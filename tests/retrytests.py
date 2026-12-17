#!/usr/bin/env python
"""Tests of the 'ask a KO position again' feature (pl_retry / pl_retryn), written from the spec.

Usage: ~/.venvs/amitools/bin/python retrytests.py SOURCE.s [-k FILTER] [--seed N]
Prints PASS/FAIL per test (with details on failure); exit code 1 if anything failed.

Spec in short: a move = one lit target. At most one KO per move (wrong direction 2 frames in a
row on the way / not reached in 40 frames / let go 2 frames in a row while holding after the
OK). KO of a move while nothing waits (pl_retry == -1) or on the re-asked move itself
(pl_retryn == -1): pl_retry = that target, pl_retryn = random 3..11; otherwise no change.
New target: retry == -1 -> random; retryn == -1 -> retry = -1, random; retryn > 0 -> retryn -= 1,
random; retryn == 0 -> the target is pl_retry and retryn = -1, unless pl_retry is the position lit
just before: then random, retryn stays 0 and it comes at the next one. New round: retry = -1.
"""
import argparse
import os
import sys
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ko2harness import Harness  # noqa: E402

RETRY_MIN, RETRY_MAX = 3, 11
REACH_FRAMES = 40
ROUND_MOVES = 180
NO_BEST = -32768
KEY_F1, KEY_F6 = 0x50, 0x55
STICK_ARG = {'A': 'a', 'B': 'b'}
RUN, OVER = 1, 2

KO_PLANS = {'slow', 'wrong', 'letgo'}
OK_PLANS = {'good', 'letgo', 'letgo1', 'wrong1'}   # plans in which the target is reached cleanly first


class TestFail(Exception):
    pass


