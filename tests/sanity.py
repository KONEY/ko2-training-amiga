import sys; sys.dont_write_bytecode=True
from ko2harness import *
S=REPO+"/src/ko2training.s"
mock=read_png12(REPO+"/KO2_training.png"); bg=read_png12(REPO+"/gfx/background.png")
h=Harness(S); h.frame(); h.frame()
print("rest vs mockup full:", diff(h.screen(), mock, limit=0)[0])
print("rest vs bg full:", diff(h.screen(), bg, limit=0)[0])
h.poke_many('A',pl_moves=97,pl_ok=70,pl_ko=14,pl_best=104,pl_dirty=1); h.frame()
print("off-by-one counter vs mockup:", diff(h.screen(), mock, limit=0)[0])
h=Harness(S); h.poke_many('A',pl_round=1,pl_state=1,pl_target=3,pl_timer=40,pl_clean=1,pl_way=0x1ff); h.frame(a=0)
print("wrong target vs mockup grid A:", sum(1 for y in range(106,153) for x in range(51,98) if h.screen()[y][x]!=mock[y][x]))
