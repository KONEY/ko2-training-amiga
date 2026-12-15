Implement changes from KO2_training.png, keeping these new guidelines.

NEW ARROW SYSTEM

A new arrow system is in place, now movements by the player are shown by arrow colors and positions requested/OK/KO are shown by BG color.

For bot teams, the mapping is as follows:

UP-LEFT,CENTER,DOWN-LEFT,DOWN-RIGHT are normal, default.

UP is arrow color for when the player goes UP and any other background is needed. This means the CENTRE icon should have this color when stick is not moved.

UP-RIGHT is background of required direction

LEFT is background for KO, note that the arrow also shows that player moved in that direction.

RIGHT same as above but for OK

DOWN is for when the player moves from a KO position to the required position (which was previously BG required state, and now the arrow also shows player moved there.

PLAYER HIGHSCORE

The result boxes have a new item: HIGHEST which shows the highest total so far for the relative player. Only updates after a round finishes and if the new score is higher that the current highest.
