Create an Amiga program, runs from shell but takes over the hardware. With an .ADF ready, like parent project joylag-tester.

The interface is drawn in the .png file, with the states highlighted for both player

The goal is to train one or two players (team A and team B) at changing joystick directions with precision, which means no other directions are triggered when moving from a state to the next.

The program will choose a random direction every random frames from a range of 2 to 50 and show it in the cornsel. 

The player should move and keep the joystick in that direction within 40 frames,  otherwise the training reset to center and chooses another direction. 

The player must move and keep in the displayed direcition until another direction in randomized. Then he has to move on that. If a movment is correct, a pointer to score is increased, if the movement is not correct, another is substractred from a separate counter. Then a global counter is calculated, with point OK minus points KO as total.

The movement randomized should match what is normally performable with a joystick, so the 4 directions plus diagonals. Fire buttons are not used in training but they trigger a complete reset for the corresponding player.

Make questions now, then make a preliminary version. We'll add more later.
