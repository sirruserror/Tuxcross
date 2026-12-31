# Tuxcross

A crosshair overlay for games on Linux (Wayland). Pick a preset or design your own; it stays above fullscreen games and lets every click through.

![Tuxcross editor](screenshot.png)

## Install

Needs a C compiler, `wayland-scanner`, `wayland-protocols`, Python 3, GTK 4, libadwaita, PyGObject and pycairo.

    git clone https://github.com/sirruserror/Tuxcross
    cd Tuxcross
    make install      # into ~/.local; `make uninstall` removes it

## Use

    tuxcross          # open the editor
    tuxcross toggle   # show or hide; bind this to a key in your desktop settings
    tuxcross on | off

The crosshair stays up after you close the editor. Settings live in `~/.config/tuxcross/config.json`.

## How it stays light

The editor draws the crosshair once and hands the image to `tuxcross-overlay`, a small C program with no GPU context. It shows that image and sleeps until the image changes. Hiding the crosshair ends the process.

The desktop compositor still has to blend the crosshair over the game, which can turn off direct scanout.

## Limits

- Needs a compositor with `wlr-layer-shell`: KDE Plasma, Hyprland, Sway and similar. GNOME, X11 sessions and games inside a nested gamescope are not supported.
- On monitors with fractional scaling, the compositor resizes the crosshair, so it may look soft.
- If your compositor blurs or fades windows, exclude the window class `tuxcross-overlay`.
- Tuxcross does not touch the game process, but some games and tournaments ban crosshair overlays. Check the rules.

## License

[Apache 2.0](LICENSE). `protocol/wlr-layer-shell-unstable-v1.xml` comes from wlr-protocols and keeps its own license, stated in the file.
