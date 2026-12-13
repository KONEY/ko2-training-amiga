#!/usr/bin/env python3
"""Build / verify a bootable Amiga OFS DD floppy image (880K ADF).

Build:  mkadf.py OUT.adf --label NAME HOST:AMIGAPATH [...]
Check:  mkadf.py --check X.adf [--extract DIR]
"""
import argparse
import os
import struct
import sys
import time

BS = 512
NBLOCKS = 1760
SIZE = BS * NBLOCKS
ROOT = 880
BITMAP = 881
HT_SIZE = 72
MAX_DATA = 72
DATA_PER_BLOCK = 488

BOOT_CODE = bytes.fromhex("43FA0018" "4EAE" "FFA0" "4A80" "670A" "2040" "2068"
                          "0016" "7000" "4E75" "70FF" "4E75") + b"dos.library\0"


def put(b, off, val):
    struct.pack_into(">I", b, off, val & 0xFFFFFFFF)


def get(b, off):
    return struct.unpack_from(">I", b, off)[0]


def boot_checksum(boot):
    b = bytearray(boot)
    put(b, 4, 0)
    s = 0
    for i in range(0, 1024, 4):
        s += get(b, i)
        if s > 0xFFFFFFFF:
            s = (s & 0xFFFFFFFF) + 1
    return ~s & 0xFFFFFFFF


def block_sum(b):
    return sum(struct.unpack(">128I", bytes(b))) & 0xFFFFFFFF


def fix_checksum(b):
    put(b, 20, 0)
    put(b, 20, -block_sum(b))


def name_hash(name):
    h = len(name)
    for c in name:
        o = ord(c)
        if 97 <= o <= 122:
            o -= 32
        h = (h * 13 + o) & 0x7FF
    return h % HT_SIZE


def amiga_date():
    t = time.time()
    lt = time.localtime(t)
    import datetime
    d = datetime.date(lt.tm_year, lt.tm_mon, lt.tm_mday)
    days = (d - datetime.date(1978, 1, 1)).days
    mins = lt.tm_hour * 60 + lt.tm_min
    ticks = int((lt.tm_sec + (t % 1)) * 50)
    return days, mins, ticks


def set_name(b, name):
    nb = name.encode("latin-1")
    if not 1 <= len(nb) <= 30:
        raise ValueError(f"bad name length: {name!r}")
    b[432] = len(nb)
    b[433:433 + len(nb)] = nb


