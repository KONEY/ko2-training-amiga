;==============================================================================
; KO2TRAINING - Amiga joystick precision trainer for two players
; by KONEY 2026
;
; Full hardware takeover, 320x256 PAL lowres, 4 bitplanes, OCS. Two sides
; (Team A on joystick port 2, Team B on port 1, as in Kick Off 2) each light a
; 3x3 grid cell and the player must reach it, hold it, and move on to the next
; one. The whole game runs inside the level 3 (VERTB) interrupt, once per
; frame per side; the main loop only waits for ESC.
;
; Assemble: see Makefile. background.raw, palette.i and cellmask.raw are made from
; gfx/background.png by tools/png2planes.py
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

; --- CIA ---
CIAA_PRA		equ	$bfe001
CIAA_SDR		equ	$bfec01
CIAA_ICR		equ	$bfed01
CIAA_CRA		equ	$bfee01
CIAB_PRB		equ	$bfd100

KEY_ESC		equ	$45
KEY_F1		equ	$50
KEY_F2		equ	$51

; --- rules (tune here) ---
REACH_FRAMES	equ	40		; frames to reach a lit direction
HOLD_MIN		equ	2		; random pause / hold time, in frames
HOLD_MAX		equ	50
WRONG_FRAMES	equ	2		; frames in a row on a wrong direction = KO (1 = no tolerance)
SCORE_MAX		equ	9999		; OK and KO stop here

CENTRE		equ	8		; direction 8 = stick centred
ALL_CELLS		equ	$1ff		; a set of cells, bit = direction

ST_CENTRE		equ	0
ST_MOVE		equ	1
ST_HOLD		equ	2

; --- screen ---
SCR_W		equ	40		; bytes per line
PLSIZE		equ	SCR_W*256
CELL_H		equ	15		; lines in a grid cell
NUM_CELLS		equ	5		; digit cells per counter
NUM_PITCH		equ	7		; pixels between digit cells
NUM_H		equ	7		; lines in a digit
GL_MINUS		equ	10		; glyph indexes after the digits
GL_BLANK		equ	11

; --- player structure ---
pl_joy		equ	0		; .w JOYxDAT offset
pl_fire1		equ	2		; .w CIA-A PRA bit, 0 = pressed
pl_fire2		equ	4		; .w POTGOR bit, 0 = pressed
pl_grid		equ	6		; .w plane offset of the word holding the top-left cell
pl_shift		equ	8		; .w x & 15 of the grid
pl_numx		equ	10		; .w x of the first counter cell
pl_masks		equ	12		; .l cell masks of this team
pl_unlit		equ	16		; .w set of cells that are yellow when unlit
pl_state		equ	18		; .w ST_xxx
pl_target		equ	20		; .w direction to reach, lit (8 = centre)
pl_from		equ	22		; .w direction the movement started from
pl_timer		equ	24		; .w frames left in this state
pl_wrong		equ	26		; .w frames in a row on a wrong direction
pl_clean		equ	28		; .w 1 = reaching the target scores an OK
pl_ok		equ	30		; .w
pl_ko		equ	32		; .w
pl_dirty		equ	34		; .w counters need redrawing
pl_stick		equ	36		; .w direction of the stick in this frame
pl_yellow		equ	38		; .w set of cells now yellow on screen
pl_pale		equ	40		; .w set of cells now #BCA on screen
pl_on		equ	42		; .w -1 = playing, 0 = switched off
pl_SIZE		equ	44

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

	; bitplane pointers into copperlist
	lea	cop_bpl,a0
	move.l	#background,d0
	moveq	#4-1,d2
.bpl:	move.w	d0,6(a0)
	swap	d0
	move.w	d0,2(a0)
	swap	d0
	add.l	#PLSIZE,d0
	addq.l	#8,a0
	dbf	d2,.bpl

	; mix the seed
	moveq	#16-1,d7
