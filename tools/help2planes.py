#!/usr/bin/env python3
"""Build the help page: bitplanes for the program, and two pictures (stdlib only).

Usage: help2planes.py src/help.txt gfx/font8x8_basic.h gfx/background.png \\
                      build/help.raw KO2_help.png KO2_help_x2.png

Text: at most 28 lines of at most 76 characters (0x20-0x7e). [..] is yellow,
{..} is pink, they can be nested (the colour before comes back at the closing
one). A line starting with ^ is centred on the 640 pixels.

help.raw: the page starts at screen line 25 (hires 640 wide, 231 lines), as
  text plane 1 (231 lines x 80 bytes), text plane 3 (the same), then ONE row of
  $FF (80 bytes). The copper shows plane 2 as a fill that repeats that row
  (modulo -80), so colour 0, the border, stays black. The colour on screen is
  P1 + 2 + 4*P3: 2 = $060 background, 3 = $eee ink, 6 = $ff0 yellow, 7 = $e88 pink.
Pictures: 640x256, lines 0-23 the title bar of background.png with doubled
  pixels, line 24 black, then the page, decoded from the same planes. The _x2
  one has doubled lines too (640x512).
"""
import re
import struct
import sys
import zlib

sys.dont_write_bytecode = True        # no __pycache__ next to the sources
from png2planes import Fail, SPLIT_Y, read_png  # noqa: E402

W = 640
TOP = 25                  # first screen line of the page (line 24 stays blank)
LINES = 256 - TOP         # 231
ROW = W // 8              # bytes per line
MAX_ROWS, MAX_COLS = 28, 76
X0, Y0 = 16, 3            # text origin on the page
COLOURS = {2: 0x060, 3: 0xeee, 6: 0xff0, 7: 0xe88}   # background, ink, yellow, pink
BORDER = 3
OPEN = {"[": ("]", 6), "{": ("}", 7)}


def read_font(path):
    try:
        text = open(path, encoding="ascii", errors="replace").read()
    except OSError as e:
        raise Fail(f"cannot read {path}: {e.strerror}")
    font = [[int(v, 16) for v in m.split(",")]
            for m in re.findall(r"^\s*\{([^}]*)\}", text, re.M)]
    if len(font) != 128 or any(len(g) != 8 for g in font):
        raise Fail(f"{path}: expected 128 glyphs of 8 bytes")
    return font


def render(text, font):
    """The page as colour indexes: LINES rows of W values"""
    page = [[2] * W for _ in range(LINES)]
    for x in range(4, W - 4):
        page[0][x] = page[LINES - 2][x] = BORDER
    for y in range(LINES - 1):
        for x in (4, 5, W - 6, W - 5):
            page[y][x] = BORDER
    if len(text) > MAX_ROWS:
        raise Fail(f"help.txt line {MAX_ROWS + 1}: more than {MAX_ROWS} lines")
    for r, line in enumerate(text):
        n = r + 1
        centred = line.startswith("^")
        if centred:
            line = line[1:]
        cells = []                 # (character, colour)
        colour, stack = BORDER, []
        for ch in line:
            if not 0x20 <= ord(ch) <= 0x7e:
                raise Fail(f"help.txt line {n}: character {ch!r} is outside 0x20-0x7e")
            if ch in OPEN:
                stack.append((colour, OPEN[ch][0]))
                colour = OPEN[ch][1]
            elif ch in "]}":
                if not stack or stack[-1][1] != ch:
                    raise Fail(f"help.txt line {n}: unbalanced {ch}")
                colour = stack.pop()[0]
            else:
                cells.append((ch, colour))
        if stack:
            raise Fail(f"help.txt line {n}: {OPEN_OF[stack[-1][1]]} is never closed")
        if len(cells) > MAX_COLS:
            raise Fail(f"help.txt line {n}: {len(cells)} characters, more than {MAX_COLS}")
        x = (W - 8 * len(cells)) // 2 if centred else X0
        for ch, c in cells:
            for gy, bits in enumerate(font[ord(ch)]):
                for gx in range(8):
                    if bits >> gx & 1:
                        page[Y0 + r * 8 + gy][x + gx] = c
            x += 8
    return page


OPEN_OF = {v[0]: k for k, v in OPEN.items()}


def planes(page):
    """help.raw: text planes 1 and 3, then the row of the fill plane"""
    out = bytearray()
    for shift in (0, 2):
        for row in page:
            for x in range(0, W, 8):
                v = 0
                for k in range(8):
                    v = (v << 1) | ((row[x + k] >> shift) & 1)
                out.append(v)
    out += b"\xff" * ROW
    return bytes(out)


def decode(raw):
    """The page as 12-bit colours, from the bytes of help.raw"""
    fill = raw[2 * LINES * ROW:]
    rows = []
    for y in range(LINES):
        row = []
        for xb in range(ROW):
            b1 = raw[y * ROW + xb]
            b3 = raw[(LINES + y) * ROW + xb]
            for bit in range(7, -1, -1):
                i = (b1 >> bit & 1) | (fill[xb] >> bit & 1) << 1 | (b3 >> bit & 1) << 2
                row.append(COLOURS.get(i, 0))
        rows.append(row)
    return rows


def chunk(typ, body):
    return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body))


def save(path, rows, sy):
    colours = sorted({c for row in rows for c in row})
    num = {c: i for i, c in enumerate(colours)}
    raw = bytearray()
    for row in rows:
        raw += (b"\0" + bytes(num[c] for c in row)) * sy
    pal = b"".join(bytes(((c >> 8 & 15) * 17, (c >> 4 & 15) * 17, (c & 15) * 17)) for c in colours)
    try:
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n"
                    + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows) * sy, 8, 3, 0, 0, 0))
                    + chunk(b"PLTE", pal)
                    + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                    + chunk(b"IEND", b""))
    except OSError as e:
        raise Fail(f"cannot write {path}: {e.strerror}")


def main():
    if len(sys.argv) != 7:
        raise Fail("usage: help2planes.py src/help.txt gfx/font8x8_basic.h gfx/background.png "
                   "build/help.raw KO2_help.png KO2_help_x2.png")
    txt, fnt, bg, raw_path, png, png2 = sys.argv[1:]
    try:
        text = open(txt, encoding="utf-8").read().rstrip("\n").split("\n")
    except (OSError, UnicodeDecodeError) as e:
        raise Fail(f"cannot read {txt}: {e}")
    raw = planes(render(text, read_font(fnt)))
    try:
        with open(raw_path, "wb") as f:
            f.write(raw)
    except OSError as e:
        raise Fail(f"cannot write {raw_path}: {e.strerror}")
    title = [[(((r + 8) // 17) << 8) | (((g + 8) // 17) << 4) | ((b + 8) // 17)
              for r, g, b in row for _ in (0, 1)] for row in read_png(bg)[2][:SPLIT_Y]]
    rows = title + [[0] * W] + decode(raw)
    save(png, rows, 1)
    save(png2, rows, 2)


if __name__ == "__main__":
    try:
        main()
    except Fail as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
