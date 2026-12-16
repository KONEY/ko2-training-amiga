#!/usr/bin/env python3
"""Pick the sound effects out of Kick Off 2's sample file (stdlib only).

Usage: sounds2raw.py sfx/sounds OUTDIR
Writes in OUTDIR:
  sounds.raw  the picked samples (signed 8 bit), one after the other, each
              padded with a 0 byte to an even length, for chip RAM
  sounds.i    four equates per sound: SND_<NAME>_OFF (byte offset in
              sounds.raw), _LEN (words), _PER (Paula period) and _DUR (playing
              time, in 1/256 of a PAL frame)

The file is big endian: a long L at offset 0; at offset L a word n (the number
of samples) and n longs, the offset from the start of the file of each sample
entry. An entry is a word period, a long length in bytes and the samples.
"""
import os
import struct
import sys

# name, sample index, what it is
PICKS = [
    ("KO", 8, "ball hitting the woodwork (Kick Off 2 plays it for posts and crossbar)"),
    ("OK", 9, "a pass"),
    ("KICK", 7, "a shot, the loudest kick"),
    ("WHISTLE", 16, "one referee whistle blow (full time in Kick Off 2 is three of them)"),
    ("RISE", 14, "crowd cheer rising"),
    ("FADE", 13, "crowd cheer fading"),
]

# These are played back to back in one sequence, and Paula does not latch the
# period of each sample: they must all share it
SEQUENCE = ("WHISTLE", "RISE", "FADE")

# A frame is 313 lines of 227 colour clocks = 71051 clocks, and Paula takes one
# byte every `period` clocks, so a sample plays for bytes * period / 71051 frames
FRAME_CLOCKS = 313 * 227


def fail(msg):
    sys.exit("sounds2raw: " + msg)


def entries(data):
    """-> list of (period, samples) for every entry of the file"""
    if len(data) < 6:
        fail("file too short")
    (table,) = struct.unpack(">L", data[:4])
    if table < 4 or table + 2 > len(data):
        fail("bad table offset %d" % table)
    (n,) = struct.unpack(">H", data[table:table + 2])
    if n != 18:
        fail("expected 18 samples, the file says %d" % n)
    if table + 2 + 4 * n > len(data):
        fail("offset table runs past the end of the file")
    out = []
    for i in range(n):
        (off,) = struct.unpack(">L", data[table + 2 + 4 * i:table + 6 + 4 * i])
        if off + 6 > len(data):
            fail("sample %d: entry at %d is past the end" % (i, off))
        period, length = struct.unpack(">HL", data[off:off + 6])
        if period == 0 or off + 6 + length > len(data):
            fail("sample %d: bad period %d or length %d" % (i, period, length))
        out.append((period, data[off + 6:off + 6 + length]))
    return out


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with open(sys.argv[1], "rb") as f:
        samples = entries(f.read())
    outdir = sys.argv[2]

    periods = {}
    raw = bytearray()
    lines = ["; made by tools/sounds2raw.py from sfx/sounds, do not edit",
             "; _OFF byte offset in sounds.raw, _LEN words, _PER Paula period,",
             "; _DUR playing time in 1/256 of a PAL frame"]
    for name, index, what in PICKS:
        period, data = samples[index]
        if len(data) & 1:
            data += b"\0"
        periods[name] = period
        dur = round(len(data) * period * 256 / FRAME_CLOCKS)
        lines += ["",
                  "; #%d: %s" % (index, what),
                  "SND_%s_OFF\tequ\t%d" % (name, len(raw)),
                  "SND_%s_LEN\tequ\t%d" % (name, len(data) // 2),
                  "SND_%s_PER\tequ\t%d" % (name, period),
                  "SND_%s_DUR\tequ\t%d" % (name, dur)]
        raw += data

    if len({periods[n] for n in SEQUENCE}) != 1:
        fail("%s must have the same period, they are %s"
             % (", ".join(SEQUENCE), ", ".join("%s=%d" % (n, periods[n]) for n in SEQUENCE)))

    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "sounds.raw"), "wb") as f:
        f.write(raw)
    with open(os.path.join(outdir, "sounds.i"), "w") as f:
        f.write("\n".join(lines) + "\n")


main()
