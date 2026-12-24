"""MP Delta Pro under HAOS. No serial auto-detection or automatic print start."""
from pathlib import Path
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import time
import threading
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import diagnose
import mp_usb

DATA = Path('/data')
PD = DATA / 'printer_data'
CFG = Path('/config')
BASE = Path('/opt/mp')
COMMS = PD / 'comms'
LOGS = PD / 'logs'
STOP = False
UID = GID = 1000
log = logging.getLogger('MP')


def options():
    values = json.loads((DATA / 'options.json').read_text('utf-8'))
    mode = values.get('mode', 'diagnose')
    graphical = values.get('screen', False)
    port = values.get('usb_port', 'off')
    if mode not in ('diagnose', 'test', 'druck') or type(graphical) is not bool or not isinstance(port, str):
        raise ValueError('Ungültige Optionen. Bitte Betriebsart und Portcode prüfen.')
    return mode, port, graphical, values.get('mqtt_status') is True


def writable(path):
    if path.is_symlink():
        raise ValueError(f'Unerwarteter Link {path}')
    path.mkdir(exist_ok=True)
    os.chown(path, UID, GID, follow_symlinks=False)


def prepare():
    # Only the app's two private mounts and their own data directories.
    # Never follow user-provided links while running with elevated permissions.
    for path in (DATA, CFG, PD, COMMS, LOGS, PD/'gcodes', PD/'database'):
        writable(path)
    config_link = PD / 'config'
    if config_link.is_symlink():
        if os.readlink(config_link) != str(CFG):
            raise ValueError('Falscher Konfigurationspfad.')
    elif config_link.exists():
        raise ValueError('printer_data/config muss auf /config zeigen.')
    else:
        config_link.symlink_to(CFG, target_is_directory=True)


def app_timezone(value):
    # Supervisor sets TZ, but the base image's /etc/localtime may be UTC.
    try:
        return ZoneInfo(value).key
    except (ValueError, TypeError, ZoneInfoNotFoundError, OSError):
        return 'UTC'


def drop(gid=None):
    os.setgroups([] if gid is None else [gid])
    os.setgid(GID)
    os.setuid(UID)
    os.umask(0o027)
    tz = app_timezone(os.environ.get('TZ', 'UTC'))
    os.environ.clear()
    os.environ.update(TZ=tz, HOME=str(DATA), USER='mp', LOGNAME='mp', LANG='C.UTF-8',
                      PATH='/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
                      PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1')
    time.tzset()
    os.chdir(BASE)


def choose_profile(mode):
    if mode == 'test':
        return BASE / 'profiles/test.cfg'
    if mode != 'druck':
        raise ValueError('Kein aktives Profil.')
    for name in ('lerdge_tft.cfg', 'printer.cfg'):
        dest = CFG / name
        if not dest.exists():
            with (BASE / 'profiles' / name).open('rb') as src, dest.open('xb') as dst:
                shutil.copyfileobj(src, dst)
    return CFG / 'printer.cfg'


def interrupt(*_):
    global STOP
    STOP = True


def terminate(proc):
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=7)
    except subprocess.TimeoutExpired:
        log.warning('Beende Prozessgruppe von %s', proc.pid)
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=3)


def recover_interfaces(commands, procs, launched, pending, failures, now):
    """Only relaunch user interfaces and the API, never the printer process."""
    for name in ('moonraker', 'mainsail', 'screen'):
        if STOP or name not in commands:
            continue
        proc = procs.get(name)
        if proc is not None and proc.poll() is None:
            continue
        if name not in pending:
            if proc is not None:
                # All of this service's children share its private process group.
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                if now - launched[name] >= 120:
                    failures[name] = 0
            delay = min(60, 3 * 2**min(5, failures.get(name, 0)))
            failures[name] = failures.get(name, 0) + 1
            pending[name] = now + delay
            log.warning('%s ausgefallen, neuer Versuch in %d s', name, delay)
        elif now >= pending[name]:
            pending.pop(name)
            try:
                procs[name] = subprocess.Popen(commands[name], start_new_session=True)
            except OSError:
                procs.pop(name, None)
                log.exception('Start von %s fehlgeschlagen', name)
            else:
                launched[name] = now
                log.info('%s wieder gestartet', name)


def run(mode, graphical):
    profile = choose_profile(mode)
    for name in ('klippy.sock', 'moonraker.sock', 'klippy.tty'):
        p = COMMS / name
        if p.is_socket() or p.is_symlink():
            p.unlink()
    os.environ['MP_MODE'] = mode
    klippy = ['/opt/klippy-env/bin/python', '/opt/klipper/klippy/klippy.py',
              str(profile), '-l', str(LOGS / 'klippy.log'), '-a', str(COMMS / 'klippy.sock'),
              '-I', str(COMMS / 'klippy.tty')]
    commands = {'klippy': klippy, 'moonraker': [str(BASE / 'start-moonraker')],
                'mainsail': [str(BASE / 'start-web')]}
    if mode == 'druck' and graphical:
        commands['screen'] = [str(BASE / 'start-screen')]
    procs, launched, pending, failures = {}, {}, {}, {}
    klippy_dead = False
    log.info('Aktiv: %s · %s · 1500000 Baud', mode, profile)
    try:
        for name, argv in commands.items():
            if STOP:
                return
            env = dict(os.environ)
            if name == 'klippy':
                env['PYTHONPATH'] = str(BASE / 'runtime')
            try:
                procs[name] = subprocess.Popen(argv, start_new_session=True, env=env)
                launched[name] = time.monotonic()
            except OSError:
                if name == 'klippy':
                    raise
                log.exception('Start von %s fehlgeschlagen', name)
        while not STOP:
            if not klippy_dead and procs['klippy'].poll() is not None:
                klippy_dead = True
                log.error('Klippy ist beendet (Code %d). Drucker vor Ort prüfen.',
                          procs['klippy'].returncode)
            recover_interfaces(commands, procs, launched, pending, failures, time.monotonic())
            time.sleep(.5)
    finally:
        for proc in reversed(list(procs.values())):
            terminate(proc)


def main():
    # Only the optional telemetry worker needs the Supervisor service lookup.
    # The child process environment is cleared by drop().
    service_token = os.environ.pop('SUPERVISOR_TOKEN', None)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    mp_usb.RUN.mkdir(mode=0o755, exist_ok=True)
    mp_usb.RUN.chmod(0o755)
    mp_usb.clear()
    try:
        mode, port, graphical, telemetry = options()
        if mode != 'diagnose':
            info = mp_usb.bind(port)
            prepare()
    except Exception as exc:
        mp_usb.clear()
        log.error('Gesperrt. %s', exc)
        drop()
        return diagnose.serve(str(exc))
    if mode == 'diagnose':
        drop()
        return diagnose.serve()
    drop(info['gid'])
    if not os.access(mp_usb.LINK, os.R_OK | os.W_OK):
        msg = 'Kein Zugriff auf den Druckeradapter. USB-Gerät und App-Berechtigung überprüfen.'
        log.error(msg)
        return diagnose.serve(msg)
    try:
        mp_usb.verify_current()
    except RuntimeError as exc:
        log.error('Gesperrt. %s', exc)
        return diagnose.serve(str(exc))
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    if mode == 'druck' and telemetry and service_token:
        import mp_status
        threading.Thread(target=mp_status.worker, args=(service_token, lambda: STOP),
                         daemon=True, name='ha-status').start()
    run(mode, graphical)


if __name__ == '__main__':
    sys.exit(main())
