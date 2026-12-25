"""Offline tests. Run with Python 3.11+ and PyYAML from any directory."""
import builtins
import io
import json
import os
from pathlib import Path
import signal
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import yaml

APP = Path(__file__).resolve().parents[1] / 'mp_delta_pro'
sys.path.insert(0, str(APP / 'runtime'))
import diagnose
import mp_usb
import start

PRINTER_CODE = '0000:00:15.0/1-2/1a86:7523/0264'
ZIGBEE_CODE = '0000:00:15.0/1-4/1a86:7523/a233'
CONTROLLER = '0000_00_15.0' if os.name == 'nt' else '0000:00:15.0'


class UsbTest(unittest.TestCase):
    def setUp(self):
        # Simulate sysfs and device nodes in a private directory. Text files
        # stand in for symlinks so Windows needs no symlink privileges.
        nodes = self.nodes = {}

        class UsbPath(type(Path())):
            def symlink_to(self, target, target_is_directory=False):
                self.write_text(str(target), 'utf-8')

            def resolve(self, strict=False):
                if self.name == 'device':
                    return Path(self.read_text('utf-8')).resolve(strict=strict)
                return super().resolve(strict=strict)

            def lstat(self):
                if self in nodes:
                    return nodes[self]
                return super().lstat()

        self.root = UsbPath(self.enterContext(TemporaryDirectory()))
        dev, run, tty = self.root / 'dev', self.root / 'run', self.root / 'sys/class/tty'
        for folder in (dev / 'serial/by-id', run, tty):
            folder.mkdir(parents=True)
        fake_os = SimpleNamespace(major=lambda d: d[0], minor=lambda d: d[1],
                                  readlink=lambda p: p.read_text('utf-8'))
        self.enterContext(patch.multiple(mp_usb, SYS=tty, DEV=dev, RUN=run, os=fake_os,
                                         LINK=run / 'printer-serial', LOCK=run / 'usb.json'))
        # Windows does not permit colons in a controller directory name.
        self.code = PRINTER_CODE.replace('0000:00:15.0', CONTROLLER)
        self.zigbee_code = ZIGBEE_CODE.replace('0000:00:15.0', CONTROLLER)
        self.enterContext(patch.multiple(mp_usb, PRINTER_CODE=self.code,
                                         ZIGBEE_CODE=self.zigbee_code))
        self.attach(0, '1-4', bcd='A233')
        self.printer = self.attach(1, '1-2')
        self.node = dev / 'ttyUSB1'
        # Both CH340s report the same name. The single alias points at Zigbee.
        self.alias = dev / 'serial/by-id/usb-1a86_USB_Serial-if00-port0'
        self.alias.symlink_to(dev / 'ttyUSB0')

    def attach(self, minor, port, *, controller=CONTROLLER, product='7523', bcd='0264'):
        name = f'ttyUSB{minor}'
        tty = mp_usb.SYS / name
        tty.mkdir(exist_ok=True)
        usb = self.root / 'sys/devices' / controller / 'usb1' / port
        interface = usb / (port + '_1.0') / name
        interface.mkdir(parents=True, exist_ok=True)
        (tty / 'device').symlink_to(interface)
        (tty / 'dev').write_text(f'188:{minor}\n', 'ascii')
        for attr, value in [('idVendor', '1A86'), ('idProduct', product), ('bcdDevice', bcd),
                            ('devnum', '6' if port == '1-2' else '5')]:
            (usb / attr).write_text(value + '\n', 'ascii')
        self.nodes[mp_usb.DEV / name] = SimpleNamespace(
            st_mode=stat.S_IFCHR, st_rdev=(188, minor), st_gid=20, st_ino=100 + minor)
        return usb

    def assert_unbound(self):
        self.assertFalse(mp_usb.LINK.exists())
        self.assertFalse(mp_usb.LOCK.exists())
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()

    def test_duplicate_ch340_uses_physical_port_and_revision(self):
        zigbee, printer = mp_usb.survey()
        self.assertEqual(zigbee['chip'], printer['chip'])
        self.assertEqual(zigbee['code'], self.zigbee_code)
        self.assertEqual(printer['code'], self.code)
        bound = mp_usb.bind(self.code)
        self.assertEqual(bound['name'], 'ttyUSB1')
        self.assertEqual(bound['gid'], 20)
        self.assertEqual(mp_usb.os.readlink(mp_usb.LINK), str(self.node))
        self.assertEqual(mp_usb.verify_current(), bound)
        mp_usb.clear()
        self.assert_unbound()

    def swap_ttys(self):
        self.attach(0, '1-2')
        self.attach(1, '1-4', bcd='A233')
        self.alias.symlink_to(mp_usb.DEV / 'ttyUSB1')

    def test_number_swap_requires_explicit_restart(self):
        mp_usb.bind(self.code)
        self.swap_ttys()
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()
        page = diagnose.render().decode()
        self.assertEqual(page.count('class="candidate"'), 1)
        self.assertIn('class="candidate"><div><h3>/dev/ttyUSB0', page)
        self.assertIn('/dev/ttyUSB1</h3><span>Für Zigbee reserviert', page)
        calls = self.simulate_start(dict(mode='test', usb_port=self.code))
        calls.run.assert_called_once_with('test', False)
        bound = mp_usb.verify_current()
        self.assertEqual(bound['name'], 'ttyUSB0')
        self.assertEqual(bound['code'], self.code)
        self.assertEqual(mp_usb.os.readlink(mp_usb.LINK), str(mp_usb.DEV / 'ttyUSB0'))

    def test_printer_on_unlisted_tty_is_rejected(self):
        (mp_usb.SYS / 'ttyUSB1').rename(mp_usb.SYS / 'unplugged')
        self.attach(2, '1-2')
        self.assertEqual(mp_usb.identify('ttyUSB2')['code'], self.code)
        with self.assertRaises(RuntimeError):
            mp_usb.bind(self.code)
        self.assert_unbound()
        self.assertNotIn('class="candidate"', diagnose.render().decode())

    def test_two_matching_ttys_are_ambiguous(self):
        self.attach(0, '1-2')
        with self.assertRaises(RuntimeError):
            mp_usb.bind(self.code)
        self.assert_unbound()

    def test_rejected_binding_clears_previous_pairing(self):
        for code in ('', 'off', 'ttyUSB1', str(self.alias), mp_usb.identify('ttyUSB0')['code']):
            with self.subTest(code=code):
                mp_usb.bind(self.code)
                with self.assertRaises(RuntimeError):
                    mp_usb.bind(code)
                self.assert_unbound()

    def test_other_adapters_rejected_even_with_matching_configuration(self):
        for port, kwargs in [('1-2', {'product': '1234'}), ('1-2', {'bcd': 'a233'}),
                             ('1-2', {'bcd': '0265'}), ('1-3', {}),
                             ('1-2', {'controller': '0000_00_14.0'})]:
            with self.subTest(port=port, **kwargs):
                self.attach(1, port, **kwargs)
                wrong_code = mp_usb.identify('ttyUSB1')['code']
                self.assertNotEqual(self.code, wrong_code)
                for code in (self.code, wrong_code):
                    with self.assertRaises(RuntimeError):
                        mp_usb.bind(code)
                    self.assert_unbound()
                self.assertNotIn('class="candidate"', diagnose.render().decode())

    def test_device_node_must_match_sysfs(self):
        node = self.nodes[self.node]
        for mode, rdev in [(stat.S_IFREG, (188, 1)), (stat.S_IFLNK, (188, 1)),
                           (stat.S_IFCHR, (188, 0)), (stat.S_IFCHR, (189, 1))]:
            with self.subTest(mode=mode, rdev=rdev):
                node.st_mode, node.st_rdev = mode, rdev
                with self.assertRaises(RuntimeError):
                    mp_usb.bind(self.code)
                self.assert_unbound()

    def test_unplug_never_falls_back_to_zigbee(self):
        mp_usb.bind(self.code)
        (mp_usb.SYS / 'ttyUSB1').rename(mp_usb.SYS / 'unplugged')
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()
        self.assertEqual([row['name'] for row in mp_usb.survey()], ['ttyUSB0'])
        self.assertNotIn('class="candidate"', diagnose.render().decode())

    def test_same_tty_on_other_hub_port_or_controller(self):
        mp_usb.bind(self.code)
        self.attach(1, '1-2.3')
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()
        self.attach(1, '1-2', controller='0000_00_14.0')
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()

    def test_replug_same_port_requires_fresh_binding(self):
        mp_usb.bind(self.code)
        (self.printer / 'devnum').write_text('20\n', 'ascii')
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()
        self.assertEqual(mp_usb.bind(self.code)['device'], '20')
        self.nodes[self.node].st_ino += 1
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()

    def test_link_change_and_incomplete_lock(self):
        mp_usb.bind(self.code)
        mp_usb.LINK.unlink()
        mp_usb.LINK.symlink_to(mp_usb.DEV / 'ttyUSB0')
        with self.assertRaises(RuntimeError):
            mp_usb.verify_current()
        mp_usb.bind(self.code)
        for invalid in ('{', 'null', '{}'):
            with self.subTest(invalid=invalid):
                mp_usb.LOCK.write_text(invalid, 'ascii')
                with self.assertRaises(RuntimeError):
                    mp_usb.verify_current()

    def test_change_during_binding_rolls_back(self):
        snapshot = mp_usb.snapshot

        def replug(code):
            result = snapshot(code)
            (self.printer / 'devnum').write_text('9', 'ascii')
            return result

        with patch.object(mp_usb, 'snapshot', side_effect=replug):
            with self.assertRaises(RuntimeError):
                mp_usb.bind(self.code)
        self.assert_unbound()

    def test_diagnose_reads_sysfs_without_opening_devices(self):
        def guard(opener):
            def checked(filename, *args, **kwargs):
                if Path(filename).is_relative_to(mp_usb.DEV):
                    self.fail(f'Device access during diagnosis: {filename}')
                return opener(filename, *args, **kwargs)
            return checked

        with (patch.object(builtins, 'open', guard(builtins.open)),
              patch.object(io, 'open', guard(io.open)),
              patch.object(os, 'open', guard(os.open))):
            page = diagnose.render('A < B & C').decode()
        self.assertIn('A &lt; B &amp; C', page)
        self.assertEqual(page.count('class="candidate"'), 1)
        self.assertIn(self.code, page)
        self.assertIn('Für Zigbee reserviert', page)
        self.assertNotIn(mp_usb.identify('ttyUSB0')['code'], page)
        self.assert_unbound()

    def test_missing_sysfs_attribute_keeps_diagnosis_available(self):
        (self.printer / 'bcdDevice').unlink()
        zigbee, printer = mp_usb.survey()
        self.assertEqual(zigbee['name'], 'ttyUSB0')
        self.assertIn('error', printer)
        self.assertNotIn('class="candidate"', diagnose.render().decode())
        with self.assertRaises(RuntimeError):
            mp_usb.bind(self.code)
        self.assert_unbound()

    def simulate_start(self, options, access=True, on_drop=None):
        (self.root / 'options.json').write_text(json.dumps(options), 'utf-8')
        with (patch.object(start, 'DATA', self.root),
              patch.object(start.logging, 'basicConfig'),
              patch.object(start.log, 'error'),
              patch.object(start.os, 'access', return_value=access) as permission,
              patch.object(start.signal, 'signal'),
              patch.object(start, 'drop', side_effect=on_drop) as drop,
              patch.object(start, 'prepare') as prepare,
              patch.object(start, 'run') as run,
              patch.object(diagnose, 'serve') as serve):
            start.main()
        return SimpleNamespace(drop=drop, prepare=prepare, run=run, serve=serve,
                               permission=permission)

    def test_diagnose_and_unconfirmed_test_do_not_launch_services(self):
        for options in ({}, {'mode': 'diagnose', 'usb_port': self.code},
                        {'mode': 'test', 'usb_port': 'off'}, {'mode': 'druck'},
                        {'mode': 'invalid'}, {'screen': 'false'}):
            with self.subTest(options=options):
                calls = self.simulate_start(options)
                calls.drop.assert_called_once_with()
                calls.serve.assert_called_once()
                calls.prepare.assert_not_called()
                calls.permission.assert_not_called()
                calls.run.assert_not_called()
                self.assert_unbound()

    def test_diagnosis_stops_and_closes_listener(self):
        for sig, reason in [(signal.SIGTERM, ''), (signal.SIGINT, 'Adapter fehlt')]:
            with self.subTest(sig=sig), patch.object(diagnose, 'ThreadingHTTPServer') as factory:
                prev = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
                server = factory.return_value.__enter__.return_value

                def stop():
                    self.assertLessEqual(server.timeout, 1)
                    self.assertEqual(server.reason, reason)
                    handler = signal.getsignal(sig)
                    self.assertIsNot(handler, prev[sig])
                    handler(sig, None)

                server.handle_request.side_effect = stop
                self.assertIsNone(diagnose.serve(reason))
                server.handle_request.assert_called_once_with()
                factory.return_value.__exit__.assert_called_once()
                for s in prev:
                    self.assertIs(signal.getsignal(s), prev[s])
                self.assert_unbound()

    def test_confirmed_port_without_permission_shows_diagnosis(self):
        calls = self.simulate_start(dict(mode='test', usb_port=self.code), access=False)
        calls.permission.assert_called_once_with(mp_usb.LINK, os.R_OK | os.W_OK)
        calls.serve.assert_called_once()
        calls.run.assert_not_called()

    def test_number_swap_before_launch_returns_to_diagnosis(self):
        calls = self.simulate_start(dict(mode='test', usb_port=self.code),
                                    on_drop=lambda gid: self.swap_ttys())
        calls.drop.assert_called_once_with(20)
        calls.serve.assert_called_once()
        calls.run.assert_not_called()

    def test_confirmed_port_uses_bound_group(self):
        calls = self.simulate_start(dict(mode='test', usb_port=self.code))
        calls.prepare.assert_called_once_with()
        calls.drop.assert_called_once_with(20)
        calls.permission.assert_called_once_with(mp_usb.LINK, os.R_OK | os.W_OK)
        calls.run.assert_called_once_with('test', False)
        calls.serve.assert_not_called()

    def test_no_adapters_stays_in_diagnosis(self):
        mp_usb.SYS.rename(self.root / 'unplugged')
        calls = self.simulate_start(dict(mode='druck', usb_port=self.code))
        calls.run.assert_not_called()
        calls.serve.assert_called_once()
        self.assertIn('Kein ttyUSB-Gerät', diagnose.render().decode())
        self.assert_unbound()


