"""MP Delta Pro: reconnect the Klipper host after a cold Lerdge-X power cycle.

The normal shutdown runs first. No motion, heating, homing, job resume or
firmware reset. After a handshake timeout listen only for the board's boot
frame on the released UART. No recurring restarts while the printer is off.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
# Adapted for the HAOS Lerdge-X USB port, 2026-12-24.
import mp_uart
import logging
import os
from pathlib import Path

LOSS = "Lost communication with MCU 'mcu'"
NO_BOARD = "mcu 'mcu': Unable to connect"
MOTORS = {"stepper_a", "stepper_b", "stepper_c", "extruder"}


def cold_idle(printer, now, fresh=True):
    def status(name):
        return printer.lookup_object(name).get_status(now)

    if status('idle_timeout')['state'] != 'Idle':
        return False
    if printer.lookup_object('gcode').get_mutex().test():
        return False
    if status('print_stats')['state'] not in ('standby', 'complete'):
        return False
    if status('pause_resume')['is_paused'] or status('virtual_sdcard')['is_active']:
        return False
    if status('configfile')['save_config_pending'] or status('manual_probe')['is_active']:
        return False
    motors = status('stepper_enable')['steppers']
    if set(motors) != MOTORS or any(v is not False for v in motors.values()):
        return False
    for key in ('extruder', 'heater_bed'):
        h = status(key)
        if h['target'] != 0 or h['power'] != 0 or not 5 < h['temperature'] < 40:
            return False
        if fresh:
            heater = printer.lookup_object('heaters').lookup_heater(key)
            temp, target = heater.get_temp(now)
            if target != 0 or not 5 < temp < 40:
                return False
    return True


class ColdReconnect:
    def __init__(self, config):
        self.printer = p = config.get_printer()
        self.reactor = p.get_reactor()
        self.args = p.get_start_args()
        self.previous = self.since = None
        self.reason = None
        self.retry = 0
        self.fd = None
        self.parser = None
        self.buffer = b''
        self.signature = None
        if 'debugoutput' in self.args or 'debuginput' in self.args:
            return
        # start_args survives a Klippy host reload only in this process.
        # Consume the one-shot handoff even if this session never connects.
        pending = self.args.pop('mp_cold_retry', None)
        self.signature = self._config()
        if (pending and self.args.get('start_reason') == 'restart'
                and self.signature and pending[0] == self.signature):
            self.retry = 1
            self.parser = pending[1]
        p.register_event_handler('klippy:ready', self._ready)
        p.register_event_handler('klippy:analyze_shutdown', self._lost)
        p.register_event_handler('klippy:notify_mcu_error', self._failed)
        p.register_event_handler('klippy:disconnect', self._close)

    def _config(self):
        try:
            cfg = Path(self.args['config_file'])
            return (cfg.read_bytes(), cfg.with_name('lerdge_tft.cfg').read_bytes(),
                    Path(__file__).read_bytes())
        except (KeyError, OSError):
            return None

    def _cold(self, now, fresh=True):
        try:
            return cold_idle(self.printer, now, fresh)
        except Exception:
            return False

    def _ready(self):
        self.retry = 0
        self.parser = None
        self.reason = None
        self.reactor.register_timer(self._poll, self.reactor.NOW)

    def _poll(self, now):
        if self.printer.is_shutdown():
            return self.reactor.NEVER
        if self.printer.get_state_message()[1] != 'ready' or not self._cold(now):
            self.since = self.previous = None
        else:
            if self.previous is None or now - self.previous > 3.0:
                self.since = now
            self.previous = now
        return now + 2.0

    def _lost(self, msg, details):
        now = self.reactor.monotonic()
        self.reason = None
        if (msg != LOSS or self.since is None or now - self.since < 30.
                or now - self.previous > 3. or not self._cold(now)):
            return
        try:
            mcu = self.printer.lookup_object('mcu')
            if mcu._conn_helper.get_serialport() != (mp_uart.PORT, mp_uart.BAUD):
                return
            self.parser = mcu._serial.get_msgparser()
            self.parser.lookup_msgid('starting')
        except Exception:
            return
        self._schedule(LOSS, 2.)

    def _failed(self, msg, details):
        # The native UART handshake times out after about 90 seconds.
        # A protocol/config error, MCU shutdown, or normal Pi boot never qualifies.
        if (self.retry == 1 and msg == 'MCU error during connect'
                and details.get('error') == NO_BOARD and not self.printer.is_shutdown()):
            try:
                # Only after Klipper's own SerialReader closed its port.
                if self.printer.lookup_object('mcu')._serial.serial_dev is not None:
                    return
                self.fd = listen_port(mp_uart.PORT)
                self.reactor.register_timer(self._listen, self.reactor.NOW)
                logging.info('mp_kaltstart: waiting for MCU boot')
            except Exception:
                self._close()
                logging.exception('mp_kaltstart: passive listener unavailable')

    def _close(self):
        if self.fd is not None:
            fd, self.fd = self.fd, None
            os.close(fd)

    def _listen(self, now):
        if self.fd is None or self.printer.is_shutdown():
            self._close()
            return self.reactor.NEVER
        try:
            self.buffer = self.buffer[-63:] + os.read(self.fd, 512)
            # Klipper's parser checks length, direction, CRC and sync byte.
            for i in range(len(self.buffer)):
                packet = self.buffer[i:]
                n = self.parser.check_packet(packet)
                if n <= 5:
                    continue
                if self.parser.parse(packet[:n])['#name'] == 'starting':
                    self._close()
                    self._schedule(NO_BOARD, 0.5)
                    return self.reactor.NEVER
        except BlockingIOError:
            pass
        except Exception:
            self._close()
            logging.exception('mp_kaltstart: listening stopped')
            return self.reactor.NEVER
        return now + 0.5

    def _schedule(self, reason, delay):
        self.reason = reason
        self.reactor.register_timer(self._reload, self.reactor.monotonic() + delay)

    def _reload(self, now):
        msg, state = self.printer.get_state_message()
        reason, self.reason = self.reason, None
        if not reason or not self.signature or self._config() != self.signature:
            return self.reactor.NEVER
        if msg.split('\n', 1)[0] != reason:
            return self.reactor.NEVER
        if reason == LOSS:
            if state != 'shutdown' or not self._cold(now, fresh=False):
                return self.reactor.NEVER
            self.args['mp_cold_retry'] = (self.signature, self.parser)
        elif state != 'error' or not self.retry or self.printer.is_shutdown():
            return self.reactor.NEVER
        logging.info('mp_kaltstart: cold idle, host reconnect %s', self.retry + 1)
        self.printer.request_exit('restart')
        return self.reactor.NEVER

    def get_status(self, eventtime):
        qualified = (self.since is not None and eventtime - self.since >= 30.
                     and eventtime - self.previous <= 3. and not self.printer.is_shutdown())
        return {'cold_idle': qualified, 'waiting_boot': self.fd is not None}


def listen_port(path):
    import fcntl
    import termios
    mp_uart.verify_port(path)
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
    try:
        mp_uart.verify_port(path, fd=fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        attrs = termios.tcgetattr(fd)
        if attrs[3] & (termios.ICANON | termios.ECHO) or attrs[4] != termios.B1500000:
            raise RuntimeError('UART must already be raw at 1500000 baud')
        return fd
    except Exception:
        os.close(fd)
        raise


def load_config(config):
    return ColdReconnect(config)