# ------------------------------------------------------------------ one team's bot + oracle
class Match:
    """Plays one team with a scripted bot and checks every frame against a model of the spec."""

    def __init__(self, sess, team, chooser):
        self.sess, self.team, self.chooser = sess, team, chooser
        self.p = sess.h.player(team)
        self.manual = False
        self.last_stick = 8
        self.best_before = self.p['pl_best']
        self.rounds_done = 0
        self.rolls = []          # every recorded roll, all rounds
        self.stats = dict(record=0, rerecord=0, ignored=0, reask=0, delayed=0, cleared=0)
        self.log = []
        self.restart(self.p)

    # -- bookkeeping
    def restart(self, p=None):
        self.p = p or self.sess.h.player(self.team)
        self.cur = None
        self.prev_target = None
        self.idx = -1
        self.targets = []        # target of each lit move, by index
        self.records = []        # (idx, target, roll) per recorded KO of this round
        self.m_retry, self.m_n = -1, -1
        self.sum_ok = self.sum_ko = 0
        self.manual = False
        self.best_before = self.p['pl_best']
        self.events = []         # dicts, see ev()

    def ev(self, kind, **kw):
        d = dict(kind=kind, frame=self.sess.h.frames, idx=self.idx, **kw)
        self.events.append(d)
        self.log.append("f%d %s idx=%d %s" % (d['frame'], kind, self.idx, kw))
        del self.log[:-40]
        return d

    def fail(self, msg):
        p = self.p
        raise TestFail("Team %s frame %d move idx %d: %s\n   state: retry=%d retryn=%d target=%d last=%d stick=%d "
                       "moves=%d ok=%d ko=%d round=%d state=%d\n   model: retry=%s retryn=%s\n   recent:\n     %s"
                       % (self.team, self.sess.h.frames, self.idx, msg, p['pl_retry'], p['pl_retryn'],
                          p['pl_target'], p['pl_last'], p['pl_stick'], p['pl_moves'], p['pl_ok'], p['pl_ko'],
                          p['pl_round'], p['pl_state'], self.m_retry, self.m_n, "\n     ".join(self.log[-12:])))

    # -- bot
    def decide(self):
        c = self.cur
        if self.manual or c is None or self.p['pl_round'] != RUN:
            return 8
        t, n, plan = c['target'], c['n'], c['plan']
        if plan == 'good':
            return t
        if plan == 'slow':
            return c['hold'] if c['ko'] == 0 else t
        if plan == 'wrong':
            return c['w'] if n < 2 else t
        if plan == 'wrong1':
            return c['w'] if n == 0 else t
        if plan == 'letgo':
            return t if n == 0 else (c['x'] if n <= 2 else t)
        if plan == 'letgo1':
            return c['x'] if n == 1 else t
        raise ValueError(plan)

    def _new_move(self, p):
        self.idx += 1
        t = p['pl_target']
        c = dict(idx=self.idx, target=t, n=0, ok=0, ko=0, ko_n=None, hold=self.last_stick, plan='good',
                 reask=(p['pl_retry'] == t and p['pl_retryn'] == -1))
        way = p['pl_way']
        wl = [d for d in range(9) if not (way >> d) & 1 and d != t]
        c['w'] = wl[0] if wl else None
        c['x'] = 8 if t != 8 else 0
        plan = self.chooser(self, p) if self.chooser else 'good'
        if plan in ('wrong', 'wrong1') and c['w'] is None:
            self.fail("no wrong position available for plan %s (pl_way=%03x target=%d)" % (plan, way, t))
        c['plan'] = plan
        self.cur = c
        self.targets.append(t)
        self.sum_ok += plan in OK_PLANS
        self.sum_ko += plan in KO_PLANS

    def _finish_move(self):
        c = self.cur
        if c is None:
            return
        eko = 1 if c['plan'] in KO_PLANS else 0
        eok = 1 if c['plan'] in OK_PLANS else 0
        if (c['ok'], c['ko']) != (eok, eko):
            self.fail("move %d (plan %s) scored OK=%d KO=%d, expected OK=%d KO=%d"
                      % (c['idx'], c['plan'], c['ok'], c['ko'], eok, eko))
        exp_n = {'slow': REACH_FRAMES - 1, 'wrong': 1, 'letgo': 2}.get(c['plan'])
        if exp_n is not None and c['ko_n'] != exp_n:
            self.fail("move %d (plan %s): KO came %s frames after the lit one, expected %d"
                      % (c['idx'], c['plan'], c['ko_n'], exp_n))

    # -- observe the frame that was just run
    def observe(self, new):
        old, self.p = self.p, new
        if self.manual:
            return
        if old['pl_round'] == RUN and new['pl_round'] == RUN:
            dm = old['pl_moves'] - new['pl_moves']
            dko, dok = new['pl_ko'] - old['pl_ko'], new['pl_ok'] - old['pl_ok']
            if dm not in (0, 1):
                self.fail("pl_moves went %d -> %d" % (old['pl_moves'], new['pl_moves']))
            if dm == 1:
                self._lit(old, new, dko, dok)
            else:
                c = self.cur
                if (dko or dok) and c is None:
                    self.fail("OK/KO scored before any target was lit")
                if dok:
                    if dok != 1:
                        self.fail("pl_ok jumped by %d" % dok)
                    c['ok'] += 1
                    self.ev('ok', target=c['target'])
                if dko:
                    if dko != 1:
                        self.fail("pl_ko jumped by %d" % dko)
                    c['ko'] += 1
                    c['ko_n'] = c['n']
                    self._ko(new)
                if c is not None:
                    c['n'] += 1
        elif old['pl_round'] == RUN and new['pl_round'] == OVER:
            self._finish_move()
            self._over(new)
        elif old['pl_round'] != RUN and new['pl_round'] == RUN:
            self.restart(new)      # a bot that restarted itself without telling: start clean
        self._check_model(new)

    def _lit(self, old, new, dko, dok):
        if dko or dok:
            self.fail("OK/KO changed on the frame a new target lit up")
        self._finish_move()
        t = new['pl_target']
        prev = self.prev_target
        if prev is not None and t == prev:
            self.fail("new target %d is the same as the one before" % t)
        if new['pl_state'] != 1 or new['pl_clean'] != 1:
            self.fail("after a new target pl_state=%d pl_clean=%d (expected 1, 1)" % (new['pl_state'], new['pl_clean']))
        if new['pl_moves'] != ROUND_MOVES - (self.idx + 2):
            self.fail("pl_moves=%d after lit move #%d" % (new['pl_moves'], self.idx + 2))
        r, n = self.m_retry, self.m_n
        if r == -1:
            pass
        elif n == -1:
            r = -1
            self.stats['cleared'] += 1
        elif n > 0:
            n -= 1
        else:   # n == 0
            if r == prev:
                self.stats['delayed'] += 1       # stays 0, the target must be random (and not r: it is `prev`)
                if t == r:
                    self.fail("retry target %d lit again right after itself" % r)
            else:
                if t != r:
                    self.fail("expected the re-asked position %d to light now (retryn was 0), got %d" % (r, t))
                n = -1
                self.stats['reask'] += 1
        self.m_retry, self.m_n = r, n
        self._new_move(new)
        self.prev_target = t
        self.ev('lit', target=t, retry=new['pl_retry'], retryn=new['pl_retryn'], plan=self.cur['plan'])

    def _ko(self, new):
        t = self.cur['target']
        if self.m_retry == -1 or self.m_n == -1:
            if self.m_retry == -1:
                self.stats['record'] += 1
            else:
                self.stats['rerecord'] += 1
            self.m_retry, self.m_n = t, None       # roll unknown: adopt (after range check)
            self.ev('ko', target=t, record=True)
        else:
            self.stats['ignored'] += 1
            self.ev('ko', target=t, record=False)

    def _check_model(self, new):
        if new['pl_retry'] != self.m_retry:
            self.fail("pl_retry=%d, model expects %d" % (new['pl_retry'], self.m_retry))
        if self.m_retry == -1:
            return
        if self.m_n is None:
            n = new['pl_retryn']
            if not RETRY_MIN <= n <= RETRY_MAX:
                self.fail("new roll pl_retryn=%d outside %d..%d" % (n, RETRY_MIN, RETRY_MAX))
            self.m_n = n
            self.rolls.append(n)
            self.records.append((self.idx, self.m_retry, n))
            self.events[-1]['roll'] = n
        elif new['pl_retryn'] != self.m_n:
            self.fail("pl_retryn=%d, model expects %d" % (new['pl_retryn'], self.m_n))

    def _over(self, new):
        if len(self.targets) != ROUND_MOVES:
            self.fail("round over after %d lit targets, expected %d" % (len(self.targets), ROUND_MOVES))
        if new['pl_moves'] != 0:
            self.fail("round over with pl_moves=%d" % new['pl_moves'])
        if (new['pl_ok'], new['pl_ko']) != (self.sum_ok, self.sum_ko):
            self.fail("round totals ok=%d ko=%d, the bot made ok=%d ko=%d"
                      % (new['pl_ok'], new['pl_ko'], self.sum_ok, self.sum_ko))
        exp_best = max(self.best_before, self.sum_ok - self.sum_ko)
        if new['pl_best'] != exp_best:
            self.fail("pl_best=%d, expected %d" % (new['pl_best'], exp_best))
        self.rounds_done += 1
        self.cur = None
        # the model stays as it is; nothing is checked until the next round starts


