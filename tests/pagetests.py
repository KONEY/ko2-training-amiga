#!/usr/bin/env python
"""Tests of the three pages (training, scoreboard, help), written from the spec.

Usage: ~/.venvs/amitools/bin/python pagetests.py [SOURCE.s] [--old OLD.s]
--old: a version without pages; the training page must play and look the same as that one.
Prints PASS/FAIL per test; exit code 1 if anything failed.
"""
import os
import random
import sys
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ko2harness import Harness, REPO, diff, read_png12  # noqa: E402

args = sys.argv[1:]
OLD = None
if "--old" in args:
    i = args.index("--old")
    OLD = args[i + 1]
    del args[i:i + 2]
SRC = args[0] if args else os.path.join(REPO, "src", "ko2training.s")

HELP, ESC, F1, F6, F10 = 0x5F, 0x45, 0x50, 0x55, 0x59
CENTRE = 8
FRAME = 141876             # CPU cycles in a PAL frame
LISTS = ("copper", "copscore", "cophelp")


def new(page=0, seed=1234):
    h = Harness(SRC, seed=seed, page=2)
    for _ in range((page - 2) % 3):
        h.frame(key=HELP)
    h.frame()
    assert h.word("page") == page, h.word("page")
    return h


def png(name, w=320):
    import png2planes
    png2planes.W = w
    try:
        return read_png12(os.path.join(REPO, name))
    finally:
        png2planes.W = 320


def same(h, ref, what):
    n, d = diff(h.screen(), ref)
    assert len(h.screen()[0]) == len(ref[0]), "%s: width" % what
    assert n == 0, "%s: %d pixels differ: %s" % (what, n, d[:6])


def state(h, skip=()):
    out = {}
    for t in "AB":
        for k, v in h.player(t).items():
            if k not in skip:
                out[t + k] = v
    return out


def finish(h, team, ok, ko):
    """The frame in which the last move of a round ends with this score."""
    p = h.player(team)
    h.poke_many(team, pl_round=1, pl_state=2, pl_moves=0, pl_timer=1, pl_target=CENTRE,
                pl_wrong=0, pl_clean=0, pl_ok=ok, pl_ko=ko, pl_last=CENTRE, pl_stick=CENTRE)
    return p


# ---------------------------------------------------------------- pages
def t_start_on_help():
    h = Harness(SRC, seed=5, page=2)
    h.frame()
    assert h.word("page") == 2 and h.hw.shown == h.sym["cophelp"]
    same(h, png("KO2_help.png", 640), "help page")


def t_cycle():
    h = Harness(SRC, seed=5, page=2)
    h.frame()
    for want in (0, 1, 2, 0, 1, 2):
        before = h.hw.shown
        h.frame(key=HELP)
        assert h.hw.shown == before, "switched in mid frame"
        h.frame(keyup=HELP)
        assert h.word("page") == want and h.hw.shown == h.sym[LISTS[want]], want
    same(h, png("KO2_help.png", 640), "help page again")


def t_game_page_art():
    h = new(0)
    # the arrows under the sticks are the only thing that differs from the art at rest
    n, d = diff(h.screen(), png("gfx/background.png"), limit=5000)
    bad = [p for p in d if not (106 <= p[1] < 153 or 105 <= p[1] < 152 or 185 <= p[1] < 236)]
    assert not bad, bad[:5]


def t_empty_scoreboard():
    same(new(1), png("gfx/scoreboard.png"), "empty scoreboard")


def t_keys_ignored():
    for page in (1, 2):
        h = new(page)
        for setup in (0, 1, 2):                   # round waiting, running, over
            for t in "AB":
                h.poke(t, "pl_round", setup)
            s, snd, log = state(h, ("pl_fire",)), h.word("oksound"), len(h.hw.audlog)
            for k in (F1, F6, F10):
                h.frame(key=k)
                h.frame(keyup=k)
            for _ in range(3):
                h.frame(a=3, b=5, fire_a=True, fire_b=True)
                h.frame(a=1, b=7)
            assert state(h, ("pl_fire",)) == s, (page, setup)
            assert h.word("oksound") == snd and len(h.hw.audlog) == log, "sound"


