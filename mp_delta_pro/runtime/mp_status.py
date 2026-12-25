"""Read local Moonraker data, publish HA MQTT sensors. No command topics."""
from array import array
from bisect import bisect_right
import json
import logging
import os
from pathlib import Path
import re
import stat
import sys
import time
from urllib.request import build_opener, ProxyHandler, Request

VERSION = "0.1.8"
ID = "mp_delta_pro"
BASE = "klipper_on_ha/" + ID
LOG = logging.getLogger("MP.Status")
HTTP = build_opener(ProxyHandler({}))
FIELDS = {
    "status": ("Status", None, "printer-3d"),
    "datei": ("Datei", None, "file-document-outline"),
    "fortschritt": ("Fortschritt", "%", "progress-clock"),
    "restzeit": ("Restzeit", "min", "timer-sand"),
    "druckzeit": ("Druckzeit", "min", "timer-outline"),
    "duese": ("Düse", "°C", "printer-3d-nozzle"),
    "duese_soll": ("Düse Soll", "°C", "target"),
    "bett": ("Bett", "°C", "radiator"),
    "bett_soll": ("Bett Soll", "°C", "target"),
    "schicht": ("Schicht", None, "layers-outline"),
    "schichten": ("Schichten", None, "layers-triple"),
    "z": ("Z", "mm", "axis-z-arrow"),
    "filament": ("Filament", "m", "texture"),
}


def discovery():
    components = {}
    for key, (title, unit, icon) in FIELDS.items():
        uid = ID + "_" + key
        field = dict(platform="sensor", name=title, icon="mdi:" + icon,
                     unique_id="klipper_on_ha_" + uid, default_entity_id="sensor." + uid,
                     value_template="{{ value_json." + key + " }}", expire_after=60)
        if unit:
            field["unit_of_measurement"] = unit
        if unit == "°C":
            field.update(device_class="temperature", state_class="measurement")
        components[uid] = field
    return dict(device=dict(identifiers=["klipper_on_ha_" + ID], name="MP Delta Pro",
                            manufacturer="Monoprice", model="MP Delta Pro / Lerdge-X"),
                origin=dict(name="Klipper on HA", sw_version=VERSION),
                components=components, state_topic=BASE + "/state",
                availability_topic=BASE + "/availability", qos=1)


GCODE_ROOT = Path('/data/printer_data/gcodes')
MAX_SIZE = 256 * 1024 * 1024
MAX_MARKERS = 100000
BLOCK_SIZE = 256 * 1024
MARKER = re.compile(rb';[ \t]*(LAYER_CHANGE|CHANGE_LAYER|LAYER:[ \t]*(-?[0-9]{1,8}))[ \t]*\r?\n')


def _parts(name):
    if (not isinstance(name, str) or not name or len(name)>1024
            or any(c in name for c in ('\\', ':', '\x00'))
            or not name.lower().endswith(('.gcode', '.gco', '.g'))):
        raise ValueError('Not a relative G-code file')
    parts = name.split('/')
    if len(parts)>16 or any(not p or p.startswith('.') for p in parts):
        raise ValueError('Invalid G-code path')
    return parts


def _open_gcode(parts):
    # HA OS is Linux. Refuse paths if no safe descriptor-relative open exists.
    if os.open not in os.supports_dir_fd or not hasattr(os, 'O_NOFOLLOW'):
        raise OSError('Descriptor-relative access unavailable')
    base = os.O_RDONLY | os.O_NOFOLLOW
    directory = base | os.O_DIRECTORY
    fd = os.open('/', directory)
    try:
        for component in (*GCODE_ROOT.parts[1:], *parts[:-1]):
            nested = os.open(component, directory, dir_fd=fd)
            os.close(fd)
            fd = nested
        leaf = os.open(parts[-1], base | os.O_NONBLOCK, dir_fd=fd)
    finally:
        os.close(fd)
    return os.fdopen(leaf, 'rb')


def _key(stream):
    s = os.fstat(stream.fileno())
    if not stat.S_ISREG(s.st_mode):
        raise ValueError('Not a regular file')
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _marks(stream, size):
    # Klipper's file_position points at the next command in bytes. Use the
    # byte after each marker newline, preserving UTF-8 and CRLF byte counts.
    offsets = array('Q')
    carry = b''
    read = 0
    style = last = None
    while read < size:
        chunk = stream.read(min(BLOCK_SIZE, size-read))
        if not chunk or b'\x00' in chunk:
            return ()
        block = carry + chunk
        base = read - len(carry)
        read += len(chunk)
        for match in MARKER.finditer(block):
            i = match.start()
            if i and block[i-1] != 10 and not (base+i == 3 and block[:i] == b'\xef\xbb\xbf'):
                continue
            kind = b'CURA' if match[2] else match[1]
            if (style is not None and kind != style) or len(offsets) >= MAX_MARKERS:
                return ()
            style = kind
            if kind == b'CURA':
                n = int(match[2])
                if (last is None and n > 0) or (last is not None and n != last+1):
                    return ()
                last = n
            offsets.append(base+match.end())
        # Carry at most one short, incomplete line across block boundaries.
        tail = block[block.rfind(b'\n')+1:]
        carry = tail if len(tail) <= 128 else b'!'
    return () if last is not None and last < 0 else offsets