# ------------------------------------------------------------------ session
class Session:
    def __init__(self, src, teams=('A',), chooser=None, seed=0):
        self.h = Harness(src, seed=seed)
        self.h.frame()
        self.h.frame()
        self.matches = {t: Match(self, t, chooser) for t in teams}
        self.src = src

    def step(self, key=None, fire=(), manual=()):
        sticks = {t: m.decide() for t, m in self.matches.items()}
        for t, m in self.matches.items():
            m.last_stick = sticks[t]
            if t in manual:
                m.manual = True
        self.h.frame(a=sticks.get('A', 8), b=sticks.get('B', 8), fire_a='A' in fire, fire_b='B' in fire, key=key)
        for t, m in self.matches.items():
            m.observe(self.h.player(t))

    def start_all(self):
        """Fire on every team with a match (they were released in the frame before)."""
        self.step()
        self.step(fire=tuple(self.matches))
        for t, m in self.matches.items():
            p = m.p
            if p['pl_round'] != RUN or p['pl_moves'] != ROUND_MOVES or p['pl_retry'] != -1:
                m.fail("fire did not start a clean round (round=%d moves=%d retry=%d)"
                       % (p['pl_round'], p['pl_moves'], p['pl_retry']))
            m.restart(p)

    def new_round(self, team):
        """Over -> one press of F1 / F6."""
        m = self.matches[team]
        key = KEY_F1 if team == 'A' else KEY_F6
        if m.p['pl_round'] != OVER:
            raise TestFail("new_round needs a finished round")
        self.step(key=key, manual=(team,))
        p = m.p
        if p['pl_round'] != RUN or p['pl_moves'] != ROUND_MOVES or p['pl_retry'] != -1:
            m.fail("key did not start a clean round (round=%d moves=%d retry=%d)"
                   % (p['pl_round'], p['pl_moves'], p['pl_retry']))
        m.restart(p)

    def run_until(self, cond, limit=40000, what="condition"):
        for _ in range(limit):
            if cond():
                return
            self.step()
        raise TestFail("timeout waiting for %s (%d frames)" % (what, limit))