class Image:
    def __init__(self, label):
        self.blocks = {}          # blocknum -> bytearray
        self.next_free = 882
        self.date = amiga_date()
        self.label = label
        self.blocks[ROOT] = bytearray(BS)
        self.dirs = {(): ROOT}    # path tuple -> header block

    def alloc(self):
        if self.next_free >= NBLOCKS:
            raise SystemExit("error: disk full")
        n = self.next_free
        self.next_free += 1
        self.blocks[n] = bytearray(BS)
        return n

    def link(self, parent_blk, name, blk):
        """Insert header blk into parent's hash table, chained at the end."""
        pb = self.blocks[parent_blk]
        slot = 24 + name_hash(name) * 4
        cur = get(pb, slot)
        if cur == 0:
            put(pb, slot, blk)
            return
        while True:
            nxt = get(self.blocks[cur], 496)
            if nxt == 0:
                put(self.blocks[cur], 496, blk)
                return
            cur = nxt

    def check_dup(self, parent_blk, name):
        cur = get(self.blocks[parent_blk], 24 + name_hash(name) * 4)
        while cur:
            b = self.blocks[cur]
            if bytes(b[433:433 + b[432]]).upper() == name.encode("latin-1").upper():
                raise SystemExit(f"error: duplicate entry {name!r}")
            cur = get(b, 496)

    def header_common(self, b, blk, name, parent, sec_type):
        put(b, 0, 2)
        put(b, 4, blk)
        d, m, t = self.date
        put(b, 420, d); put(b, 424, m); put(b, 428, t)
        set_name(b, name)
        put(b, 500, parent)
        put(b, 508, sec_type)

    def mkdir(self, path):
        path = tuple(path)
        if path in self.dirs:
            return self.dirs[path]
        parent = self.mkdir(path[:-1])
        name = path[-1]
        self.check_dup(parent, name)
        blk = self.alloc()
        self.header_common(self.blocks[blk], blk, name, parent, 2)
        self.link(parent, name, blk)
        self.dirs[path] = blk
        return blk

    def add_file(self, amipath, data):
        parts = [p for p in amipath.split("/") if p]
        if not parts:
            raise SystemExit(f"error: bad Amiga path {amipath!r}")
        parent = self.mkdir(parts[:-1])
        name = parts[-1]
        self.check_dup(parent, name)
        nblk = (len(data) + DATA_PER_BLOCK - 1) // DATA_PER_BLOCK
        hdr = self.alloc()
        h = self.blocks[hdr]
        self.header_common(h, hdr, name, parent, 0xFFFFFFFD)
        # allocate in reading order: header, 72 data, extension, 72 data, ...
        dblks = []
        tables = [(hdr, [])]          # (block holding the table, its pointers)
        for i in range(nblk):
            if i and i % MAX_DATA == 0:
                ext = self.alloc()
                tables.append((ext, []))
            dblks.append(self.alloc())
            tables[-1][1].append(dblks[-1])
        put(h, 16, dblks[0] if dblks else 0)
        put(h, 320, 0)
        put(h, 324, len(data))
        for t, (tb, ptrs) in enumerate(tables):
            b = self.blocks[tb]
            put(b, 8, len(ptrs))
            for i, d in enumerate(ptrs):
                put(b, 24 + (71 - i) * 4, d)
            nxt = tables[t + 1][0] if t + 1 < len(tables) else 0
            if t == 0:
                put(b, 504, nxt)
            else:
                put(b, 0, 16)
                put(b, 4, tb)
                put(b, 500, hdr)
                put(b, 504, nxt)
                put(b, 508, 0xFFFFFFFD)
        for i, d in enumerate(dblks):
            chunk = data[i * DATA_PER_BLOCK:(i + 1) * DATA_PER_BLOCK]
            b = self.blocks[d]
            put(b, 0, 8)
            put(b, 4, hdr)
            put(b, 8, i + 1)
            put(b, 12, len(chunk))
            put(b, 16, dblks[i + 1] if i + 1 < nblk else 0)
            b[24:24 + len(chunk)] = chunk
        self.link(parent, name, hdr)

    def finish(self):
        r = self.blocks[ROOT]
        d, m, t = self.date
        put(r, 0, 2)
        put(r, 12, HT_SIZE)
        put(r, 312, 0xFFFFFFFF)
        put(r, 316, BITMAP)
        for off in (420, 472, 484):
            put(r, off, d); put(r, off + 4, m); put(r, off + 8, t)
        set_name(r, self.label)
        put(r, 508, 1)

        bm = bytearray(BS)
        used = set(self.blocks) | {ROOT, BITMAP}
        for blk in range(2, NBLOCKS):
            if blk not in used:
                i, j = divmod(blk - 2, 32)
                off = 4 + i * 4
                put(bm, off, get(bm, off) | (1 << j))
        put(bm, 0, -(sum(struct.unpack(">127I", bytes(bm[4:]))) & 0xFFFFFFFF))
        self.blocks[BITMAP] = bm

        for n, b in self.blocks.items():
            if n != BITMAP:
                fix_checksum(b)

        img = bytearray(SIZE)
        boot = bytearray(1024)
        boot[0:4] = b"DOS\0"
        put(boot, 8, ROOT)
        boot[12:12 + len(BOOT_CODE)] = BOOT_CODE
        put(boot, 4, boot_checksum(boot))
        img[0:1024] = boot
        for n, b in self.blocks.items():
            img[n * BS:(n + 1) * BS] = b
        return bytes(img)


def build(args):
    img = Image(args.label)
    for spec in args.files:
        host, sep, ami = spec.partition(":")
        if not sep or not host or not ami:
            raise SystemExit(f"error: expected HOSTFILE:AMIGAPATH, got {spec!r}")
        with open(host, "rb") as f:
            img.add_file(ami, f.read())
    data = img.finish()
    assert len(data) == SIZE
    with open(args.out, "wb") as f:
        f.write(data)
    print(f"wrote {args.out} ({len(data)} bytes, {img.next_free - 882} blocks allocated)")


