;==============================================================================
; KO2TRAINING - Amiga joystick precision trainer for two players
; by KONEY 2026
;
; Full hardware takeover, 320x256 PAL lowres, 4 bitplanes, OCS. Two sides
; (Team A on joystick port 2, Team B on port 1, as in Kick Off 2) each light a
; 3x3 grid cell and the player must reach it, hold it, and move on to the next
; one. The whole game runs inside the level 3 (VERTB) interrupt, once per
; frame per side; the main loop only waits for ESC. There are three pages, HELP goes
; to the next one: help (shown at the start, hires text under the lowres title bar),
; training, and the scoreboard with every round played to the end. While the training
; is not shown its rounds wait. Each side plays rounds of
; 180 moves: fire starts one for that side, F1 / F6 stop and start those of
; Team A / B. A position that gets a KO is asked again 3 to 11 moves later,
; until it is done without one.
;
; The sounds are Kick Off 2's own samples: F1 / F6 start a round with a whistle,
; fire is a kick, three whistles end a round (with a cheer when it beats the
; HIGHEST), a KO is the ball hitting the woodwork, an OK is a pass. Team A plays on
; the left speaker, Team B on the right. The player runs in the VBL interrupt, once per frame, with no audio
; interrupts: see `sounds`.
;
; Assemble: see Makefile. background.raw, palette.i, palette2.i and cellmask.raw are
; made from gfx/background.png by tools/png2planes.py, scoreboard.raw from
; gfx/scoreboard.png by the same; help.raw from src/help.txt by tools/help2planes.py;
; sounds.raw and sounds.i from sfx/sounds by tools/sounds2raw.py
;==============================================================================

; --- exec ---
_LVOSupervisor	equ	-30
_LVOForbid	equ	-132
_LVOPermit	equ	-138
_LVOCloseLibrary	equ	-414
_LVOOpenLibrary	equ	-552
AttnFlags		equ	296

; --- graphics ---
_LVOLoadView	equ	-222
_LVOWaitBlit	equ	-228
_LVOWaitTOF	equ	-270
_LVOOwnBlitter	equ	-456
_LVODisownBlitter	equ	-462
gb_ActiView	equ	34
gb_copinit	equ	38

; --- custom chips ---
CUSTOM		equ	$dff000
DMACONR		equ	$002
VPOSR		equ	$004
VHPOSR		equ	$006
JOY0DAT		equ	$00a
JOY1DAT		equ	$00c
POTGOR		equ	$016
INTENAR		equ	$01c
INTREQR		equ	$01e
COP1LC		equ	$080
COPJMP1		equ	$088
POTGO		equ	$034
DMACON		equ	$096
INTENA		equ	$09a
INTREQ		equ	$09c
SPR0POS		equ	$140
AUD0LC		equ	$0a0		; channel n is at AUD0LC+n*$10, with these inside it:
AUD_LC		equ	0		; .l address of the sample
AUD_LEN		equ	4		; .w length in words
AUD_PER		equ	6		; .w period
AUD_VOL		equ	8		; .w volume 0-64
AUD_STEP		equ	$10

; --- CIA ---
CIAA_PRA		equ	$bfe001
CIAA_SDR		equ	$bfec01
CIAA_ICR		equ	$bfed01
CIAA_CRA		equ	$bfee01
CIAB_PRB		equ	$bfd100

KEY_ESC		equ	$45
KEY_F1		equ	$50
KEY_F6		equ	$55
KEY_F10		equ	$59
KEY_HELP		equ	$5f

; --- pages, in the order of the HELP key ---
PG_GAME		equ	0
PG_SCORE		equ	1
PG_HELP		equ	2

; --- rules (tune here) ---
REACH_FRAMES	equ	40		; frames to reach a lit cell
HOLD_MIN		equ	2		; random hold time, and pause before the first one, in frames
HOLD_MAX		equ	50
WRONG_FRAMES	equ	2		; frames in a row on a wrong direction = KO (1 = no tolerance)
SCORE_MAX		equ	9999		; OK and KO stop here
ROUND_MOVES	equ	180		; length of a round: how many times a cell lights up
FLASH_FRAMES	equ	2		; how long a cell shows an OK or a KO, then its colour comes back
RETRY_MIN		equ	3		; a position that got a KO is asked again after this many
RETRY_MAX		equ	11		; to this many more moves, at random
VOL_KO		equ	64		; volumes of the sounds, 0-64
VOL_OK		equ	40		; (a sequence plays at the volume of its first sample)
VOL_KICK		equ	64
VOL_WHISTLE	equ	64

CENTRE		equ	8		; direction 8 = stick centred

ST_PAUSE		equ	0		; start of a round, nothing to reach yet
ST_MOVE		equ	1
ST_HOLD		equ	2

RD_WAIT		equ	0		; stopped, fire starts the round
RD_RUN		equ	1
RD_OVER		equ	2		; all moves done or stopped by key, only F1 / F6 start another one

; --- sound channels ---
CH_IDLE		equ	0		; looping the silent word
CH_CUT		equ	1		; DMA off for this frame, the new sound starts in the next one
CH_PLAY		equ	2		; a sample is playing, nothing queued after it yet
CH_QUEUED		equ	3		; the one after it (or the silence) is queued

; --- screen ---
SCR_W		equ	40		; bytes per line
PLSIZE		equ	SCR_W*256
GRID_Y_A		equ	106		; first line of the grid cells of Team A
GRID_Y_B		equ	105		; and of Team B, one higher
CELL_H		equ	15		; lines in a grid cell
NUM_CELLS		equ	5		; digit cells per counter
NUM_PITCH		equ	7		; pixels between digit cells
NUM_H		equ	7		; lines in a digit
GL_MINUS		equ	10		; glyph indexes after the digits
GL_BLANK		equ	11

; --- scoreboard page ---
SC_ROWS		equ	21		; rows in a table
SC_Y		equ	56		; first line of the first one
SC_PITCH		equ	9		; lines from one to the next
SC_W_CLR		equ	16		; bytes per line to wipe: the inside of the plate
SC_MAX		equ	999		; the round number stops here
SC_X_NO		equ	0		; x of the columns from pl_scx: round,
SC_X_OK		equ	30		; OK,
SC_X_KO		equ	58		; KO
SC_X_TOTAL	equ	88		; and TOTAL

; --- help page ---
HLP_SIZE		equ	231*80		; one hires plane, from screen line 25 down

COL_BLUE		equ	8
COL_YELLOW	equ	9
COL_STICK		equ	5		; pink: the arrow under the stick
COL_REQ		equ	10		; grey: the cell to reach
COL_OK		equ	13		; #0F0 and #F00 from the title bar down, see the copper list
COL_KO		equ	14

NO_BEST		equ	-32768		; pl_best before the first round is over