def t_esc():
    for page in (0, 1, 2):
        h = new(page)
        assert h.word("quitflag") == 0
        h.frame(key=ESC)
        assert h.word("quitflag") == 1, page


def t_held_fire():
    h = new(0)
    h.poke_many("A", pl_round=1, pl_state=1, pl_target=2, pl_timer=20, pl_clean=1, pl_moves=77, pl_ok=50)
    h.frame(key=HELP)
    h.frame()
    h.frame(key=HELP, fire_a=True)
    h.frame(fire_a=True)
    h.frame(key=HELP, fire_a=True)                # back, still held
    h.frame(fire_a=True)
    p = h.player("A")
    assert p["pl_moves"] == 77 and p["pl_ok"] == 50, "a held button restarted the round"
    h.frame()
    h.frame(fire_a=True)
    assert h.player("A")["pl_moves"] == 180 and h.player("A")["pl_ok"] == 0, "a new press must restart"


# ---------------------------------------------------------------- pause
def way_spec(stick, target):
    """Allowed on the way: the centre, the old position, those in between the shorter way round"""
    w = {CENTRE}
    if stick == CENTRE:
        return w
    if target == CENTRE:
        return w | ({stick} if stick % 2 == 0 else {(stick - 1) % 8, stick, (stick + 1) % 8})
    n = (target - stick) % 8
    if n == 0:
        return w
    if n == 4:
        return w | {stick}
    step = 1 if n < 4 else -1
    while stick != target:
        w.add(stick)
        stick = (stick + step) % 8
    return w


def away(h, frames=100, back_a=8, back_b=8):
    h.frame(key=HELP)
    for i in range(frames):
        h.frame(a=i % 9, b=(i * 5) % 9)
    h.frame(key=HELP)
    h.frame()
    h.frame(key=HELP, a=back_a, b=back_b)
    assert h.word("page") == 0


def t_pause_move():
    h = new(0)
    for stick in range(9):
        for target in range(9):
            if stick == target:
                continue
            h.poke_many("A", pl_round=1, pl_state=1, pl_target=target, pl_timer=7, pl_clean=1, pl_moves=77,
                        pl_ok=50, pl_ko=9, pl_wrong=1, pl_way=0)
            h.poke_many("B", pl_round=0)
            away(h, 3, back_a=stick)
            p = h.player("A")
            got = {d for d in range(9) if p["pl_way"] >> d & 1}
            assert got == way_spec(stick, target), (stick, target, got)
            assert (p["pl_state"], p["pl_target"], p["pl_timer"], p["pl_clean"], p["pl_moves"], p["pl_ok"], p["pl_ko"],
                    p["pl_wrong"]) == (1, target, 41, 1, 77, 50, 9, 0), p


def t_pause_40_frames():
    """As many frames with the page on screen as a move that just lit up: too slow 40 later"""
    h = new(0)
    h.poke_many("A", pl_round=1, pl_state=1, pl_target=2, pl_timer=3, pl_clean=1, pl_moves=77, pl_ko=0)
    away(h, 5)
    h.frame()                                     # the first frame that shows the page
    assert h.hw.shown == h.sym["copper"]
    for i in range(39):
        h.frame()
        assert h.player("A")["pl_ko"] == 0, "too slow after %d frames" % (i + 1)
    h.frame()
    assert h.player("A")["pl_ko"] == 1


def t_pause_frozen():
    h = new(0)
    for st in (0, 1, 2):
        h.poke_many("A", pl_round=1, pl_state=st, pl_target=2, pl_timer=20, pl_clean=0, pl_moves=77, pl_ok=50)
        h.poke_many("B", pl_round=1, pl_state=st, pl_target=5, pl_timer=9, pl_clean=-1, pl_moves=3, pl_ok=5)
        s = state(h, ("pl_fire",))
        h.frame(key=HELP)
        for i in range(200):
            h.frame(a=i % 9, b=(i * 5) % 9)
        assert state(h, ("pl_fire",)) == s, "something moved during the pause, state %d" % st
        h.frame(key=HELP)
        h.frame(key=HELP)


