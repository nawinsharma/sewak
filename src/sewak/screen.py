"""Screen capture, change detection and encoding for the model."""

from __future__ import annotations

import base64
import io
import subprocess
import sys
import tempfile
import time

MAX_EDGE = 1280  # screenshot long edge sent to the model


_size: tuple[int, int] | None = None


def size() -> tuple[int, int]:
    """Size of a screenshot in pixels, the space the model's coordinates are in. Measured once."""
    if _size is None:
        screenshot()
    return _size


def screenshot():
    """Main display as an RGB image, long edge capped at MAX_EDGE."""
    global _size
    from PIL import Image

    with tempfile.NamedTemporaryFile(suffix=".jpg") as f:
        # macOS native capture, physical pixels (Retina = 2x points)
        if subprocess.run(["screencapture", "-x", "-m", "-t", "jpg", f.name]).returncode:
            sys.exit("Screen capture failed. Allow Screen Recording for Sewak (or your terminal, if you run it there) in "
                     "System Settings > Privacy & Security, then restart it.")
        img = Image.open(f.name).convert("RGB")
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    _size = img.size
    return img


def diff(a, b) -> float:
    """Mean absolute grayscale difference of tiny thumbnails, 0..255."""
    from PIL import ImageChops, ImageStat

    ta, tb = (x.convert("L").resize((96, 60)) for x in (a, b))
    return ImageStat.Stat(ImageChops.difference(ta, tb)).mean[0]


def wait_for_change(before, timeout: float = 3.0, changed_at: float = 1.0, settled_at: float = 0.3):
    """After acting: poll until the screen changed and then held still, or timeout. Returns last frame."""
    t0, last, changed = time.monotonic(), before, False
    while time.monotonic() - t0 < timeout:
        time.sleep(0.2)
        img = screenshot()
        if changed and diff(last, img) < settled_at:
            return img
        changed = changed or diff(before, img) > changed_at
        last = img
    return last


def to_jpeg_b64(img) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    return base64.standard_b64encode(buf.getvalue()).decode()
