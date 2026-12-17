#!/usr/bin/env python
"""Sound tests for ko2training.s: runs the program headless and feeds its DMACON / AUDx writes
to a small Paula model (writes take effect at the start of their frame, in order; a channel
reloads LC/LEN at the end of every pass; DMA off stops it, DMA on loads LC/LEN and starts).

Usage: ~/.venvs/amitools/bin/python sndtests.py SOURCE.s
"""
import os
import re
import sys
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ko2harness import Harness  # noqa: E402

FRAME = 313 * 227          # colour clocks per PAL frame
KEY_F1, KEY_F6, KEY_F10, KEY_ESC = 0x50, 0x55, 0x59, 0x45
LEFT, RIGHT = (0, 3), (1, 2)


class TestFail(Exception):
    pass


def sounds_i(h):
    inc = os.path.join(h.workdir, "inc", "sounds.i")
    eq = {}
    for line in open(inc):
        m = re.match(r"\s*(SND_\w+)\s+equ\s+(\d+)", line)
        if m:
            eq[m.group(1)] = int(m.group(2))
    return eq


def names(h):
    eq = sounds_i(h)
    base = h.sym["samples"]
    out = {h.sym["silence"]: "silence"}
    for n in ("KO", "OK", "KICK", "WHISTLE", "RISE", "FADE"):
        out[base + eq["SND_%s_OFF" % n]] = n
    return out, eq


class Paula:
    def __init__(self):
        self.lc = [0] * 4
        self.len = [0] * 4
        self.per = [0] * 4
        self.vol = [0] * 4
        self.dmacon = 0
        self.cur = [None] * 4        # (lc, len, per, start, end)
        self.log = []                # (ch, lc, len, vol, start, end, how_it_ended)

    def on(self, ch):
        return (self.dmacon & 0x200) and (self.dmacon >> ch) & 1

    def _start(self, ch, t):
        per = max(self.per[ch], 124)
        n = self.len[ch] or 0x10000
        self.cur[ch] = [self.lc[ch], n, per, t, t + n * 2 * per]

    def _close(self, ch, t, how):
        c = self.cur[ch]
        if c is not None:
            self.log.append((ch, c[0], c[1], self.vol[ch], c[3], min(t, c[4]), how))
        self.cur[ch] = None

    def advance(self, t):
        """Run every channel up to time t."""
        for ch in range(4):
            while self.cur[ch] is not None and self.cur[ch][4] <= t:
                end = self.cur[ch][4]
                self._close(ch, end, "end")
                self._start(ch, end)       # reload from the registers

    def write(self, t, reg, v):
        self.advance(t)
        if reg == 0x96:
            before = [self.on(c) for c in range(4)]
            if v & 0x8000:
                self.dmacon |= v & 0x7FFF
            else:
                self.dmacon &= ~v & 0x7FFF
            for c in range(4):
                now = self.on(c)
                if before[c] and not now:
                    self._close(c, t, "cut")
                elif now and not before[c]:
                    self._start(c, t)
            return
        ch = (reg - 0xA0) >> 4
        r = reg & 0xF
        if r == 0 and v > 0xFFFF:
            self.lc[ch] = v
        elif r == 0:
            self.lc[ch] = (self.lc[ch] & 0xFFFF) | (v << 16)
        elif r == 2:
            self.lc[ch] = (self.lc[ch] & 0xFFFF0000) | v
        elif r == 4:
            self.len[ch] = v
        elif r == 6:
            self.per[ch] = v
        elif r == 8:
            self.vol[ch] = v


def play_log(h, until_frame):
    """-> list of (ch, name, start_frame, end_frame, how, vol) of non-silent plays."""
    nm, _ = names(h)
    p = Paula()
    k = 0
    for f, reg, v in h.hw.audlog:
        k += 1
        p.write(f * FRAME + k, reg, v)        # startup = frame -1
    p.advance(until_frame * FRAME)
    for ch in range(4):
        p._close(ch, until_frame * FRAME, "running")
    out = []
    for ch, lc, n, vol, s, e, how in sorted(p.log, key=lambda x: x[4]):
        name = nm.get(lc, "?%06x" % lc)
        if name == "silence":
            continue
        out.append((ch, name, round(s / FRAME, 2), round(e / FRAME, 2), how, vol))
    return out


