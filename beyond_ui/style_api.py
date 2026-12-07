"""Small, native-safe presentation helpers. Styles are data, never executable CSS."""

from collections.abc import Mapping
from copy import deepcopy, copy
from math import isfinite
from weakref import WeakValueDictionary

_LAYOUT = {
    "responsive",
    "padding",
    "margin",
    "gap",
    "width",
    "height",
    "min_width",
    "max_width",
    "min_height",
    "max_height",
    "align",
    "flex_grow",
    "flex_wrap",
    "align_items",
    "display",
    "template",
    "surface",
    "surface_region",
    "align_card_header",
    "surface_radius",
    "surface_color",
}
_NUMERIC = {"units", "precision", "value_width", "slider", "disabled_accent"}
_VISUAL = {
    "attention",
    "enum_style",
    "button_artwork",
    "label_artwork",
    "curve_lock_start", "curve_lock_end",
    "accent_slot",
    "colors",
    "color",
    "background",
    "accent",
    "opacity",
    "radius",
    "font_size",
    "icon_size",
    "color_role",
    "value_feedback",
    "text_inset",
    "line_height",
    "divider_width",
    "font_weight",
    "text_effects",
    "text_align",
    "icon",
    "trailing_icon",
    "trailing_icon_align",
    "highlight_expanded",
    "motion",
    "variant",
    "wrap",
    "list_row_height",
    "list_rows",
    "inline_label",
    "label_position",
    "label_width",
    "button_padding",
    "list_dividers",
    "list_row_padding",
    "list_row_align",
    "list_item_layout",
}


def _number(name, value, low, high):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        or not low <= value <= high
    ):
        raise ValueError(f"{name} must be finite in [{low}, {high}]")
    return value


def _edges(name, value):
    values = (value,) if isinstance(value, (int, float)) else tuple(value)
    if not 1 <= len(values) <= 4:
        raise ValueError(name + " requires one to four CSS-order values")
    for v in values:
        _number(name, v, 0, 128)
    if len(values) == 1:
        return values * 4
    if len(values) == 2:
        return values * 2
    if len(values) == 3:
        return values + (values[1],)
    return values


