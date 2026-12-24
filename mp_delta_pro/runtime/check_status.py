"""Synthetic telemetry. Never contact an MQTT server or Moonraker."""
import json
import unittest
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


if __name__ == '__main__':
    unittest.main()