; --- player structure ---
pl_joy		equ	0		; .w JOYxDAT offset
pl_fire1		equ	2		; .w CIA-A PRA bit, 0 = pressed
pl_fire2		equ	4		; .w POTGOR bit, 0 = pressed
pl_grid		equ	6		; .w plane offset of the word holding the top-left cell
pl_shift		equ	8		; .w x & 15 of the grid
pl_numx		equ	10		; .w x of the first counter cell
pl_masks		equ	12		; .l cell masks of this team (per cell: background, then arrow)
pl_unlit		equ	16		; .w background of a cell at rest (its arrow is the other one of the two)
pl_state		equ	18		; .w ST_xxx
pl_target		equ	20		; .w position to reach, grey (8 = centre)
pl_way		equ	22		; .w set of positions allowed on the way there
pl_timer		equ	24		; .w frames left in this state
pl_wrong		equ	26		; .w frames in a row in a wrong position
pl_clean		equ	28		; .w 1 = nothing scored yet on this move, 0 = OK scored, -1 = KO scored
pl_ok		equ	30		; .w
pl_ko		equ	32		; .w
pl_dirty		equ	34		; .w numbers need redrawing
pl_stick		equ	36		; .w direction of the stick in this frame
pl_last		equ	38		; .w the last one that was lit (at first the centre)
pl_round		equ	40		; .w RD_xxx
pl_moves		equ	42		; .w moves still to come in the round, without the one now lit
pl_fire		equ	44		; .w 1 = fire was down in the frame before
pl_flash		equ	46		; .w frames left of the OK / KO flash
pl_flcell		equ	48		; .w its cell
pl_flcol		equ	50		; .w its colour
pl_cells		equ	52		; 9 x .b colour of each cell as it is on screen now, + 1 pad byte
pl_arrows		equ	62		; 9 x .b colour of the arrow of each cell as it is on screen now, + 1 pad byte
pl_best		equ	72		; .w highest TOTAL of a finished round, NO_BEST = none yet
pl_retry		equ	74		; .w position that got a KO and will be asked again, -1 = none
pl_retryn		equ	76		; .w moves to come before it is, -1 = it is the one lit now
pl_fxch		equ	78		; .l channel of the OK / KO sounds
pl_refch		equ	82		; .l channel of the whistles and the crowd
pl_scx		equ	86		; .w x of the first digit cell on the scoreboard
pl_sno		equ	88		; .w rounds completed so far, stops at SC_MAX
pl_sok		equ	90		; .w OK of the newest of them
pl_sko		equ	92		; .w and its KO
pl_kok		equ	94		; .w OK of the one before it
pl_kko		equ	96		; .w and its KO
pl_srow		equ	98		; .w next free row of the scoreboard, SC_ROWS = full
pl_swipe		equ	100		; .w rows still to wipe
pl_stodo		equ	102		; .w rows still to draw, 0-2
pl_SIZE		equ	104

; --- sound channel structure: one for each of the four Paula channels ---
ch_regs		equ	0		; .l address of its AUDxLC
ch_bit		equ	4		; .w its bit in DMACON
ch_new		equ	6		; .l sequence asked for in this frame, 0 = none
ch_seq		equ	10		; .l next entries of the sequence playing (pointer into the list)
ch_left		equ	14		; .l time left of the sample now playing, 1/256 of a frame
ch_next		equ	18		; .l descriptor queued to follow it, 0 = silence
ch_state		equ	22		; .w CH_xxx
ch_SIZE		equ	24

; --- sample descriptor ---
sd_ptr		equ	0		; .l the samples, in chip RAM
sd_len		equ	4		; .w length in words
sd_per		equ	6		; .w period
sd_vol		equ	8		; .w volume
sd_dur		equ	10		; .l playing time, 1/256 of a frame

	include	"sounds.i"

	section	code,code

;------------------------------------------------------------------------------
start:
	; the beam position at launch is the only entropy there is
	lea	CUSTOM,a6
	move.l	VPOSR(a6),d0
	swap	d0
	or.l	#1,d0
	move.l	d0,seed

	move.l	4.w,a6
	move.l	a6,execbase

	lea	gfxname(pc),a1
	moveq	#0,d0
	jsr	_LVOOpenLibrary(a6)
	move.l	d0,gfxbase
	beq	nogfx

	; VBR (68010+)
	move.l	execbase,a6
	moveq	#0,d0
	btst	#0,AttnFlags+1(a6)
	beq.s	.novbr
	lea	getvbr(pc),a5
	jsr	_LVOSupervisor(a6)
.novbr:	move.l	d0,vbrbase

	; ---- take over ----
	move.l	gfxbase,a6
	move.l	gb_ActiView(a6),oldview
	sub.l	a1,a1
	jsr	_LVOLoadView(a6)
	jsr	_LVOWaitTOF(a6)
	jsr	_LVOWaitTOF(a6)
	jsr	_LVOOwnBlitter(a6)
	jsr	_LVOWaitBlit(a6)
	move.l	execbase,a6
	jsr	_LVOForbid(a6)

	lea	CUSTOM,a6
	move.w	DMACONR(a6),olddma
	move.w	INTENAR(a6),oldint
	move.w	#$7fff,INTENA(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	bsr	waitvb
	move.w	#$7fff,DMACON(a6)

	; floppy motors off (drive light would otherwise stay on)
	or.b	#$f8,CIAB_PRB
	and.b	#$87,CIAB_PRB
	or.b	#$78,CIAB_PRB

	; kill sprites
	lea	SPR0POS(a6),a0
	moveq	#8*2-1,d0
.spr:	clr.l	(a0)+
	dbf	d0,.spr

	; POTGO: drive the POTGOR button pins so the second fire buttons can be read
	move.w	#$ff00,POTGO(a6)

	; sound: every channel plays the silent word in a loop, the volume is 0 until
	; something is asked for
	lea	chan0,a0
	moveq	#4-1,d1
.aud:	move.l	ch_regs(a0),a1
	move.l	#silence,AUD_LC(a1)
	move.w	#1,AUD_LEN(a1)
	move.w	#1193,AUD_PER(a1)
	move.w	#0,AUD_VOL(a1)
	lea	ch_SIZE(a0),a0
	dbf	d1,.aud

	; bitplane pointers into the copperlists
	move.l	#PLSIZE,d1
	lea	cop_bpl,a0
	move.l	#background,d0
	moveq	#4-1,d2
	bsr	setbpl
	lea	copscore_bpl,a0
	move.l	#scoreboard,d0
	moveq	#4-1,d2
	bsr	setbpl
	lea	cophelp_bpl,a0		; its title bar is the one of the game page
	move.l	#background,d0
	moveq	#4-1,d2
	bsr	setbpl
	move.l	#HLP_SIZE,d1
	lea	cophelp_txt,a0
	move.l	#help,d0
	moveq	#3-1,d2
	bsr	setbpl

	; mix the seed
	moveq	#16-1,d7
.mix:	bsr	random
	dbf	d7,.mix

	; the game page before it is ever shown: only the numbers, nothing is lit (the
	; stick shows from the first frame of it)
	lea	playerA,a5
	bsr	numbers
	lea	playerB,a5
	bsr	numbers

	move.l	vbrbase,a0
	move.l	$6c(a0),oldvec
	move.l	#vblirq,$6c(a0)

	move.l	#cophelp,COP1LC(a6)	; page is PG_HELP
	move.w	d0,COPJMP1(a6)
	move.w	#$838f,DMACON(a6)	; SET|DMAEN|BPLEN|COPEN|AUD3-AUD0
	move.w	#$c020,INTENA(a6)	; SET|INTEN|VERTB

;------------------------------------------------------------------------------
mainloop:
	tst.w	quitflag
	beq.s	mainloop

;------------------------------------------------------------------------------
exit:
	lea	CUSTOM,a6
	move.w	#$7fff,INTENA(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	bsr	waitvb
	move.w	#$7fff,DMACON(a6)
	move.w	#0,AUD0LC+0*AUD_STEP+AUD_VOL(a6)	; the volumes stay where they are otherwise
	move.w	#0,AUD0LC+1*AUD_STEP+AUD_VOL(a6)
	move.w	#0,AUD0LC+2*AUD_STEP+AUD_VOL(a6)
	move.w	#0,AUD0LC+3*AUD_STEP+AUD_VOL(a6)

	move.l	vbrbase,a0
	move.l	oldvec,$6c(a0)

	move.l	gfxbase,a0
	move.l	gb_copinit(a0),COP1LC(a6)
	move.w	d0,COPJMP1(a6)
	move.w	olddma,d0
	or.w	#$8000,d0
	move.w	d0,DMACON(a6)
	move.w	oldint,d0
	or.w	#$c000,d0
	move.w	d0,INTENA(a6)

	move.l	execbase,a6
	jsr	_LVOPermit(a6)

	move.l	gfxbase,a6
	move.l	oldview,a1
	jsr	_LVOLoadView(a6)
	jsr	_LVOWaitTOF(a6)
	jsr	_LVOWaitTOF(a6)
	jsr	_LVODisownBlitter(a6)

	move.l	execbase,a6
	move.l	gfxbase,a1
	jsr	_LVOCloseLibrary(a6)
