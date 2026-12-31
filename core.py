"""Crosshair model, rendering, config and overlay control. No GTK in here."""
import json
import math
import os
import signal
import struct
import subprocess
from pathlib import Path

import cairo

HERE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tuxcross/config.json"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
FRAME = RUNTIME / "tuxcross.frame"
PIDFILE = RUNTIME / "tuxcross.pid"

# name: (default, min, max), all in pixels unless noted
RANGES = {
    "length": (8, 0, 60),
    "thickness": (2, 1, 20),
    "gap": (4, 0, 60),
    "angle": (0, 0, 90),  # degrees
    "dot": (0, 0, 30),
    "ring": (0, 0, 100),  # radius
    "ring_thickness": (2, 1, 20),
    "outline": (1, 0, 6),
    "opacity": (100, 10, 100),  # percent
    "x": (0, -200, 200),
    "y": (0, -200, 200),
}
DEFAULT = {k: v[0] for k, v in RANGES.items()} | {"color": "#00ff66", "top": True}

PRESETS = {
    "Classic": {},
    "Dot": {"length": 0, "dot": 6, "color": "#ff3344"},
    "Pixel": {"length": 0, "dot": 2, "color": "#00ffff"},
    "Tight": {"length": 4, "gap": 2, "color": "#00ffff"},
    "Cross + dot": {"length": 7, "gap": 5, "dot": 2, "color": "#ffffff"},
    "T-shape": {"length": 9, "gap": 4, "top": False, "color": "#ffee00"},
    "Plus": {"length": 10, "gap": 0, "color": "#ffffff"},
    "X": {"length": 10, "gap": 4, "angle": 45, "color": "#ff3344"},
    "Ring": {"length": 0, "ring": 12, "color": "#00ff66"},
    "Ring + dot": {"length": 0, "ring": 14, "dot": 4, "color": "#ff44ff"},
    "Shotgun": {"length": 6, "gap": 22, "ring": 18, "dot": 4, "color": "#ffaa00"},
    "Sniper": {"length": 20, "thickness": 1, "gap": 8, "dot": 1, "color": "#ff3344"},
}


def clean(raw):
    """Turn any dict into a valid crosshair; bad or missing values become defaults."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT)
    for key, (default, lo, hi) in RANGES.items():
        try:
            out[key] = min(hi, max(lo, int(raw.get(key, default))))
        except (TypeError, ValueError, OverflowError):
            pass
    out["top"] = bool(raw.get("top", True))
    try:
        hex_rgb(raw["color"])
        out["color"] = raw["color"]
    except (KeyError, TypeError, ValueError):
        pass
    return out


def hex_rgb(color):
    if len(color) != 7 or color[0] != "#":
        raise ValueError(color)
    return tuple(b / 255 for b in bytes.fromhex(color[1:]))


def load():
    try:
        raw = json.loads(CONFIG.read_text())
    except FileNotFoundError:
        raw = {}
    except ValueError:
        os.replace(CONFIG, CONFIG.with_suffix(".broken"))  # keep it, do not overwrite
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    saved = raw.get("saved")
    return {
        "current": clean(raw.get("current")),
        "monitor": str(raw.get("monitor") or ""),
        "saved": [clean(s) for s in saved] if isinstance(saved, list) else [],
    }


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def save(config):
    write_atomic(CONFIG, json.dumps(config, indent=2).encode())


def render(c):
    """Draw a crosshair at 1:1 on a tight canvas whose centre is the screen centre."""
    reach = max(
        c["gap"] + c["length"] + c["thickness"] if c["length"] else 0,
        c["dot"],
        c["ring"] + c["ring_thickness"] if c["ring"] else 0,
    ) + c["outline"] + 2
    # The overlay is centred, so an offset widens the canvas on both sides.
    w, h = 2 * (reach + abs(c["x"])), 2 * (reach + abs(c["y"]))
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surface)
    cr.set_antialias(cairo.ANTIALIAS_BEST)

    # Screens have an even pixel count: odd widths centre on a pixel, even on an edge.
    half = ((c["thickness"] if c["length"] else c["dot"]) % 2) / 2
    cr.translate(w / 2 + c["x"] + half, h / 2 + c["y"] + half)

    def shapes(grow):
        t, start = c["thickness"], c["gap"] + half
        if c["length"]:
            for quarter in range(4):
                if quarter == 0 and not c["top"]:
                    continue
                cr.save()
                cr.rotate(math.radians(c["angle"] + 90 * quarter))
                cr.rectangle(-t / 2 - grow, -start - c["length"] - grow,
                             t + 2 * grow, c["length"] + 2 * grow)
                cr.restore()
                cr.fill()
        if c["ring"]:
            cr.set_line_width(c["ring_thickness"] + 2 * grow)
            cr.arc(0, 0, c["ring"], 0, math.tau)
            cr.stroke()
        d = c["dot"]
        if d > 3:
            cr.arc(0, 0, d / 2 + grow, 0, math.tau)
            cr.fill()
        elif d:  # a round dot this small only blurs, so snap a square to pixels
            corner = math.floor(half - d / 2) - half - grow
            cr.rectangle(corner, corner, d + 2 * grow, d + 2 * grow)
            cr.fill()

    cr.push_group()  # so opacity applies once where shapes overlap
    if c["outline"]:
        cr.set_source_rgb(0, 0, 0)
        shapes(c["outline"])
    cr.set_source_rgb(*hex_rgb(c["color"]))
    shapes(0)
    cr.pop_group_to_source()
    cr.paint_with_alpha(c["opacity"] / 100)
    surface.flush()
    return surface


def write_frame(crosshair):
    s = render(crosshair)
    write_atomic(FRAME, struct.pack("=II", s.get_width(), s.get_height()) + bytes(s.get_data()))


def overlay_pid():
    try:
        pid = int(PIDFILE.read_text())
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()  # empty for a zombie
    except (OSError, ValueError):
        return None
    return pid if b"tuxcross-overlay" in cmdline else None


def start(config):
    """Show the overlay. Raises RuntimeError with a readable reason on failure."""
    stop()
    write_frame(config["current"])
    cmd = [str(HERE / "tuxcross-overlay"), str(FRAME)]
    if config["monitor"]:
        cmd.append(config["monitor"])
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, text=True, start_new_session=True)
    except OSError as e:
        raise RuntimeError(f"Cannot start the overlay: {e}") from e
    PIDFILE.write_text(str(proc.pid))
    try:
        proc.wait(0.15)
    except subprocess.TimeoutExpired:
        proc.stderr.close()
        return
    raise RuntimeError(proc.stderr.read().strip() or "The overlay stopped unexpectedly.")


def stop():
    if pid := overlay_pid():
        os.kill(pid, signal.SIGTERM)
    PIDFILE.unlink(missing_ok=True)


def update(crosshair):
    """Push a changed crosshair to the overlay if it is showing."""
    if pid := overlay_pid():
        write_frame(crosshair)
        os.kill(pid, signal.SIGHUP)