class ManifestTest(unittest.TestCase):
    def test_manual_start_in_diagnosis_with_only_two_devices(self):
        config = yaml.safe_load((APP / 'config.yaml').read_text('utf-8'))
        self.assertEqual(config['boot'], 'manual')
        self.assertEqual(config['options'], dict(mode='diagnose', usb_port='off', screen=False, mqtt_status=False))
        self.assertEqual(config['services'], ['mqtt:want'])
        self.assertFalse(config.get('homeassistant_api'))
        self.assertEqual(mp_usb.PRINTER_CODE, PRINTER_CODE)
        self.assertEqual(mp_usb.ZIGBEE_CODE, ZIGBEE_CODE)
        self.assertEqual(mp_usb.ALLOWED, ('ttyUSB0', 'ttyUSB1'))
        self.assertCountEqual(config['devices'], ['/dev/ttyUSB0', '/dev/ttyUSB1'])
        self.assertTrue(config['ingress'])
        self.assertTrue(config['panel_admin'])
        self.assertEqual(config['ingress_port'], 8099)
        for key in ('uart', 'usb', 'full_access', 'privileged', 'host_network', 'ports'):
            self.assertFalse(config.get(key), key)


if __name__ == '__main__':
    unittest.main(argv=[__file__], verbosity=2)
