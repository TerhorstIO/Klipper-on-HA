"""Local first-layer trim in build-plate coordinates, upstream of BedMesh.

An optional per-machine JSON file enables this transform. No G-code commands,
no persistent offsets, no modification of probing data or queued files.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ramp(x):
    x = max(0., min(x, 1.))
    return x*x*(3. - 2.*x)


def weight(x, bounds):
    a, b, c, d = bounds
    return ramp((x-a)/(b-a))*ramp((d-x)/(d-c))


def validate(data):
    def check(ok):
        if not ok:
            raise ValueError("Invalid first layer calibration")
    check(isinstance(data['mesh'], str) and data['mesh'])
    check(re.fullmatch('[a-f0-9]{64}', data['points_sha256']))
    zones = data['zones']
    check(1 <= len(zones) <= 8)
    for i, zone in enumerate(zones):
        check(isinstance(zone['name'], str) and abs(zone['z']) <= .030)
        for key in ('x', 'y'):
            a, b, c, d = zone[key]
            check(-135 <= a and a+5 <= b <= c and c+5 <= d <= 135)
        for other in zones[:i]:
            check(any(zone[k][-1] <= other[k][0] or other[k][-1] <= zone[k][0]
                      for k in ('x', 'y')))
        for item in zone.get('skip_body_sha256', []):
            check(re.fullmatch('[a-f0-9]{64}', item))
    return data


def header(data):
    body = data.replace(b'\r', b'').split(b';MP20PATH', 1)[-1]
    match = re.search(rb'(?m)^;LAYER_CHANGE\n;Z:([0-9]+(?:\.[0-9]+)?)\s*$', body)
    height = float(match[1]) if match else None
    return height, digest(body[:1536])


def crosses(a, b, zone):
    for i, key in enumerate(('x', 'y')):
        bounds = zone[key]
        if max(a[i], b[i]) <= bounds[0] or min(a[i], b[i]) >= bounds[-1]:
            return False
    return True


def intermediate(a, b, zones):
    # Split exactly at each zone boundary. Avoid short chords outside blends.
    dx, dy = b[0]-a[0], b[1]-a[1]
    distance = math.hypot(dx, dy)
    if distance <= .25:
        return
    cuts = {0., 1.}
    for zone in zones:
        for i, key, delta in ((0, 'x', dx), (1, 'y', dy)):
            if delta:
                for val in zone[key]:
                    t = (val-a[i])/delta
                    if 0. < t < 1.:
                        cuts.add(t)
    cuts = sorted(cuts)
    previous = 0.
    for left, right in zip(cuts, cuts[1:]):
        mid = .5*(left+right)
        x, y = a[0]+mid*dx, a[1]+mid*dy
        for zone in zones:
            u, v = zone['x'], zone['y']
            if not (u[0] < x < u[3] and v[0] < y < v[3]):
                continue
            # At most 1 mm in Y and 0.25 mm across narrow X transitions.
            scale = distance
            if x < u[1] or x > u[2]:
                scale = max(scale, abs(dx)*4)
            count = max(1, math.ceil((right-left)*scale))
            for i in range(count+1):
                t = left + (right-left)*i/count
                if min(t-previous, 1.-t)*distance > .00005:
                    yield [p+t*(q-p) for p, q in zip(a, b)]
                    previous = t
            break


class FirstLayer:
    def __init__(self, printer, spec):
        self.printer = printer
        self.spec = validate(spec)
        self.job = self.profile = self.height = self.sent = None
        self.bias = 0.
        self.zones = []
        self.ready = False
        printer.register_event_handler('klippy:connect', self.connect)

    def connect(self):
        self.gm = self.printer.lookup_object('gcode_move')
        self.bed = self.printer.lookup_object('bed_mesh')
        self.sd = self.printer.lookup_object('virtual_sdcard')
        if self.gm.move_transform is not self.bed:
            raise self.printer.config_error("First layer trim needs BedMesh as the only transform")
        self.gm.set_move_transform(self, force=True)
        self.ready = True

    def _select(self, job, profile):
        self.job, self.profile = job, profile
        self.height, self.zones = None, []
        if not job or not profile or profile.get_profile_name() != self.spec['mesh']:
            return
        points = json.dumps(profile.get_probed_matrix(), separators=(',', ':'))
        if digest(points.encode()) != self.spec['points_sha256']:
            logging.warning('First layer trim inactive: changed measurement')
            return
        try:
            # Read at most 32 KiB without moving the SD stream's file cursor.
            fd = job.fileno()
            part = self.sd.executor.submit(os.pread, fd, 32768, 0)
            h, body = header(part)
        except (OSError, ValueError, AttributeError):
            logging.exception('First layer trim skipped: no usable file header')
            return
        self.height = h
        self.zones = [z for z in self.spec['zones']
                      if body not in z.get('skip_body_sha256', [])]
        logging.info('First layer trim: Z=%s, zones=%s', h,
                     [z['name'] for z in self.zones])

    def _nominal(self, actual):
        p = list(actual)
        if self.bias and self.sent is self.bed.get_mesh() and all(
                abs(u-v) < .000001 for u, v in zip(p[:3], self.xyz)):
            p[2] -= self.bias
        return p

    def get_position(self):
        return self._nominal(self.bed.get_position())

    def _send(self, p, speed, dz=0.):
        q = list(p)
        q[2] += dz
        self.bed.move(q, speed)
        self.sent, self.bias = self.bed.get_mesh(), dz
        if dz:
            self.xyz = q[:3]

    @staticmethod
    def _trim(p, zones):
        return sum(z['z']*weight(p[0], z['x'])*weight(p[1], z['y']) for z in zones)

    def move(self, newpos, speed):
        profile, job = self.bed.get_mesh(), self.sd.current_file
        if self.job is not job or self.profile is not profile:
            self._select(job, profile)
        if not self.zones or not job or not profile:
            return self._send(newpos, speed)
        z = newpos[2] - self.gm.base_position[2]
        if z < .1499 or z > .3501:
            return self._send(newpos, speed)
        a = self._nominal(self.bed.last_position)
        if not self.sd.is_cmd_from_sd():
            # The built-in RESUME restores the saved point from outside SD.
            state = self.gm.saved_states.get('PAUSE_STATE', {})
            pause = self.printer.lookup_object('pause_resume', None)
            if not (pause and pause.is_paused and state and self.height is not None
                    and state['last_position'][:3] == newpos[:3]):
                # A manual E-only operation leaves the tip where it is.
                same = all(abs(x-y) < 1.e-7 for x, y in zip(a[:3], newpos[:3]))
                dz = self.bed.last_position[2]-a[2] if same else 0.
                return self._send(newpos, speed, dz)
        if self.height is None:
            # Non-Prusa files: infer the first plane from a flat XY deposition,
            # never from a travel hop or an E-only purge.
            if (abs(a[2]-newpos[2]) > .000001 or newpos[3] <= a[3]
                    or a[:2] == newpos[:2]):
                return self._send(newpos, speed)
            self.height = z
        if abs(z-self.height) > .00051:
            return self._send(newpos, speed)
        zones = [zone for zone in self.zones if crosses(a, newpos, zone)]
        if not zones:
            return self._send(newpos, speed)
        if abs(a[2]-newpos[2]) < .000001:
            for p in intermediate(a, newpos, zones):
                self._send(p, speed, self._trim(p, zones))
        self._send(newpos, speed, self._trim(newpos, zones))

    def get_status(self, eventtime):
        return {'mesh': self.spec['mesh'], 'first_layer': self.height,
                'active_zones': [z['name'] for z in self.zones]
                    if self.ready and self.sd.current_file is self.job
                    and self.bed.get_mesh() is self.profile else [],
                'last_trim': self.bias}


def attach(config):
    printer = config.get_printer()
    args = printer.get_start_args()
    file = Path(args['config_file']).with_name('mp_first_layer.json')
    if file.exists():
        try:
            extra = FirstLayer(printer, json.loads(file.read_text('utf-8')))
        except (KeyError, OSError, TypeError, ValueError) as e:
            raise config.error('mp_first_layer.json: %s' % (e,))
        printer.add_object('mp_first_layer', extra)