def events(m, kind=None):
    return [e for e in m.events if kind is None or e['kind'] == kind]


def check_consequence(m, k, T, N, label):
    """Targets after a KO on move k (target T) with roll N: the next N are random, the (N+1)-th is T,
    unless the N-th is T: then the (N+2)-th is. Returns the index at which T is lit again, or None."""
    tg = m.targets
    if tg[k] != T:
        raise TestFail("%s: internal, target of move %d is %d not %d" % (label, k, tg[k], T))
    want = k + N + 1
    if want - 1 < len(tg) and tg[want - 1] == T and N >= 1:
        want += 1
    if want >= len(tg):
        return None
    if tg[want] != T:
        raise TestFail("%s: KO on move %d (target %d), roll %d: expected target %d at move %d (the %d-th after), "
                       "got %d; targets after the KO: %s" % (label, k, T, N, T, want, want - k, tg[want], tg[k + 1:want + 1]))
    return want


# ------------------------------------------------------------------ tests
def plan_at(table, default='good'):
    return lambda m, p: table.get(m.idx, default)


def r1(src, team, seed=1, K=5):
    """Too slow on move K, perfect afterwards."""
    s = Session(src, (team,), plan_at({K: 'slow'}), seed)
    s.start_all()
    m = s.matches[team]
    s.run_until(lambda: len(events(m, 'ko')) > 0 and m.idx >= K + RETRY_MAX + 5, what="the KO and what follows")
    kos = events(m, 'ko')
    if len(kos) != 1 or kos[0]['idx'] != K:
        raise TestFail("expected exactly one KO, on move %d: %s" % (K, kos))
    T = m.targets[K]
    ko = kos[0]
    if not ko.get('record'):
        raise TestFail("the KO was not recorded")
    N = ko['roll']
    # right after the KO: pl_retry == T and 3 <= pl_retryn <= 11 are checked by the model on that very frame
    w = check_consequence(m, K, T, N, "R1")
    if w is None:
        raise TestFail("T never came back within the run")
    lit = {e['idx']: e for e in events(m, 'lit')}
    if (lit[w]['retry'], lit[w]['retryn']) != (T, -1):
        raise TestFail("when T lights again: pl_retry=%d pl_retryn=%d, expected %d, -1" % (lit[w]['retry'], lit[w]['retryn'], T))
    if lit[w + 1]['retry'] != -1:
        raise TestFail("after T done cleanly, at the next new target pl_retry=%d, expected -1" % lit[w + 1]['retry'])
    return "T=%d N=%d came back at move %d (K=%d)" % (T, N, w, K)