def t_pause_hold():
    """OK already scored: must be reached again, for no OK; letting it expire is the one KO"""
    h = new(0)
    h.poke_many("A", pl_round=1, pl_state=2, pl_target=2, pl_timer=20, pl_clean=0, pl_moves=77, pl_ok=50, pl_ko=1)
    away(h, 10, back_a=8)
    p = h.player("A")
    assert p["pl_state"] == 1 and p["pl_ko"] == 1 and p["pl_timer"] == 41, p
    for _ in range(5):
        h.frame()
    h.frame(a=2)
    p = h.player("A")
    assert p["pl_state"] == 2 and p["pl_ok"] == 50 and p["pl_ko"] == 1 and p["pl_moves"] == 77, p


def t_pause_recover():
    """A KO before the pause: still to be reached, no limit, no OK and no second KO"""
    h = new(0)
    h.poke_many("A", pl_round=1, pl_state=1, pl_target=2, pl_timer=20, pl_clean=-1, pl_moves=77, pl_ok=50, pl_ko=1)
    away(h, 10)
    for _ in range(100):
        h.frame(a=6)
    h.frame(a=2)
    p = h.player("A")
    assert p["pl_state"] == 2 and p["pl_ok"] == 50 and p["pl_ko"] == 1 and p["pl_clean"] == -1, p


def t_pause_before_first():
    h = new(0)
    h.poke_many("A", pl_round=1, pl_state=0, pl_timer=20, pl_moves=180)
    away(h, 10)
    p = h.player("A")
    assert p["pl_state"] == 0 and p["pl_timer"] == 20 and p["pl_moves"] == 180, p


def t_pause_not_running():
    h = new(0)
    for rd in (0, 2):
        for t in "AB":
            h.poke_many(t, pl_round=rd, pl_state=1, pl_timer=11, pl_way=3, pl_clean=1)
        away(h, 10)
        for t in "AB":
            p = h.player(t)
            assert (p["pl_round"], p["pl_timer"], p["pl_way"]) == (rd, 11, 3), p


# ---------------------------------------------------------------- scoreboard
GL = [[0x78, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc, 0x78], [0x30, 0x70, 0x30, 0x30, 0x30, 0x30, 0xfc],
      [0x78, 0xcc, 0x0c, 0x18, 0x30, 0x60, 0xfc], [0x78, 0xcc, 0x0c, 0x38, 0x0c, 0xcc, 0x78],
      [0x18, 0x38, 0x78, 0xd8, 0xfc, 0x18, 0x18], [0xfc, 0xc0, 0xf8, 0x0c, 0x0c, 0xcc, 0x78],
      [0x78, 0xc0, 0xc0, 0xf8, 0xcc, 0xcc, 0x78], [0xfc, 0x0c, 0x18, 0x30, 0x60, 0x60, 0x60],
      [0x78, 0xcc, 0xcc, 0x78, 0xcc, 0xcc, 0x78], [0x78, 0xcc, 0xcc, 0x7c, 0x0c, 0x0c, 0x78],
      [0, 0, 0, 0xfc, 0, 0, 0]]


def expected(a, b):
    """The scoreboard art with these rows [(round, ok, ko)] on it"""
    rows = [r[:] for r in png("gfx/scoreboard.png")]

    def num(v, cells, x, y, c):
        for i, ch in enumerate(str(v).rjust(cells)):
            if ch != " ":
                for r, bits in enumerate(GL[10 if ch == "-" else int(ch)]):
                    for k in range(8):
                        if bits >> (7 - k) & 1:
                            rows[y + r][x + i * 7 + k] = c
    for x, data, colour in ((30, a, 0xff0), (175, b, 0x00b)):
        for i, (n, ok, ko) in enumerate(data):
            y = 56 + 9 * i
            num(n, 3, x, y, 0xaaa)
            num(ok, 3, x + 30, y, 0xeee)
            num(ko, 3, x + 58, y, 0x000)
            num(ok - ko, 4, x + 88, y, colour)
    return rows


