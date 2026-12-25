"""Synthetic telemetry. Never contact an MQTT server or Moonraker."""
import json
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import mp_status as m
from mp_status import discovery, snapshot


class Status(unittest.TestCase):
    def test_device(self):
        cfg = discovery()
        sensors = cfg['components']
        self.assertEqual(len(sensors), 13)
        self.assertNotIn('command_topic', json.dumps(cfg))
        self.assertEqual(len(set(c['unique_id'] for c in sensors.values())), 13)
        self.assertEqual(set(sensors), {'mp_delta_pro_'+k for k in snapshot({})})

    def test_idle(self):
        s = snapshot({'webhooks':{'state':'ready'},'extruder':{'temperature':24.56,'target':0}})
        self.assertEqual((s['status'], s['duese'], s['duese_soll']), ('Bereit',24.6,0))
        self.assertIsNone(s['restzeit'])
        self.assertIsNone(s['z'])

    def test_progress(self):
        data = {'webhooks':{'state':'ready'}, 'print_stats':{
            'state':'printing','print_duration':600, 'filename':'private/sample.gcode',
            'info':{'current_layer':12,'total_layer':40},'filament_used':1598},
            'virtual_sdcard':{'progress':.25}}
        s = snapshot(data)
        self.assertEqual((s['datei'],s['restzeit'],s['schicht'],s['filament']),
                         ('sample.gcode',30,12,1.598))
        data['print_stats']['state'] = 'paused'
        self.assertEqual(snapshot(data)['status'],'Pause')
        self.assertIsNone(snapshot(data)['restzeit'])

    def test_measurement(self):
        s = snapshot({'webhooks':{'state':'ready'}, 'gcode_macro MP_SENSOR_BEREIT':{'aktiv':1}})
        self.assertEqual(s['status'],'Messung')

    def test_stale(self):
        self.assertEqual(snapshot({})['status'],'Offline')
        s = snapshot({'webhooks':{'state':'shutdown'}, 'heater_bed':{'temperature':60}})
        self.assertEqual(s['status'],'Angehalten')
        self.assertIsNone(s['bett'])


class LayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir=Path(__file__).parent))
        self.root = Path(self.tmp).resolve()/'gcodes'
        self.root.mkdir()
        self.enterContext(patch.object(m, 'GCODE_ROOT', self.root))
        self.enterContext(patch.object(m, 'LAYERS', m.LayerIndex()))
        if os.name == 'nt':
            # Only the Linux runtime has openat. Exercise the scanner on Windows.
            self.enterContext(patch.object(m, '_open_gcode',
                              lambda parts: self.root.joinpath(*parts).open('rb')))
        self.stats = {'state':'printing', 'filename':'demo.gcode'}
        self.sd = {'file_position':0}
        self.data = {'webhooks':{'state':'ready'}, 'print_stats':self.stats,
                     'virtual_sdcard':self.sd}

    def load(self, raw):
        file = self.root/self.stats['filename']
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(raw)
        self.sd['file_size'] = len(raw)
        return file

    def value(self, position):
        self.sd['file_position'] = position
        out = snapshot(self.data)
        return out['schicht'], out['schichten']

    def test_bytes_pause_finish_and_cache(self):
        prefix = '; Düse ö €\r\nPAUSE\r\n'.encode()
        one = prefix + b';LAYER_CHANGE\r\n'
        two = one + b'G1 X12\r\n;LAYER_CHANGE\r\n'
        self.load(two + b'G1 Z3\n')
        with patch.object(m,'_marks',wraps=m._marks) as scan:
            self.assertEqual(self.value(len(one)-1), (None,2))
            self.assertEqual(self.value(len(one)), (1,2))
            self.stats['state'] = 'paused'
            self.assertEqual(self.value(len(two)-1), (1,2))
            self.assertEqual(self.value(len(two)), (2,2))
            self.stats['state'] = 'complete'
            self.assertEqual(self.value(0), (2,2))
            self.assertEqual(scan.call_count,1)
        self.stats['state'] = 'standby'
        self.assertEqual(self.value(0), (None,None))

    def test_formats_and_block_boundaries(self):
        with patch.object(m, 'BLOCK_SIZE', 7):
            for marker in (b'; CHANGE_LAYER\n', b';LAYER_CHANGE\n', b';LAYER:0\n'):
                data = b';'+b'Z'*501+b'\n'+marker+b'G1 X1\n'
                self.assertEqual(list(m._marks(io.BytesIO(data),len(data))),[len(data)-6])
            for data in (b';LAYER:0\n;LAYER:2\n', b'G1 X1 ;LAYER_CHANGE\n',
                         b';LAYER_CHANGE\n; CHANGE_LAYER\n', b';LAYER_CHANGE_EXTRA\n'):
                self.assertFalse(m._marks(io.BytesIO(data),len(data)))
            data = b';LAYER:0\n;LAYER:1\n'
            self.assertEqual(list(m._marks(io.BytesIO(data),len(data))), [9,18])

    def test_native_first_and_missing(self):
        self.stats['info']={'current_layer':7,'total_layer':9}
        self.sd['file_size']=100
        with patch.object(m,'_open_gcode',side_effect=AssertionError):
            self.assertEqual(self.value(0), (7,9))
        self.stats['info']={'current_layer':10,'total_layer':9}
        self.assertEqual(self.value(0), (None,9))
        self.stats['info']={}
        self.assertEqual(self.value(0), (None,None))
        self.load(b';LAYER_CHANGE\n')
        self.assertEqual(self.value(-1), (None,1))
        self.assertEqual(self.value(1000), (None,1))
        self.sd['file_size']+=1
        self.assertEqual(self.value(0), (None,None))

    def test_change_replace_and_remove(self):
        one = b';LAYER_CHANGE\n'
        self.load(one*2)
        self.assertEqual(self.value(len(one)*2), (2,2))
        self.stats['filename']='test/neu.gcode'
        current = self.load(one+b' '*len(one))
        self.assertEqual(self.value(len(one)*2), (1,1))
        another = self.root/'new.gcode'
        another.write_bytes(one*2)
        another.replace(current)
        self.assertEqual(self.value(len(one)*2), (2,2))
        current.unlink()
        self.assertEqual(self.value(len(one)), (None,None))

    def test_bad_paths_and_limits(self):
        self.sd['file_size']=20
        with patch.object(m,'_open_gcode',side_effect=AssertionError):
            for bad in ['../bad.gcode','a/../b.gcode','/x.gcode','a//b.gcode',
                        'a\\b.gcode','C:/x.gcode','bad.txt','a/.secret.gcode']:
                self.stats['filename']=bad
                self.assertEqual(self.value(1),(None,None))
            self.stats['filename']='ok.gcode'
            self.sd['file_size']=m.MAX_SIZE+1
            self.assertEqual(self.value(1),(None,None))

    @unittest.skipUnless(os.name=='posix','Linux descriptor-relative traversal')
    def test_symlinks_refused(self):
        original=self.load(b';LAYER_CHANGE\n')
        (self.root/'link.gcode').symlink_to(original)
        (self.root/'via').symlink_to(self.root, target_is_directory=True)
        for name in ('link.gcode','via/demo.gcode'):
            self.stats['filename']=name
            self.assertEqual(self.value(14),(None,None))


if __name__ == '__main__':
    unittest.main()