.mix:	bsr	random
	dbf	d7,.mix

	; screen content before display is enabled
	lea	playerA,a5
	bsr	resetplayer
	bsr	show
	lea	playerB,a5
	bsr	resetplayer
	bsr	show

	move.l	vbrbase,a0
	move.l	$6c(a0),oldvec
	move.l	#vblirq,$6c(a0)

	move.l	#copper,COP1LC(a6)
	move.w	d0,COPJMP1(a6)
	move.w	#$8380,DMACON(a6)	; SET|DMAEN|BPLEN|COPEN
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
; Level 3 interrupt: keyboard + both players, once per frame
;------------------------------------------------------------------------------
vblirq:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	btst	#5,INTREQR+1(a6)
	beq.s	.out

	bsr	keyboard
	bsr	random			; one step per frame: the players' timing shapes the sequence
	lea	playerA,a5
	bsr	doplayer
	lea	playerB,a5
	bsr	doplayer

.out:	move.w	#$0070,INTREQ(a6)
	move.w	#$0070,INTREQ(a6)
	movem.l	(sp)+,d0-d7/a0-a6
	rte

; ESC quits, F1 / F2 switch Team A / Team B off and on
keyboard:
	move.b	CIAA_ICR,d0		; read clears flags
	btst	#3,d0
	beq.s	.nokey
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
	bmi.s	.nokey			; key up
	cmp.b	#KEY_ESC,d0
	bne.s	.f1
	move.w	#1,quitflag
.f1:	lea	playerA,a5
	cmp.b	#KEY_F1,d0
	beq	switchplayer
	lea	playerB,a5
	cmp.b	#KEY_F2,d0
	beq	switchplayer
.nokey:	rts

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
	tst.w	pl_on(a5)
	beq	show			; switched off: stick and fire are ignored
	bsr	readstick		; d0 = direction, d1 = fire
	move.w	d0,pl_stick(a5)
	tst.w	d1
	beq.s	.run
	bsr	resetplayer
	bra	show

.run:	move.w	pl_state(a5),d2
	beq.s	.centre
	subq.w	#ST_MOVE,d2
	beq.s	.move
	bra.s	.hold

	; CENTRE: wait for the stick to be centred, then a random pause
.centre:
	cmp.w	#CENTRE,d0
	beq.s	.c1
	bsr	rndhold
	move.w	d0,pl_timer(a5)
	bra	show
.c1:	subq.w	#1,pl_timer(a5)
	bne	show
	moveq	#8,d0
	bsr	rndrange
	moveq	#CENTRE,d1
	bsr	newtarget
	bra	show

	; MOVE: reach the lit direction before the time is up
.move:	cmp.w	pl_target(a5),d0
	bne.s	.m2
	tst.w	pl_clean(a5)
	beq.s	.m1
	clr.w	pl_clean(a5)
	bsr	addok
.m1:	clr.w	pl_wrong(a5)
	move.w	#ST_HOLD,pl_state(a5)
	bsr	rndhold
	move.w	d0,pl_timer(a5)
	bra	show
.m2:	cmp.w	#CENTRE,d0
	beq.s	.m3
	cmp.w	pl_from(a5),d0
	beq.s	.m3
	bsr	wrongdir
	bra.s	.m4
.m3:	clr.w	pl_wrong(a5)
.m4:	subq.w	#1,pl_timer(a5)
	bne	show
	bsr	addko
	bsr	gocentre
	bra	show

	; HOLD: stay on the target until the timer runs out
.hold:	cmp.w	pl_target(a5),d0
	bne.s	.h2
	clr.w	pl_wrong(a5)
	subq.w	#1,pl_timer(a5)
	bne	show
	move.w	pl_target(a5),d2
	moveq	#7,d0
	bsr	rndrange
	add.w	d2,d0
	addq.w	#1,d0
	and.w	#7,d0			; any direction but the old one
	move.w	d2,d1
	bsr	newtarget
	bra	show