def normalize(*presets, **options):
    from .stylesheet import color, _COLORS

    result = {}
    for preset in (*presets, options):
        if not isinstance(preset, Mapping):
            raise TypeError("Style presets must be mappings")
        for key, value in preset.items():
            if key in {"colors", "motion", "text_effects"} and key in result:
                result[key] = {**result[key], **value}
            else:
                result[key] = deepcopy(value)
    unknown = result.keys() - _LAYOUT - _NUMERIC - _VISUAL
    if unknown:
        raise ValueError("Unsupported style properties: " + ", ".join(sorted(unknown)))
    for key, value in tuple(result.items()):
        if key in {'button_artwork', 'label_artwork'} and (not isinstance(value, str) or ':' not in value):
            raise ValueError(f'{key} requires a namespaced artwork token')
        if key == 'enum_style':
            if value not in {'menu', 'segment', 'track'}:
                raise ValueError('enum_style must be menu, segment or track')
        elif key == "trailing_icon_align" and value not in {"text", "end"}:
            raise ValueError("trailing_icon_align must be text or end")
        elif key in {"curve_lock_start", "curve_lock_end", "highlight_expanded", "align_card_header", "inline_label"}:
            if type(value) is not bool:raise ValueError(key+" must be Boolean")
        elif key == "responsive":
            from .responsive import normalize_rules
            result[key] = normalize_rules(value)
        elif key in {"padding", "margin", "button_padding", "list_row_padding"}:
            result[key] = _edges(key, value)
            if key == "list_row_padding" and max(result[key]) > 24:
                raise ValueError("list_row_padding edges must be at most 24")
        elif key == "accent_slot" and (type(value) is not int or not 1 <= value <= 8):
            raise ValueError("accent_slot must be an integer in 1..8")
        elif key == "list_row_align" and value not in {"top", "center", "bottom"}:
            raise ValueError("list_row_align must be top, center or bottom")
        elif key == "list_item_layout" and value not in {"auto", "authored"}:
            raise ValueError("list_item_layout must be auto or authored")
        elif key == "surface" and value not in {"none", "card", "field", "input"}:
            raise ValueError("surface must be none, card, field or input")
        elif key == "surface_region" and value not in {"group", "value"}:
            raise ValueError("surface_region must be group or value")
        elif key == "list_dividers" and type(value) is not bool:
            raise ValueError("list_dividers must be Boolean")
        elif key in {
            "width",
            "height",
            "min_width",
            "max_width",
            "min_height",
            "max_height",
        }:
            _number(key, value, 1, 4096)
        elif key == "list_row_height":
            _number(key, value, 28, 88)
        elif key == "list_rows":
            if type(value) is not int or not 1 <= value <= 128:
                raise ValueError("list_rows must be an integer in [1, 128]")
        elif key == "label_width":
            _number(key, value, 0, 320)
        elif key == "label_position" and value not in {"auto", "left", "top"}:
            raise ValueError("label_position must be auto, left or top")
        elif key == "display" and value not in {"flex", "none"}:
            raise ValueError("display must be flex or none")
        elif key == "wrap" and type(value) is not bool:
            raise ValueError("wrap must be Boolean")
        elif key in {"gap", "radius", "surface_radius"}:
            _number(key, value, 0, 64)
        elif key == "flex_wrap":
            if type(value) is not bool:raise ValueError("flex_wrap must be Boolean")
        elif key == "align_items":
            if value not in {"start", "center", "end", "value"}:
                raise ValueError("align_items must be start, center, end or value")
        elif key == "color_role":
            if value not in _COLORS:
                raise ValueError("color_role must name a semantic theme color")
        elif key == "value_feedback":
            from .value_feedback import normalize as feedback_options
            result[key] = feedback_options(value)
        elif key == "text_inset":
            _number(key, value, 0, 64)
        elif key == "line_height":
            _number(key, value, 8, 96)
        elif key == "divider_width":
            _number(key, value, 0.25, 8)
        elif key == "flex_grow":
            _number(key, value, 0.01, 100)
        elif key == "text_effects":
            from .text_effects import normalize as text_effects
            result[key] = text_effects(value)
        elif key == "icon_size":
            _number(key, value, 8, 128)
        elif key == "font_size":
            _number(key, value, 8, 32)
        elif key == "value_width":
            _number(key, value, 24, 240)
        elif key == "opacity":
            _number(key, value, 0, 1)
        elif key == "precision":
            if type(value) is not int or not 0 <= value <= 6:
                raise ValueError("precision must be an integer in [0, 6]")
        elif key in {"slider", "disabled_accent"} and type(value) is not bool:
            raise ValueError(key + " must be Boolean")
        elif key in {"align", "text_align"}:
            value = str(value).upper()
            if value not in {"LEFT", "CENTER", "RIGHT", "EXPAND"}:
                raise ValueError(key + " must be left, center, right or expand")
            result[key] = value
        elif key == "font_weight" and value not in {"normal", "bold"}:
            raise ValueError("font_weight must be normal or bold")
        elif key in {"units", "icon", "trailing_icon", "variant", "template"}:
            if (
                not isinstance(value, str)
                or len(value) > 64
                or any(ord(c) < 32 for c in value)
            ):
                raise ValueError(key + " must be short display text")
        elif key in {"color", "background", "accent", "surface_color"}:
            result[key] = color(value)
        elif key == "colors":
            if not isinstance(value, Mapping) or value.keys() - _COLORS:
                raise ValueError("colors must map shared theme roles to colors")
            result[key] = {k: color(v) for k, v in value.items()}
        elif key == "attention":
            if type(value) is not bool:
                raise ValueError("attention must be Boolean")
        elif key == "motion":
            from .animation import AnimationSettings

            if not isinstance(value, Mapping) or value.keys() - {
                "enabled",
                "strength",
                "speed",
            }:
                raise ValueError("motion accepts enabled, strength and speed")
            if "enabled" in value and type(value["enabled"]) is not bool:
                raise ValueError("motion.enabled must be Boolean")
            AnimationSettings(**value)
    for axis in ("width", "height"):
        if result.get("min_" + axis, 0) > result.get("max_" + axis, 4096):
            raise ValueError("min_" + axis + " exceeds max_" + axis)
    return result