def board(h):
    return h.screen(h.sym["copscore"])


def check(h, a, b, what):
    n, d = diff(board(h), expected(a, b))
    assert n == 0, "%s: %d pixels differ: %s" % (what, n, d[:6])


def play(h, rounds_a, rounds_b, settle=50):    # two full tables take 46 frames
    for i in range(max(len(rounds_a), len(rounds_b))):
        if i < len(rounds_a):
            finish(h, "A", *rounds_a[i])
        if i < len(rounds_b):
            finish(h, "B", *rounds_b[i])
        for _ in range(settle):
            h.frame()


def mock_data(n, seed):
    """The made up rounds of KO2_scoreboard.png"""
    r = random.Random(seed)
    out = []
    for i in range(n):
        ko = max(2, int(r.gauss(40 - i * 1.5, 8)))
        out.append((180 - ko + r.randint(0, 4), ko))
    return out


def t_matches_mockup():
    h = new(0)
    play(h, mock_data(14, 1), mock_data(21, 2), 4)
    h.frame(key=HELP)
    h.frame()
    same(h, png("KO2_scoreboard.png"), "scoreboard mockup")


def t_full_board():
    h = new(0)
    r = random.Random(7)
    data = [(r.randint(0, 180), r.randint(0, 180)) for _ in range(64)]
    data[3], data[21], data[40] = (0, 180), (180, 0), (0, 0)
    for i, d in enumerate(data):
        play(h, [d], [d[::-1]])
        n = i + 1
        first = 1 if n <= 21 else 21 + (n - 22) // 20 * 20       # the row kept at the top
        ids = range(first, n + 1)
        check(h, [(k, *data[k - 1]) for k in ids], [(k, *data[k - 1][::-1]) for k in ids], "after round %d" % n)
        p = h.player("A")
        assert p["pl_sno"] == n and p["pl_srow"] == len(ids), (n, p["pl_srow"])


def t_draws_while_hidden():
    """HELP pressed right after a round ends: the row still arrives"""
    h = new(0)
    play(h, [(100, 5)] * 21, [], 4)
    finish(h, "A", 90, 80)
    h.frame()
    h.frame(key=HELP)
    for _ in range(40):
        h.frame()
    check(h, [(21, 100, 5), (22, 90, 80)], [], "wipe on the scoreboard page")


def t_only_complete_rounds():
    h = new(0)
    h.frame(key=F1)                               # start
    for _ in range(80):
        h.frame()
    h.frame(key=F1)                               # stop
    h.frame(key=F1)                               # start
    for _ in range(80):
        h.frame()
    h.frame(fire_a=True, fire_b=True)             # restart
    for _ in range(80):
        h.frame()
    h.frame(key=F1)
    for _ in range(10):
        h.frame()
    check(h, [], [], "stopped and restarted rounds")


def t_number_stops():
    h = new(0)
    h.poke("A", "pl_sno", 998)
    play(h, [(1, 1), (2, 2)], [])
    assert h.player("A")["pl_sno"] == 999
    check(h, [(999, 1, 1), (999, 2, 2)], [], "round 999")


def bot(h, r, errors, frames):
    """Both sides play: sometimes a wrong direction"""
    for _ in range(frames):
        pos = []
        for t in "AB":
            p = h.player(t)
            d = p["pl_target"] if p["pl_round"] == 1 and p["pl_state"] else CENTRE
            pos.append(r.randrange(9) if r.random() < errors else d)
        yield pos