def check(path, extract):
    data = open(path, "rb").read()
    errors = []

    def err(msg):
        errors.append(msg)
        print("ERROR:", msg)

    if len(data) != SIZE:
        err(f"size {len(data)} != {SIZE}")
        if len(data) < SIZE:
            raise SystemExit(1)

    def blk(n):
        return data[n * BS:(n + 1) * BS]

    boot = data[:1024]
    if boot[:4] != b"DOS\0":
        err("bad boot magic")
    if get(boot, 4) != boot_checksum(boot):
        err("bootblock checksum mismatch")
    if get(boot, 8) != ROOT:
        err(f"bootblock rootblock {get(boot, 8)} != {ROOT}")

    def norm_ok(n, what):
        b = blk(n)
        if block_sum(b) != 0:
            err(f"{what} block {n}: checksum mismatch")
            return False
        return True

    r = blk(ROOT)
    norm_ok(ROOT, "root")
    if get(r, 0) != 2 or get(r, 508) != 1:
        err("root type/sec_type wrong")
    bmp = get(r, 316)
    if bmp != BITMAP:
        err(f"bm_pages[0]={bmp}")
    bb = blk(bmp)
    if (get(bb, 0) + sum(struct.unpack(">127I", bb[4:]))) & 0xFFFFFFFF:
        err("bitmap checksum mismatch")
    print(f"volume: {r[433:433 + r[432]].decode('latin-1')}")

    seen = {ROOT, BITMAP}
    files = []

    def walk(dblk, prefix):
        d = blk(dblk)
        for s in range(HT_SIZE):
            cur = get(d, 24 + s * 4)
            while cur:
                if cur in seen or not 2 <= cur < NBLOCKS:
                    err(f"bad/duplicate block {cur} in {prefix or '/'}")
                    break
                seen.add(cur)
                b = blk(cur)
                norm_ok(cur, "header")
                name = b[433:433 + b[432]].decode("latin-1")
                p = prefix + name
                if name_hash(name) != s:
                    err(f"{p}: wrong hash slot")
                if get(b, 4) != cur:
                    err(f"{p}: header_key mismatch")
                if get(b, 500) != dblk:
                    err(f"{p}: parent mismatch")
                st = get(b, 508)
                if st == 2:
                    print(f"{p}/  <dir>")
                    walk(cur, p + "/")
                elif st == 0xFFFFFFFD:
                    size = get(b, 324)
                    out = bytearray()
                    n = get(b, 8)
                    ptrs = [get(b, 24 + (71 - i) * 4) for i in range(min(n, MAX_DATA))]
                    if n > MAX_DATA:
                        err(f"{p}: header holds {n} pointers (max {MAX_DATA})")
                    ext = get(b, 504)
                    while ext:
                        if ext in seen or not 2 <= ext < NBLOCKS:
                            err(f"{p}: bad/duplicate extension block {ext}")
                            break
                        seen.add(ext)
                        e = blk(ext)
                        norm_ok(ext, "extension")
                        if get(e, 0) != 16 or get(e, 4) != ext:
                            err(f"{p}: extension block {ext} type/key wrong")
                        if get(e, 500) != cur:
                            err(f"{p}: extension block {ext} parent mismatch")
                        if get(e, 508) != 0xFFFFFFFD:
                            err(f"{p}: extension block {ext} sec_type wrong")
                        en = get(e, 8)
                        if en > MAX_DATA:
                            err(f"{p}: extension block {ext} holds {en} pointers")
                            en = MAX_DATA
                        if len(ptrs) % MAX_DATA:
                            err(f"{p}: non-full block before extension {ext}")
                        ptrs += [get(e, 24 + (71 - i) * 4) for i in range(en)]
                        ext = get(e, 504)
                    n = len(ptrs)
                    if n and get(b, 16) != ptrs[0]:
                        err(f"{p}: first_data mismatch")
                    for i, db in enumerate(ptrs):
                        if db in seen or not 2 <= db < NBLOCKS:
                            err(f"{p}: bad data block {db}")
                            break
                        seen.add(db)
                        x = blk(db)
                        norm_ok(db, "data")
                        if get(x, 0) != 8 or get(x, 4) != cur or get(x, 8) != i + 1:
                            err(f"{p}: data block {db} header wrong")
                        nxt = ptrs[i + 1] if i + 1 < n else 0
                        if get(x, 16) != nxt:
                            err(f"{p}: data block {db} next wrong")
                        out += x[24:24 + get(x, 12)]
                    if len(out) != size:
                        err(f"{p}: size {size} but data {len(out)}")
                    print(f"{p}  {size} bytes")
                    files.append((p, bytes(out)))
                else:
                    err(f"{p}: unknown sec_type {st:#x}")
                cur = get(b, 496)

    walk(ROOT, "")

    # bitmap consistency
    for n in range(2, NBLOCKS):
        i, j = divmod(n - 2, 32)
        free = (get(bb, 4 + i * 4) >> j) & 1
        if free and n in seen:
            err(f"block {n} used but marked free")
        if not free and n not in seen:
            err(f"block {n} marked used but unreachable")
    for n in range(1760 - 2, 32 * 55):
        pass  # bits past end checked below
    tail = get(bb, 4 + 54 * 4) >> ((NBLOCKS - 2) - 54 * 32)
    if tail:
        err("bitmap bits set beyond last block")

    if extract:
        for p, content in files:
            dest = os.path.join(extract, *p.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(content)
        print(f"extracted {len(files)} file(s) to {extract}")

    print("OK" if not errors else f"{len(errors)} error(s)")
    return 0 if not errors else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", help="output .adf (build mode)")
    ap.add_argument("files", nargs="*", help="HOSTFILE:AMIGAPATH")
    ap.add_argument("--label", default="EMPTY")
    ap.add_argument("--check", metavar="ADF")
    ap.add_argument("--extract", metavar="DIR")
    args = ap.parse_intermixed_args()
    if args.check:
        sys.exit(check(args.check, args.extract))
    if not args.out:
        ap.error("output file required")
    build(args)


if __name__ == "__main__":
    main()