def prepare_style(*presets, scope="last", **options):
    """Compile a reusable static style. Apply the result to any target layout.

    The declarations are copied and validated once. Each application still uses
    the target layout's normal geometry, composition and control validation.
    """
    from .layout import Layout
    from .layout_recording import Node, freeze

    values = normalize(*presets, **options)
    _validate_scope(scope, values)
    args, kwargs = (values,), {"scope": scope}
    signature = (freeze(args), freeze(kwargs))

    def apply_to(layout):
        if isinstance(layout, Node):
            command = ("call", layout._key, "style_item", args, kwargs, None)
            layout._tape.record(command, frozen_arguments=signature)
        elif isinstance(layout, Layout):
            layout.style_item(values, scope=scope)
        return layout

    return apply_to


def _validate_scope(scope, values):
    if scope not in {"last", "group"}:
        raise ValueError("scope must be last or group")
    if scope == "group" and values.keys() & _NUMERIC:
        raise ValueError("Numeric formatting belongs to scope=last")


# Recording is frequent during viewport motion. Only pure declarations can share
# a compiled command. Typed keys keep invalid Boolean sizes distinct from 0/1.
_recorded_styles = {}


def _style_token(value):
    kind = type(value)
    if kind in (str, int, float, bool, type(None)):
        return kind, value
    if kind in (list, tuple):
        return kind, tuple(_style_token(item) for item in value)
    if kind is dict:
        return kind, tuple((key, _style_token(item)) for key, item in value.items())
    raise TypeError


def style(layout, *presets, scope="last", **options):
    """Style the preceding item on this exact layout; native UILayout is a no-op.

    scope='group' sets container geometry and shared visual defaults for existing
    and future children. Formatting options belong to individual properties.
    """
    from .layout import Layout
    from .layout_recording import Node

    if isinstance(layout, Node):
        try:
            key = (scope, _style_token(presets), _style_token(options))
        except TypeError:
            pass  # Custom mappings still follow their ordinary validation path.
        else:
            compiled = _recorded_styles.get(key)
            if compiled is None:
                compiled = prepare_style(*presets, scope=scope, **options)
                if len(_recorded_styles) >= 512:
                    _recorded_styles.pop(next(iter(_recorded_styles)))
                _recorded_styles[key] = compiled
            return compiled(layout)
    values = normalize(*presets, **options)
    _validate_scope(scope, values)
    if isinstance(layout, (Layout, Node)):
        layout.style_item(values, scope=scope)
    return layout


def prop(layout, data, property, *, style=None, **native_options):
    """Optional one-call form. Only native_options reach Blender's prop()."""
    values = normalize(style or {})  # Validate before emitting anything.
    result = layout.prop(data, property, **native_options)
    globals()["style"](layout, values)
    return result


def _leaves(node):
    if hasattr(node, "children"):
        for child in node.children:
            yield from _leaves(child)
    else:
        yield node


def prepare_control(control, values):
    """Preflight without mutating any control; compound styles commit atomically."""
    merged = normalize(control.options.get("_inline_style", {}), values)
    numeric = None
    if control.kind == "number" and values.keys() & _NUMERIC:
        numeric = copy(control.options["numeric"])
        presentation = dict(numeric.presentation)
        if "precision" in merged:
            presentation["precision"] = merged["precision"]
            numeric.precision = merged["precision"]
        if "units" in merged:
            presentation.pop("suffix", None)
            presentation["units"] = merged["units"]
        numeric.presentation = presentation
        numeric.validate_presentation()
    return merged, numeric


# These private sheets resolve colors only. Controls with identical declarations
# can use the same base-palette cache until the last owning control disappears.
_inline_palettes = WeakValueDictionary()


