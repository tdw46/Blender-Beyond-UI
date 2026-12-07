from .gpu import style
from .gpu.paint import gpu_state
from .stylesheet import accent_palette


def prepare(canvas, rect, clip):
    if not canvas.visible:
        return ()
    x, y, w, h = rect
    cx, cy, cw, ch = clip
    sx, sy = w / max(1, canvas._width), h / max(1, canvas.height)
    if sx <= 0 or sy <= 0 or cw <= 0 or ch <= 0:
        return ()
    shift = canvas.page_motion.position('slide', 0.0) if hasattr(canvas, 'page_motion') else 0.0
    active = []
    for key, control in tuple(canvas._attention_controls.items()):
        if canvas.controls.get(key) is not control:
            canvas._attention_controls.pop(key, None)
            continue
        a, b, c, d = control.rect
        bounds = x + (a + shift) * sx, y + h - (b + d) * sy, c * sx, d * sy
        a, b, c, d = bounds
        if (c <= 0 or d <= 0 or not control.enabled or canvas.overlay or canvas.context_menu
                or a >= cx + cw or a + c <= cx or b >= cy + ch or b + d <= cy):
            control.motion.clear()
            continue
        control.motion.attention()
        if control.motion.attention_start is not None:
            active.append((control, bounds))
    return active


def draw(canvas, active, rect, clip, preferences, font):
    import gpu
    from .gpu.typography import flush_text

    flush_text(font)
    palette = style.theme_palette(preferences, reference=canvas.theme.palette == 'REFERENCE')
    sheet = canvas.theme.stylesheet
    if sheet:
        palette = sheet.palette(palette)
    scale = min(rect[2] / max(1, canvas._width), rect[3] / max(1, canvas.height))
    with gpu_state():
        previous = gpu.state.scissor_get()
        x, y = max(previous[0], clip[0]), max(previous[1], clip[1])
        right = min(previous[0] + previous[2], clip[0] + clip[2])
        top = min(previous[1] + previous[3], clip[1] + clip[3])
        gpu.state.scissor_set(int(x), int(y), max(0, int(right - x)), max(0, int(top - y)))
        for control, bounds in active:
            amount = control.motion.attention_amount()
            if amount <= 0:
                continue
            colors = sheet.control_palette(palette, control) if sheet else palette
            inline = control.options.get('_inline_sheet')
            if inline:
                colors = inline.palette(colors)
            colors = accent_palette(colors, control)
            radius = control.options.get('_inline_style', {}).get('radius', canvas.theme.radius) * scale
            a, b, w, h = bounds
            with control.motion.deform('body', bounds):
                for spread, opacity in ((4.0, .08), (2.0, .16), (0.0, .5)):
                    pad = spread * scale
                    style.draw(a - pad, b - pad, w + 2 * pad, h + 2 * pad,
                               (*colors['accent'][:3], opacity * amount),
                               radius=radius + pad, border=2.0 * scale)
