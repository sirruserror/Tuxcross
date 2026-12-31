"""Run: python3 test_core.py"""
import core


def pixels(c):
    s = core.render(core.clean(c))
    w, h, data = s.get_width(), s.get_height(), bytes(s.get_data())
    return w, h, {(i % w - w // 2, i // w - h // 2): data[i * 4 + 3]
                  for i in range(w * h) if data[i * 4 + 3]}


for name, shape in core.PRESETS.items():
    w, h, lit = pixels(shape)
    assert w % 2 == h % 2 == 0 and lit, name  # even canvas keeps the centre exact
    assert all(-w // 2 < x < w // 2 - 1 and -h // 2 < y < h // 2 - 1 for x, y in lit), f"{name} clipped"
    if shape.get("top", True) and not shape.get("angle"):
        # Mirror around the centre edge, or around pixel 0 for odd widths.
        # Curved edges get a small tolerance for antialiasing noise.
        assert any(all(abs(a - lit.get((k - x, k - y), 0)) < 30 for (x, y), a in lit.items())
                   for k in (-1, 0)), f"{name} off centre"

# A 2px dot covers exactly the four centre pixels.
assert pixels({"length": 0, "dot": 2, "outline": 0})[2].keys() == {(-1, -1), (0, -1), (-1, 0), (0, 0)}
# Offsets move the drawing, not the canvas centre.
assert pixels({"length": 0, "dot": 2, "outline": 0, "x": 5, "y": -3})[2].keys() == {(4, -4), (5, -4), (4, -3), (5, -3)}
# Bad config never raises.
bad = core.clean({"length": "x", "gap": 1e999, "dot": 9999, "color": "red"})
assert (bad["length"], bad["gap"], bad["dot"], bad["color"]) == (8, 4, 30, "#00ff66")
assert core.clean(None) == core.DEFAULT
print("ok")