nogfx:
	moveq	#0,d0
	rts

; a0 = pointer moves in a copperlist, d0.l = first plane, d1.l = bytes from one plane to
; the next, d2.w = planes - 1. Keeps d1
setbpl:
	move.w	d0,6(a0)
	swap	d0
	move.w	d0,2(a0)
	swap	d0
	add.l	d1,d0
	addq.l	#8,a0
	dbf	d2,setbpl
	rts

; supervisor: d0 = VBR
getvbr:	dc.w	$4e7a,$0801		; movec vbr,d0
	rte

; wait for start of vertical blank (line 0..)
waitvb:
.w1:	move.l	4(a6),d0		; VPOSR+VHPOSR
	and.l	#$1ff00,d0
	cmp.l	#$00100,d0		; line 1 (exists on PAL and NTSC)
	bne.s	.w1
.w2:	move.l	4(a6),d0
	and.l	#$1ff00,d0
	cmp.l	#$00100,d0
	beq.s	.w2
	rts

;------------------------------------------------------------------------------
; Level 3 interrupt: keyboard + both players, once per frame. The players wait while
; their page is not shown
;------------------------------------------------------------------------------
vblirq:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	btst	#5,INTREQR+1(a6)
	beq.s	.out

	move.w	page,-(sp)
	bsr	keyboard
	bsr	random			; one step per frame: the players' timing shapes the sequence
	move.w	(sp)+,d0		; HELP shows a page from the next frame on, so the players
	or.w	page,d0			; also wait in the frame that brings theirs back
	bne.s	.hidden			; not PG_GAME, before or now
	lea	playerA,a5
	bsr	doplayer
	lea	playerB,a5
	bsr	doplayer
	bra.s	.sound
.hidden:	lea	playerA,a5		; only the fire buttons: one that is held when the page comes
	bsr	readstick		; back is not a new press
	move.w	d1,pl_fire(a5)
	lea	playerB,a5
	bsr	readstick
	move.w	d1,pl_fire(a5)
.sound:	bsr	sounds			; after both players have asked for theirs
	; the numbers are below the grids, so they can wait until both grids are done
	lea	playerA,a5
	bsr	numbers
	lea	playerB,a5
	bsr	numbers
	bsr	score			; last: nobody sees it late

.out:	move.w	#$0070,INTREQ(a6)
	move.w	#$0070,INTREQ(a6)
	movem.l	(sp)+,d0-d7/a0-a6
	rte

; ESC quits, HELP shows the next page. The others work on the game page only: F1 / F6
; stop and start the rounds of Team A / Team B (the same keys as in Kick Off 2), F10
; turns the OK sound off and on
keyboard:
	move.b	CIAA_ICR,d0		; read clears flags
	btst	#3,d0
	beq	.nokey
	move.b	CIAA_SDR,d0
	bset	#6,CIAA_CRA		; SP output = handshake low
	moveq	#3-1,d2			; >= 85us: wait 3 raster lines
.hs:	move.b	VHPOSR(a6),d1
.hs1:	cmp.b	VHPOSR(a6),d1
	beq.s	.hs1
	dbf	d2,.hs
	bclr	#6,CIAA_CRA
	not.b	d0
	ror.b	#1,d0
	bmi	.nokey			; key up
	cmp.b	#KEY_ESC,d0
	bne.s	.help
	move.w	#1,quitflag
	rts
.help:	cmp.b	#KEY_HELP,d0
	bne.s	.game
	move.w	page,d0
	addq.w	#1,d0
	cmp.w	#PG_HELP,d0
	bls.s	.page
	moveq	#PG_GAME,d0		; after the last one
.page:	move.w	d0,page
	add.w	d0,d0
	add.w	d0,d0
	lea	coplists(pc),a0
	move.l	0(a0,d0.w),COP1LC(a6)	; the copper takes it at the start of the next frame
	tst.w	d0
	bne.s	.nokey			; not PG_GAME
	lea	playerA,a5
	bsr	resume
	lea	playerB,a5
	bra	resume
.game:	tst.w	page
	bne.s	.nokey			; not PG_GAME
	cmp.b	#KEY_F10,d0
	bne.s	.f1
	eor.w	#1,oksound
	beq.s	.nokey			; off now
	lea	seq_ok,a0		; on again: both sides hear it is back
	lea	chan0,a1
	bsr	sound
	lea	chan1,a1
	bra	sound
.f1:	lea	playerA,a5
	cmp.b	#KEY_F1,d0
	beq.s	roundkey
	lea	playerB,a5
	cmp.b	#KEY_F6,d0
	beq.s	roundkey
.nokey:	rts

; The first press stops a round that is running: its score and moves stay on screen.
; The next one starts a new round, as it does for any side that is not running, with
; the referee's whistle (fire starts one with a kick instead, see doplayer)
roundkey:
	cmp.w	#RD_RUN,pl_round(a5)
	bne.s	.new
	move.w	#RD_OVER,pl_round(a5)
	rts
.new:	bsr	newround
	lea	seq_start,a0		; one whistle
	move.l	pl_refch(a5),a1
	bra	sound

;------------------------------------------------------------------------------
; Random numbers (xorshift32). random and friends trash d0/d1 only.
;------------------------------------------------------------------------------
; -> d0.l
random:
	move.l	seed,d0
	move.l	d0,d1
	lsl.l	#8,d1			; x << 13 (immediate counts stop at 8)
	lsl.l	#5,d1
	eor.l	d1,d0
	move.l	d0,d1
	lsr.l	#8,d1			; x >> 17
	lsr.l	#8,d1
	lsr.l	#1,d1
	eor.l	d1,d0
	move.l	d0,d1
	lsl.l	#5,d1
	eor.l	d1,d0
	move.l	d0,seed
	rts

; d0.w = n -> d0.l = 0..n-1 (high word of a random 16 bit number * n)
rndrange:
	move.w	d0,-(sp)
	bsr	random
	swap	d0
	mulu	(sp)+,d0
	clr.w	d0
	swap	d0
	rts

; -> d0.w = HOLD_MIN..HOLD_MAX
rndhold:
	moveq	#HOLD_MAX-HOLD_MIN+1,d0
	bsr	rndrange
	add.w	#HOLD_MIN,d0
	rts

;------------------------------------------------------------------------------
; One side, one frame. a5 = player, a6 = CUSTOM.
;------------------------------------------------------------------------------
doplayer:
	bsr	readstick		; d0 = direction, d1 = fire
	move.w	d0,pl_stick(a5)
	move.w	pl_fire(a5),d2
	move.w	d1,pl_fire(a5)
	tst.w	d1
	beq.s	.nofire
	tst.w	d2
	bne.s	.nofire
	lea	seq_kick,a0		; fire has just been pressed: a kick, whatever it does
	move.l	pl_fxch(a5),a1
	bsr	sound
	cmp.w	#RD_OVER,pl_round(a5)
	beq	show			; the round is over: only F1 / F6 go on from here
	bsr	newround
	bra	show
.nofire:
	move.w	pl_round(a5),d2
	beq	show			; RD_WAIT
	subq.w	#RD_OVER,d2
	beq	show			; the round is over: only F1 / F6 go on from here

	move.w	pl_state(a5),d2
	beq.s	.pause
	subq.w	#ST_MOVE,d2
	beq.s	.move
	bra	.hold

	; PAUSE: a random wait before the first one of a round, wherever the stick is
.pause:	subq.w	#1,pl_timer(a5)
	bne	show

	; The next one lights up and takes one move. When there are none left the round is
	; over
