# BridgeZX - Makefile (sjasmplus)
#
# make / make brzx -> build/brzx (dot stub) + build/brzx.bin (server payload)
#
# On the Spectrum SD:
#   /BIN/BRZX      <- small .dot stub
#   /BIN/BRZX.BIN  <- server (org #8000)
# Run: .brzx
#
# Autoupdate over LAIN (name BRZX): replaces /BIN/BRZX.BIN safely via BRZX.NEW
# after CRC OK. The stub rarely changes; send brzx.bin as file "BRZX".

SJASMPLUS ?= sjasmplus

BUILD_DIR := build
BUILD_NEXT_DIR := build/next
SRC_MAIN  := dot.asm
SRC_LOADER := brzx_loader.asm
SRC_NEXT_MAIN := dot_next.asm
SRC_NEXT_LOADER := brzxn_loader.asm
VERSION_SOURCE := ../client/bridgezx/__init__.py

COMMON_DEPS := \
  payload_layout.inc \
  boot.asm \
  modules/display.asm \
  modules/ui.asm \
  modules/queue_ui.asm \
  modules/net.asm \
  modules/crc.asm \
  modules/util.asm \
  modules/esxdos.asm

DEFAULT_DEPS := $(SRC_MAIN) $(COMMON_DEPS) drivers/divmmc.asm
NEXT_DEPS := $(SRC_NEXT_MAIN) $(COMMON_DEPS) drivers/next.asm

.PHONY: all clean brzx brx queue next-poc

all: brzx

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_NEXT_DIR):
	mkdir -p $(BUILD_NEXT_DIR)

$(BUILD_DIR)/version.inc: $(VERSION_SOURCE) | $(BUILD_DIR)
	@sed -n 's/^__version__ = "\([^"]*\)"/    db "\1", 0/p' $< > $@
	@test -s $@ || (echo "ERROR: version missing in '$(VERSION_SOURCE)'"; exit 1)

$(BUILD_NEXT_DIR)/version.inc: $(VERSION_SOURCE) | $(BUILD_NEXT_DIR)
	@sed -n 's/^__version__ = "\([^"]*\)"/    db "\1", 0/p' $< > $@
	@test -s $@ || (echo "ERROR: version missing in '$(VERSION_SOURCE)'"; exit 1)

$(BUILD_DIR)/probe_version.inc: $(VERSION_SOURCE) | $(BUILD_DIR)
	@sed -n 's/^__version__ = "\([^"]*\)"/    db "\1"/p' $< > $@
	@test -s $@ || (echo "ERROR: version missing in '$(VERSION_SOURCE)'"; exit 1)

$(BUILD_NEXT_DIR)/probe_version.inc: $(VERSION_SOURCE) | $(BUILD_NEXT_DIR)
	@sed -n 's/^__version__ = "\([^"]*\)"/    db "\1"/p' $< > $@
	@test -s $@ || (echo "ERROR: version missing in '$(VERSION_SOURCE)'"; exit 1)

$(BUILD_DIR)/brzx.bin: $(DEFAULT_DEPS) $(BUILD_DIR)/version.inc $(BUILD_DIR)/probe_version.inc | $(BUILD_DIR)
	cd $(BUILD_DIR) && $(SJASMPLUS) --nologo --inc=. --inc=.. --lst=brzx-audit.lst --sym=brzx-audit.sym ../$(SRC_MAIN)
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

$(BUILD_DIR)/brzx: $(SRC_LOADER) payload_layout.inc | $(BUILD_DIR)
	cd $(BUILD_DIR) && $(SJASMPLUS) --nologo --inc=.. --lst=brzx-loader.lst --sym=brzx-loader.sym ../$(SRC_LOADER)
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

brzx: $(BUILD_DIR)/brzx.bin $(BUILD_DIR)/brzx
	@echo "brzx=$$(wc -c < $(BUILD_DIR)/brzx)  brzx.bin=$$(wc -c < $(BUILD_DIR)/brzx.bin)"

$(BUILD_NEXT_DIR)/brzxn.bin: $(NEXT_DEPS) $(BUILD_NEXT_DIR)/version.inc $(BUILD_NEXT_DIR)/probe_version.inc | $(BUILD_NEXT_DIR)
	cd $(BUILD_NEXT_DIR) && $(SJASMPLUS) --nologo --inc=. --inc=../.. --lst=brzxn-audit.lst --sym=brzxn-audit.sym ../../$(SRC_NEXT_MAIN)
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

$(BUILD_NEXT_DIR)/brzxn: $(SRC_LOADER) $(SRC_NEXT_LOADER) payload_layout.inc | $(BUILD_NEXT_DIR)
	cd $(BUILD_NEXT_DIR) && $(SJASMPLUS) --nologo --inc=../.. --lst=brzxn-loader.lst --sym=brzxn-loader.sym ../../$(SRC_NEXT_LOADER)
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

next-poc: $(BUILD_NEXT_DIR)/brzxn.bin $(BUILD_NEXT_DIR)/brzxn
	@echo "brzxn=$$(wc -c < $(BUILD_NEXT_DIR)/brzxn)  brzxn.bin=$$(wc -c < $(BUILD_NEXT_DIR)/brzxn.bin)"

# Legacy aliases
brx: brzx
queue: brzx

clean:
	rm -rf $(BUILD_DIR)