def _inline_palette(kind, colors, opacity, effects):
    from .stylesheet import StyleSheet

    # Compound widgets can pass their resolved ink into a child canvas. Keep
    # their sheets distinct so equal parent/child opacity still composes.
    if kind == "widget":
        return StyleSheet(colors=colors, opacity=opacity, text_effects=effects)
    key = (tuple(sorted(colors.items())), opacity, tuple(sorted(effects.items())))
    sheet = _inline_palettes.get(key)
    if sheet is None:
        sheet = StyleSheet(colors=colors, opacity=opacity, text_effects=effects)
        _inline_palettes[key] = sheet
    return sheet


def apply_control(control, values, prepared=None):
    if "highlight_expanded" in values and control.kind == "toggle" and "disclosure_open" in control.options:
        control.options.update(bool_button=True, icon="TRIA_DOWN" if control.options["disclosure_open"] else "TRIA_RIGHT")
    if 'enum_style' in values and control.kind == 'button' and 'selected' in control.options:
        control.options['menu_option'] = values['enum_style'] == 'menu'

    merged, numeric = prepared or prepare_control(control, values)
    control.options["_inline_style"] = merged
    if numeric is not None:
        control.options["numeric"] = numeric
    for key in ("slider", "value_width", "disabled_accent", "icon", "trailing_icon", "inline_label"):
        if key in values:
            control.options[key] = values[key]
    if "wrap" in values:
        control.options["wrap_text"] = values["wrap"]
    if "list_row_height" in values and control.kind == "widget":
        widget = control.options["widget"]
        if hasattr(widget, "row_height"):
            widget.style_row_height = values["list_row_height"]
    if control.kind == "widget":
        widget=control.options["widget"]
        for key in ("curve_lock_start", "curve_lock_end"):
            if key in values and hasattr(widget,key):setattr(widget,key,values[key])
    if "list_rows" in values and control.kind == "widget":
        control.options["widget"].style_visible_rows = values["list_rows"]
    if "list_item_layout" in values and control.kind == "widget":
        widget = control.options["widget"]
        if getattr(widget, "style_item_layout", "auto") != values["list_item_layout"]:
            widget.style_item_layout = values["list_item_layout"]
            widget.epoch += 1
    if "list_dividers" in values and control.kind == "widget":
        control.options["widget"].style_dividers = values["list_dividers"]
    if control.kind == "widget":
        for key in ("list_row_padding", "list_row_align"):
            if key in values:
                setattr(control.options["widget"], "style_" + key.removeprefix("list_"), values[key])
    if "variant" in values:
        control.options["style_class"] = values["variant"]
    if "text_align" in values:
        control.options["text_alignment"] = values["text_align"]
    for key in ("font_size", "icon_size", "color_role", "value_feedback", "text_inset", "line_height", "divider_width", "font_weight", "radius", "label_width", "label_position", "button_padding"):
        if key in values:
            control.options[key] = values[key]
    colors = dict(merged.get("colors", {}))
    for key, roles in {
        "color": ("text", "title"),
        "background": ("input", "field"),
        "accent": ("accent",),
    }.items():
        if key in merged:
            colors.update({role: merged[key] for role in roles})
    if colors or "opacity" in merged or "text_effects" in merged:
        control.options["_inline_sheet"] = _inline_palette(
            control.kind, colors, merged.get("opacity", 1), merged.get("text_effects", {})
        )
    if "motion" in merged:
        for key, value in merged["motion"].items():
            setattr(control.motion.settings, key, value)


