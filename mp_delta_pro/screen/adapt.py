"""Adapt the pinned KlipperScreen sources to a local, unprivileged HAOS app."""
import ast
from pathlib import Path
import re
import sys


def replace(path, before, after):
    source = path.read_text(encoding="utf-8")
    if source.count(before) != 1:
        raise RuntimeError(f"Unexpected KlipperScreen source in {path}: {before!r}")
    updated = source.replace(before, after)
    compile(updated, str(path), "exec")
    path.write_text(updated, encoding="utf-8", newline="\n")


def replace_function(path, name, body):
    source = path.read_text(encoding="utf-8")
    [function] = [f for f in ast.parse(source).body
                  if isinstance(f, ast.FunctionDef) and f.name == name]
    replace(path, ast.get_source_segment(source, function), body)


def adapt(root):
    functions = root / "ks_includes/functions.py"
    replace_function(functions, "get_software_version",
                     'def get_software_version():\n    return "c198419-mp-haos"')
    replace_function(functions, "run_systemctl",
                     'def run_systemctl(action):\n    return -1, "Managed by Home Assistant OS"')

    # Keep display clients local even when a foreign KlipperScreen.conf
    # with a remote printer definition is accidentally restored.
    anchor = '        moonraker_ssl = self.printers[ind][name]["moonraker_ssl"]'
    replace(root / "screen.py", anchor, anchor + '''
        if (moonraker_host != "127.0.0.1" or int(moonraker_port) != 7125
                or moonraker_path or moonraker_ssl):
            raise RuntimeError("Only Moonraker at 127.0.0.1:7125 is supported")''')
    anchor = '    def send_method(self, method, params=None, callback=None, *args):'
    replace(root / "ks_includes/KlippyWebsocket.py", anchor, anchor + '''
        if method.startswith("machine.") and method not in (
                "machine.system_info", "machine.device_power.devices",
                "machine.proc_stats"):
            logging.warning("System action not supported in HAOS: %s", method)
            return False''')

    # Preserve the emergency-stop control. No OS shutdown/service buttons.
    replace(root / "panels/base_panel.py",
            'self.control["shutdown"].set_visible(not printing)',
            'self.control["shutdown"].set_visible(False)')
    replace(root / "panels/splash_screen.py", '''        else:
            self.labels["actions"].add(self.labels["restart_system"])
            self.labels["actions"].add(self.labels["shutdown"])''', '')
    for name in ("main_menu", "print_menu", "splash_menu"):
        config = root / "config" / f"{name}.conf"
        sections = re.split(r"(?m)(?=^\[menu )", config.read_text(encoding="utf-8"))
        keep = [s for s in sections if not re.search(
            r"(?m)^panel:\s*(network|power|updater|system|camera)\s*$", s)]
        if not 0 < len(keep) < len(sections):
            raise RuntimeError(f"Unexpected menu in {config}")
        config.write_text("".join(keep), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    adapt(Path(sys.argv[1]))
