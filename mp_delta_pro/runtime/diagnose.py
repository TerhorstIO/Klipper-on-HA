"""Read-only Ingress page. Does not import or open pyserial."""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
from pathlib import Path
import logging
import signal
import mp_usb

TEMPLATE = Path(__file__).with_name('diagnose.html')
SUPERVISOR = ipaddress.ip_address('172.30.32.2')


def render(error=''):
    parts = []
    for row in mp_usb.survey():
        name = escape(row['name'])
        code = escape(row.get('code', ''))
        printer = name in mp_usb.ALLOWED and code == mp_usb.PRINTER_CODE
        if printer:
            title, style = 'Drucker prüfen', 'candidate'
        elif code == mp_usb.ZIGBEE_CODE:
            title, style = 'Für Zigbee reserviert', 'locked'
        else:
            title, style = 'Gesperrt', 'locked'
        caption = 'Portcode' if printer else 'Buchse · Revision'
        value = code if printer else escape(row.get('location', '–').split('/')[-1]
                                            + ' · ' + row.get('revision', '–'))
        parts.append(f'<section class="{style}"><div><h3>/dev/{name}</h3>'
                     f'<span>{title}</span></div><small>{caption}</small>'
                     f'<code>{value}</code></section>')
    if not parts:
        parts.append('<p>Kein ttyUSB-Gerät im System sichtbar. Überprüfe den Adapter und '
                     'starte die Diagnose nach dem Einstecken erneut.</p>')
    notice = f'<aside role="alert">{escape(error)}</aside>' if error else ''
    return (TEMPLATE.read_text('utf-8').replace('<!--notice-->', notice)
            .replace('<!--ports-->', ''.join(parts))).encode('utf-8')


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if ipaddress.ip_address(self.client_address[0]) != SUPERVISOR:
            self.send_error(403)
            return
        if self.path.split('?')[0] not in ('/', '/index.html'):
            self.send_error(404)
            return
        data = render(self.server.reason)
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        pass


def serve(error=''):
    # Diagnosis and every fallback run before the service manager takes over.
    # shutdown() would deadlock in the thread serving requests.
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        with ThreadingHTTPServer(('0.0.0.0', 8099), Page) as server:
            server.reason = error
            server.timeout = 0.25
            logging.info('Diagnose über die HA-Seitenleiste. Kein serieller Anschluss geöffnet.')
            for item in mp_usb.survey():
                logging.info('%s  %s', item['name'], item.get('code', 'unbekannt'))
            while not stopping:
                server.handle_request()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
