"""Webcam snapshots, so Sewak can see you: "watch me, how many fingers am I holding up?"

Only used when you start Sewak with --camera: a photo is sent to the model,
so it never happens without that explicit opt-in.
"""

from __future__ import annotations

MAX_EDGE = 1024


def snapshot():
    """One frame from the default camera as an RGB image, or None if unavailable."""
    import cv2
    from PIL import Image

    cam = cv2.VideoCapture(0)
    try:
        if not cam.isOpened():
            return None
        frame = None
        for _ in range(8):  # the first frames are dark while auto-exposure settles
            ok, f = cam.read()
            if ok:
                frame = f
        if frame is None:
            return None
    finally:
        cam.release()
    img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    return img