.next:	tst.w	pl_moves(a5)
	beq.s	.over
	subq.w	#1,pl_moves(a5)
	move.w	#1,pl_dirty(a5)
	bsr	newtarget
	bra	show
.over:	move.w	#RD_OVER,pl_round(a5)
	bsr	record			; for the scoreboard
	lea	seq_end,a0		; three whistles
	move.w	pl_ok(a5),d0		; a round that has played all its moves: is it the best?
	sub.w	pl_ko(a5),d0
	cmp.w	pl_best(a5),d0
	ble.s	.nobest
	cmp.w	#NO_BEST,pl_best(a5)
	beq.s	.first			; the first HIGHEST: no cheer, there was nothing to beat
	lea	seq_best,a0		; whistles and the crowd
.first:	move.w	d0,pl_best(a5)
	move.w	#1,pl_dirty(a5)
.nobest:	move.l	pl_refch(a5),a1
	bsr	sound
	bra	show

	; MOVE: reach the lit cell before the time is up. After a KO it stays lit, and
	; nothing else counts, until it is reached: that scores nothing
.move:	cmp.w	pl_target(a5),d0
	bne.s	.m2
	tst.w	pl_clean(a5)
	ble.s	.m1
	clr.w	pl_clean(a5)
	bsr	addok
.m1:	clr.w	pl_wrong(a5)
	move.w	#ST_HOLD,pl_state(a5)
	bsr	rndhold
	move.w	d0,pl_timer(a5)
	bra	show
.m2:	tst.w	pl_clean(a5)
	bmi	show
	move.w	pl_way(a5),d1
	btst	d0,d1
	bne.s	.m3
	bsr	wrongdir
	bra.s	.m4
.m3:	clr.w	pl_wrong(a5)
.m4:	subq.w	#1,pl_timer(a5)
	bne	show
	bsr	addko			; too slow
	bra	show

	; HOLD: stay on it until the timer runs out, then the next one comes. Losing it is
	; a KO (only one per move), and it has to be reached again
.hold:	cmp.w	pl_target(a5),d0
	bne.s	.h2
	clr.w	pl_wrong(a5)
	subq.w	#1,pl_timer(a5)
	bne	show
	bra	.next
.h2:	bsr	wrongdir		; adds the KO
	tst.w	pl_clean(a5)
	bpl	show
	move.w	#ST_MOVE,pl_state(a5)
	bra	show

;------------------------------------------------------------------------------
; -> d0.w = direction 0-8, d1.w = 1 if a fire button is down
; Joystick bits: right = 1, left = 9, down = 0 xor 1, up = 8 xor 9; the word
; is folded to a 4 bit index of those four lines.
;------------------------------------------------------------------------------
readstick:
	move.w	POTGOR(a6),d2
	moveq	#0,d0
	move.w	pl_joy(a5),d0
	move.w	0(a6,d0.w),d0
	and.w	#$0303,d0
	move.w	d0,d1
	lsr.w	#6,d1
	or.w	d1,d0
	and.w	#15,d0
	move.b	stickdir(pc,d0.w),d0
	moveq	#0,d1
	move.w	pl_fire1(a5),d3
	btst	d3,CIAA_PRA
	beq.s	.fire
	move.w	pl_fire2(a5),d3
	btst	d3,d2
	bne.s	.nofire
.fire:	moveq	#1,d1
.nofire:
	rts

; Kick Off 2's own table; impossible combinations read as centre
stickdir:	dc.b	8,4,3,2,0,8,8,1,7,8,8,8,6,5,8,8

;------------------------------------------------------------------------------
; State helpers (a5 = player)
;------------------------------------------------------------------------------
; Light a random position, centre included. Never the one that was lit before, not
; even across rounds (nothing clears pl_last), nor the one where the stick is. In a
; round these are the same one, pl_target too, because it has just been held; before
; the first one pl_target is the centre, which so never comes first. When the moves
; of a position that got a KO have passed, that one comes instead (see addko), unless
; it is one that can't come: then after one more
newtarget:
	moveq	#0,d2			; d2 = set of those that can't come
	move.w	pl_last(a5),d0
	bset	d0,d2
	move.w	pl_stick(a5),d1
	bset	d1,d2
	move.w	pl_target(a5),d0
	bset	d0,d2

	move.w	pl_retry(a5),d3
	bmi.s	.rand			; no KO to ask again
	move.w	pl_retryn(a5),d0
	bmi.s	.done			; it was the one before, and with no KO: done with it
	beq.s	.again
	subq.w	#1,pl_retryn(a5)	; one move less to wait
	bra.s	.rand
.again:	btst	d3,d2
	bne.s	.rand			; it is the one where the stick is: one more move first
	move.w	#-1,pl_retryn(a5)	; it is lit again now
	bra.s	.got
.done:	move.w	#-1,pl_retry(a5)

.rand:	moveq	#9,d0			; how many can?
	moveq	#9-1,d3
.each:	btst	d3,d2
	beq.s	.can
	subq.w	#1,d0
.can:	dbf	d3,.each
	bsr	rndrange		; keeps d2
	moveq	#-1,d3			; take the d0-th of them, from 0
.find:	addq.w	#1,d3
	btst	d3,d2
	bne.s	.find
	dbf	d0,.find
.got:	move.w	d3,pl_last(a5)

	cmp.w	pl_flcell(a5),d3	; a flash must never hide a new one
	bne.s	.noflash
	clr.w	pl_flash(a5)
.noflash:
	move.w	d3,pl_target(a5)
	move.w	#1,pl_clean(a5)

; The move to the position d3.w starts now, from where the stick is (pl_stick).
; Allowed on the way: the centre, the position where the stick is now and those
; between it and the new one. From the centre there is nothing to add
startmove:
	move.w	#1<<CENTRE,d2
	move.w	pl_stick(a5),d1
	cmp.w	#CENTRE,d1
	beq.s	.way
	moveq	#1,d0
	and.w	d1,d0
	addq.w	#8,d0			; to the centre: 8 = from a straight one, 9 = from a diagonal
	cmp.w	#CENTRE,d3
	beq.s	.set
	move.w	d3,d0
	sub.w	d1,d0
	and.w	#7,d0			; clockwise steps to the new direction
.set:	move.b	onway(pc,d0.w),d0
	rol.b	d1,d0			; count them from the old direction
	or.b	d0,d2
.way:	move.w	d2,pl_way(a5)

	move.w	#REACH_FRAMES,pl_timer(a5)
	clr.w	pl_wrong(a5)
	move.w	#ST_MOVE,pl_state(a5)
	rts

; Allowed on the way for 0 to 7 steps: the old direction (bit 0) and those between
; the two, the shorter way round. Opposite directions (4) have none in between.
onway:	dc.b	0,%00000001,%00000011,%00000111,%00000001,%11000001,%10000001,%00000001
; The same to the centre: a lever that leaves a diagonal opens one switch first, so
; its two halves are in between
	dc.b	%00000001,%10000011

; The game page is back: the lit move of a round that is running starts over, because
; the stick can be anywhere by now. pl_clean stays, so an OK or a KO that it has
; already scored is not scored again, and it is still the same move of the round
resume:
	cmp.w	#RD_RUN,pl_round(a5)
	bne.s	.rts
	tst.w	pl_state(a5)
	beq.s	.rts			; ST_PAUSE: nothing is lit, the wait just goes on
	bsr	readstick
	move.w	d0,pl_stick(a5)
	move.w	pl_target(a5),d3
	bsr	startmove
	addq.w	#1,pl_timer(a5)		; the page shows from the next frame: all of them are seen
.rts:	rts

