# BridgeZX - Makefile (sjasmplus)
#
# make / make brzx -> build/brzx (dot stub) + build/brzx.bin (server payload)
#
# On the Spectrum SD:
#   /BIN/BRZX      <- loader
#   /BIN/BRZX.BIN  <- server (org #8000) + -send section (#C000)
# Run: .brzx [-unsafe] [port] [directory] / .brzx -send [HOST [PORT]] "PATH|MASK"
#
# Autoupdate over LAIN (name BRZX): replaces /BIN/BRZX.BIN safely via BRZX.NEW
# after CRC OK. Each payload identifies the exact loader it can promote.

SJASMPLUS ?= sjasmplus
PYTHON ?= $(if $(filter Windows_NT,$(OS)),py -3,python3)
PAYLOAD_FLAGS :=

BUILD_DIR := build
BUILD_NEXT_DIR := build/next
SRC_MAIN  := dot.asm
SRC_LOADER := brzx_loader.asm
SRC_NEXT_MAIN := dot_next.asm
SRC_NEXT_LOADER := brzxn_loader.asm
SRC_NEXT_SENDER := sender_next.asm
VERSION_SOURCE := ../client/bridgezx/versions.py

COMMON_DEPS := \
  Makefile \
  payload_layout.inc \
  dzx0_v2.inc \
  crc16_fast.inc \
  boot.asm \
  banner_logo.inc \
  modules/display.asm \
  modules/ui.asm \
  modules/queue_ui.asm \
  font64_bowl.inc \
  modules/net.asm \
  modules/crc.asm \
  modules/util.asm \
  modules/esxdos.asm \
  sender_core.inc \
  send_endpoint.inc \
  modules/send_ui.asm

UARTZX_CLASSIC_DEPS := \
  ../vendor/UartZX/src/divmmc_core_try.inc \
  ../vendor/UartZX/src/divmmc_tx_fail.inc \
  ../vendor/UartZX/src/divmmc_try_write_fast.inc \
  ../vendor/UartZX/examples/divmmc_duplex_shared.inc \
  ../vendor/UartZX/src/divmmc_vars.inc
UARTZX_NEXT_SENDER_DEPS := \
  ../vendor/UartZX/src/next_core.inc \
  ../vendor/UartZX/src/next_write_block.inc \
  ../vendor/UartZX/src/next_vars.inc
UARTZX_NEXT_DEPS := \
  $(UARTZX_NEXT_SENDER_DEPS) \
  ../vendor/UartZX/src/next_baud_230400.inc \
  ../vendor/UartZX/src/next_baud_2000000.inc \
  ../vendor/UartZX/src/next_baud_khz.inc \
  ../vendor/UartZX/src/next_esp_reset.inc \
  ../vendor/UartZX/src/next_reset.inc \
  ../vendor/UartZX/src/next_tx_idle.inc \
  ../vendor/UartZX/src/next_flush_budget.inc
UARTZX_DEPS := $(UARTZX_CLASSIC_DEPS) $(UARTZX_NEXT_DEPS)

DEFAULT_DEPS := $(SRC_MAIN) $(COMMON_DEPS) modules/classic_logo.asm drivers/divmmc.asm $(UARTZX_CLASSIC_DEPS) modules/compression.asm send_selection.inc send_host_store.inc
NEXT_DEPS := $(SRC_NEXT_MAIN) $(SRC_MAIN) $(COMMON_DEPS) next_write_file_bytes.inc drivers/next.asm $(UARTZX_NEXT_DEPS) modules/next_l2.asm next_l2abi.inc next_rename.inc
NEXT_SENDER_DEPS := $(SRC_NEXT_SENDER) sender_core.inc next_write_file_bytes.inc send_endpoint.inc drivers/next.asm $(UARTZX_NEXT_SENDER_DEPS) Makefile

.PHONY: all clean brzx next-poc brzxns senders dev-payloads uartzx-updates test

all: brzx

$(UARTZX_DEPS):
	@test -f $@ || (echo "Missing $@. Run: git submodule update --init vendor/UartZX" >&2; exit 1)

uartzx-updates:
	git -C ../vendor/UartZX fetch origin main
	git -C ../vendor/UartZX log --oneline HEAD..FETCH_HEAD

# Assemble development updates separately from all release inputs.
dev-payloads:
	$(MAKE) BUILD_DIR=build/dev BUILD_NEXT_DIR=build/dev/next \
	    PAYLOAD_FLAGS=-DDEV_SYSTEM_DIRS build/dev/brzx.bin build/dev/next/brzxn.bin

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_NEXT_DIR):
	mkdir -p $(BUILD_NEXT_DIR)

$(BUILD_DIR)/probe_version.inc $(BUILD_NEXT_DIR)/probe_version.inc: $(VERSION_SOURCE)
	@mkdir -p $(@D)
	@sed -n 's/^SERVER_VERSION = "\([^"]*\)"/    db "\1"/p' $< > $@
	@test -s $@ || (echo "ERROR: version missing in '$(VERSION_SOURCE)'"; exit 1)

$(BUILD_DIR)/loader_info.inc: $(BUILD_DIR)/brzx loader_info.py
	$(PYTHON) loader_info.py $<