def run(h, n, **kw):
    for _ in range(n):
        h.frame(**kw)


def fmt(plays):
    return "\n    ".join(str(p) for p in plays)


def expect(plays, want, label):
    got = [(ch, name, how) for ch, name, s, e, how, vol in plays]
    if got != want:
        raise TestFail("%s:\n  want %s\n  got\n    %s" % (label, want, fmt(plays)))


def start_move(h, team, target, way):
    h.poke_many(team, pl_round=1, pl_state=1, pl_target=target, pl_timer=40, pl_clean=1,
                pl_way=way, pl_wrong=0)


# ------------------------------------------------------------------------------ tests
def t_startup(src):
    h = Harness(src)
    log = [x for x in h.hw.audlog if x[0] == -1]
    dma = [v for f, r, v in log if r == 0x96 and v & 0x8000]
    if not dma or not any(v & 0x20F == 0x20F for v in dma):
        raise TestFail("audio DMA not enabled at startup: %s" % [hex(v) for v in dma])
    run(h, 100)
    plays = play_log(h, 100)
    if plays:
        raise TestFail("sound with nothing happening:\n    " + fmt(plays))


def t_ko_and_ok(src):
    for team, ch in (("A", 0), ("B", 1)):
        h = Harness(src)
        run(h, 2)
        start_move(h, team, 2, 1 << 8)
        stick = {"a": 0} if team == "A" else {"b": 0}
        run(h, 2, **stick)                       # 2 frames on UP: KO
        if h.player(team)["pl_ko"] != 1:
            raise TestFail("no KO scored")
        run(h, 20)                               # back to the centre, no more scoring
        expect(play_log(h, h.frames), [(ch, "KO", "end")], "team %s KO" % team)
        # now an OK: reach the target cleanly
        h = Harness(src)
        run(h, 2)
        start_move(h, team, 2, 1 << 8)
        stick = {"a": 2} if team == "A" else {"b": 2}
        run(h, 10, **stick)
        if h.player(team)["pl_ok"] != 1:
            raise TestFail("no OK scored")
        expect(play_log(h, h.frames), [(ch, "OK", "end")], "team %s OK" % team)
        p = play_log(h, h.frames)[0]
        if p[5] != 40:
            raise TestFail("OK volume %d" % p[5])


def t_ko_cuts_ok(src):
    """An OK, then a KO 1 frame later on the same channel (let go at once): the OK is cut,
    the KO plays whole."""
    h = Harness(src)
    run(h, 2)
    start_move(h, "A", 2, 1 << 8)
    h.frame(a=2)                                 # OK
    h.frame(a=0)
    h.frame(a=0)                                 # let go 2 frames: KO
    run(h, 20)
    expect(play_log(h, h.frames), [(0, "OK", "cut"), (0, "KO", "end")], "OK cut by KO")


def t_start_whistle(src):
    for team, ch, fx, kw, key in (("A", 3, 0, {"fire_a": True}, KEY_F1),
                                  ("B", 2, 1, {"fire_b": True}, KEY_F6)):
        h = Harness(src)
        run(h, 2)
        run(h, 10, **kw)                          # held: one kick only
        run(h, 20)                                # (a too slow KO could come from frame 42)
        if h.player(team)["pl_round"] != 1:
            raise TestFail("fire did not start the round")
        expect(play_log(h, h.frames), [(fx, "KICK", "end")], "fire kick %s" % team)
        p = play_log(h, h.frames)[0]
        if p[5] != 64:
            raise TestFail("kick volume %d" % p[5])
        # fire when the round is over: a kick, and the round stays over
        h = Harness(src)
        run(h, 2)
        h.poke(team, "pl_round", 2)
        h.frame(**kw)
        run(h, 10)
        if h.player(team)["pl_round"] != 2:
            raise TestFail("fire restarted a round that is over")
        expect(play_log(h, h.frames), [(fx, "KICK", "end")], "fire kick, over %s" % team)
        h = Harness(src)
        run(h, 2)
        h.frame(key=key)
        h.frame(keyup=key)
        run(h, 3)
        h.frame(key=key)                          # stop it: no sound
        h.frame(keyup=key)
        run(h, 40)
        expect(play_log(h, h.frames), [(ch, "WHISTLE", "end")], "key whistle %s" % team)


