"""Headless CPU-level test harness for ko2training.s (machine68k, no window).

API:
  h = Harness(source_path, seed=0, page=0)  # assembles, loads, runs startup to mainloop, goes to
                                            # that page with HELP (0 training, 1 scoreboard, 2 help)
  h.frame(a=8, b=8, fire_a=False, fire_b=False, key=None, keyup=None)  # one VBL
  h.player('A'|'B') -> dict of pl_ fields ; h.poke(team, field, value)
  h.screen(cop=None) -> 256 rows x 320 (or 640, when a line is hires) of 12-bit
                        colours (0xRGB), of the copper list shown (the one
                        COP1LC held when the frame began) or of the one at `cop`
  h.save_png(path) ; h.word(symbol) -> signed word at a label
  h.max_cycles -> the longest frame so far (cycles)
  h.sym[name] -> absolute address ; h.fields -> {name: (offset, kind)}
Helpers: quant(r,g,b), read_png12(path), write_png(path, rows12)
"""
import os
import re
import struct
import subprocess
import sys
import zlib
import hashlib

import machine68k
from machine68k import Machine, CPUType, Register

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
VASM = os.path.expanduser("~/bin/vasmm68k_mot")

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(REPO, "tools"))
import png2planes  # noqa: E402

LOAD_BASE = 0x20000
RAM_KIB = 1024
SSP = 0xFFFF0
EXECBASE = 0x2000
GFXBASE = 0x4000
ENDTRAP = 0x500
FRAME_CYCLE_BUDGET = 3_000_000


class HarnessError(Exception):
    pass