.h2:	bsr	wrongdir
	cmp.w	#WRONG_FRAMES,pl_wrong(a5)
	blo	show
	move.w	#ST_MOVE,pl_state(a5)	; same target, fresh time
	move.w	#REACH_FRAMES,pl_timer(a5)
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
; d0.w = target, d1.w = direction we start from
newtarget:
	move.w	d0,pl_target(a5)
	move.w	d1,pl_from(a5)
	move.w	#REACH_FRAMES,pl_timer(a5)
	clr.w	pl_wrong(a5)
	move.w	#1,pl_clean(a5)
	move.w	#ST_MOVE,pl_state(a5)
	rts

gocentre:
	move.w	#CENTRE,pl_target(a5)
	move.w	#ST_CENTRE,pl_state(a5)
	bsr	rndhold
	move.w	d0,pl_timer(a5)
	rts

resetplayer:
	clr.w	pl_ok(a5)
	clr.w	pl_ko(a5)
	clr.w	pl_wrong(a5)
	clr.w	pl_clean(a5)
	move.w	#1,pl_dirty(a5)
	bra.s	gocentre

; off <-> on. The score is kept, a side switched on starts again from the centre
switchplayer:
	move.w	#1,pl_dirty(a5)		; hide the numbers or bring them back
	not.w	pl_on(a5)
	bne.s	gocentre
	rts

; one wrong frame; the KO comes only on the frame that reaches the limit
wrongdir:
	addq.w	#1,pl_wrong(a5)
	cmp.w	#WRONG_FRAMES,pl_wrong(a5)
	bne.s	.rts
	bra.s	addko
.rts:	rts

addok:
	cmp.w	#SCORE_MAX,pl_ok(a5)
	bhs.s	.max
	addq.w	#1,pl_ok(a5)
.max:	move.w	#1,pl_dirty(a5)
	rts

addko:
	clr.w	pl_clean(a5)
	cmp.w	#SCORE_MAX,pl_ko(a5)
	bhs.s	.max
	addq.w	#1,pl_ko(a5)
.max:	move.w	#1,pl_dirty(a5)
	rts

;------------------------------------------------------------------------------
; Screen
;------------------------------------------------------------------------------
; Cell colours. The stick is #BCA (12) for both teams, centre included, even on
; the cell to reach. That one is blue (8) for Team A and yellow (9) for Team B;
; all the others are the opposite. So plane 0 tells yellow from blue, plane 2
; turns blue into #BCA, and only the cells that change are flipped. A side that
; is switched off has nothing lit.
show:
	moveq	#0,d5
	move.w	pl_unlit(a5),d4
	tst.w	pl_on(a5)
	beq.s	.off
	move.w	pl_stick(a5),d0
	bset	d0,d5			; plane 2: the stick
	move.w	pl_target(a5),d1
	bchg	d1,d4			; plane 0: the yellow cells...
	bclr	d0,d4			; ...but never the stick

.off:	move.w	pl_yellow(a5),d0
	eor.w	d4,d0			; cells that changed
	move.w	d4,pl_yellow(a5)
	lea	background,a2
	bsr	flipcells
	move.w	pl_pale(a5),d0
	eor.w	d5,d0
	move.w	d5,pl_pale(a5)
	lea	background+PLSIZE*2,a2
	bsr	flipcells

	tst.w	pl_dirty(a5)
	beq.s	.rts
	clr.w	pl_dirty(a5)
	bra	counters
.rts:	rts

; Flip the background of some cells in one plane, leaving the arrows alone.
; d0.w = set of cells, a2 = plane. Keeps d4/d5.
flipcells:
	moveq	#CENTRE,d6
.cell:	btst	d6,d0
	beq.s	.next
	move.w	d6,d1
	add.w	d1,d1
	lea	celloffs(pc),a0
	move.l	a2,a1
	adda.w	pl_grid(a5),a1
	adda.w	0(a0,d1.w),a1
	mulu	#CELL_H,d1		; d1 was already a word offset
	move.l	pl_masks(a5),a0
	add.l	d1,a0
	move.w	pl_shift(a5),d2
	moveq	#CELL_H-1,d3