def end_round(h, team, best, ok, ko):
    h.poke_many(team, pl_round=1, pl_state=2, pl_target=8, pl_timer=1, pl_moves=0,
                pl_ok=ok, pl_ko=ko, pl_best=best, pl_clean=0)
    h.frame()                                    # hold timer runs out: round over


def t_round_end(src):
    for team, ch in (("A", 3), ("B", 2)):
        for best, ok, ko, want in ((-32768, 100, 10, ["WHISTLE"] * 3),       # first HIGHEST
                                   (50, 100, 10, ["WHISTLE"] * 3 + ["RISE", "FADE"]),
                                   (90, 100, 10, ["WHISTLE"] * 3),          # equal: no
                                   (200, 100, 10, ["WHISTLE"] * 3)):
            h = Harness(src)
            run(h, 2)
            end_round(h, team, best, ok, ko)
            if h.player(team)["pl_round"] != 2:
                raise TestFail("round not over")
            run(h, 200)
            plays = play_log(h, h.frames)
            expect(plays, [(ch, n, "end") for n in want], "end %s best=%d" % (team, best))
            # back to back, no gap, no repeat
            for a, b in zip(plays, plays[1:]):
                if abs(a[3] - b[2]) > 0.01:
                    raise TestFail("gap between %s and %s:\n    %s" % (a, b, fmt(plays)))


def t_f10(src):
    h = Harness(src)
    run(h, 2)
    h.frame(key=KEY_F10)                          # off
    h.frame(keyup=KEY_F10)
    start_move(h, "A", 2, 1 << 8)
    run(h, 10, a=2)
    if h.player("A")["pl_ok"] != 1:
        raise TestFail("no OK")
    run(h, 10, a=2)
    expect(play_log(h, h.frames), [], "OK with sound off")
    h.frame(a=2, key=KEY_F10)                     # on again: a tick on both sides
    h.frame(a=2, keyup=KEY_F10)
    run(h, 10, a=2)
    plays = play_log(h, h.frames)
    if sorted((p[0], p[1]) for p in plays) != [(0, "OK"), (1, "OK")]:
        raise TestFail("F10 on:\n    " + fmt(plays))
    # KO still sounds when the OK sound is off
    h = Harness(src)
    run(h, 2)
    h.frame(key=KEY_F10)
    h.frame(keyup=KEY_F10)
    start_move(h, "A", 2, 1 << 8)
    run(h, 2, a=0)
    run(h, 20)
    expect(play_log(h, h.frames), [(0, "KO", "end")], "KO with OK sound off")


def t_both_teams(src):
    """Both sides at once: each side's sounds on its own channels."""
    h = Harness(src)
    run(h, 2)
    h.frame(fire_a=True, fire_b=True)
    run(h, 2)
    start_move(h, "A", 2, 1 << 8)
    start_move(h, "B", 6, 1 << 8)
    run(h, 2, a=0, b=6)                           # A: KO, B: OK
    h.poke("B", "pl_round", 2)                    # B stops there (letting go would be a KO)
    run(h, 40)
    plays = play_log(h, h.frames)
    got = sorted((p[0], p[1], p[4]) for p in plays)
    want = sorted([(0, "KICK", "end"), (1, "KICK", "end"), (0, "KO", "end"), (1, "OK", "end")])
    if got != want:
        raise TestFail("both teams:\n    " + fmt(plays))


