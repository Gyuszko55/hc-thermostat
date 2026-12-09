// hc-common.js — 0.106.0 (M4b): what every HC page shares – escaping, the language, number and time formatting,
// the websocket calls with a readable error, the reason colours. The panels load it with their own ?v= (cache).

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export const langOf = (hass) => String(hass?.locale?.language || hass?.language || "en");
export const isHu = (hass) => langOf(hass).startsWith("hu");
export const pick = (texts, hass) => texts[isHu(hass) ? "hu" : "en"];

export function num(value, digits = 1, hass = null) {
  if (value === null || value === undefined || value === "" || Number.isNaN(Number(value))) return "–";
  const s = Number(value).toFixed(digits);
  return isHu(hass) ? s.replace(".", ",") : s;
}
export const temp = (value, hass = null) => (value === null || value === undefined ? "–" : `${num(value, 1, hass)} °C`);

export function time(iso, hass = null) {
  if (!iso) return "–";
  try {
    return new Date(iso).toLocaleTimeString(langOf(hass), { hour: "2-digit", minute: "2-digit" });
  } catch (e) { return String(iso); }
}

export async function ws(hass, msg) {
  try { return { ok: true, data: await hass.callWS(msg) }; }
  catch (e) { return { ok: false, error: (e && (e.message || e.code)) || String(e) }; }
}

// what a decision reason looks like on every page (heating, waiting, paused, fault)
export const REASON_TONE = {
  regulating: "heat", boost: "heat", afterheat: "heat", floor_temper: "heat", sensor_lost: "warn", frost: "warn",
  window: "pause", disabled: "pause", season_off: "pause", managed_off: "pause", safety_stop: "fault",
  at_target: "idle", restart_hold: "wait", floor_limit: "warn", valve_exercise: "idle",
};
export const toneOf = (reason) => REASON_TONE[reason] || "idle";

export const COMMON_CSS = `
  .hc-pill { display:inline-block; padding:2px 8px; border-radius:10px; font-size:12px; background: var(--secondary-background-color); }
  .hc-pill.heat { background: rgba(255,129,0,.18); color: var(--state-climate-heat-color, #ff8100); }
  .hc-pill.warn { background: rgba(255,152,0,.18); color: var(--warning-color, #ff9800); }
  .hc-pill.fault { background: rgba(219,68,55,.18); color: var(--error-color, #db4437); }
  .hc-pill.pause, .hc-pill.wait, .hc-pill.idle { color: var(--secondary-text-color); }
  .hc-muted { color: var(--secondary-text-color); }
  .hc-card { background: var(--card-background-color); border-radius: var(--ha-card-border-radius, 12px);
    box-shadow: var(--ha-card-box-shadow, none); border: 1px solid var(--divider-color); padding: 12px 16px; }
`;