# ---------------------------------------------------------------- helpers
def quant(r, g, b):
    return (((r + 8) // 17) << 8) | (((g + 8) // 17) << 4) | ((b + 8) // 17)


def read_png12(path):
    w, h, rows = png2planes.read_png(path)
    return [[quant(*px[:3]) for px in row] for row in rows]


def write_png(path, rows12):
    h = len(rows12)
    w = len(rows12[0])
    raw = bytearray()
    for row in rows12:
        raw.append(0)
        for v in row:
            raw += bytes((((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17))

    def chunk(t, body):
        c = struct.pack(">I", len(body)) + t + body
        return c + struct.pack(">I", zlib.crc32(t + body) & 0xFFFFFFFF)

    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(data)


def hex12(v):
    return "#%03X" % v


# ---------------------------------------------------------------- build
_BUILD_CACHE = {}


def build(source, workdir=None, gfx=None):
    """Assemble `source` (read only use). Returns (exe_path, workdir). Cached per content."""
    source = os.path.abspath(source)
    key = (source, hashlib.md5(open(source, "rb").read()).hexdigest(), workdir, gfx)
    if key not in _BUILD_CACHE:
        _BUILD_CACHE[key] = _build(source, workdir, gfx)
    return _BUILD_CACHE[key]


def _build(source, workdir=None, gfx=None):
    if workdir is None:
        tag = hashlib.md5(open(source, "rb").read()).hexdigest()[:8]
        workdir = os.path.join(REPO, "build", "harness", os.path.basename(source) + "-" + tag)
    os.makedirs(workdir, exist_ok=True)
    inc = os.path.join(workdir, "inc")
    os.makedirs(inc, exist_ok=True)
    gfx = gfx or os.path.join(REPO, "gfx", "background.png")
    subprocess.run([sys.executable, "-B", os.path.join(REPO, "tools", "png2planes.py"), gfx, inc],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "-B", os.path.join(REPO, "tools", "png2planes.py"), "--page",
                    os.path.join(REPO, "gfx", "scoreboard.png"), os.path.join(inc, "scoreboard.raw")],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "-B", os.path.join(REPO, "tools", "help2planes.py"),
                    os.path.join(REPO, "src", "help.txt"), os.path.join(REPO, "gfx", "font8x8_basic.h"),
                    gfx, os.path.join(inc, "help.raw"),
                    os.path.join(workdir, "KO2_help.png"), os.path.join(workdir, "KO2_help_x2.png")],
                   check=True, stdout=subprocess.DEVNULL)
    snd = os.path.join(REPO, "tools", "sounds2raw.py")
    if os.path.exists(snd):
        subprocess.run([sys.executable, "-B", snd, os.path.join(REPO, "sfx", "sounds"), inc],
                       check=True, stdout=subprocess.DEVNULL)
    exe = os.path.join(workdir, "ko2.exe")
    r = subprocess.run([VASM, "-Fhunkexe", "-kick1hunks", "-m68000", "-I" + inc,
                        "-I" + os.path.dirname(source), "-quiet", "-o", exe, source],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise HarnessError("vasm failed:\n" + r.stdout + r.stderr)
    return exe, workdir


def load_hunks(path):
    """-> (list of (base, bytearray, relocs), symbols{name: (hunk, off)}) hand parsed."""
    d = open(path, "rb").read()
    pos = 0

    def l():
        nonlocal pos
        v = struct.unpack(">I", d[pos:pos + 4])[0]
        pos += 4
        return v

    if l() != 0x3F3:
        raise HarnessError("not a hunk exe")
    while True:
        n = l()
        if n == 0:
            break
        pos += 4 * n
    l()
    first = l()
    last = l()
    nh = last - first + 1
    sizes = [(l() & 0x3FFFFFFF) * 4 for _ in range(nh)]
    hunks = []
    syms = {}
    for hi in range(nh):
        data = bytearray(sizes[hi])
        relocs = []
        while True:
            t = l() & 0x3FFFFFFF
            if t in (0x3E9, 0x3EA):
                n = l() * 4
                data[:n] = d[pos:pos + n]
                pos += n
            elif t == 0x3EB:
                l()
            elif t == 0x3EC:
                while True:
                    n = l()
                    if n == 0:
                        break
                    tgt = l()
                    for _ in range(n):
                        relocs.append((l(), tgt))
            elif t == 0x3F0:
                while True:
                    n = l() & 0xFFFFFF
                    if n == 0:
                        break
                    name = d[pos:pos + n * 4].rstrip(b"\0").decode()
                    pos += n * 4
                    syms[name] = (hi, l())
            elif t == 0x3F1:
                pos += l() * 4
            elif t == 0x3F2:
                break
            else:
                raise HarnessError("unknown hunk type %x" % t)
        hunks.append([0, data, relocs])
    return hunks, syms


# ---------------------------------------------------------------- hardware
class Hw:
    def __init__(self, seed):
        self.line = seed % 312
        self.hpos = (seed * 37 + 11) & 0xFF
        self.joy = {0x0A: 0, 0x0C: 0}
        self.intreq = 0
        self.pra = 0xFF
        self.cia = {}
        self.cop1lc = 0
        self.shown = 0              # COP1LC as it was when the frame began
        self.key_pending = False
        self.sdr = 0
        self.accesses = 0
        self.frame_no = -1          # -1 = startup
        self.audlog = []            # (frame, reg offset, value) of DMACON and audio writes

    def step(self):
        self.line = (self.line + 1) % 312
        self.hpos = (self.hpos + 7) & 0xFF

    def vhpos(self):
        return ((self.line & 0xFF) << 8) | self.hpos

    def vpos(self):
        return (self.line >> 8) & 1

    # custom
    def cr16(self, a):
        o = a & 0x1FE
        if o == 0x04:
            return self.vpos()
        if o == 0x06:
            self.step()
            return self.vhpos()
        if o in (0x0A, 0x0C):
            return self.joy[o]
        if o == 0x16:
            return 0xFFFF
        if o == 0x1E:
            return self.intreq
        return 0

    def cr8(self, a):
        w = self.cr16(a & ~1)
        return (w >> (0 if a & 1 else 8)) & 0xFF

    def cr32(self, a):
        o = a & 0x1FE
        if o == 0x04:
            self.step()
            return (self.vpos() << 16) | self.vhpos()
        return (self.cr16(a) << 16) | self.cr16(a + 2)

    def cw16(self, a, v):
        o = a & 0x1FE
        if o == 0x96 or 0xA0 <= o <= 0xDF:
            self.audlog.append((self.frame_no, o, v & 0xFFFF))
        if o == 0x9C:
            if v & 0x8000:
                self.intreq |= v & 0x7FFF
            else:
                self.intreq &= ~v & 0xFFFF
        elif o == 0x80:
            self.cop1lc = (self.cop1lc & 0xFFFF) | (v << 16)
        elif o == 0x82:
            self.cop1lc = (self.cop1lc & 0xFFFF0000) | v

    def cw8(self, a, v):
        pass

    def cw32(self, a, v):
        o = a & 0x1FE
        if o == 0x80:
            self.cop1lc = v
        elif 0xA0 <= o <= 0xDF and (o & 0xF) == 0:
            self.audlog.append((self.frame_no, o, v & 0xFFFFFFFF))   # AUDxLC as one long
        else:
            self.cw16(a, v >> 16)
            self.cw16(a + 2, v & 0xFFFF)

    # cia
    def ar8(self, a):
        a &= 0xFFFF
        if a == 0xE001:
            return self.pra
        if a == 0xED01:
            v = 0x08 if self.key_pending else 0
            self.key_pending = False
            return v
        if a == 0xEC01:
            return self.sdr
        return self.cia.get(a, 0)

    def aw8(self, a, v):
        self.cia[a & 0xFFFF] = v & 0xFF

    def ar16(self, a):
        return (self.ar8(a) << 8) | self.ar8(a + 1)

    def ar32(self, a):
        return (self.ar16(a) << 16) | self.ar16(a + 2)

    def aw16(self, a, v):
        self.aw8(a, v >> 8)
        self.aw8(a + 1, v)

    def aw32(self, a, v):
        self.aw16(a, v >> 16)
        self.aw16(a + 2, v)


def joydat(d):
    """Direction 0-8 -> JOYxDAT word."""
    up = d in (0, 1, 7)
    down = d in (3, 4, 5)
    right = d in (1, 2, 3)
    left = d in (5, 6, 7)
    w = 0
    if right:
        w |= 2
    if left:
        w |= 0x200
    if right ^ down:
        w |= 1
    if left ^ up:
        w |= 0x100
    return w


# ---------------------------------------------------------------- harness
class Harness:
    def __init__(self, source, seed=0, workdir=None, gfx=None, page=0):
        self.source = os.path.abspath(source)
        self.exe, self.workdir = build(self.source, workdir, gfx)
        self.seed = seed
        self.frames = 0
        self.max_cycles = 0
        self._parse_fields()
        self.m = Machine(CPUType.M68000, RAM_KIB)
        self.cpu, self.mem, self.traps = self.m.cpu, self.m.mem, self.m.traps
        self.hw = Hw(seed)
        self._install_hw()
        self._load()
        self._fake_os()
        self._startup()
        # the program starts on the help page (2): go to the one wanted with the HELP key
        if page is not None and "page" in self.sym:
            while self.word("page") != page:
                self.frame(key=0x5F)
            self.hw.shown = self.hw.cop1lc
            self.hw.audlog = [(-1, o, v) for _, o, v in self.hw.audlog]
            self.frames = 0

    # -- fields
    def _parse_fields(self):
        self.fields = {}
        rx = re.compile(r"^(pl_\w+)\s+equ\s+(\d+)\s*(?:;(.*))?$")
        for line in open(self.source, encoding="utf-8", errors="replace"):
            mo = rx.match(line.strip())
            if not mo or mo.group(1) == "pl_SIZE":
                continue
            c = mo.group(3) or ""
            if re.search(r"9\s*x\s*\.b", c):
                kind = "bytes9"
            elif re.match(r"\s*\.l\b", c):
                kind = "long"
            else:
                kind = "word"
            self.fields[mo.group(1)] = (int(mo.group(2)), kind)

    # -- setup
    def _install_hw(self):
        hw = self.hw
        self.mem.set_special_range_read_funcs(0xDF0000, 1, hw.cr8, hw.cr16, hw.cr32)
        self.mem.set_special_range_write_funcs(0xDF0000, 1, hw.cw8, hw.cw16, hw.cw32)
        self.mem.set_special_range_read_funcs(0xBF0000, 1, hw.ar8, hw.ar16, hw.ar32)
        self.mem.set_special_range_write_funcs(0xBF0000, 1, hw.aw8, hw.aw16, hw.aw32)

    def _load(self):
        hunks, syms = load_hunks(self.exe)
        cur = LOAD_BASE
        for h in hunks:
            h[0] = cur
            cur = (cur + len(h[1]) + 3) & ~3
        if cur >= RAM_KIB * 1024 - 0x10000:
            raise HarnessError("program too large")
        for base, data, relocs in hunks:
            for off, tgt in relocs:
                v = struct.unpack(">I", data[off:off + 4])[0] + hunks[tgt][0]
                data[off:off + 4] = struct.pack(">I", v)
            self.mem.w_block(base, bytes(data))
        self.sym = {n: hunks[hi][0] + off for n, (hi, off) in syms.items()}
        for need in ("start", "mainloop", "exit", "vblirq", "copper", "playerA", "playerB"):
            if need not in self.sym:
                raise HarnessError("symbol %s missing (assembled with -nosym?)" % need)

    def _fake_os(self):
        m, mem = self.m, self.mem
        self.end_obj = m.create_execute_end("frame end")
        self.end_tid = self.traps.alloc(lambda op, pc: self.end_obj)
        mem.w16(ENDTRAP, 0xA000 | self.end_tid)
        self.oplog = []

        def mk(base, lvo, func):
            tid = self.traps.alloc(func)
            a = base + lvo
            mem.w16(a, 0xA000 | tid)
            mem.w16(a + 2, 0x4E75)

        def noop(op, pc):
            return None

        def openlib(op, pc):
            self.cpu.w_reg(Register.D0, GFXBASE)
            return None

        for a in range(EXECBASE - 700, EXECBASE):
            mem.w8(a, 0)
        mk(EXECBASE, -552, openlib)
        for lvo in (-414, -132, -138, -30):
            mk(EXECBASE, lvo, noop)
        for lvo in (-222, -228, -270, -456, -462):
            mk(GFXBASE, lvo, noop)
        mem.w16(EXECBASE + 296, 0)          # AttnFlags: 68000
        mem.w32(GFXBASE + 34, 0x6000)       # gb_ActiView
        mem.w32(GFXBASE + 38, 0x6100)       # gb_copinit
        mem.w32(4, EXECBASE)

    def _startup(self):
        cpu = self.cpu
        cpu.w_sr(0x2700)
        cpu.w_sp(SSP)
        cpu.w_pc(self.sym["start"])
        lo, hi = self.sym["mainloop"], self.sym["exit"]
        for _ in range(20000):
            r = self.m.execute(2000)
            if r.result is not None:
                raise HarnessError("unexpected execution end during startup")
            if lo <= cpu.r_pc() < hi:
                break
        else:
            raise HarnessError("startup did not reach mainloop (pc=%06x)" % cpu.r_pc())
        self.startup_sp = cpu.r_sp()
        self.startup_sr = cpu.r_sr()
        self.hw.shown = self.hw.cop1lc

    # -- running
    def frame(self, a=8, b=8, fire_a=False, fire_b=False, key=None, keyup=None):
        hw, cpu, mem = self.hw, self.cpu, self.mem
        hw.frame_no = self.frames
        hw.shown = hw.cop1lc
        hw.joy[0x0C] = joydat(a)    # Team A = JOY1DAT
        hw.joy[0x0A] = joydat(b)    # Team B = JOY0DAT
        pra = 0xFF
        if fire_a:
            pra &= ~0x80
        if fire_b:
            pra &= ~0x40
        hw.pra = pra
        raw = None
        if key is not None:
            raw = key & 0x7F
        elif keyup is not None:
            raw = (keyup & 0x7F) | 0x80
        if raw is not None:
            hw.sdr = (~(((raw << 1) | (raw >> 7)) & 0xFF)) & 0xFF
            hw.key_pending = True
        else:
            hw.key_pending = False
        hw.intreq |= 0x20
        sp, sr, pc = cpu.r_sp(), cpu.r_sr(), cpu.r_pc()
        nsp = sp - 6
        mem.w16(nsp, sr)
        mem.w32(nsp + 2, ENDTRAP)
        cpu.w_sp(nsp)
        cpu.w_sr(0x2300)
        cpu.w_pc(mem.r32(0x6C))
        r = self.m.execute(FRAME_CYCLE_BUDGET)
        if r.result is not self.end_obj:
            raise HarnessError("VBL handler did not finish in %d cycles (pc=%06x)"
                               % (FRAME_CYCLE_BUDGET, cpu.r_pc()))
        self.last_cycles = r.cycles
        self.max_cycles = max(self.max_cycles, r.cycles)
        if cpu.r_sp() != sp:
            raise HarnessError("stack imbalance after handler: %x vs %x" % (cpu.r_sp(), sp))
        cpu.w_sp(sp)
        cpu.w_sr(sr)
        cpu.w_pc(pc)
        self.frames += 1

    # -- state
    def _base(self, team):
        return self.sym["player" + team.upper()]

    def player(self, team):
        base = self._base(team)
        out = {}
        for n, (off, kind) in self.fields.items():
            if kind == "word":
                out[n] = self.mem.r16s(base + off)
            elif kind == "long":
                out[n] = self.mem.r32(base + off)
            else:
                out[n] = [self.mem.r8(base + off + i) for i in range(9)]
        return out

    def word(self, symbol):
        """Signed word at a label"""
        return self.mem.r16s(self.sym[symbol])

    def poke(self, team, field, value):
        off, kind = self.fields[field]
        base = self._base(team)
        if kind == "word":
            self.mem.w16(base + off, value & 0xFFFF)
        elif kind == "long":
            self.mem.w32(base + off, value)
        else:
            for i, v in enumerate(value):
                self.mem.w8(base + off + i, v)

    def poke_many(self, team, **kw):
        for k, v in kw.items():
            self.poke(team, k, v)

    # -- screen
    def screen(self, cop=None):
        """The picture of a copper list: the one shown (COP1LC when the frame
        began), or the one at address `cop`. 256 rows of 320 colours, or of 640
        when any line is hires (the lowres ones are doubled)."""
        mem = self.mem
        a = cop or self.hw.shown or self.sym["copper"]
        events = {}         # screen line -> [(register, value)] in list order
        line = 0
        for _ in range(4096):
            w1, w2 = mem.r16(a), mem.r16(a + 2)
            a += 4
            if w1 & 1:
                if w1 == 0xFFFF and w2 == 0xFFFE:
                    break
                line = max(0, (w1 >> 8) - 0x2C)
            else:
                events.setdefault(line, []).append((w1 & 0x1FE, w2))
        else:
            raise HarnessError("copper list without an end")
        regs = {0x100: 0, 0x92: 0x38, 0x94: 0xD0, 0x108: 0, 0x10A: 0}
        ptr = [0] * 6
        pal = [0] * 32
        lines = []          # (hires, [12-bit colours]) per screen line
        for y in range(256):
            for reg, val in events.get(y, []):
                if 0xE0 <= reg <= 0xFA:
                    i = (reg - 0xE0) // 4
                    if reg & 2:
                        ptr[i] = (ptr[i] & 0xFFFF0000) | val
                    else:
                        ptr[i] = (ptr[i] & 0xFFFF) | (val << 16)
                elif 0x180 <= reg <= 0x19E:
                    pal[(reg - 0x180) // 2] = val & 0xFFF
                else:
                    regs[reg] = val
            bplcon0 = regs[0x100]
            hires = bool(bplcon0 & 0x8000)
            npl = (bplcon0 >> 12) & 7
            if hires:
                words = ((regs[0x94] - regs[0x92]) >> 2) + 2
            else:
                words = ((regs[0x94] - regs[0x92]) >> 3) + 1
            nbytes = 2 * words
            data = []
            for i in range(npl):
                data.append(mem.r_block(ptr[i], nbytes))
                mod = regs[0x10A] if i & 1 else regs[0x108]
                ptr[i] += nbytes + (mod - 0x10000 if mod & 0x8000 else mod)
                ptr[i] &= 0xFFFFFFFF
            row = []
            for xb in range(nbytes):
                for bit in range(7, -1, -1):
                    ci = 0
                    for i in range(npl):
                        ci |= ((data[i][xb] >> bit) & 1) << i
                    row.append(pal[ci])
            lines.append((hires, row))
        wide = any(h for h, _ in lines)
        out = []
        for hires, row in lines:
            if wide and not hires:
                row = [c for c in row for _ in (0, 1)]
            out.append(row)
        return out

    def save_png(self, path, rows=None):
        write_png(path, rows or self.screen())


def diff(rows, ref, skip=lambda x, y: False, limit=20):
    """List of (x, y, got, expected) of differing pixels (12-bit)."""
    out = []
    n = 0
    for y in range(min(len(rows), len(ref))):
        for x in range(min(len(rows[y]), len(ref[y]))):
            if rows[y][x] != ref[y][x] and not skip(x, y):
                n += 1
                if len(out) < limit:
                    out.append((x, y, hex12(rows[y][x]), hex12(ref[y][x])))
    return n, out
