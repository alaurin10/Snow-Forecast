"""A stand-in for the map's tile hosts in the e2e tests (e2e/serve.sh), so no test waits
on OpenTopoMap, Esri, OpenFreeMap, OpenSnowMap, NASA GIBS or Mapterhorn.

The API fetches every proxied tile from here when TILES_UPSTREAM points at it
(snowwatch/tiles.py), at /{layer}/{z}/{x}/{y}:
- labels: an empty vector tile (no names or borders)
- pistes: a transparent PNG (no runs)
- dem: a flat Terrarium-encoded PNG at 1,500 m (the snow-total tiles' terrain)
- anything else (otm, esri, sat, gibs/<layer>/<day>): a plain light grey PNG

Usage: python tiles_fixture.py PORT
"""

from __future__ import annotations

import struct
import sys
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SIZE = 256


def png(rgba: tuple[int, int, int, int]) -> bytes:
    """A SIZE × SIZE PNG of one colour."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    row = b"\x00" + bytes(rgba) * SIZE
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * SIZE, 9))
        + chunk(b"IEND", b"")
    )


BASE = png((232, 232, 228, 255))
CLEAR = png((0, 0, 0, 0))
# Terrarium: R × 256 + G + B / 256 − 32768 = 133 × 256 + 220 − 32768 = 1,500 m.
FLAT = png((133, 220, 0, 255))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parts = self.path.split("?")[0].strip("/").split("/")
        if len(parts) < 4 or not all(p.isdigit() for p in parts[-3:]):
            self.send_error(404)
            return
        layer = parts[0]
        if layer == "labels":
            body, kind = b"", "application/x-protobuf"
        else:
            body = {"pistes": CLEAR, "dem": FLAT}.get(layer, BASE)
            kind = "image/png"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:  # quiet
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
