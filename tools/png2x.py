#!/usr/bin/env python3
"""Double a 320x256 PNG, every pixel becomes 2x2 (stdlib only).

Usage: png2x.py IN.png OUT.png
"""
import struct
import sys
import zlib

sys.dont_write_bytecode = True        # no __pycache__ next to the sources
from png2planes import Fail, read_png  # noqa: E402


def chunk(typ, body):
    return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body))


def main():
    if len(sys.argv) != 3:
        raise Fail("usage: png2x.py IN.png OUT.png")
    w, h, rows = read_png(sys.argv[1])
    colours = sorted({c for row in rows for c in row})
    if len(colours) > 256:
        raise Fail("more than 256 colours")
    num = {c: i for i, c in enumerate(colours)}
    raw = bytearray()
    for row in rows:
        raw += (b"\0" + bytes(num[c] for c in row for _ in (0, 1))) * 2
    with open(sys.argv[2], "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", 2 * w, 2 * h, 8, 3, 0, 0, 0))
                + chunk(b"PLTE", b"".join(bytes(c) for c in colours))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))


if __name__ == "__main__":
    try:
        main()
    except Fail as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
