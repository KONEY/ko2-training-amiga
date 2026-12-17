import sys, time, os
sys.dont_write_bytecode = True
from ko2harness import *
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "src", "ko2training.s")
OUT = os.path.join(REPO, "build", "harness")
mock = read_png12(os.path.join(REPO, "KO2_training.png"))
bg = read_png12(os.path.join(REPO, "gfx", "background.png"))
print("mockup size", len(mock[0]), len(mock), "bg", len(bg[0]), len(bg))

# T1
h = Harness(SRC)
ok = h.mem.r32(0x6C) == h.sym['vblirq'] and h.hw.cop1lc == h.sym['copper']
print("T1", "PASS" if ok else "FAIL", hex(h.mem.r32(0x6C)), hex(h.hw.cop1lc))

# stick encoding
bad = [d for d in range(9) if (h.frame(a=d, b=8) or h.player('A')['pl_stick']) != d or h.player('B')['pl_stick'] != 8]
bad += [d for d in range(9) if (h.frame(a=8, b=d) or h.player('B')['pl_stick']) != d]
print("stick decode", "PASS" if not bad else "FAIL %s" % bad)

# T2
h = Harness(SRC)
for _ in range(5): h.frame()
def innum(x, y):
    if not (76 <= x <= 110 or 238 <= x <= 272): return False
    return any(a <= y <= b for a, b in ((185,191),(196,202),(207,213),(218,224),(228,234)))
scr = h.screen()
# at rest the stick is the pink arrow in the centre cell
def centre(x, y):
    return (67 <= x <= 81 and 122 <= y <= 136) or (229 <= x <= 243 and 121 <= y <= 135)
n, lst = diff(scr, bg, lambda x, y: innum(x, y) or (centre(x, y) and scr[y][x] == 0xE88), 50)
print("T2", "PASS" if n == 0 else "FAIL %d px" % n, lst)
if n: h.save_png(os.path.join(OUT, "t2.png"))

# T3a
GA = (51, 97, 106, 152); GB = (213, 259, 105, 151)
def ingrid(x, y):
    return (GA[0] <= x <= GA[1] and GA[2] <= y <= GA[3]) or (GB[0] <= x <= GB[1] and GB[2] <= y <= GB[3])
h = Harness(SRC)
for t in "AB":
    h.poke_many(t, pl_moves=97, pl_ok=71, pl_ko=14, pl_best=104, pl_dirty=1)
h.frame()
scr = h.screen()
n, lst = diff(scr, mock, ingrid, 40)
print("T3a", "PASS" if n == 0 else "FAIL %d px" % n)
for e in lst: print("   x=%d y=%d got %s want %s" % e)
if n: h.save_png(os.path.join(OUT, "t3a.png"))

# T3b
POS = {0:(1,0),1:(2,0),2:(2,1),3:(2,2),4:(1,2),5:(0,2),6:(0,1),7:(0,0),8:(1,1)}
NAME = ["UP","UP-RIGHT","RIGHT","DOWN-RIGHT","DOWN","DOWN-LEFT","LEFT","UP-LEFT","CENTRE"]
def cell_pixels(team, d):
    x0, y0 = (51, 106) if team == 'A' else (213, 105)
    c, r = POS[d]
    return [(x0 + c*16 + i, y0 + r*16 + j) for j in range(15) for i in range(15)]
scen = {
 "S1": (dict(pl_round=1, pl_state=1, pl_target=1, pl_timer=40, pl_clean=1, pl_way=0x1FF, pl_wrong=0, pl_flash=0), 0, [0,1,7,8,5,3]),
 "S2": (dict(pl_round=1, pl_state=2, pl_target=4, pl_timer=50, pl_flash=0), 4, [4]),
 "S3": (dict(pl_round=1, pl_state=0, pl_timer=1000, pl_flash=15, pl_flcell=6, pl_flcol=14), 6, [6]),
 "S4": (dict(pl_round=1, pl_state=0, pl_timer=1000, pl_flash=15, pl_flcell=2, pl_flcol=13), 2, [2]),
}
for team in "AB":
    for name, (pk, stick, cmp_) in scen.items():
        h = Harness(SRC)
        h.poke_many(team, **pk)
        if team == 'A': h.frame(a=stick)
        else: h.frame(b=stick)
        scr = h.screen()
        tot = 0; msgs = []
        for d in cmp_:
            bad = [(x, y, hex12(scr[y][x]), hex12(mock[y][x])) for x, y in cell_pixels(team, d) if scr[y][x] != mock[y][x]]
            if bad:
                tot += len(bad)
                msgs.append("   %s: %d px, first x=%d y=%d got %s want %s" % ((NAME[d], len(bad)) + bad[0]))
        print("T3b", team, name, "PASS" if not tot else "FAIL %d px" % tot)
        for m in msgs: print(m)
        if tot: h.save_png(os.path.join(OUT, "t3b_%s_%s.png" % (team, name)))

# T4
h = Harness(SRC, seed=5)
t0 = time.time()
newA = []; newB = []
prev = {'A': h.player('A'), 'B': h.player('B')}
histB = [8]*10
a = 8
h.frame(); h.frame(fire_a=True, fire_b=True)
nf = 1
lastA = h.player('A'); lastB = h.player('B')
stkA = 8; histB = []
targetsA = []; targetsB = []
while (lastA['pl_round'] != 2 or lastB['pl_round'] != 2) and nf < 20000:
    histB.append(lastB['pl_target'])
    stkB = histB[-4] if len(histB) >= 4 else 8
    stkA = lastA['pl_target']
    h.frame(a=stkA, b=stkB)
    nf += 1
    pa, pb = h.player('A'), h.player('B')
    if pa['pl_moves'] == lastA['pl_moves'] - 1: targetsA.append(pa['pl_target'])
    if pb['pl_moves'] == lastB['pl_moves'] - 1: targetsB.append(pb['pl_target'])
    lastA, lastB = pa, pb
dt = time.time() - t0
for t, p, tg in (("A", lastA, targetsA), ("B", lastB, targetsB)):
    same = sum(1 for i in range(1, len(tg)) if tg[i] == tg[i-1])
    good = (p['pl_ok'], p['pl_ko'], p['pl_moves'], p['pl_best'], len(tg), p['pl_round']) == (180, 0, 0, 180, 180, 2) and same == 0
    print("T4", t, "PASS" if good else "FAIL", "ok", p['pl_ok'], "ko", p['pl_ko'], "moves", p['pl_moves'], "best", p['pl_best'], "newtargets", len(tg), "repeats", same, "round", p['pl_round'])
print("T4 frames", nf, "time %.2fs" % dt, "fps %.0f" % (nf/dt))
