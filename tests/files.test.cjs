// Offline Lovelace card tests. Run with node --test tests/files.test.cjs
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

// Load the actual card without creating a DOM, a card instance or an HA session.
const script = readFileSync(join(__dirname, "..", "klipper-on-ha-files.js"), "utf8");
const locked = runInNewContext(script + "\nlocked", {
  HTMLElement: class {},
  customElements: { get() {}, define() {} },
});

function ready() {
  return {
    webhooks: { state: "ready" },
    print_stats: { state: "standby" },
    pause_resume: { is_paused: false },
    virtual_sdcard: { is_active: false },
    idle_timeout: { state: "Ready" },
    "gcode_macro MP_SENSOR_BEREIT": { aktiv: 0 },
    configfile: { save_config_pending: false },
    manual_probe: { is_active: false },
    motion_report: { live_velocity: 0 },
    extruder: { temperature: 205, target: 205 },
    heater_bed: { temperature: 60, target: 60 },
  };
}

test("idle printer accepts active preheating, residual heat and cold starts", () => {
  const q = ready();
  assert.equal(locked(q), "");
  q.print_stats.state = "cancelled";
  q.extruder.target = q.heater_bed.target = 0;
  assert.equal(locked(q), "");
  q.extruder.temperature = 35;
  q.heater_bed.temperature = 50;
  assert.equal(locked(q), "");
  q.print_stats.state = "complete";
  q.idle_timeout.state = "Idle";
  q.heater_bed.temperature = 24;
  assert.equal(locked(q), "");
  q.heater_bed.target = 60;
  assert.equal(locked(q), "");
});

test("preheating never overrides other start conditions", () => {
  for (const [object, field, value] of [
    ["webhooks", "state", "shutdown"],
    ["print_stats", "state", "printing"],
    ["print_stats", "state", "paused"],
    ["print_stats", "state", "error"],
    ["pause_resume", "is_paused", true],
    ["virtual_sdcard", "is_active", true],
    ["idle_timeout", "state", "Printing"],
    ["gcode_macro MP_SENSOR_BEREIT", "aktiv", 1],
    ["manual_probe", "is_active", true],
    ["configfile", "save_config_pending", true],
    ["motion_report", "live_velocity", 0.1],
  ]) {
    const q = ready();
    q[object][field] = value;
    assert.ok(locked(q), object + "." + field + "=" + value);
  }
});

test("missing status or malformed heater data blocks the start", () => {
  assert.ok(locked(null));
  for (const object of Object.keys(ready())) {
    const q = ready();
    delete q[object];
    assert.ok(locked(q), "missing " + object);
  }
  for (const heater of ["heater_bed", "extruder"]) {
    const coldSensor = ready();
    coldSensor[heater].temperature = 0;
    assert.ok(locked(coldSensor), heater + " reads zero");
    for (const field of ["temperature", "target"]) {
      for (const value of [undefined, null, "60", NaN, Infinity, -1]) {
        const q = ready();
        q[heater][field] = value;
        assert.ok(locked(q), heater + "." + field + "=" + value);
      }
    }
  }
});
