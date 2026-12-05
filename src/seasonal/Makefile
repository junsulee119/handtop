# handtop-seasonal: plain C Wayland client (wl_shm + wlr-layer-shell + wlr-foreign-toplevel-management).
# Needs wayland-scanner and the wayland-client development files (pkg-config).
#   make                                      native build
#   make CC=aarch64-linux-gnu-gcc SYSROOT=/path/to/arm64/rootfs    cross build (build/07b-osd.sh)
CFLAGS ?= -O2
CFLAGS += -Wall -Wextra -Wno-unused-parameter -std=gnu11
SYSROOT ?=
PKG_CONFIG ?= pkg-config
ifneq ($(SYSROOT),)
  SYSFLAGS := --sysroot=$(SYSROOT)
  PKG_CONFIG := PKG_CONFIG_SYSROOT_DIR=$(SYSROOT) \
    PKG_CONFIG_LIBDIR=$(SYSROOT)/usr/lib/aarch64-linux-gnu/pkgconfig:$(SYSROOT)/usr/share/pkgconfig pkg-config
  WL_PROTOCOLS ?= $(SYSROOT)/usr/share/wayland-protocols
endif
WL_PROTOCOLS ?= $(shell $(PKG_CONFIG) --variable=pkgdatadir wayland-protocols)
XDG_SHELL := $(WL_PROTOCOLS)/stable/xdg-shell/xdg-shell.xml   # layer-shell's popups refer to it
WAYLAND_SCANNER ?= wayland-scanner
LAYER_SHELL := ../osd/protocol/wlr-layer-shell-unstable-v1.xml   # shared with rg35xxh-osd
TOPLEVEL := protocol/wlr-foreign-toplevel-management-unstable-v1.xml
GEN := gen
PROTO_H := $(GEN)/wlr-layer-shell-unstable-v1-client-protocol.h \
           $(GEN)/wlr-foreign-toplevel-management-unstable-v1-client-protocol.h
PROTO_C := $(GEN)/wlr-layer-shell-unstable-v1-protocol.c $(GEN)/wlr-foreign-toplevel-management-unstable-v1-protocol.c \
           $(GEN)/xdg-shell-protocol.c

handtop-seasonal: handtop-seasonal.c $(PROTO_H) $(PROTO_C)
	$(CC) $(SYSFLAGS) $(CFLAGS) -I$(GEN) $(shell $(PKG_CONFIG) --cflags wayland-client) -o $@ \
	  handtop-seasonal.c $(PROTO_C) $(LDFLAGS) $(shell $(PKG_CONFIG) --libs wayland-client) -lm

$(GEN)/wlr-layer-shell-unstable-v1-client-protocol.h: $(LAYER_SHELL)
	mkdir -p $(GEN) && $(WAYLAND_SCANNER) client-header $< $@
$(GEN)/wlr-layer-shell-unstable-v1-protocol.c: $(LAYER_SHELL)
	mkdir -p $(GEN) && $(WAYLAND_SCANNER) private-code $< $@
$(GEN)/%-client-protocol.h: protocol/%.xml
	mkdir -p $(GEN) && $(WAYLAND_SCANNER) client-header $< $@
$(GEN)/xdg-shell-protocol.c: $(XDG_SHELL)
	mkdir -p $(GEN) && $(WAYLAND_SCANNER) private-code $< $@
$(GEN)/%-protocol.c: protocol/%.xml
	mkdir -p $(GEN) && $(WAYLAND_SCANNER) private-code $< $@

clean:
	rm -rf $(GEN) handtop-seasonal
.PHONY: clean
