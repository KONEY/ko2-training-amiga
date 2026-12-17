# ko2-training-amiga
A tool for training joystick skills, mostly aimed at Kickoff 2 players

<img src="KO2_training_x2.png" width="640" alt="KO2 Training screen">

<img src="KO2_scoreboard_x2.png" width="640" alt="KO2 Training scoreboard page">

<img src="KO2_help_x2.png" width="640" alt="KO2 Training help page">

One or two players, PAL Amiga, Kickstart 1.2+. Run ko2training.exe from the
shell or boot from the .ADF. It takes over the hardware, like a game would.

- Three pages, HELP goes to the next one: help (shown at the start),
  training and scoreboard. While the training is not shown its rounds wait,
  and only HELP and ESC work. Back there, the grey cell gives you 40 frames
  again.
- The scoreboard lists every round played to the end, until you quit. When
  it is full the last one moves to the top and the others go.
- Team A is the joystick in port 2, Team B is port 1, same as Kick Off 2.
- Fire starts a round of 180 moves for its own side, or starts it again from
  zero. F1 (Team A) and F6 (Team B) stop a round, press again for a new one.
  When it is stopped or over, only these keys work. ESC quits.
- The grey cell is where to move, centre included. Get there within 40
  frames, then hold it until another one turns grey, after a random 2 to 50.
- The pink arrow is your stick, shown at any time. A short green flash is an
  OK, a red one is a KO.
- On the way you may pass the centre, the old position and those in between.
  Any other one for 1 frame is forgiven, 2 frames in a row are a KO.
- OK: position reached cleanly. KO: wrong direction, too slow or let go too
  early; the cell stays grey until you reach it, for no OK.
- Sounds from Kick Off 2: F1 / F6 start a round with a whistle, fire is a
  kick, three whistles end a round, with a cheer when it beats the HIGHEST.
  A KO hits the woodwork, an OK is a pass (F10 turns this one off and on).
  Team A plays on the left speaker, Team B on the right.
- A position you got a KO on is more likely to come back shortly after.
- TOTAL = OK - KO. HIGHEST = the best TOTAL of the rounds played to the end.

BUILD: "make" (needs vasmm68k_mot and python3). Screens: gfx/background.png,
gfx/scoreboard.png. Help text: src/help.txt.
Sounds: sfx/sounds (Kick Off 2's own).
Font: font8x8, public domain, by Daniel Hepper / Marcel Sondaar.

REMEMBER: KEEP THE REQUIRED POSITION UNTIL THE NEXT MOVE, ALSO AFTER AN OK!