; a new round from zero: a random pause, then the first one lights up. pl_last and
; pl_fire stay as they are
newround:
	move.w	#RD_RUN,pl_round(a5)
	move.w	#ROUND_MOVES,pl_moves(a5)
	clr.w	pl_ok(a5)
	clr.w	pl_ko(a5)
	clr.w	pl_wrong(a5)
	clr.w	pl_clean(a5)
	clr.w	pl_flash(a5)
	move.w	#-1,pl_retry(a5)	; a KO of the round before is not asked again
	move.w	#1,pl_dirty(a5)
	move.w	#CENTRE,pl_target(a5)	; not lit: just no old one to come from
	move.w	#ST_PAUSE,pl_state(a5)
	bsr	rndhold
	move.w	d0,pl_timer(a5)
	rts

; one wrong frame; the KO comes only on the frame that reaches the limit
wrongdir:
	addq.w	#1,pl_wrong(a5)
	cmp.w	#WRONG_FRAMES,pl_wrong(a5)
	bne.s	.rts
	bra.s	addko
.rts:	rts

; d0.w = colour: the cell where the stick is shows it for a while
flash:
	move.w	d0,pl_flcol(a5)
	move.w	pl_stick(a5),pl_flcell(a5)
	move.w	#FLASH_FRAMES,pl_flash(a5)
	rts

addok:
	moveq	#COL_OK,d0
	bsr	flash
	tst.w	oksound			; F10 can turn this one off
	beq.s	.mute
	lea	seq_ok,a0
	move.l	pl_fxch(a5),a1
	bsr	sound
.mute:	cmp.w	#SCORE_MAX,pl_ok(a5)
	bhs.s	.max
	addq.w	#1,pl_ok(a5)
.max:	move.w	#1,pl_dirty(a5)
	rts

; only the first KO of a move counts. Its position will be asked again after
; RETRY_MIN to RETRY_MAX more moves, whatever happens in them: then newtarget lights it,
; and if it gets a KO again it is put back the same way. A KO while another one is
; waiting is not kept
addko:
	tst.w	pl_clean(a5)
	bmi.s	.rts
	lea	seq_ko,a0		; only a KO that counts hits the woodwork
	move.l	pl_fxch(a5),a1
	bsr	sound
	moveq	#COL_KO,d0
	bsr	flash
	move.w	#-1,pl_clean(a5)
	cmp.w	#SCORE_MAX,pl_ko(a5)
	bhs.s	.max
	addq.w	#1,pl_ko(a5)
.max:	move.w	#1,pl_dirty(a5)
	tst.w	pl_retry(a5)
	bmi.s	.keep			; none waiting
	tst.w	pl_retryn(a5)
	bpl.s	.rts			; another one is waiting for its turn
.keep:	move.w	pl_target(a5),pl_retry(a5)	; none, or this is the one asked again
	moveq	#RETRY_MAX-RETRY_MIN+1,d0
	bsr	rndrange
	add.w	#RETRY_MIN,d0
	move.w	d0,pl_retryn(a5)
.rts:	rts

;------------------------------------------------------------------------------
; Sound
;------------------------------------------------------------------------------
; Every channel always runs with its DMA on. When it has nothing to play it loops
; the one silent word `silence` (LEN = 1). Paula reloads AUDxLC / AUDxLEN at the end
; of every pass, so a sample whose LC / LEN are written starts within one silent
; word. One frame later, when it has certainly been latched, the follower (the next
; sample of the sequence, or the silence) is written, and it plays when the current
; one ends: so a sequence is gapless without any audio interrupt. The period and
; the volume are not latched, they would change the sample that is playing, so
; they are written once, at the start of a sequence (which is why the whistles, the
; rise and the fade share a period, and a sequence has the volume of its first
; sample). ch_left counts down the playing time, to know when the queued sample has
; begun and the next one can be queued.
; A new sound on a channel that is busy has to cut it: Paula needs the DMA of the
; channel off for a moment to drop the sample it is playing, so this frame it is
; switched off and the new sound starts, with the DMA on, in the next one.

; a0 = sequence (a list of sample descriptors ending with 0), a1 = channel.
; The game logic calls this, only `sounds` touches the hardware. Keeps all registers
sound:	move.l	a0,ch_new(a1)
	rts

; Once per frame, after the players. a6 = CUSTOM
sounds:
	lea	chan0,a1
	moveq	#4-1,d2
.chan:	move.l	ch_new(a1),d0
	beq.s	.old
	clr.l	ch_new(a1)
	move.l	d0,ch_seq(a1)
	tst.w	ch_state(a1)		; CH_IDLE
	beq.s	.start
	move.w	ch_bit(a1),DMACON(a6)	; cut the one that plays, no SET bit: off
	move.w	#CH_CUT,ch_state(a1)
	bra	.next

.old:	move.w	ch_state(a1),d0
	beq	.next			; CH_IDLE
	subq.w	#CH_CUT,d0
	beq.s	.start			; the DMA was off, the new one starts now
	subq.w	#CH_PLAY-CH_CUT,d0
	bne.s	.queued

	; CH_PLAY: queue what comes after it, the next of the sequence or the silence
	move.l	ch_regs(a1),a2
	move.l	ch_seq(a1),a0
	move.l	(a0)+,d0
	beq.s	.silent
	move.l	d0,a3
	move.l	sd_ptr(a3),AUD_LC(a2)
	move.w	sd_len(a3),AUD_LEN(a2)
	move.l	d0,ch_next(a1)
	move.l	a0,ch_seq(a1)		; past the one queued
	bra.s	.queue
.silent:	move.l	#silence,AUD_LC(a2)	; the end: ch_seq stays, nothing more is read
	move.w	#1,AUD_LEN(a2)
	clr.l	ch_next(a1)
.queue:	move.w	#CH_QUEUED,ch_state(a1)

.queued:	sub.l	#256,ch_left(a1)	; one more frame played
	bgt.s	.next
	; the one that was playing has ended, the queued one is playing now
	move.l	ch_next(a1),d0
	bne.s	.go
	clr.w	ch_state(a1)		; CH_IDLE: it is the silence
	bra.s	.next
.go:	move.l	d0,a3
	move.l	sd_dur(a3),d0
	add.l	d0,ch_left(a1)		; what is left over is part of the new one
	move.w	#CH_PLAY,ch_state(a1)
	bra.s	.next

	; start the first sample of the sequence: its LC / LEN go in while the channel
	; loops the silence, or while its DMA is off after a cut
.start:	move.l	ch_regs(a1),a2
	move.l	ch_seq(a1),a0
	move.l	(a0)+,d0		; never 0: a sequence has at least one sample
	move.l	a0,ch_seq(a1)
	move.l	d0,a3
	move.l	sd_ptr(a3),AUD_LC(a2)
	move.w	sd_len(a3),AUD_LEN(a2)
	move.w	sd_per(a3),AUD_PER(a2)
	move.w	sd_vol(a3),AUD_VOL(a2)
	cmp.w	#CH_CUT,ch_state(a1)
	bne.s	.run
	move.w	ch_bit(a1),d1
	or.w	#$8000,d1		; SET
	move.w	d1,DMACON(a6)
.run:	move.l	sd_dur(a3),ch_left(a1)	; it is not counted down in this frame
	move.w	#CH_PLAY,ch_state(a1)

.next:	lea	ch_SIZE(a1),a1
	dbf	d2,.chan
	rts

;------------------------------------------------------------------------------
; Screen
;------------------------------------------------------------------------------
; Cell colours. A cell has a background and an arrow. The background is pl_unlit
; (yellow for Team A, blue for Team B); grey is the cell to reach, and it stays grey
; with the stick on it, and after a KO until it is reached. Green / red is the OK / KO
; flash on the cell where the stick was, for FLASH_FRAMES frames, over everything else,
; also after the round has stopped; then the cell is drawn as it would be without it.
; The arrow is the other one of yellow / blue; pink is where the stick is (also the
; centre at rest) at any time, round running or not. The wanted colours are built
; in `wanted` (backgrounds) and `wantarr` (arrows), and only the planes where a colour differs from what is on
; screen are flipped, on the background mask and on the arrow mask.
show:
	move.w	pl_unlit(a5),d4
	move.w	d4,d3
	eor.b	#1,d3			; the arrow colour
	lea	wanted+9,a4
	lea	wantarr+9,a0
	moveq	#9-1,d0