def apply(layout, values, scope):
    from .canvas import Group
    from .responsive import restore
    restore(layout.canvas)

    if scope == "last" and not layout.group.children:
        raise ValueError("style() needs a preceding item on this layout")
    target = layout.group if scope == "group" else layout.group.children[-1]
    # Validate the composed geometry before changing the tree or its controls.
    # Separate calls must obey the same constraints as one merged preset.
    geometry = normalize(
        {k: v for k, v in target.options.items() if k in _LAYOUT and k != "align"},
        {k: v for k, v in values.items() if k in _LAYOUT},
    )
    if values.keys() & {"list_row_height", "list_rows", "list_dividers", "list_row_padding", "list_row_align", "list_item_layout"}:
        from .registered_list import RegisteredList
        from .widgets.collection_list import CollectionList

        list_type = RegisteredList if values.keys() & {"list_row_height", "list_rows", "list_item_layout"} else CollectionList
        if not any(
            isinstance(c.options.get("widget"), list_type) for c in _leaves(target)
        ):
            raise ValueError("List styling requires a supported UIList (registered for row height/count)")
    if values.keys() & _NUMERIC and not any(
        c.kind == "number" for c in _leaves(target)
    ):
        raise ValueError("Numeric style options require a numeric property")
    if "template" in values:
        if scope != "group" or layout.group is not layout.canvas:
            raise ValueError("template applies to the root layout only")
        sheet = layout.canvas.theme.stylesheet
        if (
            sheet is None
            or values["template"] not in sheet.to_dict()["geometry_variants"]
        ):
            raise ValueError("template requires a named StyleSheet geometry variant")
    if "attention" in values and any(c.kind != "button" for c in _leaves(target)):
        raise ValueError("attention requires an action button")
    visual = {k: v for k, v in values.items() if k not in _LAYOUT}
    staged = [(c, prepare_control(c, visual)) for c in _leaves(target)]
    if scope == "last" and not isinstance(target, Group):
        wrapper = Group(layout.canvas, "column", layout.group, _style_wrapper=True)
        layout.group.children[-1] = wrapper
        wrapper.children.append(target)
        target = wrapper
    rules=geometry.pop("responsive",None)
    if rules is not None:
        target.options['_responsive_rules']=rules
        if not hasattr(layout.canvas,'_responsive_targets'):layout.canvas._responsive_targets=[]
        if target not in layout.canvas._responsive_targets:layout.canvas._responsive_targets.append(target)
    target.options.update(geometry)
    target.options["_inline_geometry"] = True
    target.options["_style_defaults"] = normalize(
        target.options.get("_style_defaults", {}), visual
    )
    if "align" in geometry:
        target.options["alignment"] = geometry["align"]
    layout.canvas._sized_groups.add(target)
    if values.get("display") == "none":
        hidden_controls = list(_leaves(target))
        hidden = {id(c) for c in hidden_controls}
        for c in hidden_controls:
            c.motion.clear()
        if layout.canvas.hover in {c.key for c in hidden_controls}:
            layout.canvas.hover = None
        owned = (
            layout.canvas.active,
            layout.canvas.keyboard_focus,
            layout.canvas.widget_capture,
            layout.canvas.context_focus,
            (layout.canvas.overlay or {}).get("owner"),
        )
        if any(c is not None and id(c) in hidden for c in owned):
            layout.canvas.cancel()
    for control, prepared in staged:
        apply_control(control, visual, prepared)
        if "attention" in visual:
            entries = layout.canvas._attention_controls
            if visual["attention"]:
                entries[control.key] = control
            else:
                entries.pop(control.key, None)
                control.motion.clear()
                control.motion.attention_seen = False
    if "template" in values:
        sheet.apply(layout.canvas, variant=values["template"])
    layout.canvas.invalidate()


def surface_rect(group):
    """Resolve decorative geometry during layout; never create a new hit owner."""
    if group.options.get("surface_region") != "value":
        return group.rect
    controls = list(_leaves(group))
    if len(controls) != 1:
        return group.rect
    control = controls[0]
    from .scalar_geometry import slider_parts, entry_parts

    if control.kind == "number" and control.options.get("slider", True):
        _, track, field = slider_parts(
            control.rect, bool(control.label),
            stacked=control.options.get("_slider_stacked"),
            label_width=control.options.get("_slider_label_width"),
            label_band=control.options.get("_label_band", 24),
            value_width=control.options.get("value_width", 53),
        )
        x = max(control.rect[0], track[0] - 8)
        return (x, field[1] - 3, field[0] + field[2] - x + 3, field[3] + 6)
    if control.kind in {"number", "text", "event", "enum", "pointer", "search"}:
        return entry_parts(control.rect, bool(control.label),
                           label_width=control.options.get("_entry_label_width"),
                           stacked=control.options.get("_entry_stacked", False),
                           label_band=control.options.get("_label_band", 20))[1]
    return group.rect
