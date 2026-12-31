PREFIX ?= $(HOME)/.local
APP = $(PREFIX)/share/tuxcross
ID = io.github.tuxcross
XDG_SHELL = $(shell pkg-config --variable=pkgdatadir wayland-protocols)/stable/xdg-shell/xdg-shell.xml
LAYER = protocol/wlr-layer-shell-unstable-v1.xml
CFLAGS ?= -O2 -Wall

tuxcross-overlay: overlay.c layer-shell.h layer-shell.c xdg-shell.c
	$(CC) $(CFLAGS) -o $@ overlay.c layer-shell.c xdg-shell.c $(shell pkg-config --cflags --libs wayland-client)

layer-shell.h: $(LAYER)
	wayland-scanner client-header $< $@
layer-shell.c: $(LAYER)
	wayland-scanner private-code $< $@
xdg-shell.c: # layer-shell refers to xdg_popup
	wayland-scanner private-code $(XDG_SHELL) $@

test: tuxcross-overlay
	python3 test_core.py

install: tuxcross-overlay
	install -d $(APP) $(PREFIX)/bin $(PREFIX)/share/applications $(PREFIX)/share/icons/hicolor/scalable/apps
	install -m755 tuxcross tuxcross-overlay $(APP)
	install -m644 core.py gui.py $(APP)
	ln -sf $(APP)/tuxcross $(PREFIX)/bin/tuxcross
	install -m644 tuxcross.svg $(PREFIX)/share/icons/hicolor/scalable/apps/$(ID).svg
	sed 's|@BIN@|$(PREFIX)/bin/tuxcross|' $(ID).desktop.in > $(PREFIX)/share/applications/$(ID).desktop

uninstall:
	rm -f $(APP)/tuxcross $(APP)/tuxcross-overlay $(APP)/core.py $(APP)/gui.py $(PREFIX)/bin/tuxcross
	rm -f $(PREFIX)/share/icons/hicolor/scalable/apps/$(ID).svg $(PREFIX)/share/applications/$(ID).desktop

clean:
	rm -f tuxcross-overlay layer-shell.h layer-shell.c xdg-shell.c

.PHONY: test install uninstall clean
