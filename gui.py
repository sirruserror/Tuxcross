"""Crosshair editor window."""
import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

import core  # noqa: E402

APP_ID = "io.github.tuxcross"
CSS = """
.tile { padding: 6px; }
.tile-delete { min-width: 24px; min-height: 24px; padding: 0; margin: 2px; }
.preview { border-radius: 12px; }
"""
SLIDERS = {
    "Lines": [("length", "Length"), ("thickness", "Thickness"), ("gap", "Gap"), ("angle", "Angle")],
    "Dot and ring": [("dot", "Dot size"), ("ring", "Ring radius"), ("ring_thickness", "Ring thickness")],
    "Look": [("outline", "Outline"), ("opacity", "Opacity")],
    "Position": [("x", "Horizontal offset"), ("y", "Vertical offset")],
}


def paint_crosshair(cr, crosshair, cx, cy, zoom):
    image = core.render(crosshair | {"x": 0, "y": 0})
    cr.save()
    cr.translate(cx, cy)
    cr.scale(zoom, zoom)
    cr.set_source_surface(image, -image.get_width() / 2, -image.get_height() / 2)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    cr.paint()
    cr.restore()


def paint_scene(cr, w, h):
    """Bright sky over dark ground, so contrast shows against both at once."""
    sky = cairo.LinearGradient(0, 0, 0, h / 2)
    sky.add_color_stop_rgb(0, 0.36, 0.55, 0.75)
    sky.add_color_stop_rgb(1, 0.85, 0.87, 0.84)
    cr.set_source(sky)
    cr.paint()
    ground = cairo.LinearGradient(0, h / 2, 0, h)
    ground.add_color_stop_rgb(0, 0.33, 0.36, 0.28)
    ground.add_color_stop_rgb(1, 0.10, 0.12, 0.10)
    cr.set_source(ground)
    cr.rectangle(0, h / 2, w, h / 2)
    cr.fill()
    cr.set_source_rgb(0.24, 0.29, 0.30)
    for x, width, height in ((0.05, 0.14, 0.20), (0.19, 0.08, 0.11), (0.70, 0.10, 0.15), (0.80, 0.16, 0.26)):
        cr.rectangle(x * w, h * (0.5 - height), width * w, h * height)
    cr.fill()


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Tuxcross", default_width=1040, default_height=760)
        self.config = core.load()
        self.loading = False  # true while widgets are being filled from the config
        self.adjustments = {}

        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        switch_label = Gtk.Label(label="_Show crosshair", use_underline=True, mnemonic_widget=self.switch)
        header = Adw.HeaderBar()
        header.pack_end(self.switch)
        header.pack_end(switch_label)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True,
                       margin_top=6, margin_bottom=18, margin_start=18, margin_end=18)
        self.preview = Gtk.DrawingArea(height_request=300, overflow=Gtk.Overflow.HIDDEN,
                                       css_classes=["preview"],
                                       accessible_role=Gtk.AccessibleRole.IMG)
        self.preview.update_property([Gtk.AccessibleProperty.LABEL], ["Crosshair preview"])
        self.preview.set_draw_func(self.draw_preview)
        main.append(self.preview)
        main.append(self.heading("Presets"))
        presets = self.tile_box()
        for name, shape in core.PRESETS.items():
            presets.append(self.tile(core.clean(shape), name))
        main.append(presets)

        save = Gtk.Button(label="Save current")
        save.connect("clicked", self.on_save)
        saved_heading = Gtk.Box(spacing=12)
        saved_heading.append(self.heading("Saved"))
        saved_heading.append(save)
        main.append(saved_heading)
        self.saved_empty = Gtk.Label(label="Crosshairs you save appear here.", xalign=0,
                                     css_classes=["dim-label"])
        main.append(self.saved_empty)
        self.saved_box = self.tile_box()
        main.append(self.saved_box)

        body = Gtk.Box()
        body.append(Gtk.ScrolledWindow(child=main, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        body.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        body.append(Gtk.ScrolledWindow(child=self.build_controls(), width_request=400, hexpand=False,
                                       hscrollbar_policy=Gtk.PolicyType.NEVER))

        view = Adw.ToolbarView(content=body)
        view.add_top_bar(header)
        self.toasts = Adw.ToastOverlay(child=view)
        self.set_content(self.toasts)

        self.fill_controls()
        self.fill_saved()
        self.sync_switch()
        self.switch.connect("notify::active", self.on_switch)
        # The toggle command may have changed the overlay while we were unfocused.
        self.connect("notify::is-active", lambda *_: self.sync_switch())

    # --- building blocks

    def heading(self, text):
        return Gtk.Label(label=text, xalign=0, hexpand=True, css_classes=["heading"])

    def tile_box(self):
        return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                           min_children_per_line=3, max_children_per_line=8,
                           column_spacing=6, row_spacing=6)

    def tile(self, shape, name, on_delete=None):
        area = Gtk.DrawingArea(content_width=72, content_height=64)
        area.set_draw_func(lambda _a, cr, w, h: paint_crosshair(cr, shape, w // 2, h // 2, 1))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(area)
        if not on_delete:
            box.append(Gtk.Label(label=name, css_classes=["caption"]))
        button = Gtk.Button(child=box, css_classes=["tile"])
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"Use {name}"])
        button.connect("clicked", lambda *_: self.use(shape))
        child = button
        if on_delete:
            delete = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=f"Delete {name}",
                                halign=Gtk.Align.END, valign=Gtk.Align.START,
                                css_classes=["tile-delete", "circular", "flat"])
            delete.connect("clicked", lambda *_: on_delete())
            child = Gtk.Overlay(child=button)
            child.add_overlay(delete)
        # Focus belongs to the button, not to the FlowBox cell around it.
        return Gtk.FlowBoxChild(child=child, focusable=False)

    def build_controls(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                       margin_top=6, margin_bottom=18, margin_start=18, margin_end=18)
        groups = {}
        for title, sliders in SLIDERS.items():
            group = groups[title] = Adw.PreferencesGroup(title=title)
            for key, label in sliders:
                group.add(self.slider_row(key, label))
            page.append(group)

        self.top = Adw.SwitchRow(title="Top line", subtitle="Turn off for a T-shape")
        self.top.connect("notify::active", lambda row, _: self.change("top", row.get_active()))
        groups["Lines"].add(self.top)

        self.color = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False),
                                           valign=Gtk.Align.CENTER)
        self.color.connect("notify::rgba", self.on_color)
        color_row = Adw.ActionRow(title="Color", activatable_widget=self.color)
        color_row.add_suffix(self.color)
        groups["Look"].add(color_row)

        self.monitors = [""]
        labels = ["Automatic"]
        for m in self.get_display().get_monitors():
            self.monitors.append(m.get_connector())
            labels.append(f"{m.get_connector()} · {m.get_model() or 'Unknown'}")
        if self.config["monitor"] not in self.monitors:  # unplugged: keep the choice
            self.monitors.append(self.config["monitor"])
            labels.append(f"{self.config['monitor']} (not connected)")
        self.monitor = Adw.ComboRow(title="Monitor", model=Gtk.StringList.new(labels),
                                    selected=self.monitors.index(self.config["monitor"]))
        self.monitor.connect("notify::selected", self.on_monitor)
        groups["Position"].add(self.monitor)

        shortcut = Adw.PreferencesGroup(
            title="Toggle in game",
            description="Assign a key to this command in your desktop's shortcut settings.")
        command = Adw.ActionRow(title="tuxcross toggle", css_classes=["monospace"])
        copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Copy command",
                          valign=Gtk.Align.CENTER, css_classes=["flat"])
        copy.connect("clicked", self.on_copy)
        command.add_suffix(copy)
        shortcut.add(command)
        page.append(shortcut)
        return page

    def slider_row(self, key, label):
        _, lo, hi = core.RANGES[key]
        adjustment = Gtk.Adjustment(lower=lo, upper=hi, step_increment=1, page_increment=5)
        adjustment.connect("value-changed", lambda a: self.change(key, round(a.get_value())))
        self.adjustments[key] = adjustment
        scale = Gtk.Scale(adjustment=adjustment, digits=0, draw_value=True, width_request=190,
                          value_pos=Gtk.PositionType.RIGHT, valign=Gtk.Align.CENTER)
        scale.update_property([Gtk.AccessibleProperty.LABEL], [label])
        row = Adw.ActionRow(title=label)
        row.add_suffix(scale)
        return row

    def draw_preview(self, _area, cr, w, h):
        paint_scene(cr, w, h)
        shape = self.config["current"]
        size = core.render(shape | {"x": 0, "y": 0}).get_height()
        paint_crosshair(cr, shape, w // 2, h // 2, max(1, min(6, h // size)))
        # Actual-size inset
        side = min(110, h // 2)
        x, y = w - side - 12, h - side - 12
        cr.rectangle(x, y, side, side)
        cr.clip()
        cr.set_source_rgb(0.13, 0.14, 0.16)
        cr.paint()
        paint_crosshair(cr, shape, x + side // 2, y + side // 2, 1)
        cr.set_source_rgb(1, 1, 1)
        cr.set_font_size(11)
        cr.move_to(x + 8, y + side - 8)
        cr.show_text("Actual size")

    # --- state

    def change(self, key, value):
        if self.loading or self.config["current"][key] == value:
            return
        self.config["current"][key] = value
        self.apply()

    def apply(self):
        core.save(self.config)
        core.update(self.config["current"])
        self.preview.queue_draw()

    def use(self, shape):
        """Load a shape but keep the position: that belongs to the screen, not the design."""
        current = self.config["current"]
        self.config["current"] = shape | {"x": current["x"], "y": current["y"]}
        self.fill_controls()
        self.apply()

    def fill_controls(self):
        self.loading = True
        for key, adjustment in self.adjustments.items():
            adjustment.set_value(self.config["current"][key])
        self.top.set_active(self.config["current"]["top"])
        rgba = Gdk.RGBA()
        rgba.parse(self.config["current"]["color"])
        self.color.set_rgba(rgba)
        self.loading = False

    def fill_saved(self):
        self.saved_box.remove_all()
        for i, shape in enumerate(self.config["saved"]):
            self.saved_box.append(
                self.tile(shape, f"saved crosshair {i + 1}", lambda i=i: self.delete_saved(i)))
        self.saved_empty.set_visible(not self.config["saved"])
        self.saved_box.set_visible(bool(self.config["saved"]))

    def on_save(self, _button):
        self.config["saved"].append(dict(self.config["current"]))
        core.save(self.config)
        self.fill_saved()

    def delete_saved(self, index):
        shape = self.config["saved"].pop(index)
        core.save(self.config)
        self.fill_saved()

        def undo(_toast):
            self.config["saved"].insert(index, shape)
            core.save(self.config)
            self.fill_saved()

        toast = Adw.Toast(title="Crosshair deleted", button_label="Undo")
        toast.connect("button-clicked", undo)
        self.toasts.add_toast(toast)

    def on_color(self, button, _param):
        c = button.get_rgba()
        self.change("color", "#%02x%02x%02x" % tuple(round(v * 255) for v in (c.red, c.green, c.blue)))

    def on_monitor(self, row, _param):
        self.config["monitor"] = self.monitors[row.get_selected()]
        core.save(self.config)
        if core.overlay_pid():
            self.show_overlay()

    def on_copy(self, _button):
        self.get_clipboard().set("tuxcross toggle")
        self.toasts.add_toast(Adw.Toast(title="Command copied"))

    def show_overlay(self):
        try:
            core.start(self.config)
        except RuntimeError as e:
            self.toasts.add_toast(Adw.Toast(title=str(e), use_markup=False, timeout=0))
        self.sync_switch()

    def sync_switch(self):
        self.switch.set_active(core.overlay_pid() is not None)

    def on_switch(self, switch, _param):
        if switch.get_active() == (core.overlay_pid() is not None):
            return
        if switch.get_active():
            self.show_overlay()
        else:
            core.stop()


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.PREFER_DARK)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        (self.get_active_window() or Window(self)).present()
