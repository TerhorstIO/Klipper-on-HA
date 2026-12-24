"""Lock the printer to one Linux USB topology. Never probe a serial interface."""
import json
import os
from pathlib import Path
import re
import stat

SYS = Path('/sys/class/tty')
DEV = Path('/dev')
RUN = Path('/run/mp')
ALLOWED = ('ttyUSB0', 'ttyUSB1')
PRINTER_CODE = '0000:00:15.0/1-2/1a86:7523/0264'
ZIGBEE_CODE = '0000:00:15.0/1-4/1a86:7523/a233'
LINK = RUN / 'printer-serial'
LOCK = RUN / 'usb.json'
CH34X = {'1a86:7523', '1a86:5523'}


def identify(name):
    """Use sysfs attributes only. A sysfs read does not open a tty."""
    if not re.fullmatch(r'ttyUSB[0-9]+', name):
        raise ValueError('Kein USB-UART.')
    tty = SYS / name
    interface = (tty / 'device').resolve(strict=True)
    for port in (interface, *interface.parents):
        if not (port / 'idVendor').is_file():
            continue
        def get(attr):
            return (port / attr).read_text('ascii').strip()
        chipset = (get('idVendor') + ':' + get('idProduct')).lower()
        if not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{4}', chipset):
            raise ValueError('Unerwartete Gerätekennung.')
        # Root controller plus full USB bus/hub path. Two CH340s may have
        # the same by-id path. A change of bus numbering requires re-pairing.
        root = next(p for p in port.parents if re.fullmatch(r'usb\d+', p.name))
        location = root.parent.name + '/' + port.name
        if not re.fullmatch(r'[a-zA-Z0-9._:-]+/[0-9]+-[0-9.]+', location):
            raise ValueError('Unbekannter USB-Pfad.')
        revision = get('bcdDevice').lower()
        if not re.fullmatch(r'[0-9a-f]{4}', revision):
            raise ValueError('Unbekannte USB-Revision.')
        return dict(name=name, code=f'{location}/{chipset}/{revision}', chip=chipset,
                    revision=revision, location=location,
                    device=get('devnum'), dev=(tty / 'dev').read_text('ascii').strip(),
                    path=str(interface))
    raise RuntimeError('Kein physischer USB-Port erkennbar.')


def survey():
    items = []
    for entry in sorted(SYS.glob('ttyUSB*')):
        try:
            items.append(identify(entry.name))
        except (OSError, ValueError, StopIteration, RuntimeError) as err:
            items.append(dict(name=entry.name, error=str(err)))
    return items


def snapshot(portcode):
    if not portcode or portcode == 'off':
        raise RuntimeError('Portcode fehlt. Erst den USB-Vergleich in diagnose machen.')
    if portcode != PRINTER_CODE:
        raise RuntimeError('Nur der Druckeradapter an der vorgesehenen Buchse ist zugelassen.')
    candidates = [i for i in survey() if i.get('code') == portcode
                  and i['name'] in ALLOWED and i.get('chip') in CH34X]
    if len(candidates) != 1:
        raise RuntimeError('Keine eindeutige Zuordnung für den Drucker. Bitte Buchse und Revision prüfen.')
    info = candidates[0]
    node = DEV / info['name']
    s = node.lstat()
    if not stat.S_ISCHR(s.st_mode) or info['dev'] != f'{os.major(s.st_rdev)}:{os.minor(s.st_rdev)}':
        raise RuntimeError('USB-Geräteknoten ist nicht eindeutig.')
    info.update(inode=s.st_ino, gid=s.st_gid)
    return info


def verify_current():
    """Called by the patched Klipper UART before every open and handshake."""
    try:
        bound = json.loads(LOCK.read_text('ascii'))
        if (bound['name'] not in ALLOWED or os.readlink(LINK) != str(DEV / bound['name'])
                or snapshot(bound['code']) != bound):
            raise RuntimeError('USB-Zuordnung hat sich geändert. App nach Prüfung neu starten.')
        return bound
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as exc:
        raise RuntimeError('USB-Zuordnung fehlt oder ist ungültig.') from exc


def clear():
    for path in (LINK, LOCK):
        path.unlink(missing_ok=True)


def bind(portcode):
    # RUN belongs to root, neither Klipper nor the web UI can change this file.
    clear()
    try:
        info = snapshot(portcode)
        LOCK.write_text(json.dumps(info), 'ascii')
        LOCK.chmod(0o644)
        LINK.symlink_to(DEV / info['name'])
        return verify_current()
    except Exception:
        clear()
        raise
