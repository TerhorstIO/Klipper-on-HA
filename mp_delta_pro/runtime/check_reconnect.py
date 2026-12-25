"""Offline: actual Klippy state transitions, parser and restart policy, fake I/O."""
# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import klippy
import mcu
import msgproto
from extras import mp_kaltstart as cold
from extras.error_mcu import PrinterMCUError
import start


class Reconnect(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.cfg = Path(tmp, "printer.cfg")
        self.cfg.write_text("test")
        self.cfg.with_name("lerdge_tft.cfg").write_text("tft")
        self.verify = self.enterContext(patch.object(cold.mp_uart, 'verify_port'))
        self.listen = self.enterContext(patch.object(cold, "listen_port", return_value=91))
        self.close = self.enterContext(patch.object(cold.os, "close"))
        self.device = Mock()
        self.device._conn_helper.get_serialport.return_value = (cold.mp_uart.PORT, cold.mp_uart.BAUD)
        self.device._conn_helper.is_shutdown.return_value = False
        self.device._serial.serial_dev = None
        self.args = dict(config_file=str(self.cfg), start_reason='startup')
        self.boot()

    def boot(self):
        r = self.r = Mock(NOW=0., NEVER=1.e16)
        r.assert_no_pause = contextlib.nullcontext
        r.monotonic.return_value = 41.
        p = self.p = klippy.Printer.__new__(klippy.Printer)
        p.start_args, p.reactor = self.args, r
        p.objects = dict(mcu=self.device)
        p.in_shutdown_state, p.mp_shutdown_count, p.run_result = False, 0, None
        p.event_handlers = {}
        p.state_message = klippy.message_startup
        self.state = {
            'idle_timeout': dict(state='Idle'), 'pause_resume': dict(is_paused=False),
            'print_stats': dict(state='standby'), 'virtual_sdcard': dict(is_active=False),
            'stepper_enable': dict(steppers=dict.fromkeys(cold.MOTORS, False)),
            'configfile': dict(save_config_pending=False), 'manual_probe': dict(is_active=False),
            'heater_bed': dict(target=0, power=0, temperature=23),
            'extruder': dict(target=0, power=0, temperature=23)}
        for name, value in self.state.items():
            p.objects[name] = Mock()
            p.objects[name].get_status.return_value = value
        p.objects['gcode'] = Mock()
        p.objects['gcode'].get_mutex.return_value.test.return_value = False
        p.objects['heaters'] = Mock()
        p.objects['heaters'].lookup_heater.return_value.get_temp.return_value = (23., 0.)
        cfg = Mock()
        cfg.get_printer.return_value = p
        PrinterMCUError(cfg)
        self.c = p.objects['mp_kaltstart'] = cold.ColdReconnect(cfg)

    def off(self, reason=cold.NO_BOARD):
        self.p._read_config = Mock(side_effect=mcu.error(reason))
        with patch.object(klippy.util, "dump_mcu_build"):
            self.p._connect(0.)

    def idle(self, duration=40):
        self.p.state_message = klippy.message_ready
        self.p.send_event("klippy:ready")
        for t in range(0, duration+1, 2):
            self.c._poll(float(t))
        self.r.monotonic.return_value = duration+1.

    def test_boot_after_long_off(self):
        self.off()
        self.assertEqual(self.c.fd, 91)
        header = [7, 0x10] + self.c.parser.create_command("starting")
        msg = bytes(header + msgproto.crc16_ccitt(header) + [msgproto.MESSAGE_SYNC])
        with patch.object(cold.os, "read", side_effect=[msg[:4]+b"xx~", msg[:3], msg[3:]]):
            self.c._listen(1.)
            self.c._listen(2.)
            self.assertIsNone(self.c.reason)
            self.c._listen(3.)
        self.close.assert_called_once_with(91)
        self.c._reload(4.)
        self.assertEqual(self.p.run_result, 'restart')
        self.args['start_reason'] = 'restart'
        self.boot()
        self.off()
        self.assertEqual(self.c.fd, 91)

    def test_long_loss(self):
        self.idle()
        self.p.invoke_shutdown(cold.LOSS)
        self.c._reload(43.)
        self.assertEqual(self.p.run_result, 'restart')
        self.args['start_reason'] = 'restart'
        self.boot()
        self.off()
        self.assertEqual(self.c.fd, 91)

    def test_second_shutdown_veto(self):
        self.idle()
        self.p.invoke_shutdown(cold.LOSS)
        self.p.invoke_shutdown("Emergency stop")
        self.c._reload(43.)
        self.assertIsNone(self.p.run_result)

    def test_shutdown_veto(self):
        for reason in ('MCU shutdown: ADC out of range', 'Emergency stop', 'Heater fault'):
            self.boot()
            self.idle()
            self.p.invoke_shutdown(reason)
            self.c._reload(43.)
            self.assertIsNone(self.p.run_result)

    def test_startup_guards(self):
        for reason in ('firmware_restart', 'restart'):
            self.args['start_reason'] = reason
            self.boot()
            self.off()
        self.args['start_reason'] = 'startup'
        self.boot()
        self.off("wrong dictionary")
        self.device._serial.serial_dev = object()
        self.boot()
        self.off()
        self.listen.assert_not_called()

    def test_no_reset_on_crc_mismatch(self):
        helper = mcu.MCURestartHelper.__new__(mcu.MCURestartHelper)
        helper._printer, helper._name = self.p, 'mcu'
        with self.assertRaises(mcu.error):
            helper._check_restart('CRC mismatch')
        self.assertIsNone(self.p.run_result)

    def test_activity(self):
        for name, key, value in [
                ('extruder','target',205), ('heater_bed','temperature',75),
                ('pause_resume','is_paused',True), ('print_stats','state','printing'),
                ('virtual_sdcard','is_active',True), ('manual_probe','is_active',True),
                ('configfile','save_config_pending',True), ('stepper_enable','steppers',{'a': True})]:
            self.boot()
            self.idle()
            self.state[name][key] = value
            self.p.invoke_shutdown(cold.LOSS)
            self.c._reload(43.)
            self.assertIsNone(self.p.run_result, name)

    def _restart_host(self):
        self.p.invoke_shutdown(cold.LOSS)
        self.c._reload(self.r.monotonic() + 1.)
        self.assertEqual(self.p.run_result, 'restart')
        self.assertTrue(self.args['mp_need_boot'])
        self.args['start_reason'] = 'restart'
        self.boot()
        self.assertTrue(self.c.need_boot)

    def test_short_idle_requires_fresh_mcu(self):
        self.idle(20)
        self._restart_host()
        helper = mcu.MCUConfigHelper.__new__(mcu.MCUConfigHelper)
        helper._printer = self.p
        helper._conn_helper = self.device._conn_helper
        helper._send_get_config = Mock(return_value={'is_config': 1})
        helper._send_cfg_init_commands = Mock()
        helper._finalize_config = Mock()
        with self.assertRaisesRegex(mcu.error, cold.OLD_BOARD):
            helper._connect()
        helper._finalize_config.assert_not_called()
        helper._send_cfg_init_commands.assert_not_called()
        helper._send_get_config.return_value = {'is_config': 0}
        helper._finalize_config.side_effect = RuntimeError('fresh config')
        with self.assertRaisesRegex(RuntimeError, 'fresh config'):
            helper._connect()

    def test_cancelled_hot_then_off_and_boot(self):
        self.state['print_stats']['state'] = 'cancelled'
        self.state['idle_timeout']['state'] = 'Printing'
        self.state['stepper_enable']['steppers']['stepper_b'] = True
        self.state['extruder']['temperature'] = 106
        self.state['heater_bed']['temperature'] = 51
        self.p.objects['gcode'].get_mutex.return_value.test.return_value = True
        self.idle(10)
        self._restart_host()
        self.off()
        self.assertEqual(self.c.fd, 91)
        self.assertIsNone(self.p.run_result)
        msg = [7, 0x10] + self.c.parser.create_command("starting")
        msg = bytes(msg + msgproto.crc16_ccitt(msg) + [msgproto.MESSAGE_SYNC])
        with patch.object(cold.os, "read", return_value=msg):
            self.c._listen(1.)
        self.c._reload(3.)
        self.assertEqual(self.p.run_result, 'restart')
        self.assertTrue(self.args['mp_need_boot'])
        self.boot()
        self.assertTrue(self.c.need_boot)
        self.idle(1)
        self.assertFalse(self.c.need_boot)

    def test_board_lock_only_listens_for_new_boot(self):
        for reason in (cold.LOCKED, cold.OLD_BOARD):
            self.args['start_reason'] = 'startup'
            self.device._serial.serial_dev = object()
            self.boot()
            self.off(reason)
            self.assertTrue(self.c.get_status(2.)['waiting_boot'])
            self.assertIsNone(self.p.run_result)
            fn, kind = self.device._serial.register_response.call_args.args
            self.assertEqual(kind, 'starting')
            fn({})
            self.r.register_async_callback.assert_called_once_with(self.c._after_boot)
            self.c._after_boot(4.)
            self.c._reload(5.)
            self.assertEqual(self.p.run_result, 'restart')
            self.assertTrue(self.args['mp_need_boot'])
            self.device._serial.send.assert_not_called()

    def test_locked_board_lost_boot_frame(self):
        self.device._serial.serial_dev = object()
        self.off(cold.LOCKED)
        self.device._clocksync.is_active.return_value = True
        self.assertEqual(self.c._watch_link(8.), 8.5)
        self.assertIsNone(self.p.run_result)
        self.device._clocksync.is_active.return_value = False
        self.assertEqual(self.c._watch_link(8.5), self.r.NEVER)
        self.c._reload(9.)
        self.assertTrue(self.args['mp_need_boot'])
        self.assertEqual(self.p.run_result, 'restart')

    def test_warm_standby(self):
        self.state['heater_bed']['temperature'] = 50
        self.idle()
        self._restart_host()

    def test_cancel_veto(self):
        for reason in ('active heater', 'power', 'second stop', 'bad sensor',
                       'paused', 'stale', 'config', 'usb', 'MCU shutdown'):
            self.boot()
            self.state['print_stats']['state'] = 'cancelled'
            if reason == 'active heater':
                self.state['extruder']['target'] = 210
            if reason == 'power':
                self.state['heater_bed']['power'] = .08
            if reason == 'bad sensor':
                self.state['extruder']['temperature'] = 0
            if reason == 'paused':
                self.state['pause_resume']['is_paused'] = True
            self.idle()
            self.state['extruder']['target'] = 0
            self.state['heater_bed']['power'] = 0
            if reason == 'stale':
                self.r.monotonic.return_value += 6
            self.p.invoke_shutdown(cold.LOSS)
            if reason == 'second stop':
                self.p.invoke_shutdown('Emergency stop')
            if reason == 'MCU shutdown':
                self.device._conn_helper.is_shutdown.return_value = True
            if reason == 'config':
                self.cfg.with_name('mp_limits.cfg').write_text('changed')
            if reason == 'usb':
                self.verify.side_effect = RuntimeError('adapter changed')
            self.c._reload(45.)
            self.assertIsNone(self.p.run_result, reason)
            self.verify.side_effect = None
            self.device._conn_helper.is_shutdown.return_value = False

    def test_late_fault(self):
        self.idle()
        self.p.invoke_shutdown(cold.BOOT)
        self.device._conn_helper.is_shutdown.return_value = True
        self.c._reload(43.)
        self.assertIsNone(self.p.run_result)

    def test_changed_config(self):
        self.idle()
        self.p.invoke_shutdown(cold.LOSS)
        self.cfg.write_text("changed")
        self.c._reload(43.)
        self.assertIsNone(self.p.run_result)

    def test_removed_usb(self):
        self.idle()
        self.p.invoke_shutdown(cold.LOSS)
        self.verify.side_effect = RuntimeError("port changed")
        self.c._reload(43.)
        self.assertIsNone(self.p.run_result)

    def test_screen_only(self):
        procs = dict(screen=Mock(pid=77), klippy=Mock(pid=88))
        args = (dict(screen=['ui'], klippy=['host']), procs, {'screen':0}, {}, {})
        with patch.object(start.os,'killpg',create=True) as kill, patch.object(start.subprocess,'Popen') as launch:
            start.recover_interfaces(*args, 130)
            start.recover_interfaces(*args, 132)
            launch.assert_not_called()
            start.recover_interfaces(*args, 133)
            launch.assert_called_once_with(['ui'], start_new_session=True)
            kill.assert_called_once_with(77, start.signal.SIGTERM)
            procs['klippy'].poll.assert_not_called()


class ClockTests(unittest.TestCase):
    def test_timezone_fallback(self):
        for value in (None, '', '/etc/localtime', '../UTC', 'Invalid/Place'):
            self.assertEqual(start.app_timezone(value), 'UTC')

    @unittest.skipUnless(hasattr(start.time, 'tzset'), 'Linux app environment')
    def test_supervisor_timezone_survives_drop(self):
        import os
        import time
        self.addCleanup(time.tzset)
        self.enterContext(patch.dict(os.environ, {'TZ': 'Europe/Berlin',
                                                'SUPERVISOR_TOKEN': 'test'}))
        # Never change real process credentials or directories.
        fake = self.enterContext(patch.object(start, 'os'))
        fake.environ = os.environ
        start.drop()
        self.assertNotIn('SUPERVISOR_TOKEN', os.environ)
        self.assertEqual(os.environ['TZ'], 'Europe/Berlin')
        self.assertEqual(time.strftime('%z', time.localtime(1767225600)), '+0100')
        self.assertEqual(time.strftime('%z', time.localtime(1782864000)), '+0200')


class TouchTests(unittest.TestCase):
    def setUp(self):
        from extras.display.lerdge_tft import LerdgeTFT
        self.t = t = LerdgeTFT.__new__(LerdgeTFT)
        t.printer, t.reactor = Mock(), Mock()
        t.printer.is_shutdown.return_value = False
        self.ps, self.idle = Mock(), Mock()
        t.printer.lookup_object.side_effect = {
            'print_stats': self.ps, 'idle_timeout': self.idle}.get
        self.ps.get_status.return_value = {'state': 'standby'}
        self.idle.get_status.return_value = {'state': 'Ready'}
        t.screen_ready = t.touch_enabled = t.mirror_active = True
        t.backlight_on = True
        t.touching = t.swallow_press = False
        t.int_pin = None
        t.touch_read_cmd = Mock()
        t.touch_threshold = 300
        t.mode = 'normal'
        t._beep = Mock()
        t._send_touch = Mock()
        t._read_touch = Mock(return_value=(0, 0, 0))

    def test_short_taps(self):
        # Sweep every millisecond of a 50 ms window. No real I/O or sleeps.
        for start_ms in range(1, 51):
            t = self.t
            t._send_touch.reset_mock()
            when = 0.
            for _ in range(9):
                pressed = start_ms <= round(when * 1000) < start_ms + 30
                t._read_touch.return_value = (400 if pressed else 0, 40, 50)
                following = t._touch_poll(when)
                self.assertAlmostEqual(following - when, .020)
                when = following
            events = [c.args[0] for c in t._send_touch.call_args_list]
            self.assertIn(events, (['down', 'up'], ['down', 'move', 'up']))

    def test_wake_only_and_debounce(self):
        t = self.t
        t.backlight_on = False
        t._set_backlight = Mock()
        t.backlight_timer = Mock()
        for idx, z in enumerate([400, 0, 400, 0, 0]):
            t._read_touch.return_value = (z, 40, 50)
            t._touch_poll(.02 * idx)
        t._set_backlight.assert_called_once_with(True)
        t._send_touch.assert_not_called()
        self.assertFalse(t.touching)

    def test_normal_rates_when_busy(self):
        t = self.t
        for state in ('printing', 'paused'):
            self.ps.get_status.return_value = {'state': state}
            self.assertAlmostEqual(t._touch_poll(0.), .100)
            t._read_touch.return_value = (400, 40, 50)
            self.assertAlmostEqual(t._touch_poll(0.), .030)
            t._read_touch.return_value = (0, 0, 0)
            self.assertAlmostEqual(t._touch_poll(0.), .030)
            self.assertAlmostEqual(t._touch_poll(0.), .100)
        self.ps.get_status.return_value = {'state': 'standby'}
        self.idle.get_status.return_value = {'state': 'Printing'}
        self.assertAlmostEqual(t._touch_poll(0.), .100)
        self.idle.get_status.return_value = {'state': 'Idle'}
        self.assertAlmostEqual(t._touch_poll(0.), .020)
        t.mode = 'calibrate'
        self.assertAlmostEqual(t._touch_poll(0.), .100)
        t.mode, t.mirror_active = 'normal', False
        self.assertAlmostEqual(t._touch_poll(0.), .100)
        t.printer.is_shutdown.return_value = True
        self.assertAlmostEqual(t._touch_poll(0.), .050)


if __name__ == '__main__':
    unittest.main()
