// 0.92.0: the audit's HC Lite points (HC-095, HC-096, HC-097), run on the desk Shelly
import { test } from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { ShellySim } from "./shelly_sim.mjs";

const SCRIPT = fileURLToPath(new URL(process.env.HC_LITE_MIN ? "../shelly/hc_lite.min.js" : "../shelly/hc_lite.js", import.meta.url));
const TOK = "t0ken";
const TUE_13 = Date.UTC(2026, 10, 24, 12, 0, 0) / 1000;
const sim = (o = {}) => new ShellySim({ script: SCRIPT, kvs: { hc_lite_token: TOK, ...(o.kvs || {}) }, unix: TUE_13, ...o });
const post = (s, b) => s.http("POST", { body: { tok: TOK, ...b } });

test("HC-096: a refused switch-on is tried again at once, not after min off", () => {
  const s = sim();
  s.setTemp(20.0); s.run(320);                 // past the start-up min off: on
  assert.equal(s.relay, true);
  s.setTemp(22.0); s.run(400);                 // past min on: off
  assert.equal(s.relay, false);
  s.refuse = { "Switch.Set": 1 };              // the next switch is refused
  s.setTemp(20.0); s.run(320);                 // past min off: wants on, the first try is refused
  s.run(30);                                   // the next steps try again at once
  assert.equal(s.relay, true, "on within a step of the refusal");
  assert.ok(s.calls.some((c) => c[0] === "Switch.Set" && c[2] === "refused"));
  assert.equal(s.state().starts_today, 2, "the refused start is not counted");
  assert.notEqual(s.state().sw_err, 0);
});

test("HC-095: a refused save is tried once more", () => {
  const s = sim();
  s.setTemp(20.0); s.run(20);
  s.refuse = { "KVS.Set": 1 };
  post(s, { set: { sp_day: 21.5 } });
  s.run(20);
  const sets = s.calls.filter((c) => c[0] === "KVS.Set");
  assert.ok(sets.some((c) => c[2] === "refused"));
  assert.equal(s.state().kvs_err, null, "the second try worked");
});

test("HC-097: the web page's program only from https, or http on the home network", () => {
  const s = sim();
  s.setTemp(20.0); s.run(20);
  const page = () => s.http("GET", { query: "page=1" }).body;
  post(s, { ui_src: "http://evil.example.com/x.js" });
  assert.doesNotMatch(String(page()), /evil\.example/);
  post(s, { ui_src: "https://cdn.example.com/x.js' onload='alert(1)" });
  assert.doesNotMatch(String(page()), /onload/);
  post(s, { ui_src: "http://192.168.1.10:8123/local/hc_lite_ui.js" });
  assert.match(String(page()), /192\.168\.1\.10/);
});

test("0.93.1: http only from a real private address – not a host name that starts with 10., not all of 172", () => {
  const s = sim();
  s.setTemp(20.0); s.run(20);
  const page = () => String(s.http("GET", { query: "page=1" }).body);
  post(s, { ui_src: "http://10.example.com/x.js" });
  assert.doesNotMatch(page(), /10\.example/);
  post(s, { ui_src: "http://172.67.1.1/x.js" });
  assert.doesNotMatch(page(), /172\.67/);
  post(s, { ui_src: "http://172.20.0.5/x.js" });
  assert.match(page(), /172\.20\.0\.5/);
  post(s, { ui_src: "http://10.0.0.9:8123/local/x.js" });
  assert.match(page(), /10\.0\.0\.9/);
  post(s, { ui_src: "http://hc.local/x.js" });
  assert.match(page(), /hc\.local/);
});
