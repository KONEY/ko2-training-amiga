VASM  ?= vasmm68k_mot
BUILD := build

all: $(BUILD)/ko2training.zip KO2_training_x2.png KO2_scoreboard_x2.png KO2_help.png KO2_help_x2.png

# The Windows shortcut to the repo that goes in the release zip
LINK := KONEY-ko2-training-amiga- GITHUB.url

# One run produces background.raw, palette.i, palette2.i and cellmask.raw
$(BUILD)/background.raw: gfx/background.png tools/png2planes.py | $(BUILD)
	python3 tools/png2planes.py gfx/background.png $(BUILD)

# One run produces sounds.raw and sounds.i, from Kick Off 2's own samples
$(BUILD)/sounds.raw: sfx/sounds tools/sounds2raw.py | $(BUILD)
	python3 tools/sounds2raw.py sfx/sounds $(BUILD)

# The scoreboard page: the same planes and palettes as the background, no
# palette files and no cell masks
$(BUILD)/scoreboard.raw: gfx/scoreboard.png tools/png2planes.py | $(BUILD)
	python3 tools/png2planes.py --page gfx/scoreboard.png $@

# One run produces help.raw and the two pictures of the page (made from the
# same planes). &: tells make that, so that -j runs it once
$(BUILD)/help.raw KO2_help.png KO2_help_x2.png &: src/help.txt gfx/font8x8_basic.h gfx/background.png tools/help2planes.py tools/png2planes.py | $(BUILD)
	python3 tools/help2planes.py src/help.txt gfx/font8x8_basic.h gfx/background.png $(BUILD)/help.raw KO2_help.png KO2_help_x2.png

$(BUILD)/ko2training.exe: src/ko2training.s $(BUILD)/background.raw $(BUILD)/sounds.raw $(BUILD)/scoreboard.raw $(BUILD)/help.raw | $(BUILD)
	$(VASM) -Fhunkexe -kick1hunks -nosym -m68000 -Isrc -I$(BUILD) -quiet -o $@ $<

$(BUILD)/startup-sequence: Makefile | $(BUILD)
	printf 'ko2training.exe\n' > $@

# README.md goes on the disk as a file to read, same text without the pictures
# and the BUILD paragraph
$(BUILD)/README.md: README.md Makefile | $(BUILD)
	grep -v -E '^(<img|!\[)' README.md | sed '/^BUILD:/,/^$$/d' | cat -s > $@

$(BUILD)/ko2training.adf: $(BUILD)/ko2training.exe $(BUILD)/startup-sequence $(BUILD)/README.md tools/mkadf.py
	python3 tools/mkadf.py $@ --label KO2TRAINING $(BUILD)/ko2training.exe:ko2training.exe $(BUILD)/startup-sequence:s/startup-sequence $(BUILD)/README.md:README.md
	python3 tools/mkadf.py --check $@

# The release download: ADF, exe, the README, the screenshots and the link to
# the repo
$(BUILD)/ko2training.zip: $(BUILD)/ko2training.adf $(BUILD)/ko2training.exe $(BUILD)/README.md KO2_training_x2.png KO2_scoreboard_x2.png KO2_help_x2.png $(subst $(eval) ,\ ,$(LINK))
	rm -f $@
	python3 -m zipfile -c $@ $(BUILD)/ko2training.adf $(BUILD)/ko2training.exe $(BUILD)/README.md KO2_training_x2.png KO2_scoreboard_x2.png KO2_help_x2.png "$(LINK)"

# The mockups at double size, for README.md (the help page is made above)
KO2_training_x2.png: KO2_training.png tools/png2x.py tools/png2planes.py
	python3 tools/png2x.py $< $@

KO2_scoreboard_x2.png: KO2_scoreboard.png tools/png2x.py tools/png2planes.py
	python3 tools/png2x.py $< $@

$(BUILD):
	mkdir -p $@

clean:
	rm -rf $(BUILD)

.PHONY: all clean
