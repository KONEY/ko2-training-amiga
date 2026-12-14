#!/usr/bin/env python3
"""Convert the 320x256 background PNG to Amiga data (stdlib only).

Usage: png2planes.py gfx/background.png OUTDIR
Writes in OUTDIR:
  background.raw  4 non-interleaved bitplanes, 40 bytes x 256 lines each
  palette.i       16 copper MOVEs (colour registers $0180..$019e)
  cellmask.raw    540 bytes: per team (A, B), per cell (9), 15 words (lines)
"""
import os
import struct
import sys
import zlib

W, H = 320, 256

# The index order matters, the program relies on these:
#  - grid cells: 8 blue and 9 yellow (one is the unlit colour of a team, the
#    other its lit one), 12 = #BCA for the stick. Cells are recoloured by
#    flipping planes;
#  - 13 and 14, two greys of the title bar, become #0F0 and #F00 for the OK
#    and KO flashes from line FLASH_Y down, so the art can't use them there;
#  - the counters are drawn over the dark green plates (colour 1) in a
#    single plane: plane 1 gives 3 (white), plane 2 gives 5 (pink),
#    plane 3 gives 9 (yellow).
PALETTE = [0x000, 0x060, 0x390, 0xeee, 0x080, 0xe88, 0x0a0, 0xfff,
           0x009, 0xff0, 0x6a1, 0x6b1, 0xbca, 0x889, 0x778, 0x0be]

CELL_X = (51, 213)      # top-left of the 3x3 grid, Team A and Team B
CELL_Y = 115
CELL_STEP = 16
CELL_W = 15
FLASH_Y = CELL_Y - 2     # the copper list changes colours 13 and 14 here
# (column,row): stick UP, then clockwise, then centre
CELL_ORDER = [(1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1), (0, 0), (1, 1)]


class Fail(Exception):
    pass


def paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def read_png(path):
    """Return (w, h, list of rows, each a list of (r,g,b))."""
    try:
        data = open(path, "rb").read()
    except OSError as e:
        raise Fail(f"cannot read {path}: {e.strerror}")
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise Fail(f"{path}: not a PNG file")
    pos = 8
    ihdr = None
    plte = None
    idat = bytearray()
    while pos + 8 <= len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + ln]
        if len(body) != ln:
            raise Fail("truncated PNG")
        pos += 12 + ln
        if typ == b"IHDR":
            ihdr = body
        elif typ == b"PLTE":
            plte = body
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            break
    if ihdr is None or len(ihdr) != 13:
        raise Fail("PNG has no valid IHDR")
    w, h, depth, ctype, comp, filt, interlace = struct.unpack(">IIBBBBB", ihdr)
    if interlace:
        raise Fail("interlaced PNG not supported")
    if comp or filt:
        raise Fail("unknown PNG compression/filter method")
    ok = {0: (1, 2, 4, 8), 3: (1, 2, 4, 8), 2: (8,), 4: (8,), 6: (8,)}
    if ctype not in ok or depth not in ok[ctype]:
        raise Fail(f"unsupported PNG format (colour type {ctype}, {depth} bits)")
    if (w, h) != (W, H):
        raise Fail(f"image is {w}x{h}, expected {W}x{H}")
    if ctype == 3 and plte is None:
        raise Fail("indexed PNG without PLTE")
    chans = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    bpp_bits = chans * depth
    bpp = max(1, bpp_bits // 8)           # filter byte distance
    stride = (w * bpp_bits + 7) // 8
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as e:
        raise Fail(f"corrupt PNG data: {e}")
    if len(raw) < (stride + 1) * h:
        raise Fail("PNG data too short")

    rows = []
    prev = bytearray(stride)
    p = 0
    for _ in range(h):
        f = raw[p]
        cur = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if f == 1:
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + ((left + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                ul = prev[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + paeth(left, prev[i], ul)) & 255
        elif f != 0:
            raise Fail(f"bad PNG row filter {f}")
        prev = cur
        # unpack to RGB
        if depth == 8:
            if ctype == 2:
                px = [(cur[i], cur[i + 1], cur[i + 2]) for i in range(0, stride, 3)]
            elif ctype == 6:
                px = [(cur[i], cur[i + 1], cur[i + 2]) for i in range(0, stride, 4)]
            elif ctype == 4:
                px = [(cur[i],) * 3 for i in range(0, stride, 2)]
            elif ctype == 0:
                px = [(v,) * 3 for v in cur]
            else:
                vals = list(cur)
                px = None
        else:
            mask = (1 << depth) - 1
            vals = []
            for byte in cur:
                for s in range(8 - depth, -1, -depth):
                    vals.append((byte >> s) & mask)
            vals = vals[:w]
            px = None
        if px is None:
            if ctype == 3:
                pal = [tuple(plte[i:i + 3]) for i in range(0, len(plte) - 2, 3)]
                try:
                    px = [pal[v] for v in vals]
                except IndexError:
                    raise Fail("PNG pixel index outside palette")
            else:  # grey, 1/2/4 bits
                scale = 255 // ((1 << depth) - 1)
                px = [(v * scale,) * 3 for v in vals]
        rows.append(px)
    return w, h, rows


def main():
    if len(sys.argv) != 3:
        raise Fail("usage: png2planes.py gfx/background.png OUTDIR")
    src, outdir = sys.argv[1:]
    w, h, rows = read_png(src)

    lookup = {}
    for i, c in enumerate(PALETTE):
        lookup[c] = i
    tab8 = [(((c >> 8) & 15) * 17, ((c >> 4) & 15) * 17, (c & 15) * 17) for c in PALETTE]

    cache = {}
    unmapped = {}   # rgb -> [count, index]

    def index_of(rgb):
        i = cache.get(rgb)
        if i is None:
            r, g, b = ((v + 8) // 17 for v in rgb)
            i = lookup.get((r << 8) | (g << 4) | b)
            if i is None:
                i = min(range(16), key=lambda k: sum((rgb[j] - tab8[k][j]) ** 2
                                                     for j in range(3)))
                unmapped[rgb] = [0, i]
            cache[rgb] = i
        if rgb in unmapped:
            unmapped[rgb][0] += 1
        return i

    idx = [[index_of(rgb) for rgb in row] for row in rows]
    for rgb, (n, i) in sorted(unmapped.items()):
        print(f"warning: colour #{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x} not in palette, "
              f"{n} pixels mapped to index {i} (${PALETTE[i]:03x})", file=sys.stderr)

    for y in range(FLASH_Y, H):
        for i in (13, 14):
            if i in idx[y]:
                raise Fail(f"{src}: grey #{PALETTE[i]:03x} at x {idx[y].index(i)}, line {y}: from line "
                           f"{FLASH_Y} down this colour is used for the OK / KO flashes")

    planes = []
    for pl in range(4):
        out = bytearray()
        for row in idx:
            for x in range(0, W, 8):
                v = 0
                for k in range(8):
                    v = (v << 1) | ((row[x + k] >> pl) & 1)
                out.append(v)
        planes.append(bytes(out))

    mask = bytearray()
    for cx0 in CELL_X:
        for col, row in CELL_ORDER:
            x0 = cx0 + col * CELL_STEP
            y0 = CELL_Y + row * CELL_STEP
            for y in range(y0, y0 + CELL_W):
                word = 0
                for k in range(CELL_W):
                    if idx[y][x0 + k] in (8, 9):
                        word |= 0x8000 >> k
                mask += struct.pack(">H", word)

    pal = "".join(f"\tdc.w\t${0x180 + 2 * i:04x},${c:04x}\n" for i, c in enumerate(PALETTE))

    try:
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "background.raw"), "wb") as f:
            f.write(b"".join(planes))
        with open(os.path.join(outdir, "palette.i"), "w") as f:
            f.write(pal)
        with open(os.path.join(outdir, "cellmask.raw"), "wb") as f:
            f.write(mask)
    except OSError as e:
        raise Fail(f"cannot write to {outdir}: {e.strerror}")


if __name__ == "__main__":
    try:
        main()
    except Fail as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
