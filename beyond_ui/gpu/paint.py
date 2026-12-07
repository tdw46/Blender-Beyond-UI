"""Canvas painter. Own touched GPU state; share retained style batches."""

from contextlib import contextmanager, nullcontext
from functools import lru_cache
from ..stylesheet import accent_palette
from . import style, glass, typography, skin, is_windows_vulkan
from ..editing import display_number
from ..menu_metrics import Metrics as menu_metrics

_REST = nullcontext()
_NATIVE_PANEL = __name__.endswith("._win_panel")


@contextmanager
def gpu_state():
    import gpu

    state = (
        gpu.state.blend_get(),
        gpu.state.depth_test_get(),
        gpu.state.depth_mask_get(),
        gpu.state.viewport_get(),
        gpu.state.scissor_get(),
    )
    try:
        gpu.state.blend_set("ALPHA")
        gpu.state.depth_test_set("NONE")
        gpu.state.depth_mask_set(False)
        yield
    finally:
        gpu.state.blend_set(state[0])
        gpu.state.depth_test_set(state[1])
        gpu.state.depth_mask_set(state[2])
        gpu.state.viewport_set(*state[3])
        gpu.state.scissor_set(*state[4])


@lru_cache(maxsize=2048)
def measure(font, size, text):
    import blf

    blf.size(font, size)
    return blf.dimensions(font, text)


@contextmanager
def _moving_control(font, control, rect, slider):
    body = not slider and (control.kind != "toggle" or control.options.get("bool_button"))
    with (typography.motion_text(font, control.motion),
          control.motion.deform("reveal", rect),
          control.motion.deform("body", rect) if body else _REST,
          typography.submitted_text(font)):
        yield


