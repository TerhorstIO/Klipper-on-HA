"""Adapt Mainsail v2.20.0's release assets to HA's per-session URL prefix.

The build first verifies the upstream ZIP. All substitutions below are
fail-closed for this exact release; recheck them before changing versions.
No access token is written to config.json or injected into server responses.
"""

import json
import re
import sys
from pathlib import Path


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected Mainsail bundle layout near {old!r}")
    return source.replace(old, new)


def patch(root):
    version = json.loads((root / "release_info.json").read_text())["version"]
    if version != "v2.20.0":
        raise ValueError(f"Unexpected Mainsail version: {version}")

    # Keep every URL under /api/hassio_ingress/<session>/, including chunks
    # loaded on demand, the API, WebSocket and icons. Hash routes keep the
    # browser pathname constant even when reloading a sub-page.
    index = root / "index.html"
    html = index.read_text(encoding="utf-8")
    html = once(html, '<link rel="manifest" href="/manifest.webmanifest">', "")
    html = html.replace('href="/', 'href="./').replace('src="/', 'src="./')
    html = html.replace('content="/img/', 'content="./img/')
    html = once(html, '<html lang="en">', '<html lang="de">')
    index.write_text(html, encoding="utf-8")

    assets = root / "assets"
    main, = assets.glob("index-*.js")
    js = main.read_text(encoding="utf-8")
    js = once(js, 'base:`/`,mode:`history`', 'base:location.pathname,mode:`hash`')
    js = once(js, 'port:Number(t),path:``,protocol:',
              'port:Number(t),path:location.pathname,protocol:')
    js = once(js, 'fetch(`${e}config.json`)', 'fetch(`./config.json`)')
    js = once(js, 'fb=function(e){return`/`+e}',
              'fb=function(e){return new URL(e,document.baseURI).href}')
    # Mainsail cannot register a root service worker in the HA origin.
    js = once(js, 'async mounted(){let{registerSW:',
              'async mounted(){return;let{registerSW:')
    main.write_text(js, encoding="utf-8")
    for path in assets.glob("*.js"):
        old = path.read_text(encoding="utf-8")
        new = re.sub(r'([`"\x27])/(img|css|assets|fonts)/', r'\1./\2/', old)
        if old != new:
            path.write_text(new, encoding="utf-8")
    for path in assets.glob("*.css"):
        old = path.read_text(encoding="utf-8")
        new = re.sub(r'url\((["\x27]?)/(img|fonts)/', r'url(\1../\2/', old)
        if old != new:
            path.write_text(new, encoding="utf-8")

    cfg = root / "config.json"
    values = json.loads(cfg.read_text(encoding="utf-8"))
    values["defaultLocale"] = "de"
    cfg.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    (root / "sw.js").unlink()
    (root / "manifest.webmanifest").unlink()


if __name__ == "__main__":
    patch(Path(sys.argv[1]))
