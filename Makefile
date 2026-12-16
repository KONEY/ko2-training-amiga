VASM  ?= vasmm68k_mot
BUILD := build

all: $(BUILD)/ko2training.zip KO2_training_x2.png

# The Windows shortcut to the repo that goes in the release zip
LINK := KONEY-ko2-training-amiga- GITHUB.url

# One run produces background.raw, palette.i, palette2.i and cellmask.raw
$(BUILD)/background.raw: gfx/background.png tools/png2planes.py | $(BUILD)
	python3 tools/png2planes.py gfx/background.png $(BUILD)

# One run produces sounds.raw and sounds.i, from Kick Off 2's own samples
$(BUILD)/sounds.raw: sfx/sounds tools/sounds2raw.py | $(BUILD)
	python3 tools/sounds2raw.py sfx/sounds $(BUILD)

$(BUILD)/ko2training.exe: src/ko2training.s $(BUILD)/background.raw $(BUILD)/sounds.raw | $(BUILD)
	$(VASM) -Fhunkexe -kick1hunks -nosym -m68000 -Isrc -I$(BUILD) -quiet -o $@ $<

$(BUILD)/type: src/type.s | $(BUILD)
	$(VASM) -Fhunkexe -kick1hunks -nosym -m68000 -quiet -o $@ $<

$(BUILD)/pause: src/pause.s | $(BUILD)
	$(VASM) -Fhunkexe -kick1hunks -nosym -m68000 -quiet -o $@ $<

$(BUILD)/startup-sequence: Makefile | $(BUILD)
	printf 'Type README.md\nPause\nko2training.exe\n' > $@

# The Amiga prints this copy at boot: same text, without the picture and the
# build line
$(BUILD)/README.md: README.md Makefile | $(BUILD)
	grep -v -E '^(<img|!\[|BUILD:|Sounds:)' README.md | cat -s > $@

$(BUILD)/ko2training.adf: $(BUILD)/ko2training.exe $(BUILD)/type $(BUILD)/pause $(BUILD)/startup-sequence $(BUILD)/README.md tools/mkadf.py
	python3 tools/mkadf.py $@ --label KO2TRAINING $(BUILD)/ko2training.exe:ko2training.exe $(BUILD)/type:c/Type $(BUILD)/pause:c/Pause $(BUILD)/startup-sequence:s/startup-sequence $(BUILD)/README.md:README.md
	python3 tools/mkadf.py --check $@

# The release download: ADF, exe, the boot README, the screenshot and the link
# to the repo
$(BUILD)/ko2training.zip: $(BUILD)/ko2training.adf $(BUILD)/ko2training.exe $(BUILD)/README.md KO2_training_x2.png $(subst $(eval) ,\ ,$(LINK))
	rm -f $@
	python3 -m zipfile -c $@ $(BUILD)/ko2training.adf $(BUILD)/ko2training.exe $(BUILD)/README.md KO2_training_x2.png "$(LINK)"

# The mockup at double size, for README.md
KO2_training_x2.png: KO2_training.png tools/png2x.py tools/png2planes.py
	python3 tools/png2x.py $< $@

$(BUILD):
	mkdir -p $@

clean:
	rm -rf $(BUILD)

.PHONY: all clean
