# ko2-training-amiga
A tool for training joystick skills, mostly aimed at Kickoff 2 players

<img src="KO2_training.png" width="640" alt="KO2 Training screen">

One or two players, PAL Amiga, Kickstart 1.2+. Run ko2training.exe from the
shell or boot from the .ADF. It takes over the hardware, like a game would.

- Team A is the joystick in port 2, Team B is port 1, same as Kick Off 2.
- Fire starts a 120 second round for its own side, or starts it again from
  zero. F1 (Team A) and F6 (Team B) stop a round, press again for a new one.
  When it is stopped or time is up, only these keys work. ESC quits.
- The lit cell is where to move, centre included. Get there within 40 frames,
  then hold it until another one lights up, after a random 2 to 50 frames.
- The pale cell is your stick. A green flash is an OK, a red one is a KO.
- On the way the centre, the old position and those in between are allowed;
  from the centre go straight there. Any other one for 1 frame is forgiven,
  2 frames in a row are a KO.
- OK: position reached cleanly. KO: wrong direction, too slow, or position
  lost while holding it (the next one lights up at once). TOTAL is OK - KO.

BUILD: "make" writes build/ko2training.adf (needs vasmm68k_mot and python3).
The screen is gfx/background.png: edit it and run make again.
