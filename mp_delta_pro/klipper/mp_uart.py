# SPDX-License-Identifier: GPL-3.0-or-later
"""UART and firmware checks for the MP Delta Pro HAOS app."""
import hashlib
import json
import os
import stat

PORT = '/run/mp/printer-serial'
BAUD = 1_500_000
# The original MCU dictionary includes its build machine name. Pin every
# field (including version) without publishing that identifying string.
FIRMWARE_SHA256 = '8ffd2939af3e9954c09c0b39c2bb30541e79d1d8693f854c2a1c700723a73163'


def check_config(config):
    # Check before Klipper constructs restart helpers or registers a second MCU.
    if (config.get_name() != 'mcu'
            or config.get('canbus_uuid', None) is not None
            or config.get('serial', None) != PORT
            or config.getint('baud', None) != BAUD
            or config.get('restart_method', None) != 'command'):
        raise config.error(
            "MP Delta Pro requires exactly one [mcu] with serial: %s, "
            "baud: %s and restart_method: command." % (PORT, BAUD))


def verify_port(port, baud=BAUD, fd=None):
    if (port, baud) != (PORT, BAUD):
        raise RuntimeError("Unexpected MP Delta Pro serial port or baud rate")
    # Imported only on real UART paths, not during Klipper batch processing.
    import mp_usb
    mp_usb.verify_current()
    if fd is not None:
        opened = os.fstat(fd)
        if not stat.S_ISCHR(opened.st_mode) or not os.path.samestat(
                opened, os.stat(PORT)):
            raise RuntimeError("Printer serial port changed during open")


def check_firmware(parser):
    # Ignore JSON formatting only. The offline protocol fixture has a
    # different version string and must never qualify as a connected MCU.
    actual = json.loads(parser.get_raw_data_dictionary())
    canonical = json.dumps(actual, sort_keys=True, separators=(',', ':'),
                           ensure_ascii=True, allow_nan=False).encode('ascii')
    if hashlib.sha256(canonical).hexdigest() != FIRMWARE_SHA256:
        raise RuntimeError(
            "Unexpected MCU firmware. Expected the MP Delta Pro Lerdge-X "
            "TFT-Tempo build. No MCU configuration sent.")