.fill:	move.b	d4,-(a4)		; a4 = wanted
	move.b	d3,-(a0)
	dbf	d0,.fill
	move.w	pl_stick(a5),d0
	move.b	#COL_STICK,0(a0,d0.w)
	cmp.w	#RD_RUN,pl_round(a5)
	bne.s	.flash			; nothing to reach when stopped or over
	tst.w	pl_state(a5)
	beq.s	.flash			; ST_PAUSE: nothing to reach yet
	move.w	pl_target(a5),d1
	move.b	#COL_REQ,0(a4,d1.w)
.flash:	tst.w	pl_flash(a5)
	beq.s	.draw
	subq.w	#1,pl_flash(a5)
	move.w	pl_flcell(a5),d1
	move.b	pl_flcol+1(a5),0(a4,d1.w)	; wins over all

.draw:	moveq	#CENTRE,d6
.cell:	move.b	0(a4,d6.w),d0
	move.b	pl_cells(a5,d6.w),d5
	cmp.b	d0,d5
	beq.s	.arrow
	move.b	d0,pl_cells(a5,d6.w)
	eor.b	d0,d5			; bit = plane that differs
	moveq	#0,d0			; background mask
	bsr.s	flipcell
.arrow:	lea	wantarr,a0
	move.b	0(a0,d6.w),d0
	move.b	pl_arrows(a5,d6.w),d5
	cmp.b	d0,d5
	beq.s	.next
	move.b	d0,pl_arrows(a5,d6.w)
	eor.b	d0,d5
	moveq	#CELL_H*2,d0		; arrow mask, after the background one
	bsr.s	flipcell
.next:	dbf	d6,.cell
	rts

; Flip one cell in the planes whose bit is set, on one of its two masks.
; d6.w = cell, d5.b = planes, d0.l = 0 (background) or CELL_H*2 (arrow).
; Keeps d5/d6/a4/a5/a6.
flipcell:
	move.w	d6,d1
	add.w	d1,d1
	lea	celloffs(pc),a0
	move.w	0(a0,d1.w),d4
	add.w	pl_grid(a5),d4
	lea	background,a2
	adda.w	d4,a2			; the cell in plane 0
	mulu	#CELL_H*2,d1		; d1 was already a word offset: 60 bytes per cell
	move.l	pl_masks(a5),a3
	add.l	d1,a3
	add.l	d0,a3
	move.w	pl_shift(a5),d2
	moveq	#0,d7
.plane:	btst	d7,d5
	beq.s	.nextp
	move.l	a3,a0
	move.l	a2,a1
	moveq	#CELL_H-1,d3
.line:	moveq	#0,d1
	move.w	(a0)+,d1
	swap	d1
	lsr.l	d2,d1
	eor.l	d1,(a1)
	lea	SCR_W(a1),a1
	dbf	d3,.line
.nextp:	lea	PLSIZE(a2),a2
	addq.w	#1,d7
	cmp.w	#4,d7
	bne.s	.plane
	rts

; The counter plates are dark green (colour 1). Setting a pixel in plane 1 gives white,
; in plane 2 pink, in plane 3 yellow, planes 1 and 2 together grey; clearing it in plane 0
; gives black, and with plane 3 set as well, blue. MOVES is pink, OK white, KO black,
; TOTAL yellow for Team A and blue for Team B, HIGHEST grey (only 4 digit cells: the label
; takes the first one).
numbers:
	tst.w	pl_dirty(a5)
	beq.s	.rts
	clr.w	pl_dirty(a5)
	sub.l	a4,a4			; set pixels
	move.w	pl_moves(a5),d0
	move.l	#PLSIZE*2+185*SCR_W,d1
	bsr.s	.draw5
	move.w	pl_ok(a5),d0
	move.l	#PLSIZE+196*SCR_W,d1
	bsr.s	.draw5
	move.w	pl_ok(a5),d0
	sub.w	pl_ko(a5),d0
	move.l	#PLSIZE*3+218*SCR_W,d1
	bsr.s	.draw5
	move.w	pl_best(a5),d0
	move.l	#PLSIZE+228*SCR_W,d1
	bsr.s	.best
	move.w	pl_best(a5),d0
	move.l	#PLSIZE*2+228*SCR_W,d1
	bsr.s	.best
	move.w	#-1,a4			; clear pixels (it is a long -1)
	move.w	pl_ko(a5),d0
	move.l	#207*SCR_W,d1
	bsr.s	.draw5
	cmp.w	#COL_BLUE,pl_unlit(a5)
	bne.s	.rts
	move.w	pl_ok(a5),d0		; Team B: TOTAL blue
	sub.w	pl_ko(a5),d0
	move.l	#218*SCR_W,d1
.draw5:	moveq	#0,d6
	moveq	#NUM_CELLS,d7
	bra.s	drawnum
.best:	moveq	#NUM_PITCH+1,d6		; the first cell is the label's, and the mockup has them one pixel right
	moveq	#NUM_CELLS-1,d7
	bra.s	drawnum
.rts:	rts

; d0.w = signed value (NO_BEST = blank), d1.l = offset of the first line from the
; background, a4 = 0 to set the pixels of the digits and clear those around them, -1 for
; the opposite, d6.w = x of the first cell from pl_numx, d7.w = number of cells
drawnum:
	lea	background,a1
	add.l	d1,a1
	move.w	pl_numx(a5),d2
	add.w	d6,d2
; The same anywhere: a1 = first line in the plane, d2.w = x of the first cell, d0 / d7 / a4
; as above. Trashes d0-d7 and a0-a3
drawcells:
	moveq	#0,d3
	tst.w	d0
	bpl.s	.pos
	neg.w	d0
	moveq	#1,d3			; minus sign wanted
.pos:	lea	numbuf+NUM_CELLS,a0
	moveq	#NUM_CELLS-1,d1
.blank:	move.b	#GL_BLANK,-(a0)
	dbf	d1,.blank
	addq.l	#NUM_CELLS,a0
	cmp.w	#NO_BEST,d0
	beq.s	.nosign			; nothing to show
	and.l	#$ffff,d0		; clean dividend
.dig:	divu	#10,d0
	swap	d0			; remainder = glyph index
	move.b	d0,-(a0)
	clr.w	d0
	swap	d0			; quotient
	bne.s	.dig
	tst.w	d3
	beq.s	.nosign
	move.b	#GL_MINUS,-(a0)
.nosign:
	lea	numbuf+NUM_CELLS,a0
	sub.w	d7,a0			; the last d7 characters
	move.w	d7,d3
	subq.w	#1,d3
.cell:	move.w	d2,d4
	lsr.w	#4,d4
	add.w	d4,d4
	lea	0(a1,d4.w),a2		; word holding the cell
	move.w	d2,d5
	and.w	#15,d5			; pixel shift inside it
	moveq	#0,d0
	move.b	(a0)+,d0
	lsl.w	#3,d0
	lea	glyphs(pc),a3
	adda.w	d0,a3
	move.l	#$fe000000,d6		; 7 pixel cell
	lsr.l	d5,d6
	move.l	a4,d1
	and.l	d6,d1
	not.l	d6
	moveq	#NUM_H-1,d7
.row:	moveq	#0,d0
	move.b	(a3)+,d0
	ror.l	#8,d0
	lsr.l	d5,d0
	eor.l	d1,d0
	and.l	d6,(a2)
	or.l	d0,(a2)
	lea	SCR_W(a2),a2
	dbf	d7,.row
	add.w	#NUM_PITCH,d2
	dbf	d3,.cell
	rts