.line:	moveq	#0,d1
	move.w	(a0)+,d1
	swap	d1
	lsr.l	d2,d1
	eor.l	d1,(a1)
	lea	SCR_W(a1),a1
	dbf	d3,.line
.next:	dbf	d6,.cell
	rts

; The counter plates are dark green (colour 1): a pixel set in plane 1 gives
; white, in plane 2 pink, in plane 3 yellow, so each counter lives in one plane.
counters:
	move.w	pl_ok(a5),d0
	move.l	#PLSIZE+198*SCR_W,d1
	bsr	drawnum
	move.w	pl_ko(a5),d0
	move.l	#PLSIZE*2+209*SCR_W,d1
	bsr	drawnum
	move.w	pl_ok(a5),d0
	sub.w	pl_ko(a5),d0
	move.l	#PLSIZE*3+220*SCR_W,d1

; d0.w = signed value, d1.l = offset of the first line from the background
drawnum:
	moveq	#0,d3
	tst.w	d0
	bpl.s	.pos
	neg.w	d0
	moveq	#1,d3			; minus sign wanted
.pos:	lea	numbuf+NUM_CELLS,a0
	moveq	#NUM_CELLS-1,d2
.blank:	move.b	#GL_BLANK,-(a0)
	dbf	d2,.blank
	tst.w	pl_on(a5)
	beq.s	.nosign			; switched off: blanks only
	addq.l	#NUM_CELLS,a0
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

	lea	background,a1
	add.l	d1,a1
	move.w	pl_numx(a5),d2
	lea	numbuf,a0
	moveq	#NUM_CELLS-1,d3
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
	not.l	d6
	moveq	#NUM_H-1,d7
.row:	moveq	#0,d0
	move.b	(a3)+,d0
	ror.l	#8,d0
	lsr.l	d5,d0
	and.l	d6,(a2)
	or.l	d0,(a2)
	lea	SCR_W(a2),a2
	dbf	d7,.row
	add.w	#NUM_PITCH,d2
	dbf	d3,.cell
	rts

;------------------------------------------------------------------------------
; data
;------------------------------------------------------------------------------
gfxname:	dc.b	"graphics.library",0
	even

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

; 9 masks per team (directions 0-8), 15 words each, 1 = cell background
cellmasks:
	incbin	"cellmask.raw"

;------------------------------------------------------------------------------
	section	vars,data
; Team A = joystick port 2, Team B = port 1
playerA:
	dc.w	JOY1DAT,7,14
	dc.w	115*SCR_W+(51>>4)*2,51&15,76
	dc.l	cellmasks
	dc.w	ALL_CELLS
	dc.w	ST_CENTRE,CENTRE,CENTRE,0,0,0,0,0,0
	dc.w	CENTRE,ALL_CELLS,0		; stick, then the cells as drawn in the art
	dc.w	-1
playerB:
	dc.w	JOY0DAT,6,10
	dc.w	115*SCR_W+(213>>4)*2,213&15,238
	dc.l	cellmasks+9*CELL_H*2
	dc.w	0
	dc.w	ST_CENTRE,CENTRE,CENTRE,0,0,0,0,0,0
	dc.w	CENTRE,0,0
	dc.w	-1

seed:		dc.l	1
execbase:		dc.l	0
gfxbase:		dc.l	0
vbrbase:		dc.l	0
oldview:		dc.l	0
oldvec:		dc.l	0
olddma:		dc.w	0
oldint:		dc.w	0
quitflag:		dc.w	0
numbuf:		ds.b	NUM_CELLS+1
	even

;------------------------------------------------------------------------------
	section	copper,data_c
copper:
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
cop_bpl:
	dc.w	$00e0,$0000,$00e2,$0000
	dc.w	$00e4,$0000,$00e6,$0000
	dc.w	$00e8,$0000,$00ea,$0000
	dc.w	$00ec,$0000,$00ee,$0000
	dc.w	$ffff,$fffe

;------------------------------------------------------------------------------
	section	gfx,data_c
background:
	incbin	"background.raw"
