"""Offline tests for the installed relay. Requires Python 3.11+ and NumPy."""
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

import lerdge_mirror as m


class SocketTests(unittest.TestCase):
    def setUp(self):
        # No actual Unix sockets, including on Windows.
        self.enterContext(patch.object(socket, 'AF_UNIX', 1, create=True))
        self.sock = self.enterContext(patch.object(socket, 'socket')).return_value
        self.enterContext(patch.object(m.threading, 'Thread'))
        self.touch = Mock()
        self.client = m.KlippyClient('/fake/klippy.sock', self.touch)
        self.addCleanup(self.client.close)

    def test_connect_timeout(self):
        self.sock.connect.side_effect = socket.timeout
        with self.assertRaises(socket.timeout):
            self.client.connect()
        self.assertEqual(self.sock.method_calls, [
            call.settimeout(m.SOCKET_TIMEOUT), call.connect('/fake/klippy.sock'),
            call.close()])
        self.assertIsNone(self.client.sock)

    def test_request_timeout(self):
        self.client.connect()
        with self.assertRaisesRegex(IOError, 'timeout waiting for info'):
            self.client.request('info', {}, timeout=0)
        self.assertFalse(self.client.pending)
        self.sock.sendall.side_effect = socket.timeout
        with self.assertRaises(socket.timeout):
            self.client.request('info', {})
        self.assertFalse(self.client.pending)

    def test_idle_then_eof_during_request(self):
        self.client.connect()
        self.sock.recv.side_effect = [
            b'{"method":"lerdge_touch",', socket.timeout,
            b'"params":{"action":"up"}}\x03', b'']
        # Deliver EOF between sendall and waiting for the matching reply.
        self.sock.sendall.side_effect = lambda _: self.client._read_loop(self.sock)
        with self.assertRaisesRegex(IOError, 'disconnected'):
            self.client.request('info', {}, timeout=0)
        self.touch.assert_called_once_with({'action': 'up'})
        self.assertFalse(self.client.pending)
        self.client.close()
        self.sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        self.sock.close.assert_called_once_with()
        with self.assertRaisesRegex(IOError, 'not connected'):
            self.client.request('info', {})


class ReconnectTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.
        self.clock = self.enterContext(patch.object(m, 'time'))
        self.clock.monotonic.side_effect = lambda: self.now
        self.clock.sleep.side_effect = self.advance
        self.mirror = m.Mirror(SimpleNamespace(print_share=m.PRINT_LINK_SHARE))
        self.client = Mock()
        self.not_ready = m.KlippyError('lerdge_tft/draw', {'message': 'Display not ready'})

    def advance(self, seconds):
        self.now += seconds

    def test_boot_and_reconnect_resend_same_frame(self):
        fb = Mock(width=480, height=320)
        fb.read_raw.return_value = b'same image'
        fb.to_rgb565.return_value = np.zeros((320, 480), dtype=np.uint16)
        for startup in ([{'state': 'startup'}, {'state': 'error'},
                         {'state': 'shutdown', 'state_message': "Lost communication with MCU 'mcu'"}],
                        []):
            client = Mock()
            client.request.side_effect = [
                *startup, {'state': 'ready'}, self.not_ready,
                {'printing': True, 'link_rate': 150000}, {}, {}]
            self.mirror.link_free = self.now + 100
            self.mirror.printing = True
            self.mirror.link_rate = 150000
            self.mirror.wait_frame = lambda: setattr(client, 'sock', None)
            before = self.now
            self.mirror.run_once(client, fb)
            self.assertAlmostEqual(self.now - before, len(startup) + .2)
            self.assertEqual(client.request.call_args_list[:-1], [
                *([call('info', {})] * (len(startup) + 1)),
                call('lerdge_tft/draw', {'rects': []}),
                call('lerdge_tft/draw', {'rects': []}),
                call('lerdge_tft/subscribe_touch', {
                    'response_template': {'method': 'lerdge_touch'}})])
            method, params = client.request.call_args.args
            self.assertEqual(method, 'lerdge_tft/draw')
            rect, = params['rects']
            self.assertEqual(rect['window'], [0, 0, 480, 320])
            self.assertTrue(rect['full'])

    def test_show_shutdown_diagnostics(self):
        self.client.request.side_effect = [
            {'state': 'shutdown', 'state_message': "MCU 'mcu' shutdown: ADC out of range"},
            {'need_full': True}]
        self.assertTrue(self.mirror.wait_display(self.client)['need_full'])
        self.clock.sleep.assert_not_called()

    def test_real_firmware_error(self):
        error = m.KlippyError('lerdge_tft/draw', {
            'message': 'MCU firmware lacks tft_fsmc_rle support'})
        self.client.request.side_effect = [{'state': 'ready'}, error]
        with self.assertRaisesRegex(m.KlippyError, 'tft_fsmc_rle'):
            self.mirror.wait_display(self.client)
        self.clock.sleep.assert_not_called()

    def test_display_reset_timeout(self):
        def request(method, params):
            if method == 'info':
                return {'state': 'ready'}
            raise self.not_ready
        self.client.request.side_effect = request
        with self.assertRaisesRegex(m.KlippyError, 'Display not ready'):
            self.mirror.wait_display(self.client)
        self.assertGreaterEqual(self.now, m.DISPLAY_TIMEOUT)
        self.assertLess(self.now, m.DISPLAY_TIMEOUT + .21)

    def test_serial_queue_stall(self):
        self.client.request.return_value = {'pending_bytes': m.PENDING_LIMIT + 1}
        with self.assertRaisesRegex(IOError, 'draining'):
            self.mirror.draw(self.client, ['frame'])
        self.assertGreaterEqual(self.now, m.DRAIN_TIMEOUT)
        self.assertLess(self.now, m.DRAIN_TIMEOUT + .021)
        self.assertEqual(self.client.request.call_args, call('lerdge_tft/draw', {'rects': []}))


class GestureTests(unittest.TestCase):
    def test_release_click_and_scroll(self):
        injector = m.TouchInjector.__new__(m.TouchInjector)
        injector.state = None
        injector._button, injector._move = Mock(), Mock()
        for _ in range(2):
            injector._handle({'action': 'down', 'x': 100, 'y': 80})
            injector._handle({'action': 'up'})
        self.assertEqual(injector._button.call_args_list,
                         [call(1, True), call(1, False)] * 2)
        injector._button.reset_mock()
        injector._handle({'action': 'down', 'x': 100, 'y': 80})
        injector._handle({'action': 'move', 'x': 100, 'y': 50})
        injector._handle({'action': 'up'})
        self.assertEqual(injector._button.call_args_list,
                         [call(5, True), call(5, False)])

    def test_idle_tap_redraw(self):
        mirror = m.Mirror(SimpleNamespace(print_share=m.PRINT_LINK_SHARE))
        mirror.injector = Mock()
        with patch.object(m.time, 'monotonic', side_effect=[10., 10., 10., 10.02]):
            mirror.touch({'action': 'down'})
            mirror.touch({'action': 'up'})
            self.assertAlmostEqual(mirror.paint_at, 10.020)
            mirror.wait_frame()
            self.assertAlmostEqual(mirror.recheck_at, 10.055)


if __name__ == '__main__':
    unittest.main()
