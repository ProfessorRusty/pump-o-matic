"""Camera drivers. StubCamera makes a test-pattern PNG; OpenCVCamera reads a real webcam."""

from __future__ import annotations

import asyncio
import struct
import zlib
from typing import Protocol


class Camera(Protocol):
    async def capture(self) -> bytes:
        """Return one encoded image (JPEG or PNG)."""
        ...


class StubCamera:
    """A colour test pattern that changes on each shot, so you can see new photos arrive."""

    def __init__(self, width: int = 320, height: int = 240) -> None:
        self.width, self.height = width, height
        self.shots = 0

    async def capture(self) -> bytes:
        self.shots += 1
        return _test_pattern_png(self.width, self.height, self.shots)


class OpenCVCamera:
    """Ported from kasa_bot.capture_photo. Opens the camera per shot, like the original."""

    def __init__(self, port: int, width: int, height: int) -> None:
        self.port, self.width, self.height = port, width, height
        self._lock = asyncio.Lock()  # One capture at a time.

    async def capture(self) -> bytes:
        async with self._lock:
            return await asyncio.to_thread(self._capture)

    def _capture(self) -> bytes:
        import cv2

        camera = cv2.VideoCapture()
        try:
            if not camera.open(self.port):
                raise OSError(f"Could not open webcam {self.port}.")
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            ok, frame = camera.read()
            if not ok:
                raise OSError(f"Could not read webcam {self.port}.")
            ok, image = cv2.imencode(".jpg", frame)
            if not ok:
                raise OSError("Could not encode webcam photo.")
            return image.tobytes()
        except cv2.error as exc:
            raise OSError("Webcam capture failed.") from exc
        finally:
            camera.release()


def _test_pattern_png(width: int, height: int, seed: int) -> bytes:
    shift = (seed * 47) % 256
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # Filter: none.
        for x in range(width):
            rows += bytes(((x + shift) % 256, (y + shift) % 256, (x + y + shift * 2) % 256))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")