def r1b(src, team):
    """Look for runs where the N-th new target after the KO is T itself: the (N+2)-th must be T."""
    seen = 0
    for seed in range(1, 400):
        s = Session(src, (team,), plan_at({2: 'slow'}), seed)
        s.start_all()
        m = s.matches[team]
        s.run_until(lambda: len(events(m, 'ko')) > 0 and m.idx >= 2 + RETRY_MAX + 5, what="KO and what follows")
        ko = events(m, 'ko')[0]
        T, N = ko['target'], ko['roll']
        if m.targets[2 + N] == T:
            seen += 1
            w = check_consequence(m, 2, T, N, "R1b seed %d" % seed)
            if w != 2 + N + 2:
                raise TestFail("seed %d: N-th is T but T came at %s, expected %d" % (seed, w, 2 + N + 2))
            lit = {e['idx']: e for e in events(m, 'lit')}
            if lit[2 + N + 1]['retryn'] != 0 or lit[2 + N + 1]['retry'] != T:
                raise TestFail("seed %d: while the re-ask is delayed one move pl_retryn must stay 0 (got retry=%d retryn=%d)"
                               % (seed, lit[2 + N + 1]['retry'], lit[2 + N + 1]['retryn']))
            if seen >= 3:
                return "N-th == T case seen in %d runs (seeds up to %d), all fine" % (seen, seed)
    raise TestFail("the N-th == T case did not occur in 400 seeds (seen %d)" % seen)


def r2(src, team, seed=2, K=4):
    """KO on the re-asked move: new roll, comes back again."""
    state = {'reasked': 0}

    def chooser(m, p):
        if m.idx == K:
            return 'slow'
        c = (p['pl_retry'] == p['pl_target'] and p['pl_retryn'] == -1)
        if c and state['reasked'] == 0:
            state['reasked'] = 1
            return 'slow'
        return 'good'

    s = Session(src, (team,), chooser, seed)
    s.start_all()
    m = s.matches[team]
    s.run_until(lambda: m.idx >= K + 2 * RETRY_MAX + 8, what="two cycles")
    kos = [e for e in events(m, 'ko')]
    if len(kos) != 2 or not all(k.get('record') for k in kos):
        raise TestFail("expected two recorded KOs (second on the re-asked move): %s" % kos)
    k1, k2 = kos
    T, N1, N2 = k1['target'], k1['roll'], k2['roll']
    if k2['target'] != T:
        raise TestFail("second KO is not on T")
    w1 = check_consequence(m, K, T, N1, "R2 first")
    if k2['idx'] != w1:
        raise TestFail("second KO on move %d, T was re-lit at %d" % (k2['idx'], w1))
    w2 = check_consequence(m, w1, T, N2, "R2 second")
    if w2 is None:
        raise TestFail("T did not come back a second time")
    lit = {e['idx']: e for e in events(m, 'lit')}
    if (lit[w2]['retry'], lit[w2]['retryn']) != (T, -1):
        raise TestFail("on the second re-ask pl_retry=%d pl_retryn=%d" % (lit[w2]['retry'], lit[w2]['retryn']))
    if lit[w2 + 1]['retry'] != -1:
        raise TestFail("after the second re-ask done cleanly pl_retry=%d, expected -1" % lit[w2 + 1]['retry'])
    return "T=%d rolls %d then %d, back at moves %d and %d" % (T, N1, N2, w1, w2)


def r3(src, team, method='wrong', seed=3, K=4):
    """One waiting. Move K+1: 1 frame on a wrong position = no KO. Move K+2: a KO by `method`: pl_ko + 1 only."""
    s = Session(src, (team,), plan_at({K: 'slow', K + 1: 'wrong1', K + 2: method}), seed)
    s.start_all()
    m = s.matches[team]
    s.run_until(lambda: m.idx >= K + RETRY_MAX + 6, what="the re-ask and after")
    kos = events(m, 'ko')
    if [(k['idx'], k['record']) for k in kos] != [(K, True), (K + 2, False)]:
        raise TestFail("KOs expected on moves %d (recorded) and %d (not recorded), got %s"
                       % (K, K + 2, [(k['idx'], k['record']) for k in kos]))
    T, N = kos[0]['target'], kos[0]['roll']
    lit = {e['idx']: e for e in events(m, 'lit')}
    # the model already checked that retry/retryn were unchanged on the KO frame and counted down at lits
    if lit[K + 1]['retryn'] != N - 1 or lit[K + 2]['retryn'] != N - 2:
        raise TestFail("count down after the 1-frame wrong: retryn %d, %d, expected %d, %d"
                       % (lit[K + 1]['retryn'], lit[K + 2]['retryn'], N - 1, N - 2))
    w = check_consequence(m, K, T, N, "R3")
    if w is None:
        raise TestFail("T never came back")
    if lit[w + 1]['retry'] != -1:
        raise TestFail("after T done cleanly pl_retry=%d" % lit[w + 1]['retry'])
    return "method=%s T=%d N=%d back at %d" % (method, T, N, w)