def paint(
    canvas,
    rect,
    clip,
    *,
    preferences=None,
    font=0,
    backdrop=None,
    palette=None,
    background=True,
    controls=True,
    overlays=True,
    composite_overlays=False,
):
    """rect/clip use bottom-left region pixels; logical layout is top-down.

    Use a privately loaded font: BLF has no getters for all font state, so font
    zero is suitable only when the host explicitly owns that state for this draw.
    The host must intersect any enclosing nonrectangular/scroll clip itself.
    """
    import blf

    # Double precision through layout, clipping and centering in the compiled path.
    x: float
    y: float
    w: float
    h: float
    cx: float
    cy: float
    cw: float
    ch: float
    sx: float
    sy: float
    scale: float
    shift: float
    x, y, w, h = rect
    cx, cy, cw, ch = clip
    if not canvas.visible or w <= 0 or h <= 0 or cw <= 0 or ch <= 0:
        return 0
    retained_widgets = _NATIVE_PANEL or is_windows_vulkan()
    sx = w / max(1.0, canvas._width)
    sy = h / max(1.0, canvas.height)
    scale = min(sx, sy)
    logical = ((cx - x) / sx, (y + h - cy - ch) / sy, cw / sx, ch / sy)
    host_theme = None
    if palette is None:
        host_theme = palette = style.theme_palette(
            preferences, reference=canvas.theme.palette == "REFERENCE"
        )
    t = canvas.theme
    if t.stylesheet is not None:
        palette = t.stylesheet.palette(palette)

    offset = getattr(canvas, "page_motion", None)
    shift = offset.position("slide", 0.0) if offset else 0.0

    def mapped(r):
        a: float
        b: float
        c: float
        d: float
        a, b, c, d = r
        return x + (a + shift) * sx, y + h - (b + d) * sy, c * sx, d * sy

    current_style = {}

    def text(
        value,
        r,
        ink,
        role="body",
        *,
        center=False,
        right_align=False,
        editor=None,
        inset=6,
        right_inset=4,
        icon=None,
        icon_value=0,
        trailing_icon=None,
        record=False,
    ):
        a: float
        b: float
        c: float
        d: float
        size: float
        left: float
        bottom: float
        right: float
        top: float
        group_left: float
        gutter: float
        tail_gutter: float
        origin: float
        face_role = role
        if current_style.get("font_weight") == "bold":
            face_role = "title"
        elif current_style.get("font_weight") == "normal":
            face_role = "body"
        alignment = current_style.get("text_align")
        if alignment and editor is None:
            center, right_align = alignment == "CENTER", alignment == "RIGHT"
        active_font = typography.face(font, face_role)
        a, b, c, d = r
        size = (
            current_style.get("font_size", t.font_size)
            * scale
            * (12 / 11 if role == "title" else 9 / 11 if role == "secondary" else 1)
        )
        blf.size(active_font, size)
        icon_only = not value and (
            icon not in {None, "", "NONE", 0} or bool(icon_value)
        )
        left = max(a + (0 if icon_only and center else inset) * scale, cx)
        bottom = b if record else max(b, cy)
        right = min(a + c - (0 if icon_only and center else right_inset) * scale, cx + cw)
        top = b + d if record else min(b + d, cy + ch)
        if right <= left or top <= bottom:
            return
        has_icon = icon not in {None, "", "NONE", 0} or bool(icon_value)
        icon_size = (
            t.icon_size
            if t.stylesheet
            else (14 if getattr(canvas, "panel_layout", False) else 12)
        )
        icon_size = current_style.get("icon_size", icon_size)
        has_icon = has_icon and right - left >= (icon_size + (0 if icon_only else 4)) * scale
        gutter = (icon_size + 6 if value else icon_size) * scale if has_icon else 0
        tail = trailing_icon not in {None, "", "NONE", 0}
        tail_gutter = (icon_size + 6) * scale if tail else 0
        end_icon = tail and current_style.get("trailing_icon_align") == "end"
        if end_icon:
            right -= tail_gutter
            tail_gutter = 0
        group_left = (
            max(
                left,
                a
                + (c - measure(active_font, size, str(value))[0] - gutter - tail_gutter)
                / 2,
            )
            if center
            else (
                max(
                    left,
                    right
                    - measure(active_font, size, str(value))[0]
                    - gutter
                    - tail_gutter,
                )
                if right_align
                else left
            )
        )
        disclosure = bool(value) and icon in {'TRIA_RIGHT', 'TRIA_DOWN', 'DISCLOSURE_TRI_RIGHT', 'DISCLOSURE_TRI_DOWN'}
        if disclosure:
            group_left = left if not center else max(left, a+(c-measure(active_font,size,str(value))[0])/2-gutter)
        if has_icon:
            icon_left = left if disclosure else group_left
            icon_rect = (
                icon_left,
                b + (d - icon_size * scale) / 2,
                icon_size * scale,
                icon_size * scale,
            )
            if record:
                from . import icons
                quad = icons.atlas_quad(icon, icon_left + icon_size / 2 * scale,
                                        b + d / 2, icon_size * scale)
                if quad is None:
                    return None
            else:
                handled = (
                    canvas.icon_renderer(icon, icon_value, icon_rect, ink)
                    if canvas.icon_renderer
                    else False
                )
                if not handled:
                    style.icon(
                        icon,
                        icon_left + icon_size / 2 * scale,
                        b + d / 2,
                        icon_size * scale,
                        ink,
                        palette=palette,
                    )
            left = group_left + gutter
        origin = group_left + gutter
        if record:
            return (quad if has_icon else None, active_font, size, left, right, origin,
                    (d - measure(active_font, size, "H")[1]) / 2)
        if tail:
            tail_x = right + 6 * scale if end_icon else min(
                right - icon_size * scale,
                origin + measure(active_font, size, str(value))[0] + 6 * scale,
            )
            if tail_x >= origin:
                icon_rect = (
                    tail_x,
                    b + (d - icon_size * scale) / 2,
                    icon_size * scale,
                    icon_size * scale,
                )
                handled = (
                    canvas.icon_renderer(trailing_icon, 0, icon_rect, ink)
                    if canvas.icon_renderer
                    else False
                )
                if not handled:
                    style.icon(
                        trailing_icon,
                        tail_x + icon_size * scale / 2,
                        b + d / 2,
                        icon_size * scale,
                        ink,
                        palette=palette,
                    )
                # Leave room for hinted glyph ink beyond its advance width.
                # Clipping exactly at the measured advance can drop the final
                # glyph at small host scales even with ample button space.
                right = min(right, tail_x - 2 * scale)
        if editor is not None:
            cursor = measure(active_font, size, value[: editor.cursor])[0]
            origin = left - max(0, cursor - max(0, right - left - 2 * scale))
            start, end = sorted((editor.anchor, editor.cursor))
            start = max(left, origin + measure(active_font, size, value[:start])[0])
            end = min(right, origin + measure(active_font, size, value[:end])[0])
            if end > start:
                style.draw(
                    start,
                    bottom + 2 * scale,
                    end - start,
                    top - bottom - 4 * scale,
                    palette["selected"],
                    radius=0,
                )
            caret = max(left, min(right - scale, origin + cursor))
            style.draw(
                caret,
                bottom + 4 * scale,
                scale,
                max(0, top - bottom - 8 * scale),
                ink,
                radius=0,
            )
        # Icons, trailing artwork and the caret have already been submitted.
        if _NATIVE_PANEL and not value and editor is None:
            return
        blf.enable(active_font, blf.CLIPPING)
        try:
            blf.clipping(active_font, left, bottom, right, top)
            blf.color(active_font, *ink)
            blf.position(
                active_font,
                origin,
                b + (d - measure(active_font, size, "H")[1]) / 2,
                0,
            )
            typography.draw_text(active_font, value, ink, palette.get("text_effects"), scale)
        finally:
            blf.disable(active_font, blf.CLIPPING)

    def wrapped_button(control, r, ink, *, icon_plan=False):
        a, b, c, d = r
        lines, step, lead, tail, inset = control.options["_button_lines"]
        role = control.options.get("text_role", "body")
        quad = None
        if icon_plan and (not lead or tail or control.options.get("icon_value")):
            return None
        aligned = current_style.get("text_align", "CENTER")
        start = a + inset * scale
        end = a + c - tail * scale
        if lead:
            if aligned == "CENTER":
                face_role = "title" if current_style.get("font_weight") == "bold" else role
                face = typography.face(font, face_role)
                size = current_style.get("font_size", t.font_size) * scale
                size *= 12/11 if role == "title" else 9/11 if role == "secondary" else 1
                label_width = max(measure(face, size, line)[0] for line in lines)
                group_width = lead * scale + label_width + 2  # room for glyph overhang
                start += max(0, (end - start - group_width) / 2)
                end = min(end, start + group_width)
            icon_size = min((lead - 6) * scale, d, max(0, end - start))
            if icon_size > 0:
                icon = control.options.get("icon")
                icon_value = control.options.get("icon_value", 0)
                box = (start, b + (d - icon_size) / 2, icon_size, icon_size)
                if icon_plan:
                    from . import icons
                    quad = icons.atlas_quad(icon, start + icon_size / 2, b + d / 2, icon_size)
                elif not (canvas.icon_renderer and canvas.icon_renderer(icon, icon_value, box, ink)):
                    style.icon(icon, start + icon_size / 2, b + d / 2, icon_size, ink, palette=palette)
            start += lead * scale
        if icon_plan and quad is None:
            return None
        if tail:
            glyph = control.options.get("trailing_icon") or "▾"
            style.icon(glyph, a+c-tail*scale/2, b+d/2, min(tail-4, t.icon_size)*scale, ink)
        top = b + (d + len(lines)*step*scale)/2
        run = [] if icon_plan else None
        for i, line in enumerate(lines):
            row = (start, top-(i+1)*step*scale, max(0, end-start), step*scale)
            glyph = text(line, row, ink, role, inset=0, right_inset=0, center=True, record=icon_plan)
            if icon_plan and glyph is not None:
                run.append((line, row[1], row[3], glyph))
        if icon_plan:
            return quad, tuple(run)

    def surface(r, ink, radius=None, flat=False):
        radius = current_style.get("radius", t.radius if radius is None else radius)
        if flat:
            skin.inset(r,palette,scale=scale,radius=radius,backdrop=backdrop,tint=ink)
            return
        if backdrop is None or not glass.lens(backdrop, r, radius * scale, ink):
            skin.draw(
                r,
                ink,
                ink if flat else style.shade(ink, 0.025),
                radius=radius * scale,
                border=0.6 * scale,
            )
        if flat:
            skin.inset_outline(r, palette, scale, radius)

    def editing_text(control, value, r, ink):
        """Keep the label outside the editable value's selection and caret."""
        a, b, c, d = r
        label_width = (
            min(
                max(0, c - 40 * scale),
                measure(
                    typography.face(font, "body"),
                    t.font_size * scale,
                    control.label + "  ",
                )[0],
            )
            if control.label
            else 0
        )
        if label_width:
            text(control.label, (a, b, label_width + 6 * scale, d), ink)
        text(value, (a + label_width, b, c - label_width, d), ink, editor=canvas.editor)

    queued_buttons = []

    if _NATIVE_PANEL:
        queued_keys = set()
        queued_labels = []

        def flush_stationary():
            nonlocal palette, current_style
            if not queued_keys:
                return
            saved = palette, current_style
            from . import icons
            owner = glass._owners.get(backdrop)
            painter = getattr(canvas, "_panel_card_surfaces", None)
            # Preserve the ordinary draw order at unsupported targets or capabilities.
            grouped = (len(queued_buttons) >= 2 and painter and owner and owner["slot"] >= 0
                       and "sample_rect" in owner)
            glyphs = []
            plans = []
            if grouped:
                from ..widgets.preview_icon import PreviewIcons
                bank = getattr(canvas, "preview_icons", None)
                grouped = (type(bank) is PreviewIcons
                           and getattr(canvas.icon_renderer, "__func__", None) is PreviewIcons.draw_icon)
            if grouped:
                for button, (a,b,c,d), palette, current_style in queued_buttons:
                    opts = button.options
                    key = (canvas.layout_count, font, scale, cx, cw, a, c, d, button.label,
                           opts.get("icon"), opts.get("icon_value"), opts.get("text_role", "body"),
                           opts.get("text_inset", 6), current_style.get("font_size", t.font_size),
                           current_style.get("font_weight"), current_style.get("text_align"),
                           current_style.get("icon_size", t.icon_size), id(font), id(current_style), opts.get("_button_lines"))
                    cached = getattr(button, "_panel_text_layout", None)
                    if cached is None or cached[0] != key:
                        if opts.get("_button_lines"):
                            plan = wrapped_button(button, (a, 0., c, d), palette["text"], icon_plan=True)
                        else:
                            plan = None if opts.get("icon_value") else text(
                                button.label, (a,0.,c,d), palette["text"], opts.get("text_role", "body"),
                                center=True, icon=opts.get("icon"), inset=opts.get("text_inset", 6), record=True)
                        cached = button._panel_text_layout = (key, plan)
                    if cached[1] is None or cached[1][0] is None:
                        grouped = False
                        break
                    plans.append(cached[1])
                if grouped:
                    grouped = painter.draw_buttons(queued_buttons, plans, owner, canvas, x, y + h,
                                                   sx, sy, scale, shift)

            for index, (button, bounds, palette, current_style) in enumerate(queued_buttons):
                opts = button.options
                if not grouped:
                    radius = current_style.get("radius", t.radius)
                    surface(bounds, palette["field"])
                    token = current_style.get("button_artwork")
                    if token:
                        icons.artwork_surface(token, bounds, radius * scale)
                    skin.inset_outline(bounds, palette, scale, radius)
                role = "text" if "color" in current_style else current_style.get("color_role", "text")
                ink = palette.get("accent_text", palette[role]) if role == "accent" else palette[role]
                if opts.get("_button_lines"):
                    if grouped:
                        for line, relative_y, height, glyph in plans[index][1]:
                            _, face, size, left, right, origin, offset = glyph
                            y0 = bounds[1] + relative_y
                            bottom, top = max(cy, y0), min(cy + ch, y0 + height)
                            if line and top > bottom and right > left:
                                glyphs.append((face, size, left, bottom, right, top, origin,
                                               y0 + offset, ink, line, palette.get("text_effects")))
                    else:
                        wrapped_button(button, bounds, ink)
                elif grouped:
                    if button.label:
                        _, face, size, left, right, origin, offset = plans[index]
                        bottom, top = max(cy, bounds[1]), min(cy + ch, bounds[1] + bounds[3])
                        if top > bottom and right > left:
                            glyphs.append((face, size, left, bottom, right, top, origin, bounds[1]+offset,
                                           ink, button.label, palette.get("text_effects")))
                else:
                    text(button.label, bounds, ink, opts.get("text_role", "body"), center=True,
                         icon=opts.get("icon"), icon_value=opts.get("icon_value", 0),
                         inset=opts.get("text_inset", 6))
            for button, bounds, palette, current_style in queued_labels:
                lines = button.options["_wrapped_lines"]
                a, b, c, d = bounds
                lh = current_style.get("line_height", current_style.get("font_size", t.font_size)*1.55)*scale
                key = (canvas.layout_count, font, scale, cx, cw, a, c, lh, lines, current_style.get("font_size", t.font_size),
                       current_style.get("font_weight"), current_style.get("text_align"), id(font), id(current_style))
                cached = getattr(button, "_panel_label_layout", None)
                if cached is None or cached[0] != key:
                    layouts = tuple(text(line, (a,0.,c,lh), palette["text"], inset=6, right_inset=4, record=True)
                                    for line in lines)
                    cached = button._panel_label_layout = key, layouts
                ink = palette["text"]
                for index, (line, layout) in enumerate(zip(lines, cached[1])):
                    if not line or layout is None:
                        continue
                    _, face, size, left, right, origin, offset = layout
                    y0 = b + d - (index+1)*lh
                    bottom, top = max(cy, y0), min(cy+ch, y0+lh)
                    if top > bottom and right > left:
                        glyphs.append((face, size, left, bottom, right, top, origin, y0+offset,
                                       ink, line, palette.get("text_effects")))
            # These clips are disjoint and remain in the enclosing panel matrix.
            # Submit Blender's glyphs while the font and clip are still owned.
            last_face = None
            last_size = None
            try:
                for face, size, left, bottom, right, top, px, py, ink, value, effects in glyphs:
                    if face != last_face:
                        if last_face is not None:
                            blf.disable(last_face, blf.CLIPPING)
                        blf.enable(face, blf.CLIPPING)
                        last_face, last_size = face, None
                    if size != last_size:
                        blf.size(face, size)
                        last_size = size
                    blf.clipping(face, left, bottom, right, top)
                    blf.position(face, px, py, 0)
                    typography.draw_text(face, value, ink, effects, scale)
            finally:
                if last_face is not None:
                    blf.disable(last_face, blf.CLIPPING)
            queued_labels.clear()
            typography.flush_text(font)
            queued_buttons.clear()
            queued_keys.clear()
            palette, current_style = saved

    feedback_now = canvas.value_feedback.clock()
    count = 0
    animation_colors = None
    status_colors = None
    base_palette = palette
    tip = getattr(canvas, "_control_tip", None)
    has_popup = bool(canvas.overlay or canvas.context_menu or (tip and tip.tooltip))
    # Reuse a static panel behind a popup. Record only scalar inputs already
    # read for visible controls. Custom widgets and active edits can paint
    # additional content, so their covered crop refreshes on host redraw.
    underlay = object() if controls else None
    samples = [] if controls and has_popup and not (canvas.edit or canvas._moving or canvas._composites) else None
    numeric_states = (
        {}
    )  # Resolve shared scene/view settings once per visible host paint.
    with glass.optical_scope(glass.active_optics, getattr(canvas, "glass_optics", glass.DEFAULT_GLASS)), gpu_state(), typography.submitted_text(font):
        # Geometry is clipped via scissor rectangle as well as logical culling.
        # The caller establishes scissor enable; no unsupported getter is used.
        import gpu

        gpu.state.scissor_set(int(cx), int(cy), max(0, int(cw)), max(0, int(ch)))
        if background:
            style.draw(*rect, palette["bg"], radius=t.radius * scale)
        chrome_drawn = False
        if controls and _NATIVE_PANEL and backdrop:
            from .panel_chrome import draw_card_surfaces
            chrome_drawn = draw_card_surfaces(canvas, backdrop, palette,
                                               x, y + h, sx, sy, scale, shift)
        if controls and not chrome_drawn:
            for card in getattr(canvas, "_style_cards", ()):
                if card[1] + card[3] > logical[1] and card[1] < logical[1] + logical[3]:
                    bounds_px = mapped(card)
                    surface(bounds_px, palette["card"])
                    skin.inset_outline(bounds_px, palette, scale, t.radius)
            for bounds, options in getattr(canvas, "_style_surfaces", ()):
                if bounds[1] + bounds[3] <= logical[1] or bounds[1] >= logical[1] + logical[3]:
                    continue
                radius = options.get("surface_radius", t.radius)
                tint = options.get("surface_color", palette[options["surface"]])
                opacity = options.get("_style_defaults", {}).get("opacity", 1)
                bounds_px = mapped(bounds)
                surface(bounds_px, tint[:3] + (tint[3] * opacity,), radius)
                skin.inset_outline(bounds_px, palette, scale, radius)
        for control in canvas.visible_controls(logical) if controls else ():
            opts = control.options
            current_style = opts.get("_inline_style", {})
            r = mapped(control.rect)
            if _NATIVE_PANEL and queued_keys:
                bounded = (not control.motion.tracks and (
                    (control.key in canvas._static_buttons and control.key != canvas.hover
                     and control is not canvas.active and not opts.get("selected") and not opts.get("alert"))
                    or getattr(opts.get("widget"), "bounded_panel_ink", False)
                    or (control.kind == "label" and opts.get("_wrapped_lines")
                        and not (opts.get("icon_value") or opts.get("choice_card")
                                 or opts.get("icon") not in {None, "", "NONE", 0}))))
                if not bounded or not queued_keys.isdisjoint(canvas._paint_overlaps.get(control.key, ())):
                    flush_stationary()
            if opts.get("search_bar"):
                a, b, c, d = r
                inset = menu_metrics.SEARCH_INSET * scale
                r = (a + inset, b, max(0, c - 2 * inset), d)
            a, b, c, d = r
            palette = (
                t.stylesheet.control_palette(base_palette, control)
                if t.stylesheet is not None
                else base_palette
            )
            inline_sheet = opts.get("_inline_sheet")
            if inline_sheet is not None:
                palette = inline_sheet.palette(palette)
            palette = accent_palette(palette, control)
            kind = control.kind
            if (retained_widgets and kind == "widget" and not control.motion.tracks
                    and control.binding is None and not opts.get("value_feedback")
                    and not opts.get("alert") and samples is None
                    and opts.get("status", "EMPTY") in {"EMPTY", "UNAVAILABLE"}):
                present = getattr(opts["widget"], "paint_retained_ink", None)
                if present:
                    # Previous ordinary controls drain BLF before restoring
                    # their transforms. A retained ink hit submits only a quad.
                    if count == 0:
                        typography.flush_text(font)
                    if present(r, font, palette):
                        count += 1
                        continue
            if (_NATIVE_PANEL and canvas._static_buttons and kind == "label" and opts.get("_wrapped_lines")
                    and opts.get("icon") in {None, "", "NONE", 0} and not opts.get("icon_value")
                    and (palette.get("text_effects") or {}).get("shadow") is False
                    and (palette.get("text_effects") or {}).get("outline") is False
                    and not (control.motion.tracks or has_popup or control.binding or opts.get("inline_label")
                             or opts.get("alert") or opts.get("selected") or opts.get("value_feedback")
                             or opts.get("choice_card") or opts.get("menu_option") or opts.get("label_get")
                             or opts.get("list_row") or current_style.get("label_artwork")
                             or current_style.get("color_role"))
                    and opts.get("status", "EMPTY") in {"EMPTY", "UNAVAILABLE"} and control.enabled
                    and not canvas.value_feedback.amount(control, feedback_now)):
                control.motion.begin_paint()
                queued_keys.add(control.key)
                queued_labels.append((control, r, palette, current_style))
                count += 1
                continue
            if (_NATIVE_PANEL and kind == "button" and canvas._static_buttons.get(control.key) is control
                    and canvas.hover != control.key and canvas.active is not control
                    and not control.motion.tracks and not has_popup and not opts.get("alert")
                    and not opts.get("selected") and (not opts.get("_button_lines") or
                            (palette.get("text_effects") or {}).get("shadow") is False
                            and (palette.get("text_effects") or {}).get("outline") is False)
                    and opts.get("status", "EMPTY") in {"EMPTY", "UNAVAILABLE"} and control.enabled
                    and not canvas.value_feedback.amount(control, feedback_now)):
                # The layout owner marked a stationary ordinary operator. Read the
                # live enabled/selection state before using its straight-line draw.
                control.motion.begin_paint()
                control.motion.region("body", control.rect, circular=abs(c - d) < 8)
                queued_keys.add(control.key)
                queued_buttons.append((control, r, palette, current_style))
                count += 1
                continue
            slider = kind == "number" and opts.get("slider", True)
            external_label = (
                bool(control.label)
                and not opts.get("search_bar")
                and (
                    kind in {"text", "event", "pointer", "search", "enum"}
                    or kind == "number"
                    and not slider
                )
            )
            row_rect = r
            label_rect = None
            if external_label:
                from ..scalar_geometry import entry_parts

                label_logical, field_logical = entry_parts(
                    control.rect,
                    label_width=opts.get("_entry_label_width"),
                    stacked=opts.get("_entry_stacked", False),
                    label_band=opts.get("_label_band", 20),
                )
                label_rect, r = mapped(label_logical), mapped(field_logical)
                a, b, c, d = r
            if kind in {"pointer","search","enum"}:
                from .. import typed_pick
                drop = min(20*scale, c*.30) if typed_pick.supported(control) else 0
            else:
                drop = 0
            prefix = "" if external_label else control.label
            # No binding reads for fully clipped controls or hidden canvases.
            try:
                value = control.binding.read() if control.binding else None
            except (ReferenceError, RuntimeError):
                value = None
            if control.binding is not None or opts.get("value_feedback"):
                canvas.value_feedback.observe(control, value if control.binding is not None else control.label, feedback_now)
            enabled = control.enabled
            alert = enabled and opts.get("alert", False)
            status = opts.get("status", "EMPTY")
            colored = enabled and status not in {"EMPTY", "UNAVAILABLE"}
            emboss = opts.get("emboss", "NORMAL")
            chrome = emboss != "NONE" and (
                emboss != "NONE_OR_STATUS" or alert or colored
            )
            if alert or colored:
                if status_colors is None:
                    status_colors = style.menu_status_palette(
                        preferences, reference=t.palette == "REFERENCE", theme=host_theme
                    )
                tint = (
                    status_colors["ALERT"]
                    if alert
                    else status_colors.get(status, base_palette["muted"])
                )
                palette = dict(base_palette, field=(*tint[:3], 0.3))
            role = "text" if "color" in current_style else current_style.get("color_role", "text")
            ink_role = "accent_text" if role == "accent" and "color" not in current_style else role
            ink = palette.get(ink_role, palette[role]) if enabled else palette["muted"]
            selected = opts.get("selected", False)
            selected = selected() if callable(selected) else selected
            if "disclosure_open" in opts and "highlight_expanded" in current_style:
                selected = opts["disclosure_open"] and current_style["highlight_expanded"]
            # The parent surface owns a joined segment track. Keep the hit area
            # and feedback while omitting a second bezel on inactive choices.
            track_edges = (opts.get("_track_edges")
                           if current_style.get("enum_style") == "track" else None)
            if track_edges is not None:
                chrome = False
            if samples is not None:
                if kind in {"widget", "image"} or type(value) not in (str, int, float, bool, type(None)):
                    samples = None
                else:
                    samples.append((control.key, control.label, control.rect, value, enabled,
                                    alert, status, selected, opts.get("icon")))
            menu_option = opts.get("menu_option", False)
            if menu_option and not selected and canvas.hover != control.key:
                chrome = False
            if (
                opts.get("list_row")
                and kind not in {"number", "text", "event", "search"}
                and not opts.get("list_action")
                and canvas.hover != control.key
                and canvas.active is not control
            ):
                chrome = False
            if selected and enabled:
                ink = palette["selected_text"]
            stable_ink = ink
            feedback = canvas.value_feedback.amount(control, feedback_now)
            if feedback:
                feedback_role = canvas.value_feedback.options(control)["role"]
                tint = palette.get("value_change", palette.get("accent_text", palette["accent"])) if feedback_role == "accent" else palette[feedback_role]
                ink = tuple(a + (b-a)*feedback for a,b in zip(ink,tint))
            if kind != "widget":
                control.motion.begin_paint()
                if enabled and kind in {
                    "button",
                    "number",
                    "event",
                    "pointer",
                    "search",
                    "decorator",
                    "text",
                    "enum",
                    "color",
                    "toggle",
                }:
                    control.motion.region(
                        "body", control.rect, circular=(abs(c - d) < 8)
                    )
                    if slider:
                        from ..scalar_geometry import slider_parts

                        _, (tx, ty, tw), field = slider_parts(
                            control.rect,
                            bool(control.label),
                            stacked=opts.get("_slider_stacked"),
                            label_width=opts.get("_slider_label_width"),
                            label_band=opts.get("_label_band", 24),
                            value_width=opts.get("value_width", 53),
                        )
                        control.motion.region(
                            "handle", (tx - 7, ty - 12, tw + 14, 24), circular=True
                        )
                        control.motion.region("field", field)
            moving = bool(control.motion.tracks)
            scope = (_moving_control(font, control, row_rect, slider) if moving
                     else typography.submitted_text(font))
            with scope:
                if external_label:
                    text(
                        control.label,
                        label_rect,
                        palette["text"] if enabled else palette["muted"],
                        "title" if opts.get("_entry_stacked") else "body",
                        inset=0 if getattr(canvas, "panel_layout", False) else 6,
                        icon=opts.get("icon"),
                        icon_value=opts.get("icon_value", 0),
                        trailing_icon=opts.get("trailing_icon"),
                        right_inset=0 if opts.get("inline_label") else 4,
                    )
                if (
                    kind
                    in {
                        "button",
                        "number",
                        "event",
                        "pointer",
                        "search",
                        "decorator",
                        "text",
                        "enum",
                        "color",
                    }
                    and not slider
                    and chrome
                    and not opts.get("search_bar")
                    and not opts.get("choice_card")
                ):
                    inset = kind in {"text", "number", "event", "search", "pointer", "enum"}
                    surface(
                        menu_metrics.highlight(r, scale) if menu_option else r,
                        (
                            palette["selected"]
                            if selected
                            else (
                                palette["hover"]
                                if canvas.hover == control.key
                                else (
                                    palette["input"]
                                    if inset and not (alert or colored)
                                    else palette["field"]
                                )
                            )
                        ),
                        flat=inset,
                    )
                    artwork = current_style.get("button_artwork")
                    if artwork and enabled and kind == "button" and not menu_option:
                        from . import icons
                        radius = current_style.get("radius", t.radius) * scale
                        if icons.artwork_surface(artwork, r, radius) and canvas.hover == control.key:
                            style.draw(*r, (1., 1., 1., .12), radius=radius)
                    if kind == "button" and not menu_option:
                        skin.inset_outline(r, palette, scale, current_style.get("radius", t.radius))
                    if selected or menu_option and canvas.hover == control.key:
                        skin.selection_outline(menu_metrics.highlight(r, scale) if menu_option else r,
                                               palette, scale, current_style.get("radius", t.radius))
                if track_edges is not None and (selected or (enabled and canvas.hover == control.key)):
                    import gpu
                    first, last = track_edges
                    radius = min(current_style.get("radius", t.radius)*scale, d/2)
                    left_extension = 0 if first else radius
                    right_extension = 0 if last else radius
                    bounds = (a-left_extension, b, c+left_extension+right_extension, d)
                    # Extend only the internal corners beyond their cell and clip
                    # them square. Keep the caller's scroll/overlay clipping intact.
                    prev = gpu.state.scissor_get()
                    x0 = max(prev[0], round(a))
                    x1 = min(prev[0]+prev[2], round(a+c))
                    if x1 > x0:
                        gpu.state.scissor_set(x0, prev[1], x1-x0, prev[3])
                        try:
                            skin.draw(bounds, palette["selected" if selected else "hover"],
                                      radius=radius, border=0)
                        finally:
                            gpu.state.scissor_set(*prev)
                if opts.get("choice_card"):
                    typography.flush_text(font)
                    opts["choice_card"].paint(r,font,palette,selected=selected,
                        hovered=canvas.hover == control.key,backdrop=backdrop)
                elif kind == "label" and current_style.get("label_artwork"):
                    from . import icons
                    if not icons.artwork_surface(current_style["label_artwork"], r, 0, contain=True):
                        text(control.label, r, ink, center=True)
                elif kind == "widget":
                    typography.flush_text(font)
                    opts["widget"].paint(r, font, palette, backdrop=backdrop)
                elif kind == "separator":
                    if not opts.get("space"):
                        thickness = current_style.get("divider_width", 1) * scale
                        tint = ink if "color" in current_style or "color_role" in current_style else palette["muted"]
                        if opts.get("vertical"):
                            style.draw(a + (c-thickness)/2, b, thickness, d, tint, radius=0)
                        else:
                            style.draw(a, b + (d-thickness)/2, c, thickness, tint, radius=0)
                elif kind == "toggle" and opts.get("bool_button"):
                    highlight = current_style.get("highlight_expanded")
                    if opts.get("section_disclosure") and highlight is None:
                        surface(
                            mapped(opts.get("_section_rect", control.rect)),
                            (
                                palette["hover"]
                                if canvas.hover == control.key
                                else palette["bar"]
                            ),
                        )
                    elif (value and highlight is not False) or canvas.hover == control.key:
                        surface(r, palette["selected"] if value and highlight is not False else palette["hover"])
                    if opts.get("_button_lines"):
                        wrapped_button(control, r, ink)
                    else:
                        alignment = opts.get("text_alignment", "EXPAND")
                        text(
                            control.label,
                            r,
                            ink,
                            role=opts.get("text_role", "body"),
                            center=alignment in {"EXPAND", "CENTER"},
                            right_align=alignment == "RIGHT",
                            icon=opts.get("icon"),
                            icon_value=opts.get("icon_value", 0),
                            trailing_icon=opts.get("trailing_icon"),
                        right_inset=0 if opts.get("inline_label") else 4,
                        )
                elif kind == "toggle":
                    from ..scalar_geometry import switch_rect

                    switch = mapped(switch_rect(control.rect))
                    text(
                        control.label,
                        (a, b, max(0.0, c - 52 * scale), d),
                        ink,
                        inset=0 if getattr(canvas, "panel_layout", False) else 6,
                        icon=opts.get("icon"),
                        icon_value=opts.get("icon_value", 0),
                    )
                    style.switch(
                        *switch,
                        control.motion.position("body", bool(value)),
                        shape=control.motion.sample("body")[0],
                        scale=scale,
                        palette=(
                            palette
                            if enabled
                            else dict(
                                palette,
                                text=palette["muted"],
                                toggle_on=palette["toggle_off"],
                            )
                        ),
                        backdrop=backdrop,
                    )
                elif kind in {"pointer", "search"}:
                    model = opts[
                        "search_field" if kind == "search" else "pointer_field"
                    ]
                    label = model.label()
                    c -= drop
                    clear = kind == "search" and model.can_clear()
                    quiet_pointer = (
                        opts.get("list_row")
                        and kind == "pointer"
                        and canvas.hover != control.key
                        and canvas.active is not control
                    )
                    text(
                        label if external_label or not prefix else f"{prefix}  {label}",
                        (a, b, max(0, c - (44 if clear else 0 if quiet_pointer else 22) * scale), d),
                        ink,
                        icon=(
                            opts.get("search_icon", opts.get("icon"))
                            if kind == "search" else opts.get("icon") if not external_label else None
                        ),
                        icon_value=(
                            opts.get("icon_value", 0)
                            if not external_label
                            else 0
                        ),
                    )
                    if not quiet_pointer:
                        style.icon(
                            "search" if kind == "search" else "▾",
                            a + c - (34 if clear else 12) * scale,
                            b + d / 2,
                            (13 if kind == "search" else 10) * scale,
                            ink,
                        )
                    if clear:
                        style.icon("X", a + c - 11 * scale, b + d / 2, 11 * scale, ink)
                elif kind == "decorator":
                    model = opts["decorator"]
                    if model is not None:
                        state = opts.get("status", "EMPTY")
                        if animation_colors is None:
                            animation_colors = style.animation_palette(
                                preferences, reference=t.palette == "REFERENCE"
                            )
                        colors = animation_colors
                        color = (
                            colors.get(state, palette["muted"])
                            if enabled
                            else palette["muted"]
                        )
                        glyph = {
                            "EMPTY": "●",
                            "KEYED": "◆",
                            "CHANGED": "◆",
                            "ANIMATED": "◇",
                            "DRIVEN": "◉",
                            "UNAVAILABLE": "○",
                        }[state]
                        style.icon(
                            glyph,
                            a + c / 2,
                            b + d / 2,
                            (4 if state == "EMPTY" else 12) * scale,
                            color,
                        )
                elif kind == "event":
                    label = (
                        opts["event_field"].format(value)
                        if value is not None
                        else "Unavailable"
                    )
                    text(label if external_label else f"{prefix}  {label}", r, ink)
                elif kind == "number":
                    numeric = opts.get("numeric")
                    numeric_state = None
                    if numeric is not None:
                        owner = id(numeric.context)
                        if owner not in numeric_states:
                            numeric_states[owner] = numeric.snapshot()
                        numeric_state = numeric_states[owner]
                    lo = opts.get("min", 0.0)
                    hi = opts.get("max", 1.0)
                    label = (
                        canvas.editor.text
                        if canvas.active is control and canvas.editor
                        else (
                            (
                                numeric.format(value, numeric_state)
                                if numeric is not None
                                else display_number(value)
                            )
                            if value is not None
                            else "Unavailable"
                        )
                    )
                    if slider:
                        from ..scalar_geometry import slider_parts, usable_range

                        label_rect, (tx, ty, tw), field = slider_parts(
                            control.rect,
                            bool(control.label),
                            stacked=opts.get("_slider_stacked"),
                            label_width=opts.get("_slider_label_width"),
                            label_band=opts.get("_label_band", 24),
                            value_width=opts.get("value_width", 53),
                        )
                        if control.label:
                            lx, ly, lw, lh = label_rect
                            label_rect = (
                                lx,
                                ly,
                                opts.get("_label_span", lw),
                                lh,
                            )
                            text(
                                control.label,
                                mapped(label_rect),
                                stable_ink,
                                (
                                    "title"
                                    if opts.get("_slider_stacked")
                                    else "body"
                                ),
                                inset=(
                                    0 if getattr(canvas, "panel_layout", False) else 6
                                ),
                                icon=opts.get("icon"),
                                icon_value=opts.get("icon_value", 0),
                            )
                        px, py, pw, _ = mapped((tx, ty, tw, 0))
                        ratio = (
                            (value - lo) / (hi - lo)
                            if value is not None and usable_range(lo, hi)
                            else 0.0
                        )
                        style.slider(
                            (px, py, pw),
                            ratio,
                            shape=control.motion.sample("handle")[0],
                            scale=scale,
                            palette=palette,
                            enabled=enabled
                            or opts.get("disabled_accent", False),
                        )
                        field = mapped(field)
                        with control.motion.deform("field", field):
                            surface(field, palette["input"], radius=6, flat=True)
                            text(
                                label,
                                field,
                                ink,
                                center=True,
                                editor=(
                                    canvas.editor if canvas.active is control else None
                                ),
                            )
                    else:
                        if canvas.active is control and canvas.editor:
                            (
                                text(label, r, ink, editor=canvas.editor)
                                if external_label
                                else editing_text(control, label, r, ink)
                            )
                        else:
                            text(
                                label if external_label else f"{prefix}  {label}",
                                r,
                                ink,
                            )
                elif kind == "text" and opts.get("search_bar"):
                    from .menus import search_field

                    search_field(
                        typography.face(font, "body"),
                        r,
                        scale,
                        palette,
                        backdrop,
                        (
                            canvas.editor.text
                            if canvas.active is control and canvas.editor
                            else value or ""
                        ),
                        canvas.editor if canvas.active is control else None,
                        lambda bounds: (
                            (
                                max(bounds[0], cx),
                                max(bounds[1], cy),
                                min(bounds[2], cx + cw),
                                min(bounds[3], cy + ch),
                            ),
                        ),
                        placeholder=opts.get("placeholder", "Search…"),
                    )
                elif kind == "text":
                    value = (
                        canvas.editor.text
                        if canvas.active is control and canvas.editor
                        else value
                    )
                    if canvas.active is control and canvas.editor:
                        (
                            text(value or "", r, ink, editor=canvas.editor)
                            if external_label
                            else editing_text(control, value or "", r, ink)
                        )
                    else:
                        text(
                            (
                                str(value or "")
                                if external_label or not prefix
                                else f"{prefix}  {value if value is not None else ''}"
                            ),
                            r,
                            ink,
                        )
                elif kind == "button" and opts.get("_button_lines"):
                    wrapped_button(control, r, ink)
                elif kind == "button" and (
                    opts.get("operator_enum")
                    or opts.get("menu_model")
                    or opts.get("panel_model")
                    or opts.get("hold_menu")
                ):
                    if not control.label:
                        # Icon-only menus have one centered glyph, never an edge arrow.
                        glyph = opts.get("icon")
                        text(
                            "",
                            r,
                            ink,
                            center=True,
                            icon="▾" if glyph in {None, "", "NONE", 0} else glyph,
                            icon_value=opts.get("icon_value", 0),
                        )
                    else:
                        text(
                            control.label,
                            (a, b, max(0, c - 20 * scale), d),
                            ink,
                            icon=opts.get("icon"),
                            icon_value=opts.get("icon_value", 0),
                        )
                        style.icon("▾", a + c - 12 * scale, b + d / 2, 10 * scale, ink)
                elif kind == "enum":
                    c -= drop
                    field = opts.get("enum_field")
                    label = (
                        field.format(value)
                        if field and value is not None
                        else next(
                            (
                                label
                                for key, label in opts["items"]
                                if key == value
                            ),
                            str(value),
                        )
                    )
                    text(
                        label if external_label else f"{prefix}  {label}",
                        (a, b, max(0, c - 20 * scale), d),
                        ink,
                    )
                    style.icon("▾", a + c - 12 * scale, b + d / 2, 10 * scale, ink)
                elif kind == "color":
                    text(
                        control.label,
                        (a, b, max(0, c - 40 * scale), d),
                        ink,
                        inset=0 if getattr(canvas, "panel_layout", False) else 6,
                        icon=opts.get("icon"),
                        icon_value=opts.get("icon_value", 0),
                    )
                    if value is not None:
                        rgb = tuple(value[:3])
                        alpha = value[3] if len(value) > 3 else 1.0
                        style.draw(
                            a + c - 34 * scale,
                            b + 5 * scale,
                            28 * scale,
                            d - 10 * scale,
                            (*rgb, alpha),
                            radius=4 * scale,
                        )
                elif kind == "image":
                    texture = opts["texture"]
                    texture = texture() if callable(texture) else texture
                    if texture is not None:
                        style.preview(texture, *r, radius=t.radius * scale)
                elif opts.get("_wrapped_lines"):
                    lines = opts["_wrapped_lines"]
                    line_height = (
                        current_style.get("line_height", current_style.get("font_size", t.font_size) * 1.55) * scale
                    )
                    has_icon = opts.get("icon") not in {None, "", "NONE", 0}
                    inline = opts.get("inline_label")
                    top = b + (d + len(lines) * line_height) / 2 if inline else b + d
                    for i, line in enumerate(lines):
                        gutter = (current_style.get("icon_size", t.icon_size) + 6 if inline else 20) * scale if has_icon and i else 0
                        text(
                            line,
                            (
                                a + gutter,
                                top - (i + 1) * line_height,
                                c - gutter,
                                line_height,
                            ),
                            ink,
                            inset=0 if inline else 6,
                            right_inset=0 if inline else 4,
                            icon=opts.get("icon") if i == 0 else None,
                        )
                elif opts.get("_heading_lines"):
                    lines = opts["_heading_lines"]
                    line_height = max(18, t.font_size * 18 / 11) * scale
                    top = b + d / 2 + len(lines) * line_height / 2
                    for i, line in enumerate(lines):
                        gutter = (
                            opts.get("_heading_icon_gutter", 0) * scale
                            if i
                            else 0
                        )
                        text(
                            line,
                            (
                                a + gutter,
                                top - (i + 1) * line_height,
                                c - gutter,
                                line_height,
                            ),
                            ink,
                            "title",
                            inset=0,
                            icon=opts.get("icon") if i == 0 else None,
                            icon_value=(
                                opts.get("icon_value", 0) if i == 0 else 0
                            ),
                        )
                else:
                    label_get = opts.get("label_get")
                    text(
                        label_get() if label_get else control.label,
                        (a, b, max(0, c - 22 * scale), d) if menu_option else r,
                        (
                            palette["muted"]
                            if opts.get("text_role") == "secondary"
                            else ink
                        ),
                        opts.get("text_role", "body"),
                        center=(kind == "button" and not menu_option)
                        or opts.get("text_alignment") == "CENTER",
                        right_align=opts.get("text_alignment") == "RIGHT",
                        icon=opts.get("icon"),
                        icon_value=opts.get("icon_value", 0),
                        trailing_icon=opts.get("trailing_icon"),
                        right_inset=0 if opts.get("inline_label") else 4,
                        inset=(
                            menu_metrics.TEXT_INSET
                            if menu_option
                            else opts.get(
                                "text_inset",
                                (
                                    0
                                    if getattr(canvas, "panel_layout", False)
                                    and kind == "label"
                                    else 6
                                ),
                            )
                        ),
                    )
                    if menu_option and selected:
                        style.icon("✓", a + c - 12 * scale, b + d / 2, 12 * scale, ink)
                if drop:
                    style.icon("EYEDROPPER", a+c+drop/2, b+d/2, min(12*scale, drop*.75), ink)
            count += 1
        if _NATIVE_PANEL and queued_keys:
            flush_stationary()
        palette = base_palette
        current_style = {}
        captured = canvas.widget_capture
        if captured is not None:
            indicator = getattr(captured.options.get('widget'), 'insertion_line', None)
            line = indicator() if indicator else None
            if line:
                style.draw(*mapped(line), palette['accent'], radius=scale)
        if not overlays:
            return count
        if controls or composite_overlays:
            for control in canvas.visible_controls(logical, composites=True):
                widget = control.options.get("widget")
                if hasattr(widget, "paint_overlays"):
                    widget.paint_overlays(
                        mapped(control.rect),
                        font,
                        palette,
                        backdrop=backdrop,
                        clip=clip,
                    )
        if canvas.overlay or canvas.context_menu is not None:
            typography.flush_text(font)
        # Resolve only surface colors and reuse them across popup frames.
        if samples is not None and not canvas.value_feedback.active:
            underlay = (id(canvas), canvas.schema_revision, rect, clip, canvas.hover,
                        id(base_palette), glass.backdrop_signature(backdrop), tuple(samples))
        if has_popup:
            from .popup_palette import for_canvas
            palette = for_canvas(canvas, palette)
        if canvas.overlay and "widget" in canvas.overlay:
            r = mapped(canvas.overlay["rect"])
            backdrop = glass.popup_backdrop(backdrop, r, scale, underlay=underlay)
            widget = canvas.overlay["widget"]
            with (
                typography.motion_text(font, widget.motion),
                widget.motion.deform("reveal", r),
            ):
                if not glass.lens(backdrop, r, t.radius * scale, palette["menu_glass"], blur=glass.POPUP_BLUR):
                    surface(r, palette["overlay"])
                widget.paint(r, font, palette, backdrop=backdrop)
        elif canvas.overlay:
            backdrop = glass.popup_backdrop(backdrop, mapped(canvas.overlay["rect"]), scale, underlay=underlay)
            motion = canvas.active.motion
            sheet = mapped(canvas.overlay["rect"])
            with typography.motion_text(font, motion), motion.deform("menu-reveal", sheet):
                if not glass.lens(backdrop, sheet, t.radius * scale, palette["menu_glass"], blur=glass.POPUP_BLUR):
                    surface(sheet, palette["overlay"])
                for r, value, label in canvas.overlay["items"]:
                    target = mapped(r)
                    key = ("menu", value)
                    motion.region(key, r)
                    with motion.deform(key, target):
                        text(label, target, palette["text"])
        if canvas.context_menu is not None and not canvas.context_menu.closed:
            if canvas.overlay:
                typography.flush_text(font)
            from .menus import context_menu

            context_menu(
                canvas.context_menu, mapped, scale, font, palette, backdrop, clip,
                underlay=None if canvas.overlay else underlay,
            )
        if tip is not None and tip.tooltip:
            from .menus import tooltip
            typography.flush_text(font)
            with typography.motion_text(font, tip.motion):
                tooltip(tip, mapped, scale, font, palette, backdrop, clip,
                        underlay=None if canvas.overlay or canvas.context_menu else underlay)
    return count
