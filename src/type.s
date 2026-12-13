;==============================================================================
; Type - minimal AmigaDOS "Type FILE" replacement for the boot disk
; by KONEY 2026
;
; Prints FILE to the current output. Kickstart 1.2+ (dos.library only).
; Assemble: vasmm68k_mot -Fhunkexe -kick1hunks -nosym -o type type.s
;==============================================================================

_LVOCloseLibrary	equ	-414
_LVOOpenLibrary	equ	-552
_LVOOpen		equ	-30
_LVOClose		equ	-36
_LVORead		equ	-42
_LVOWrite		equ	-48
_LVOOutput	equ	-60
MODE_OLDFILE	equ	1005
BUFSIZE		equ	512

	section	code,code

start:
	move.l	a0,a2			; command line
	move.l	d0,d2			; length
	moveq	#20,d7			; return code
	move.l	4.w,a6
	lea	dosname(pc),a1
	moveq	#0,d0
	jsr	_LVOOpenLibrary(a6)
	tst.l	d0
	beq	.nodos
	move.l	d0,a6

	; file name -> namebuf (skip blanks, optional "quotes")
	lea	namebuf,a1
	lea	NAMEMAX(a1),a3
.skip:	subq.l	#1,d2
	bmi.s	.endn
	move.b	(a2)+,d0
	cmp.b	#' ',d0
	beq.s	.skip
	cmp.b	#9,d0
	beq.s	.skip
	moveq	#' ',d1			; terminator
	cmp.b	#'"',d0
	bne.s	.put
	moveq	#'"',d1
.nxt:	subq.l	#1,d2
	bmi.s	.endn
	move.b	(a2)+,d0
.put:	cmp.b	d1,d0
	beq.s	.endn
	cmp.b	#10,d0
	beq.s	.endn
	tst.b	d0
	beq.s	.endn
	cmp.l	a3,a1
	bhs.s	.endn
	move.b	d0,(a1)+
	bra.s	.nxt
.endn:	clr.b	(a1)
	tst.b	namebuf
	beq.s	.usage

	jsr	_LVOOutput(a6)
	move.l	d0,d6			; output handle
	move.l	#namebuf,d1
	move.l	#MODE_OLDFILE,d2
	jsr	_LVOOpen(a6)
	move.l	d0,d5
	beq.s	.noopen
.rd:	move.l	d5,d1
	move.l	#buf,d2
	move.l	#BUFSIZE,d3
	jsr	_LVORead(a6)
	tst.l	d0
	ble.s	.eof
	move.l	d6,d1
	move.l	#buf,d2
	move.l	d0,d3
	jsr	_LVOWrite(a6)
	bra.s	.rd
.eof:	move.l	d5,d1
	jsr	_LVOClose(a6)
	moveq	#0,d7
	bra.s	.close

.usage:	lea	txt_usage(pc),a0
	bra.s	.msg
.noopen:	lea	txt_noopen(pc),a0
.msg:	move.l	a0,d2
	moveq	#-1,d3
.len:	addq.l	#1,d3
	tst.b	(a0)+
	bne.s	.len
	jsr	_LVOOutput(a6)
	move.l	d0,d1
	jsr	_LVOWrite(a6)

.close:	move.l	a6,a1
	move.l	4.w,a6
	jsr	_LVOCloseLibrary(a6)
.nodos:	move.l	d7,d0
	rts

dosname:	dc.b	"dos.library",0
txt_usage:	dc.b	"Usage: Type FILE",10,0
txt_noopen:	dc.b	"Type: can't open file",10,0
	even

NAMEMAX		equ	255

	section	vars,bss
namebuf:	ds.b	NAMEMAX+1
buf:	ds.b	BUFSIZE