class LayerIndex:
    """Cache only one completed scan, including a negative result."""
    def __init__(self):
        self.key = None
        self.offsets = ()

    def layers(self, stats, sd):
        info = stats.get('info')
        info = info if isinstance(info, dict) else {}
        current, total = info.get('current_layer'), info.get('total_layer')
        total = total if type(total) is int and total > 0 else None
        if total and type(current) is int and 1 <= current <= total:
            return current, total
        size = sd.get('file_size')
        position = sd.get('file_position')
        if type(size) is not int or not 0 < size <= MAX_SIZE:
            return None, total
        try:
            name = stats.get('filename')
            with _open_gcode(_parts(name)) as stream:
                key = _key(stream)
                if key[2] != size:
                    return None, total
                if (name, key) != self.key:
                    offsets = _marks(stream, size)
                    if _key(stream) != key:
                        return None, total
                    self.key, self.offsets = (name, key), offsets
        except (OSError, ValueError, OverflowError):
            return None, total
        if not self.offsets or (total and len(self.offsets) != total):
            return None, total
        total = len(self.offsets)
        if stats.get('state') == 'complete':
            return total, total
        if type(position) is not int or not 0 <= position <= size:
            return None, total
        return bisect_right(self.offsets, position) or None, total


LAYERS = LayerIndex()


def snapshot(s):
    out = dict.fromkeys(FIELDS)
    state = s.get('webhooks', {}).get('state')
    if state != 'ready':
        out['status'] = {'startup': 'Verbindet', 'shutdown': 'Angehalten',
                         'error': 'Störung'}.get(state, 'Offline')
        return out
    stats = s.get("print_stats", {})
    job = stats.get("state")
    progress = float(s.get("virtual_sdcard", {}).get("progress") or 0)
    out['status'] = {'printing': 'Druckt', 'paused': 'Pause', 'complete': 'Fertig',
                     'error': 'Störung', 'cancelled': 'Abgebrochen'}.get(job, 'Bereit')
    if s.get('gcode_macro MP_SENSOR_BEREIT', {}).get('aktiv'):
        out['status'] = 'Messung'
    elif s.get("pause_resume", {}).get("is_paused"):
        out['status'] = 'Pause'
    for obj, key in [('heater_bed', 'bett'), ('extruder', 'duese')]:
        h = s.get(obj, {})
        for attribute, suffix in [('temperature', ''), ('target', '_soll')]:
            if h.get(attribute) is not None:
                out[key+suffix] = round(h[attribute], 1)
    if 'z' in s.get('toolhead', {}).get('homed_axes', ''):
        pos = s.get("motion_report", {}).get("live_position")
        if pos:
            out["z"] = round(pos[2], 2)
    if job not in ("printing", "paused", "complete", "cancelled", "error"):
        out.update(datei="–", fortschritt=0, druckzeit=0, filament=0)
        return out
    current, total = LAYERS.layers(stats, s.get('virtual_sdcard', {}))
    seconds = float(stats.get("print_duration") or 0)
    out.update(datei=Path(stats.get("filename") or "–").name[:230],
               fortschritt=100 if job == "complete" else round(min(1,max(0,progress))*100, 1),
               druckzeit=int(seconds/60), schicht=current, schichten=total,
               filament=round(float(stats.get('filament_used') or 0)/1000, 3))
    # File-position estimate. No fabricated zero time during warmup or idle.
    if job == "printing" and 0.02 <= progress < 1 and seconds >= 60:
        out["restzeit"] = max(1, round(seconds*(1-progress)/progress/60))
    elif job == "complete":
        out['restzeit'] = 0
    return out


def read_status():
    url = ("http://127.0.0.1:7125/printer/objects/query?webhooks&print_stats"
           "&virtual_sdcard=progress,file_position,file_size&heater_bed=temperature,target&extruder=temperature,target"
           "&toolhead=homed_axes&motion_report=live_position&pause_resume=is_paused"
           "&gcode_macro%20MP_SENSOR_BEREIT=aktiv")
    try:
        with HTTP.open(url, timeout=2) as resp:
            return snapshot(json.load(resp)["result"]["status"])
    except Exception:
        return snapshot({})


def publish(mqtt, service, stop):
    # No command handler, no subscription and no incoming printer commands.
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="klipper-on-ha-"+ID)
    if service.get('ssl'):
        client.tls_set()
    client.username_pw_set(service['username'], service['password'])
    client.will_set(BASE+"/availability", "offline", qos=1, retain=True)
    client.connect(service['host'], int(service['port']), keepalive=25)
    deadline = time.monotonic()+10
    while not client.is_connected():
        if client.loop(timeout=1) or time.monotonic()>deadline or stop():
            raise ConnectionError
    def send(topic, data, retain=False):
        result = client.publish(topic, data, qos=1, retain=retain)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError
    send("homeassistant/device/"+ID+"/config", json.dumps(discovery()), True)
    send(BASE+"/availability", "online", True)
    LOG.info("MQTT verbunden. Statusmeldungen aktiv.")
    due = 0
    while not stop():
        if client.loop(timeout=1) or not client.is_connected():
            raise ConnectionError
        if time.monotonic() >= due:
            send(BASE+"/state", json.dumps(read_status(), allow_nan=False))
            due = time.monotonic()+5
    send(BASE+"/availability", "offline", True)
    client.loop(timeout=.2)
    client.disconnect()


def worker(token, stop):
    # Use the Paho package already pinned in Moonraker's isolated environment.
    for site in Path('/opt/moonraker-env/lib').glob('python*/site-packages'):
        sys.path.append(str(site))
    import paho.mqtt.client as mqtt
    while not stop():
        try:
            req = Request('http://supervisor/services/mqtt',
                          headers={"Authorization": "Bearer " + token})
            with HTTP.open(req, timeout=5) as response:
                service = json.load(response)["data"]
            publish(mqtt, service, stop)
        except Exception as exc:
            # Do not log request details, endpoints, payloads or credentials.
            LOG.warning("MQTT-Status pausiert (%s), neuer Versuch in 30 s", type(exc).__name__)
            for _ in range(30):
                if stop():
                    return
                time.sleep(1)