;------------------------------------------------------------------------------
; Scoreboard
;------------------------------------------------------------------------------
; a5 = player: its round has played all its moves. When the table is full the last
; round moves to the top, the new one goes under it and the others go. Nothing is
; drawn here, see `score`
record:
	move.w	pl_sok(a5),pl_kok(a5)
	move.w	pl_sko(a5),pl_kko(a5)
	move.w	pl_ok(a5),pl_sok(a5)
	move.w	pl_ko(a5),pl_sko(a5)
	cmp.w	#SC_MAX,pl_sno(a5)
	bhs.s	.max
	addq.w	#1,pl_sno(a5)
.max:	move.w	#1,pl_stodo(a5)
	cmp.w	#SC_ROWS,pl_srow(a5)
	bne.s	.rts
	move.w	#SC_ROWS,pl_swipe(a5)
	clr.w	pl_srow(a5)
	move.w	#2,pl_stodo(a5)
.rts:	rts

; Once per frame, on any page: wipes or draws one row at most, of Team A first. A whole
; table would take more than 2 frames, and an interrupt that long loses frames: the
; other side may still be playing
score:
	lea	playerA,a5
	move.w	pl_swipe(a5),d0
	or.w	pl_stodo(a5),d0
	bne.s	.job
	lea	playerB,a5
	move.w	pl_swipe(a5),d0
	or.w	pl_stodo(a5),d0
	beq	.rts
.job:	move.w	pl_swipe(a5),d0
	beq.s	.draw

	; wipe one row, from the last one up: plane 0 set and the others clear is the dark
	; green of the plate. Bytes, because the first one is at an odd address
	subq.w	#1,d0
	move.w	d0,pl_swipe(a5)
	mulu	#SC_PITCH*SCR_W,d0
	lea	scoreboard+SC_Y*SCR_W,a1
	add.l	d0,a1
	move.w	pl_scx(a5),d0
	lsr.w	#3,d0
	adda.w	d0,a1
	moveq	#-1,d0
	moveq	#4-1,d3
.plane:	move.l	a1,a0
	moveq	#NUM_H-1,d2
.line:	moveq	#SC_W_CLR-1,d1
.byte:	move.b	d0,(a0)+
	dbf	d1,.byte
	lea	SCR_W-SC_W_CLR(a0),a0
	dbf	d2,.line
	lea	PLSIZE(a1),a1
	moveq	#0,d0
	dbf	d3,.plane
	rts

	; draw one row: the newest round, or first the one before it when it moves to the top
.draw:	move.w	pl_sno(a5),sc_no
	move.w	pl_sok(a5),sc_ok
	move.w	pl_sko(a5),sc_ko
	cmp.w	#2,pl_stodo(a5)
	bne.s	.row
	subq.w	#1,sc_no
	move.w	pl_kok(a5),sc_ok
	move.w	pl_kko(a5),sc_ko

	; the colours are made as in `numbers`: round grey, OK white, KO black, TOTAL yellow
	; for Team A and blue for Team B
.row:	sub.l	a4,a4			; set pixels
	move.w	sc_no,d0
	move.l	#PLSIZE,d1
	moveq	#SC_X_NO,d2
	bsr.s	.num3
	move.w	sc_no,d0
	move.l	#PLSIZE*2,d1
	moveq	#SC_X_NO,d2
	bsr.s	.num3
	move.w	sc_ok,d0
	move.l	#PLSIZE,d1
	moveq	#SC_X_OK,d2
	bsr.s	.num3
	move.l	#PLSIZE*3,d1
	bsr.s	.total
	move.w	#-1,a4			; clear pixels (it is a long -1)
	move.w	sc_ko,d0
	moveq	#0,d1
	moveq	#SC_X_KO,d2
	bsr.s	.num3
	cmp.w	#COL_BLUE,pl_unlit(a5)
	bne.s	.done
	moveq	#0,d1			; Team B: TOTAL blue
	bsr.s	.total
.done:	addq.w	#1,pl_srow(a5)
	subq.w	#1,pl_stodo(a5)
.rts:	rts

.total:	move.w	sc_ok,d0
	sub.w	sc_ko,d0
	moveq	#SC_X_TOTAL,d2
	moveq	#4,d7			; one more for the minus sign
	bra.s	.num
.num3:	moveq	#3,d7
; d0.w = value, d1.l = offset of the plane, d2.w = x from pl_scx, d7.w = cells
.num:	lea	scoreboard+SC_Y*SCR_W,a1
	add.l	d1,a1
	move.w	pl_srow(a5),d1
	mulu	#SC_PITCH*SCR_W,d1
	add.l	d1,a1
	add.w	pl_scx(a5),d2
	bra	drawcells

;------------------------------------------------------------------------------
; data
;------------------------------------------------------------------------------
gfxname:	dc.b	"graphics.library",0
	even

; the copperlist of each page (PG_xxx)
coplists:	dc.l	copper,copscore,cophelp

; byte offset of each direction's cell inside the grid (row*16*SCR_W+col*2)
celloffs:
	dc.w	0*16*SCR_W+1*2		; UP
	dc.w	0*16*SCR_W+2*2		; UP-RIGHT
	dc.w	1*16*SCR_W+2*2		; RIGHT
	dc.w	2*16*SCR_W+2*2		; DOWN-RIGHT
	dc.w	2*16*SCR_W+1*2		; DOWN
	dc.w	2*16*SCR_W+0*2		; DOWN-LEFT
	dc.w	1*16*SCR_W+0*2		; LEFT
	dc.w	0*16*SCR_W+0*2		; UP-LEFT
	dc.w	1*16*SCR_W+1*2		; CENTRE

; 0-9, minus, blank
glyphs:
	dc.b	%01111000,%11001100,%11001100,%11001100,%11001100,%11001100,%01111000,0	; 0
	dc.b	%00110000,%01110000,%00110000,%00110000,%00110000,%00110000,%11111100,0	; 1
	dc.b	%01111000,%11001100,%00001100,%00011000,%00110000,%01100000,%11111100,0	; 2
	dc.b	%01111000,%11001100,%00001100,%00111000,%00001100,%11001100,%01111000,0	; 3
	dc.b	%00011000,%00111000,%01111000,%11011000,%11111100,%00011000,%00011000,0	; 4
	dc.b	%11111100,%11000000,%11111000,%00001100,%00001100,%11001100,%01111000,0	; 5
	dc.b	%01111000,%11000000,%11000000,%11111000,%11001100,%11001100,%01111000,0	; 6
	dc.b	%11111100,%00001100,%00011000,%00110000,%01100000,%01100000,%01100000,0	; 7
	dc.b	%01111000,%11001100,%11001100,%01111000,%11001100,%11001100,%01111000,0	; 8
	dc.b	%01111000,%11001100,%11001100,%01111100,%00001100,%00001100,%01111000,0	; 9
	dc.b	%00000000,%00000000,%00000000,%11111100,%00000000,%00000000,%00000000,0	; minus
	dc.b	%00000000,%00000000,%00000000,%00000000,%00000000,%00000000,%00000000,0	; blank

; Samples, as in sounds.i: pointer, length in words, period, volume, playing time
snd_ko:		dc.l	samples+SND_KO_OFF
		dc.w	SND_KO_LEN,SND_KO_PER,VOL_KO
		dc.l	SND_KO_DUR
snd_ok:		dc.l	samples+SND_OK_OFF
		dc.w	SND_OK_LEN,SND_OK_PER,VOL_OK
		dc.l	SND_OK_DUR
snd_kick:		dc.l	samples+SND_KICK_OFF
		dc.w	SND_KICK_LEN,SND_KICK_PER,VOL_KICK
		dc.l	SND_KICK_DUR
