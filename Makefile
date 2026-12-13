VASM  ?= vasmm68k_mot
BUILD := build

all: $(BUILD)/ko2training.adf

# One run produces background.raw, palette.i and cellmask.raw
$(BUILD)/background.raw: gfx/background.png tools/png2planes.py | $(BUILD)
	python3 tools/png2planes.py gfx/background.png $(BUILD)

$(BUILD)/ko2training.exe: src/ko2training.s $(BUILD)/background.raw | $(BUILD)
	$(VASM) -Fhunkexe -kick1hunks -nosym -m68000 -Isrc -I$(BUILD) -quiet -o $@ $<

$(BUILD)/type: src/type.s | $(BUILD)
	$(VASM) -Fhunkexe -kick1hunks -nosym -m68000 -quiet -o $@ $<

$(BUILD)/pause: src/pause.s | $(BUILD)
	$(VASM) -Fhunkexe -kick1hunks -nosym -m68000 -quiet -o $@ $<

$(BUILD)/startup-sequence: Makefile | $(BUILD)
	printf 'Type README.md\nPause\nko2training.exe\n' > $@

$(BUILD)/ko2training.adf: $(BUILD)/ko2training.exe $(BUILD)/type $(BUILD)/pause $(BUILD)/startup-sequence README.md tools/mkadf.py
	python3 tools/mkadf.py $@ --label KO2TRAINING $(BUILD)/ko2training.exe:ko2training.exe $(BUILD)/type:c/Type $(BUILD)/pause:c/Pause $(BUILD)/startup-sequence:s/startup-sequence README.md:README.md
	python3 tools/mkadf.py --check $@

$(BUILD):
	mkdir -p $@

clean:
	rm -rf $(BUILD)

.PHONY: all clean
