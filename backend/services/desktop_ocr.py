"""Read the foreground Windows window on demand for desktop recovery."""
from io import BytesIO
from typing import Callable

import httpx

from services import credentials

KEY_NAME = "OCR_SPACE_API_KEY"
ENDPOINT = "https://api.ocr.space/parse/image"


def capture_window() -> bytes:
    import win32gui
    from PIL import ImageGrab

    window = win32gui.GetForegroundWindow()
    if not window or not win32gui.IsWindowVisible(window):
        raise RuntimeError("No foreground window to capture.")
    with ImageGrab.grab(window=window) as frame:
        if win32gui.GetForegroundWindow() != window:
            raise RuntimeError("The foreground window changed during capture.")
        frame.thumbnail((1800, 1800))
        output = BytesIO()
        frame.convert("RGB").save(output, "JPEG", quality=85)
    return output.getvalue()


def recognize_image(image: bytes, key: str) -> str:
    if not image or len(image) > 1_000_000:
        raise RuntimeError("The recovery image is empty or too large for OCR.space.")
    try:
        response = httpx.post(
            ENDPOINT, headers={"apikey": key}, follow_redirects=False, timeout=15,
            files={"file": ("window.jpg", image, "image/jpeg")},
            data={"OCREngine": "2", "isOverlayRequired": "false"},
        )
        response.raise_for_status()
        payload = response.json()
        if str(payload.get("OCRExitCode")) not in {"1", "2"}:
            raise ValueError("OCR unsuccessful")
        rows = payload.get("ParsedResults") or []
        text = " ".join(row["ParsedText"] for row in rows if isinstance(row.get("ParsedText"), str))
    except (httpx.HTTPError, AttributeError, ValueError, TypeError) as exc:
        raise RuntimeError("OCR.space could not read the recovery image.") from exc
    return " ".join(text.split())[:1400]


def read_window(cancelled: Callable[[], bool]) -> str:
    key = credentials.get(KEY_NAME)
    if not key:
        raise RuntimeError("OCR.space is not configured.")
    image = capture_window()
    return "" if cancelled() else recognize_image(image, key)
