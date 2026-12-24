# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for the patched Klippy. Never open a serial device."""
import configparser
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import unittest
from unittest.mock import Mock, patch
import zlib

import configfile
import mp_uart
import msgproto
import serialhdl

PROFILES = Path(__file__).resolve().parent / 'profiles'
FIRMWARE = Path(mp_uart.__file__).with_name('mp_klipper.dict').read_bytes()
FIXTURE_SHA256 = '692fa754a5d5ad5fcad766a770ebc55721ed20ddc3f3c8444306042a6a34bf38'


class HostTest(unittest.TestCase):
    def test_device_policy(self):
        for name in ('test.cfg', 'printer.cfg'):
            cfg = configparser.RawConfigParser()
            cfg.read(PROFILES / name, encoding='utf8')
            if name == 'test.cfg':
                self.assertEqual(cfg.sections(), ['mcu', 'printer'])
                self.assertEqual(cfg.get('printer', 'kinematics'), 'none')
            wrapper = configfile.ConfigWrapper(None, cfg, {}, 'mcu')
            mp_uart.check_config(wrapper)
            for key, value in (('serial', '/dev/ttyUSB0'), ('baud', '250000'),
                               ('canbus_uuid', '00'), ('restart_method', 'arduino')):
                original = cfg.get('mcu', key, fallback=None)
                cfg.set('mcu', key, value)
                with self.assertRaises(configparser.Error):
                    mp_uart.check_config(wrapper)
                if original is None:
                    cfg.remove_option('mcu', key)
                else:
                    cfg.set('mcu', key, original)
            with self.assertRaises(configparser.Error):
                mp_uart.check_config(configfile.ConfigWrapper(None, cfg, {}, 'mcu adxl'))

    def test_protocol(self):
        parser = msgproto.MessageParser()
        parser.process_identify(zlib.compress(FIRMWARE))
        self.assertEqual(hashlib.sha256(FIRMWARE).hexdigest(), FIXTURE_SHA256)
        self.assertEqual(json.loads(FIRMWARE)['version'], 'mp-lerdge-tft-tempo-offline')
        with self.assertRaises(RuntimeError):
            mp_uart.check_firmware(parser)
        # Simulate the pinned dictionary only within the offline test.
        with patch.object(mp_uart, 'FIRMWARE_SHA256', FIXTURE_SHA256):
            mp_uart.check_firmware(parser)
        self.assertEqual(parser.get_constant('MCU'), 'stm32f407xx')
        self.assertEqual(parser.get_constant_int('SERIAL_BAUD'), mp_uart.BAUD)
        self.assertEqual(len(parser.get_messages()), 166)
        other = json.loads(FIRMWARE)
        other['version'] = 'another board'
        parser = msgproto.MessageParser()
        parser.process_identify(zlib.compress(json.dumps(other).encode()))
        with patch.object(mp_uart, 'FIRMWARE_SHA256', FIXTURE_SHA256), self.assertRaises(RuntimeError):
            mp_uart.check_firmware(parser)

    def test_handshake_gate(self):
        # A device change before open, after open, or while retrying the
        # handshake must prevent an identify request on the wrong adapter.
        node = os.stat_result((stat.S_IFCHR, 1, 2, 1, 0, 0, 0, 0, 0, 0))
        for step in ('before', 'after', 'retry', 'wrong_fd', 'offline', 'valid'):
            checker = Mock()
            reader = Mock()
            reader.warn_prefix = ''
            reader.reactor.monotonic.return_value = 0
            reader.msgparser.get_raw_data_dictionary.return_value = FIRMWARE
            reader._start_session.side_effect = [step != 'retry']
            deny = RuntimeError('port changed')
            checker.verify_current.side_effect = {
                'before': [deny], 'after': [None, deny], 'retry': [None, None, deny],
                'valid': [None, None], 'offline': [None, None],
                'wrong_fd': [None, None]}[step]
            opened = node if step != 'wrong_fd' else os.stat_result(
                (stat.S_IFCHR, 42, 2, 1, 0, 0, 0, 0, 0, 0))
            with (patch.dict(sys.modules, {'mp_usb': checker}),
                  patch.object(serialhdl.serial, 'Serial') as factory,
                  patch.object(serialhdl.util, 'clear_hupcl'),
                  patch.object(os, 'stat', return_value=node),
                  patch.object(os, 'fstat', return_value=opened)):
                connect = serialhdl.SerialReader.connect_uart
                if step == 'valid':
                    with patch.object(mp_uart, 'FIRMWARE_SHA256', FIXTURE_SHA256):
                        connect(reader, mp_uart.PORT, mp_uart.BAUD)
                else:
                    with self.assertRaises(RuntimeError):
                        connect(reader, mp_uart.PORT, mp_uart.BAUD)
                if step == 'offline':
                    reader.disconnect.assert_called_once_with()
                self.assertEqual(reader._start_session.call_count,
                                 int(step in ('valid', 'retry', 'offline')))
                self.assertEqual(factory.return_value.open.call_count,
                                 int(step != 'before'))
                if step in ('after', 'wrong_fd'):
                    factory.return_value.close.assert_called_once()
                factory.return_value.write.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
