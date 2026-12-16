"""Sewak (सेवक, "one who serves"): tell it what you want, it operates your Mac."""

__version__ = "0.1.0"


def _pyscreeze_without_opencv() -> None:
    import sys

    if "pyscreeze" in sys.modules or "cv2" in sys.modules:
        return
    sys.modules["cv2"] = None  # makes `import cv2` fail inside pyscreeze only
    try:
        import pyscreeze  # noqa: F401
    except Exception:
        pass
    finally:
        del sys.modules["cv2"]


_pyscreeze_without_opencv()