$(BUILD_NEXT_DIR)/loader_info.inc: $(BUILD_NEXT_DIR)/brzxn $(BUILD_NEXT_DIR)/next_l2drv.bin loader_info.py
	$(PYTHON) loader_info.py $< $(BUILD_NEXT_DIR)/next_l2drv.bin

$(BUILD_DIR)/brzx.bin: $(DEFAULT_DEPS) pack_container.py zx0.py $(BUILD_DIR)/probe_version.inc $(BUILD_DIR)/loader_info.inc | $(BUILD_DIR)
	cd $(BUILD_DIR) && $(SJASMPLUS) --nologo $(PAYLOAD_FLAGS) --inc=. --inc="$(CURDIR)" --lst=brzx-audit.lst --sym=brzx-audit.sym "$(CURDIR)/$(SRC_MAIN)"
	$(PYTHON) pack_container.py --target classic --build-dir $(BUILD_DIR) --sym $(BUILD_DIR)/brzx-audit.sym --out $@
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

$(BUILD_DIR)/brzx: $(SRC_LOADER) payload_layout.inc dzx0_v2.inc crc16_fast.inc next_send_host.asm send_endpoint.inc send_host_store.inc Makefile | $(BUILD_DIR)
	cd $(BUILD_DIR) && $(SJASMPLUS) --nologo --inc="$(CURDIR)" --lst=brzx-loader.lst --sym=brzx-loader.sym "$(CURDIR)/$(SRC_LOADER)"
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

brzx: $(BUILD_DIR)/brzx.bin $(BUILD_DIR)/brzx
	@echo "brzx=$$(wc -c < $(BUILD_DIR)/brzx)  brzx.bin=$$(wc -c < $(BUILD_DIR)/brzx.bin)"

$(BUILD_NEXT_DIR)/brzxn.bin: $(NEXT_DEPS) pack_container.py zx0.py $(BUILD_NEXT_DIR)/probe_version.inc $(BUILD_NEXT_DIR)/loader_info.inc | $(BUILD_NEXT_DIR)
	cd $(BUILD_NEXT_DIR) && $(SJASMPLUS) --nologo --zxnext $(PAYLOAD_FLAGS) --inc=. --inc="$(CURDIR)" --lst=brzxn-audit.lst --sym=brzxn-audit.sym "$(CURDIR)/$(SRC_NEXT_MAIN)"
	$(PYTHON) pack_container.py --target next --build-dir $(BUILD_NEXT_DIR) --sym $(BUILD_NEXT_DIR)/brzxn-audit.sym --out $@
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

$(BUILD_NEXT_DIR)/next_l2drv.bin: next_l2drv.asm next_l2abi.inc next_ui_c.inc font64_bowl.inc send_selection.inc next_direct.inc next_drives.inc Makefile | $(BUILD_NEXT_DIR)
	cd $(BUILD_NEXT_DIR) && $(SJASMPLUS) --nologo --zxnext --inc="$(CURDIR)" --lst=next_l2drv.lst --sym=next_l2drv.sym "$(CURDIR)/next_l2drv.asm"
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

$(BUILD_NEXT_DIR)/brzxn: $(SRC_LOADER) $(SRC_NEXT_LOADER) next_rename.inc payload_layout.inc dzx0_v2.inc crc16_fast.inc next_banner.asm next_send_host.asm next_send_runtime.asm next_send_dialog.asm send_endpoint.inc send_selection.inc send_host_store.inc banner_next.inc next_l2abi.inc $(BUILD_NEXT_DIR)/next_l2drv.bin | $(BUILD_NEXT_DIR)
	cd $(BUILD_NEXT_DIR) && $(SJASMPLUS) --nologo --inc=. --inc="$(CURDIR)" --lst=brzxn-loader.lst --sym=brzxn-loader.sym "$(CURDIR)/$(SRC_NEXT_LOADER)"
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

$(BUILD_NEXT_DIR)/brzxmenu: next_menu_install.asm next_rename.inc | $(BUILD_NEXT_DIR)
	cd $(BUILD_NEXT_DIR) && $(SJASMPLUS) --nologo --sym=brzxmenu.sym ../../next_menu_install.asm

next-poc: $(BUILD_NEXT_DIR)/brzxn.bin $(BUILD_NEXT_DIR)/brzxn $(BUILD_NEXT_DIR)/brzxmenu
	@echo "brzxn=$$(wc -c < $(BUILD_NEXT_DIR)/brzxn)  brzxn.bin=$$(wc -c < $(BUILD_NEXT_DIR)/brzxn.bin)"

$(BUILD_NEXT_DIR)/brzxns: $(NEXT_SENDER_DEPS) | $(BUILD_NEXT_DIR)
	cd $(BUILD_NEXT_DIR) && $(SJASMPLUS) --nologo --zxnext --inc=../.. --lst=brzxns-audit.lst --sym=brzxns-audit.sym ../../$(SRC_NEXT_SENDER)
	@test -f $@ || (echo "ERROR: expected '$@' missing"; exit 1)

brzxns: $(BUILD_NEXT_DIR)/brzxns
	@echo "brzxns=$$(wc -c < $(BUILD_NEXT_DIR)/brzxns)"

# Legacy Next entry remains a test fixture; public sending uses BRZX/BRZXN.
senders: brzxns

test: brzx next-poc senders dev-payloads
	$(PYTHON) run_tests.py

clean:
	rm -rf $(BUILD_DIR)
