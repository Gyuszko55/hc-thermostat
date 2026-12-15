"""Who is asking (hcd 0.2.0): Home Assistant's ingress is the owner; everyone else logs in with a name and password
(`users:` in the settings, roles from core.roles). With no `users:` the old way stays: the `web_allow` addresses
(or anyone, when that list is empty) read as "service" – view and export, nothing more.

Passwords: only scrypt hashes are kept (`python -m hcd hash-password`); sessions live in memory (12 hours), a
restart logs everyone out. After 5 failed logins for a name or from an address, that name / address is refused for
5 minutes.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import logging
import secrets
import time
from typing import Any, Callable, Iterable

from hc_core import roles

from .config import User

_LOGGER = logging.getLogger(__name__)
INGRESS = "172.30.32.2"  # the Supervisor's ingress proxy: only Home Assistant administrators reach the panel
COOKIE = "hcd_session"
SESSION_S = 12 * 3600
MAX_FAILS = 5
LOCK_S = 300
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1


# --- passwords ---------------------------------------------------------------------------------------------------
def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        tag, n, r, p, salt, dk = stored.split("$")
        if tag != "scrypt":
            return False
        n, r, p = int(n), int(r), int(p)
        want = base64.b64decode(salt), base64.b64decode(dk)
        got = hashlib.scrypt(password.encode("utf-8"), salt=want[0], n=n, r=r, p=p, dklen=len(want[1]),
                             maxmem=max(64 * 1024 * 1024, 256 * n * r))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, want[1])


_DUMMY = hash_password("-", b"0123456789abcdef")  # an unknown name costs the same time as a known one


# --- who ---------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Ident:
    name: str
    role: str
    via: str  # ingress | login | allow

    def can(self, what: str) -> bool:
        return roles.can(self.role, what)

    def caps(self) -> list[str]:
        return sorted(roles.CAN.get(self.role, ()))

    def role_name(self, lang: str = "hu") -> str:
        return roles.NAMES.get(lang, roles.NAMES["en"]).get(self.role, self.role)


class Auth:
    def __init__(self, users: Iterable[User] = (), clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], Any] | None = None) -> None:
        self.users = {u.name: u for u in users}
        self.grants = roles.grants({"who": u.name, "role": u.role, "until": u.until} for u in self.users.values())
        self.clock = clock  # sessions and lock-outs
        self.wall = wall  # the time an assignment's `until` is checked against (None: now)
        self.sessions: dict[str, tuple[str, float]] = {}  # token -> (user, expires)
        self.fails: dict[str, int] = {}  # "n:name" / "a:address" -> failures in a row
        self.locked: dict[str, float] = {}  # key -> until

    @property
    def logins(self) -> bool:
        """users are configured: non-ingress requests must log in"""
        return bool(self.users)

    def role(self, name: str) -> str | None:
        return roles.role_of(name, self.grants, now=self.wall() if self.wall else None)

    def identify(self, remote: str | None, headers: Any, cookies: Any) -> Ident | None:
        if remote == INGRESS:
            h = headers or {}
            name = h.get("X-Remote-User-Name") or h.get("X-Remote-User-Display-Name") or "ingress"
            return Ident(str(name), roles.OWNER, "ingress")
        if not self.logins:
            return Ident(remote or "?", roles.SERVICE, "allow")  # as before 0.2.0: the allow list is the gate
        token = (cookies or {}).get(COOKIE)
        got = self.sessions.get(token) if token else None
        if got is None:
            return None
        name, expires = got
        if self.clock() >= expires:
            self.sessions.pop(token, None)
            return None
        role = self.role(name)
        if role is None:  # the assignment ended meanwhile
            self.sessions.pop(token, None)
            return None
        return Ident(name, role, "login")

    # --- logging in --------------------------------------------------------------------------------------------
    def _is_locked(self, key: str) -> bool:
        until = self.locked.get(key)
        if until is None:
            return False
        if self.clock() < until:
            return True
        self.locked.pop(key, None)
        self.fails.pop(key, None)
        return False

    def _fail(self, key: str) -> None:
        n = self.fails.get(key, 0) + 1
        self.fails[key] = n
        if n >= MAX_FAILS:
            self.locked[key] = self.clock() + LOCK_S
            self.fails[key] = 0

    def login(self, name: str, password: str, remote: str | None) -> tuple[str | None, str]:
        """(a session token, "ok") or (None, why: "locked" | "bad" | "ended")."""
        name = (name or "").strip()
        keys = [f"n:{name.lower()}", f"a:{remote or '?'}"]
        if any(self._is_locked(k) for k in keys):
            _LOGGER.warning("login refused (locked): %r from %s", name, remote)
            return None, "locked"
        user = self.users.get(name)
        ok = verify_password(password or "", user.password_hash if user else _DUMMY) and user is not None
        if not ok:
            for k in keys:
                self._fail(k)
            _LOGGER.warning("failed login: %r from %s", name, remote)
            return None, "bad"
        if self.role(name) is None:
            _LOGGER.warning("login refused (assignment ended): %r from %s", name, remote)
            return None, "ended"
        for k in keys:
            self.fails.pop(k, None)
        now = self.clock()
        self.sessions = {t: v for t, v in self.sessions.items() if v[1] > now}
        token = secrets.token_urlsafe(32)
        self.sessions[token] = (name, now + SESSION_S)
        _LOGGER.info("login: %s (%s) from %s", name, self.role(name), remote)
        return token, "ok"

    def logout(self, token: str | None) -> None:
        if token:
            self.sessions.pop(token, None)