def t_real_rounds():
    """Two whole rounds played by the rules end up on the scoreboard"""
    h = new(0)
    r = random.Random(3)
    h.frame(key=F1)
    h.frame(key=F6)
    for a, b in bot(h, r, 0.05, 12000):
        h.frame(a=a, b=b)
        if h.player("A")["pl_round"] == 2 and h.player("B")["pl_round"] == 2:
            break
    for _ in range(5):
        h.frame()
    pa, pb = h.player("A"), h.player("B")
    assert pa["pl_round"] == pb["pl_round"] == 2 and pa["pl_ok"] > 100
    check(h, [(1, pa["pl_ok"], pa["pl_ko"])], [(1, pb["pl_ok"], pb["pl_ko"])], "played rounds")


def t_frame_budget():
    h = new(0)
    worst = 0
    r = random.Random(9)
    for i in range(60):
        finish(h, "A", r.randint(100, 180), r.randint(0, 99))
        finish(h, "B", r.randint(100, 180), r.randint(0, 99))
        if i % 2:
            h.poke_many("B", pl_moves=150)        # B goes on playing
        h.poke("A", "pl_best", -200)
        h.poke("B", "pl_best", -200)
        for k in range(24):
            h.poke("A", "pl_dirty", 1)
            h.poke("B", "pl_dirty", 1)
            h.frame(a=k % 9, b=k % 9)
            worst = max(worst, h.last_cycles)
    print("    worst frame %d cycles, %d%% of a frame" % (worst, worst * 100 // FRAME))
    assert worst < FRAME, worst


# ---------------------------------------------------------------- against the old version
def t_same_as_old():
    """Same seed, same inputs: first this version, then the old one (only one machine at a
    time can be alive)"""
    if not OLD:
        print("    (no --old given, skipped)")
        return
    keys = {60: F6, 3000: F10, 9000: F1, 9100: F6, 9500: F1}
    r = random.Random(11)
    skip = ("pl_masks", "pl_fxch", "pl_refch")    # addresses

    def sounds(h):
        return [(f, o, v) for f, o, v in h.hw.audlog if o == 0x96 or o & 0xF >= 4]

    h = new(0)
    start = h.frames
    h.hw.audlog.clear()
    h.mem.w32(h.sym["seed"], 0x12345678)
    trace = []
    for i, (a, b) in enumerate(bot(h, r, 0.04, 14000)):
        kw = dict(a=a, b=b, key=keys.get(i), fire_a=i in (20, 2000), fire_b=i == 10000)
        h.frame(**kw)
        trace.append((kw, [h.player(t) for t in "AB"], h.screen() if i % 97 == 0 or i in keys else None))
    log = [(f - start, o, v) for f, o, v in sounds(h)]
    assert trace[-1][1][0]["pl_sno"] and trace[-1][1][1]["pl_sno"], "no round was played to the end"
    del h

    o = Harness(OLD, seed=1234, page=None)
    o.frame()
    start = o.frames
    o.hw.audlog.clear()
    o.mem.w32(o.sym["seed"], 0x12345678)
    for i, (kw, players, screen) in enumerate(trace):
        o.frame(**kw)
        for t, x in zip("AB", players):
            y = o.player(t)
            bad = [k for k in y if k not in skip and x[k] != y[k]]
            assert not bad, (i, t, bad)
        assert screen is None or diff(screen, o.screen())[0] == 0, "screens differ at frame %d" % i
    assert log == [(f - start, o_, v) for f, o_, v in sounds(o)], "sounds differ"
    print("    %d frames, %d sound writes, rounds played: A %d, B %d"
          % (len(trace), len(log), *(p["pl_sno"] for p in trace[-1][1])))


def main():
    failed = 0
    for name, f in list(globals().items()):
        if name.startswith("t_") and callable(f):
            try:
                f()
                print("PASS", name)
            except Exception as e:
                failed += 1
                print("FAIL", name, e if isinstance(e, AssertionError) else traceback.format_exc())
    print("%s: %d failed" % ("ALL PASSED" if not failed else "FAILED", failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
