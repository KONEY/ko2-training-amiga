# ko2-training-amiga
A tool for training joystick skills, mostly aimed at Kickoff 2 players

One or two players, PAL Amiga, Kickstart 1.2+. Run ko2training.exe from the
shell or boot from the .ADF. It takes over the hardware, like a game would.

- Team A is the joystick in port 2, Team B is port 1, same as Kick Off 2.
- The lit cell is where to move. Get there within 40 frames, then hold it
  until the next one lights up, after a random 2 to 50 frames.
- The pale cell is your stick, centre included. It covers the lit cell.
- Go straight there: on the way only the centre and the old direction are
  allowed. A wrong direction for 1 frame is forgiven, 2 in a row is a KO.
- OK: direction reached cleanly. KO: wrong direction, direction lost while
  holding it, or time out. TOTAL is OK minus KO.
- After a time out, release the stick to get the next direction.
- F1 switches Team A off and on, F2 Team B, keeping the score. Switch off a
  side nobody plays, or it collects KOs. A mouse in port 1 counts as a stick.
- Any fire button resets its own player. ESC quits.

BUILD: "make" writes build/ko2training.adf (needs vasmm68k_mot and python3).
The screen is gfx/background.png: edit it and run make again.