snd_whistle:	dc.l	samples+SND_WHISTLE_OFF
		dc.w	SND_WHISTLE_LEN,SND_WHISTLE_PER,VOL_WHISTLE
		dc.l	SND_WHISTLE_DUR
snd_rise:		dc.l	samples+SND_RISE_OFF
		dc.w	SND_RISE_LEN,SND_RISE_PER,VOL_WHISTLE
		dc.l	SND_RISE_DUR
snd_fade:		dc.l	samples+SND_FADE_OFF
		dc.w	SND_FADE_LEN,SND_FADE_PER,VOL_WHISTLE
		dc.l	SND_FADE_DUR

; Sequences: the samples to play one after the other, ended by 0
seq_ko:		dc.l	snd_ko,0
seq_ok:		dc.l	snd_ok,0
seq_kick:		dc.l	snd_kick,0
seq_start:	dc.l	snd_whistle,0
seq_end:		dc.l	snd_whistle,snd_whistle,snd_whistle,0
seq_best:		dc.l	snd_whistle,snd_whistle,snd_whistle,snd_rise,snd_fade,0

; 9 cells per team (directions 0-8): 15 words of background mask, then 15 of arrow mask
cellmasks:
	incbin	"cellmask.raw"

;------------------------------------------------------------------------------
	section	vars,data
; Team A = joystick port 2, Team B = port 1
playerA:
	dc.w	JOY1DAT,7,14
	dc.w	GRID_Y_A*SCR_W+(51>>4)*2,51&15,76
	dc.l	cellmasks
	dc.w	COL_YELLOW
	dc.w	ST_PAUSE,CENTRE,0,0,0,0,0,0,1
	dc.w	CENTRE			; stick
	dc.w	CENTRE,RD_WAIT,ROUND_MOVES,1,0,CENTRE,0
	dcb.b	9,COL_YELLOW		; the cells as drawn in the art
	dc.b	0
	dcb.b	9,COL_BLUE		; their arrows
	dc.b	0
	dc.w	NO_BEST
	dc.w	-1,0			; pl_retry, pl_retryn: no KO to ask again
	dc.l	chan0,chan3		; pl_fxch, pl_refch: both on the left speaker
	dc.w	30			; pl_scx
	dc.w	0,0,0,0,0		; pl_sno to pl_kko: no rounds yet
	dc.w	0,0,0			; pl_srow, pl_swipe, pl_stodo
playerB:
	dc.w	JOY0DAT,6,10
	dc.w	GRID_Y_B*SCR_W+(213>>4)*2,213&15,238
	dc.l	cellmasks+9*CELL_H*4
	dc.w	COL_BLUE
	dc.w	ST_PAUSE,CENTRE,0,0,0,0,0,0,1
	dc.w	CENTRE
	dc.w	CENTRE,RD_WAIT,ROUND_MOVES,1,0,CENTRE,0
	dcb.b	9,COL_BLUE
	dc.b	0
	dcb.b	9,COL_YELLOW
	dc.b	0
	dc.w	NO_BEST
	dc.w	-1,0			; pl_retry, pl_retryn: no KO to ask again
	dc.l	chan1,chan2		; both on the right speaker
	dc.w	175
	dc.w	0,0,0,0,0
	dc.w	0,0,0

; Paula channels 0 and 3 are the left speaker, 1 and 2 the right one
chan0:	dc.l	CUSTOM+AUD0LC+0*AUD_STEP
	dc.w	1
	dc.l	0,0,0,0
	dc.w	CH_IDLE
chan1:	dc.l	CUSTOM+AUD0LC+1*AUD_STEP
	dc.w	2
	dc.l	0,0,0,0
	dc.w	CH_IDLE
chan2:	dc.l	CUSTOM+AUD0LC+2*AUD_STEP
	dc.w	4
	dc.l	0,0,0,0
	dc.w	CH_IDLE
chan3:	dc.l	CUSTOM+AUD0LC+3*AUD_STEP
	dc.w	8
	dc.l	0,0,0,0
	dc.w	CH_IDLE

seed:		dc.l	1
execbase:		dc.l	0
gfxbase:		dc.l	0
vbrbase:		dc.l	0
oldview:		dc.l	0
oldvec:		dc.l	0
olddma:		dc.w	0
oldint:		dc.w	0
quitflag:		dc.w	0
pageno:		dc.w	PG_HELP			; the one shown, PG_xxx
page		equ	pageno			; (as a label, vasm warns that it is also a directive)
sc_no:		dc.w	0			; the row that `score` is drawing: round number,
sc_ok:		dc.w	0			; OK
sc_ko:		dc.w	0			; and KO
oksound:		dc.w	1			; 0 = F10 turned the OK sound off
numbuf:		ds.b	NUM_CELLS+1
wanted:		ds.b	9+1
wantarr:		ds.b	9+1
	even

;------------------------------------------------------------------------------
	section	copper,data_c
; What all the lists start with: lowres, 4 planes, the palette and the pointers of the
; planes (setbpl fills them in). \1 = label of the pointers
COPTOP	macro
	dc.w	$0100,$4200
	dc.w	$0102,$0000
	dc.w	$0104,$0000
	dc.w	$0106,$0000
	dc.w	$0108,$0000
	dc.w	$010a,$0000
	dc.w	$010c,$0011
	dc.w	$01fc,$0000
	dc.w	$008e,$2c81
	dc.w	$0090,$2cc1
	dc.w	$0092,$0038
	dc.w	$0094,$00d0
	include	"palette.i"
\1:
	dc.w	$00e0,$0000,$00e2,$0000
	dc.w	$00e4,$0000,$00e6,$0000
	dc.w	$00e8,$0000,$00ea,$0000
	dc.w	$00ec,$0000,$00ee,$0000
	endm

; the game page
copper:
	COPTOP	cop_bpl
	; 16 colours are not enough for the whole screen: below the title bar 13 and 14
	; change to those of the OK and KO flashes (palette2.i has the WAIT too)
	include	"palette2.i"
	dc.w	$ffff,$fffe

; the scoreboard
copscore:
	COPTOP	copscore_bpl
	include	"palette2.i"
	dc.w	$ffff,$fffe

; the help: the title bar of the game page (lines 0-23), then hires text. The colours of
; the text are 2 + plane 1 + 4 * plane 3: green background, white, yellow, pink. Plane 2 is
; only there to add the 2, all its pixels are set: so the background of the text is not
; colour 0, which is also the border and has to stay black. It is one line of data,
; shown again and again by its modulo
cophelp:
	COPTOP	cophelp_bpl
	dc.w	$4407,$fffe
	dc.w	$0100,$0200		; planes off: line 24 stays blank, time for all the rest
	dc.w	$0092,$003c
	dc.w	$0094,$00d4
	dc.w	$010a,$ffb0		; BPL2MOD (plane 2) = -80: back to the start of the line
	dc.w	$0184,$0060		; colour 3 is already white
	dc.w	$018c,$0ff0
	dc.w	$018e,$0e88
cophelp_txt:				; planes 1, 3, 2: the order they have in help.raw
	dc.w	$00e0,$0000,$00e2,$0000
	dc.w	$00e8,$0000,$00ea,$0000
	dc.w	$00e4,$0000,$00e6,$0000
	dc.w	$4507,$fffe
	dc.w	$0100,$b200		; hires, 3 planes
	dc.w	$ffff,$fffe

;------------------------------------------------------------------------------
	section	sounds,data_c
samples:
	incbin	"sounds.raw"
silence:	dc.w	0			; the one word that idle channels loop

;------------------------------------------------------------------------------
	section	gfx,data_c
background:
	incbin	"background.raw"

;------------------------------------------------------------------------------
	section	scoregfx,data_c
scoreboard:
	incbin	"scoreboard.raw"

;------------------------------------------------------------------------------
	section	helpgfx,data_c
; plane 1, plane 3 (HLP_SIZE each), then the one line of plane 2
help:
	incbin	"help.raw"
