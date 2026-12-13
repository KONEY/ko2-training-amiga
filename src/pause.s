;==============================================================================
; Pause - print a prompt and wait for RETURN (boot disk helper)
; by KONEY 2026
;
; Kickstart 1.2+ (dos.library only).
; Assemble: vasmm68k_mot -Fhunkexe -kick1hunks -nosym -o pause pause.s
;==============================================================================

_LVOCloseLibrary	equ	-414
_LVOOpenLibrary	equ	-552
_LVORead		equ	-42
_LVOWrite		equ	-48
_LVOInput		equ	-54
_LVOOutput	equ	-60

	section	code,code

start:
	move.l	4.w,a6
	lea	dosname(pc),a1
	moveq	#0,d0
	jsr	_LVOOpenLibrary(a6)
	tst.l	d0
	beq.s	.nodos
	move.l	d0,a6

	jsr	_LVOOutput(a6)
	move.l	d0,d1
	move.l	#txt_prompt,d2
	moveq	#txt_end-txt_prompt,d3
	jsr	_LVOWrite(a6)

	jsr	_LVOInput(a6)		; console is line buffered: returns on RETURN
	move.l	d0,d1
	move.l	#buf,d2
	moveq	#BUFSIZE,d3
	jsr	_LVORead(a6)

	move.l	a6,a1
	move.l	4.w,a6
	jsr	_LVOCloseLibrary(a6)
.nodos:	moveq	#0,d0
	rts

dosname:	dc.b	"dos.library",0
txt_prompt:	dc.b	10,"Press RETURN to start KO2TRAINING..."
txt_end:
	even

BUFSIZE		equ	80

	section	vars,bss
buf:	ds.b	BUFSIZE