def t_exit(src):
    h = Harness(src)
    run(h, 2)
    h.frame(fire_a=True)
    run(h, 3)
    n = len(h.hw.audlog)
    h.frame(key=KEY_ESC)
    # run the main loop into exit, until the volumes are written (or give up)
    for _ in range(400):
        try:
            h.m.execute(500)
        except Exception:
            break
        if len([1 for f, r, v in h.hw.audlog[n:] if r in (0xA8, 0xB8, 0xC8, 0xD8)]) >= 4:
            break
    vols = {r: v for f, r, v in h.hw.audlog[n:] if r in (0xA8, 0xB8, 0xC8, 0xD8)}
    if vols != {0xA8: 0, 0xB8: 0, 0xC8: 0, 0xD8: 0}:
        raise TestFail("volumes at exit: %s" % vols)


def t_long_play(src, seed=7):
    """A whole round of random play by both sides, every channel keeps the rules of the
    model: nothing but OK / KO on 0 and 1, nothing but whistles / crowd on 2 and 3; every KO
    scored is heard (whole or cut by a newer sound), and so is every OK."""
    import random
    rnd = random.Random(seed)
    h = Harness(src, seed=seed)
    run(h, 2)
    h.frame(fire_a=True, fire_b=True)
    for i in range(9000):
        kw = {}
        for t, k in (("A", "a"), ("B", "b")):
            p = h.player(t)
            if rnd.random() < 0.03:
                kw[k] = rnd.randrange(9)
            else:
                kw[k] = p["pl_target"]
        h.frame(**kw)
        if h.player("A")["pl_round"] == 2 and h.player("B")["pl_round"] == 2:
            break
    run(h, 300)
    plays = play_log(h, h.frames)
    for ch, kinds in ((0, {"OK", "KO", "KICK"}), (1, {"OK", "KO", "KICK"}), (2, {"WHISTLE", "RISE", "FADE"}),
                      (3, {"WHISTLE", "RISE", "FADE"})):
        bad = [p for p in plays if p[0] == ch and p[1] not in kinds]
        if bad:
            raise TestFail("wrong sound on channel %d: %s" % (ch, bad[:3]))
    for t, ch in (("A", 0), ("B", 1)):
        p = h.player(t)
        n_ok = sum(1 for x in plays if x[0] == ch and x[1] == "OK")
        n_ko = sum(1 for x in plays if x[0] == ch and x[1] == "KO")
        if (n_ok, n_ko) != (p["pl_ok"], p["pl_ko"]):
            raise TestFail("team %s: heard %d OK %d KO, scored %d / %d"
                           % (t, n_ok, n_ko, p["pl_ok"], p["pl_ko"]))
    ends = [p for p in plays if p[0] in (2, 3)]
    print("    long play: A %d OK %d KO, B %d OK %d KO, %d frames, ref channel plays %d"
          % (h.player("A")["pl_ok"], h.player("A")["pl_ko"], h.player("B")["pl_ok"],
             h.player("B")["pl_ko"], h.frames, len(ends)))
    if sum(1 for p in ends if p[1] == "WHISTLE") != 6:
        raise TestFail("whistles: %s" % ends)
    # no sample may play twice by accident: every play started by the program
    reps = [p for p in plays if p[4] == "end" and p[1] in ("OK", "KO")]
    starts = [(p[0], p[2]) for p in reps]
    if len(set(starts)) != len(starts):
        raise TestFail("same start twice")


TESTS = [t_startup, t_ko_and_ok, t_ko_cuts_ok, t_start_whistle, t_round_end, t_f10,
         t_both_teams, t_exit, t_long_play]


def main():
    src = sys.argv[1]
    only = sys.argv[2] if len(sys.argv) > 2 else None
    bad = 0
    for t in TESTS:
        if only and only not in t.__name__:
            continue
        try:
            t(src)
            print("PASS", t.__name__)
        except TestFail as e:
            bad += 1
            print("FAIL", t.__name__, e)
        except Exception:
            bad += 1
            print("ERROR", t.__name__)
            traceback.print_exc()
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