def r4(src, team, seed=4, K=6):
    """Let go for 2 frames while holding (after the OK): recorded like any KO when none is waiting."""
    s = Session(src, (team,), plan_at({K: 'letgo'}), seed)
    s.start_all()
    m = s.matches[team]
    s.run_until(lambda: len(events(m, 'ko')) > 0 and m.idx >= K + RETRY_MAX + 5, what="KO and what follows")
    ev = [e for e in m.events if e['kind'] in ('ok', 'ko') and e['idx'] == K]
    if [e['kind'] for e in ev] != ['ok', 'ko']:
        raise TestFail("on the let-go move expected an OK then a KO, got %s" % [e['kind'] for e in ev])
    if ev[1]['frame'] - ev[0]['frame'] != 2:
        raise TestFail("KO came %d frames after the OK, expected 2 (let go twice)" % (ev[1]['frame'] - ev[0]['frame']))
    ko = ev[1]
    if not ko.get('record'):
        raise TestFail("let-go KO not recorded")
    T, N = ko['target'], ko['roll']
    w = check_consequence(m, K, T, N, "R4")
    if w is None:
        raise TestFail("T never came back")
    return "T=%d N=%d back at %d" % (T, N, w)


def _waiting(m):
    return m.m_retry != -1 and m.m_n is not None and m.m_n >= 1


def r5(src, team, how):
    """With one waiting: F1/F6 twice, or fire during the round, gives pl_retry == -1."""
    other = 'B' if team == 'A' else 'A'
    key = KEY_F1 if team == 'A' else KEY_F6
    flag = {'restarted': False}

    def chooser(m, p):
        return 'slow' if (m.idx == 3 and not flag['restarted']) else 'good'

    s = Session(src, ('A', 'B'), chooser, seed=5)
    s.start_all()
    m, mo = s.matches[team], s.matches[other]
    s.run_until(lambda: m.idx >= 5 and _waiting(m), what="a waiting KO")
    before = m.p['pl_retry']
    if before == -1:
        raise TestFail("no KO waiting before the restart")
    other_retry = (mo.p['pl_retry'], mo.p['pl_retryn'])
    if how == 'key':
        s.step(key=key, manual=(team,))
        if m.p['pl_round'] != OVER:
            raise TestFail("first key press did not stop the round (round=%d)" % m.p['pl_round'])
        s.step(manual=(team,))
        s.step(manual=(team,))
        s.step(key=key, manual=(team,))
    else:
        s.step(manual=(team,))      # fire released for a frame (the bot's stick goes to centre; fine)
        s.step(fire=(team,), manual=(team,))
    p = m.p
    if p['pl_round'] != RUN:
        raise TestFail("round not running after the restart (round=%d)" % p['pl_round'])
    if p['pl_retry'] != -1:
        raise TestFail("after the restart (%s) pl_retry=%d, expected -1 (was %d)" % (how, p['pl_retry'], before))
    if p['pl_moves'] != ROUND_MOVES or p['pl_ok'] != 0 or p['pl_ko'] != 0:
        raise TestFail("restart not clean: moves=%d ok=%d ko=%d" % (p['pl_moves'], p['pl_ok'], p['pl_ko']))
    flag['restarted'] = True
    m.restart(p)
    # the other team went on playing: its own state is not touched by this team's key (model checks every frame)
    s.run_until(lambda: m.idx >= 12, what="12 moves of the new round")
    if events(m, 'ko'):
        raise TestFail("unexpected KO after the restart")
    return "retry %d -> -1; stayed -1 for 12 moves (%s); other team %s" % (before, how, other_retry)


