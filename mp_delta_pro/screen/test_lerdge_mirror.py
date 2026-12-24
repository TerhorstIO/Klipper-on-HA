"""Offline tests. Run python3 -B test_lerdge_mirror.py with NumPy installed."""
import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import lerdge_mirror as m


class Pixels(unittest.TestCase):
    def replay(self, old, new, rects, full=False):
        # Simulate the controller, including the JSON and PackBits round trip.
        image = old.copy()
        client = Mock()
        client.request.return_value = {}
        m.Mirror(None).send_rects(client, new, rects, full)
        markers = []
        size = 0
        for name, args in [c.args for c in client.request.call_args_list]:
            self.assertEqual(name, 'lerdge_tft/draw')
            for rect in json.loads(json.dumps(args))['rects']:
                x, y, w, h = rect['window']
                self.assertTrue(0 <= x < x + w <= image.shape[1])
                self.assertTrue(0 <= y < y + h <= image.shape[0])
                markers.append(rect.get('full', False))
                size += 12
                pixels = bytearray()
                for data in rect['chunks']:
                    chunk = base64.b64decode(data, validate=True)
                    size += len(chunk) + 8
                    self.assertTrue(0 < len(chunk) <= 48)
                    start = len(pixels)
                    while chunk:
                        tag = chunk[0]
                        n = (tag & 127) + 1
                        count = 2 if tag & 128 else 2 * n
                        self.assertGreaterEqual(len(chunk), 1 + count)
                        pixels.extend(chunk[1:1+count] * (n if tag & 128 else 1))
                        chunk = chunk[1+count:]
                    self.assertLessEqual(len(pixels) - start, 2048)
                self.assertEqual(len(pixels), 2 * w * h)
                image[y:y+h, x:x+w] = np.frombuffer(pixels, '>u2').reshape(h, w)
        self.assertEqual(sum(markers), int(full))
        if full:
            self.assertTrue(markers[-1])
        np.testing.assert_array_equal(image, new)
        return size

    def test_digits(self):
        old = np.zeros((320, 480), np.uint16)
        new = old.copy()
        new[13:20, 15:18] = 0xffff
        new[319, 479] = 0x1234
        rects = m.dirty_rects(new, old)
        self.assertEqual(rects, [(15, 13, 3, 7), (479, 319, 1, 1)])
        before = self.replay(old, new, [(0, 0, 32, 32), (464, 304, 16, 16)])
        after = self.replay(old, new, rects)
        self.assertLess(after, before)

    def test_many_changes(self):
        rng = np.random.default_rng(77)
        for shape in ((320, 480), (1, 1), (33, 37), (320, 17)):
            old = np.zeros(shape, np.uint16)
            for fraction in (0., .0005, .003, .02, 1.):
                new = old.copy()
                change = rng.random(shape) < fraction
                new[change] = rng.integers(65536, size=change.sum(), dtype=np.uint16)
                self.replay(old, new, m.dirty_rects(new, old))
                old = new
            self.replay(np.zeros_like(old), old, m.dirty_rects(old, None), True)
            self.assertEqual(m.dirty_rects(old, old), [])

    def test_xwd_stride_endian(self):
        fb = m.XwdFrame.__new__(m.XwdFrame)
        fb.width, fb.height = 17, 19
        for fb.byte_order in (0, 1):
            for fb.bpp in (16, 32):
                dtype = ('>' if fb.byte_order else '<') + ('u2' if fb.bpp == 16 else 'u4')
                raw = np.zeros((19, 18), dtype=dtype)
                fb.bytes_per_line = raw.strides[0]
                raw[:, 17] = 0x1234
                raw[-1, 14:17] = ([0xf800, 0x07e0, 0x001f] if fb.bpp == 16
                                  else [0xff0000, 0x00ff00, 0x0000ff])
                new = fb.to_rgb565(raw.tobytes())
                old = np.zeros((19, 17), np.uint16)
                rects = m.dirty_rects(new, old)
                self.assertEqual(rects, [(14, 18, 3, 1)])
                self.assertEqual(new[-1, 14:].tolist(), [0xf800, 0x07e0, 0x001f])
                self.replay(old, new, rects)


class Timing(unittest.TestCase):
    def setUp(self):
        self.mirror = m.Mirror(SimpleNamespace(print_share=m.PRINT_LINK_SHARE))
        self.mirror.injector = Mock()
        self.now = 10.
        clock = patch.object(m, 'time')
        self.addCleanup(clock.stop)
        self.time = clock.start()
        self.time.monotonic.side_effect = self.time.time.side_effect = lambda: self.now
        self.time.sleep.side_effect = self.advance
        self.mirror.frame_ready.wait = self.advance

    def advance(self, delay):
        self.now += delay

    def tap(self):
        for action in ('down', 'move', 'up'):
            self.mirror.touch({'action': action})

    def test_long_press_and_idle(self):
        self.mirror.wait_frame()
        self.assertAlmostEqual(self.now, 10.1)
        self.mirror.touch({'action': 'down'})
        self.mirror.wait_frame()
        self.assertAlmostEqual(self.now, 10.22)
        self.mirror.wait_frame()
        self.assertAlmostEqual(self.now, 10.32)

    def test_tap_during_poll(self):
        self.mirror.printing = True
        def tap_during_wait(delay):
            self.assertAlmostEqual(delay, .5)
            self.advance(.030)
            self.tap()
            self.mirror.frame_ready.wait = self.advance
        self.mirror.frame_ready.wait = tap_during_wait
        self.mirror.wait_frame()
        self.assertAlmostEqual(self.now, 10.070)
        self.mirror.wait_frame()
        self.assertAlmostEqual(self.now, 10.145)
        self.mirror.wait_frame()
        self.assertAlmostEqual(self.now, 10.645)

    def test_taps_during_draw_and_backpressure(self):
        client = Mock()
        def draw(name, params):
            self.tap()
            self.advance(.12)
            return {'pending_bytes': 1501 if params['rects'] else 1500}
        client.request.side_effect = draw
        self.mirror.draw(client, ['dummy'])
        self.assertEqual(client.request.call_count, 2)
        self.time.sleep.assert_called_once_with(.02)
        events = self.mirror.injector.handle.call_args_list
        self.assertEqual([c.args[0]['action'] for c in events], ['down', 'move', 'up'] * 2)
        self.mirror.wait_frame()
        self.assertAlmostEqual(self.now, 10.26)

    def test_print_budget(self):
        self.mirror.printing = True
        self.mirror.link_rate = 25000
        self.mirror.throttle(2500)
        self.tap()
        self.mirror.throttle(2500)
        self.assertAlmostEqual(self.now, 10.5)
        self.assertAlmostEqual(self.mirror.link_free, 11.)


if __name__ == '__main__':
    unittest.main()
