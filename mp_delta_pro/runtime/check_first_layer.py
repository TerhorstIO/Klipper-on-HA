"""Use the real bed splitter and file wrapper. No motion hardware required."""
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from extras import aio_executor, bed_mesh, gcode_move
from extras import mp_kaltstart
import mp_first_layer as fl

class TrimTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = tmp/'test.gcode'
        self.file.write_bytes(b';MP20PATH\n;LAYER_CHANGE\n;Z:0.2\n;HEIGHT:0.2\n')
        self.p = p = Mock()
        p.get_start_args.return_value = dict(config_file=str(tmp/'printer.cfg'),
                                              start_reason='startup')
        self.profile = profile = Mock()
        profile.get_profile_name.return_value = 'example'
        profile.get_probed_matrix.return_value = [[.1]]
        profile.calc_z.side_effect = lambda x,y: .1
        self.spec = dict(mesh='example',
                         points_sha256=fl.digest(b'[[0.1]]'),
                         zones=[dict(name='demo', x=[12,22,48,60],
                                     y=[-108,-100,-86,-70], z=.024),
                                dict(name='demo2', x=[-50,-35,-16,-8],
                                     y=[72,86,100,108], z=-.012)])
        (tmp/'mp_first_layer.json').write_text(json.dumps(self.spec))
        self.bed = b = bed_mesh.BedMesh.__new__(bed_mesh.BedMesh)
        b.z_mesh = profile
        b.fade_start = b.fade_end = b.FADE_DISABLE
        b.tool_offset = b.fade_target = 0.
        b.log_fade_complete = False
        b.last_position = [0.,0.,.35,0.]
        b.toolhead = Mock()
        self.moves = []
        b.toolhead.move.side_effect = lambda q,f: self.moves.append(q[:])
        b.toolhead.get_position.side_effect = lambda: self.moves[-1][:]
        b.splitter = bed_mesh.MoveSplitter.__new__(bed_mesh.MoveSplitter)
        b.splitter.initialize(profile, 0.)
        b.splitter.move_check_distance = 3.
        b.splitter.split_delta_z = .01
        self.gm = gm = gcode_move.GCodeMove.__new__(gcode_move.GCodeMove)
        gm.saved_states = {}
        gm.move_transform = b
        gm.base_position = [0.,0.,-.15,0.]
        executor = SimpleNamespace(submit=lambda f,*args: f(*args))
        stream = io.open(self.file,'rb',buffering=0)
        wrapped = aio_executor.WrapperAIO(executor, stream)
        self.stream = self.enterContext(io.TextIOWrapper(io.BufferedReader(wrapped),newline=''))
        self.stream.readline()
        self.sd = Mock(current_file=self.stream,executor=executor)
        self.sd.is_cmd_from_sd.return_value = True
        self.pause = SimpleNamespace(is_paused=False)
        objects = dict(gcode_move=gm,bed_mesh=b,virtual_sdcard=self.sd,pause_resume=self.pause)
        p.lookup_object.side_effect = objects.get
        p.add_object.side_effect = objects.__setitem__
        cfg = Mock()
        cfg.get_printer.return_value = p
        mp_kaltstart.load_config(cfg)
        self.obj = objects['mp_first_layer']
        self.obj.connect()

    def send(self,x,y,z=.2,e=1.,dz=0.):
        q = [float(x),float(y),z-.15,float(e)]
        original = q[:]
        self.gm.move_with_transform(q, 20.)
        self.assertEqual(q, original)
        self.assertEqual(self.moves[-1][:2], q[:2])
        self.assertEqual(self.moves[-1][3], e)
        self.assertAlmostEqual(self.moves[-1][2], q[2]+(.1 if self.bed.z_mesh else 0)+dz)
        for actual, expected in zip(self.gm.position_with_transform(),q):
            self.assertAlmostEqual(actual, expected)
    def test_move(self):
        pos = self.stream.tell()
        self.send(40,0)
        self.assertEqual(pos,self.stream.tell())
        self.send(40,-97,e=4.,dz=.024)
        self.assertTrue(any(.151<p[2]<.173 for p in self.moves))
        self.send(-25,97,e=6.,dz=-.012)
        self.send(-25,97,z=.38,e=6.)
        self.send(-25,97,z=.5,e=7.)
        self.send(40,-97,z=.38,e=9.)
        self.send(-60,10)
        self.send(-125,-10)
        self.send(-25,-96)
        self.send(30,96)
        self.send(-25,116)
        self.send(82,-93)
    def test_height_and_opt_out(self):
        self.obj.spec['zones'][0]['skip_body_sha256'] = [fl.header(self.file.read_bytes())[1]]
        self.send(40,-97)
        self.send(-25,97,dz=-.012)
        self.send(-25,97,z=.5)
        self.obj.height = .3
        self.send(-25,97,z=.3,dz=-.012)
        self.send(-25,97,z=.5)
    def test_mesh_and_manual(self):
        self.bed.z_mesh = None
        self.send(-25,97)
        self.bed.z_mesh = self.profile
        self.sd.is_cmd_from_sd.return_value = False
        self.send(40,-97)
        self.sd.is_cmd_from_sd.return_value = True
        self.send(-25,97,dz=-.012)
        self.sd.is_cmd_from_sd.return_value = False
        self.pause.is_paused = True
        self.gm.saved_states['PAUSE_STATE'] = {'last_position':[-25.,97.,.2-.15,1.]}
        self.send(-25,97,dz=-.012,e=3.)
        self.send(0,0,z=5)
        self.send(-25,97,dz=-.012)
        self.sd.current_file = None
        self.send(40,-97)
    def test_new_calibration(self):
        self.profile.get_probed_matrix.return_value = [[.2]]
        self.send(40,-97)
        self.assertFalse(self.obj.zones)
    def test_invalid(self):
        spec = copy.deepcopy(self.spec)
        spec['zones'][0]['z'] = -.1
        with self.assertRaises(ValueError):
            fl.validate(spec)
        spec = copy.deepcopy(self.spec)
        spec['zones'].append(spec['zones'][0])
        with self.assertRaises(ValueError):
            fl.validate(spec)

if __name__ == '__main__':
    unittest.main()