def r6(src, rounds=30, seed=6, ko_rate=0.10):
    import random
    rng = random.Random(seed)

    def chooser(m, p):
        if rng.random() < ko_rate:
            return rng.choice(('slow', 'wrong', 'letgo'))
        return 'good'

    s = Session(src, ('A', 'B'), chooser, seed)
    s.start_all()
    all_rolls = {'A': [], 'B': []}
    totals = dict(ko=0, ok=0, checked=0, out_of_round=0)
    for r in range(rounds):
        s.run_until(lambda: all(m.p['pl_round'] == OVER for m in s.matches.values()), limit=60000,
                    what="end of round %d" % r)
        for t, m in s.matches.items():
            for (i, T, N) in m.records:
                w = check_consequence(m, i, T, N, "R6 team %s round %d" % (t, r))
                if w is None:
                    totals['out_of_round'] += 1
                else:
                    totals['checked'] += 1
            all_rolls[t] += [N for (_, _, N) in m.records]
            totals['ko'] += m.sum_ko
            totals['ok'] += m.sum_ok
        if r < rounds - 1:
            for t in s.matches:
                s.new_round(t)
    seen = set()
    for t in all_rolls:
        seen |= set(all_rolls[t])
    if not seen >= set(range(RETRY_MIN, RETRY_MAX + 1)) or not seen <= set(range(RETRY_MIN, RETRY_MAX + 1)):
        raise TestFail("rolls seen %s, expected exactly 3..11 all present" % sorted(seen))
    st = {t: dict(s.matches[t].stats) for t in s.matches}
    # rolls of the very last round are in m.rolls too; stats are for the last round only (restart resets events)
    return ("%d rounds x 2 teams, %d KOs, %d OKs; %d recorded KOs with the re-ask inside the round checked, %d fell "
            "outside; rolls seen %s (n=%d); branch stats (re-asks / delayed re-asks / cleared / records / re-records / ignored KOs) %s"
            % (rounds, totals['ko'], totals['ok'], totals['checked'], totals['out_of_round'], sorted(seen),
               sum(len(v) for v in all_rolls.values()), st))


# ------------------------------------------------------------------ runner
def tests():
    out = []
    for t in 'AB':
        out += [("R1[%s] too slow" % t, lambda src, t=t: r1(src, t)),
                ("R1b[%s] N-th target is T" % t, lambda src, t=t: r1b(src, t)),
                ("R2[%s] KO on the re-asked move" % t, lambda src, t=t: r2(src, t)),
                ("R3[%s] wrong direction while one waits (+1 frame no KO)" % t, lambda src, t=t: r3(src, t, 'wrong')),
                ("R3b[%s] too slow while one waits" % t, lambda src, t=t: r3(src, t, 'slow')),
                ("R3c[%s] let go while one waits" % t, lambda src, t=t: r3(src, t, 'letgo')),
                ("R4[%s] let go 2 frames after the OK" % t, lambda src, t=t: r4(src, t))]
    out += [("R5[A] F1 twice", lambda src: r5(src, 'A', 'key')),
            ("R5[B] F6 twice", lambda src: r5(src, 'B', 'key')),
            ("R5[A] fire during the round", lambda src: r5(src, 'A', 'fire')),
            ("R5[B] fire during the round", lambda src: r5(src, 'B', 'fire')),
            ("R6 statistics, 30 rounds x 2 teams", lambda src: r6(src))]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("-k", default="", help="only tests whose name contains this")
    args = ap.parse_args()
    bad = 0
    for name, fn in tests():
        if args.k and args.k not in name:
            continue
        try:
            detail = fn(args.source)
            print("PASS  %s%s" % (name, ("  - " + detail) if detail else ""))
        except TestFail as e:
            bad += 1
            print("FAIL  %s\n   %s" % (name, str(e).replace("\n", "\n   ")))
        except Exception:
            bad += 1
            print("ERROR %s\n%s" % (name, traceback.format_exc()))
        sys.stdout.flush()
    print("%s: %d failed" % ("FAILED" if bad else "ALL PASSED", bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
