"""Custom canvas anchoring and input routing for a host-owned Panel.

Host registers its own modal operator and calls event(). Finite animation timers
exist only while visible controls settle. Nothing is registered on import.
"""

from ..animation import AnimationSettings
from .bridge import load, BridgeUnavailable
from .. import panel_geometry


class PanelHost:
    def __init__(
        self,
        owner,
        *,
        backdrop_revision=None,
        animation=None,
        glass_enabled=True,
        panel_layout=True,
    ):
        if not owner:
            raise ValueError("Use a unique extension-qualified owner")
        self.animation = animation or AnimationSettings()
        self._animation_keys = set()
        self._animation_callback = self._animate
        self._resume_keys = set()
        self._resume_callback = self._resume_layouts
        self._tooltip_keys = set()
        self._tooltip_callback = self._reveal_tooltips
        self._in_tooltip_callback = False
        self.panel_layout = bool(panel_layout)
        self.owner = owner
        self.backdrop_revision = backdrop_revision
        self.glass_enabled = bool(glass_enabled)
        self.bridge = None
        self.records = {}
        self.handlers = []
        self.font = -1
        self.reason = "Not started"
        self.menu_adapter_reason = "Not started"
        self.menu_context_reason = "Not started"
        self.closed = False
        self.native_unavailable = False

    def start(self):
        if self.bridge is not None:
            return True
        if self.closed:
            raise RuntimeError("Create a new PanelHost after close")
        try:
            self.bridge = load()
        except BridgeUnavailable as error:
            self.native_unavailable = True
            self.reason = str(error)
            return False
        import bpy
        from ..gpu.typography import Fonts
        from . import menu_native

        # Admission hashes once at host startup, never on the first menu paint.
        menu_native.api()
        self.menu_adapter_reason = menu_native.reason()
        from . import menu_context

        try:
            menu_context.api()
            self.menu_context_reason = ""
        except (RuntimeError, OSError, ValueError) as error:
            self.menu_context_reason = str(error)

        try:
            self.font = Fonts()
        except RuntimeError as error:
            self.bridge = None
            self.reason = str(error)
            return False
        for space, region in (
            (bpy.types.SpaceView3D, "UI"),
            (bpy.types.SpaceProperties, "WINDOW"),
        ):
            handle = space.draw_handler_add(self._after_draw, (), region, "POST_PIXEL")
            self.handlers.append((space, handle, region))
        if self.glass_enabled:
            from ..gpu import glass
            glass.watch_viewport(self.records)
        self.reason = ""
        return True

    @staticmethod
    def _key(context):
        return (
            context.window.as_pointer(),
            context.area.as_pointer(),
            context.region.as_pointer(),
        )

    def defer_draw(self, layout, context, canvas):
        """Reserve a parked panel without reading bindings or rebuilding rows."""
        record = self.records.get(self._key(context))
        if (record is None or record["canvas"] is not canvas
                or record["scene"] != context.scene.as_pointer()
                or canvas.visible or record["valid"] or record.get("resume")):
            return False
        return self.draw(layout, context, canvas, deferred=True)

    def draw(self, layout, context, canvas, *, deferred=False):
        """Reserve ONE canvas in an exclusively host-owned Panel block.

        Returns False on unavailable hosts, so caller can draw its native path.
        Keep each canvas per window/area/region; never share interactive state.
        """
        if self.bridge is None or self.closed:
            return False
        if (context.area.type, context.region.type) not in {
            ("VIEW_3D", "UI"),
            ("PROPERTIES", "WINDOW"),
        }:
            return False
        key = self._key(context)
        scale = max(
            0.5,
            getattr(
                context.preferences.system,
                "ui_scale",
                getattr(context.preferences.view, "ui_scale", 1.0),
            ),
        )
        record = self.records.get(key)
        # Reserve, measure and paint the same design units. Blender still owns
        # the View2D zoom and the native tab and scrollbar widths.
        scale *= canvas.theme.panel_scale
        paint_scale = panel_geometry.pixel_scale(context.region, scale)
        gutter = record.get("native_gutter", 20) if record else 20
        width = panel_geometry.available_width(context.region.width, paint_scale, gutter)
        if deferred:
            height = canvas.height
        else:
            from ..gpu.typography import text_measurer

            font, size = self.font, canvas.theme.font_size
            measure_key = (id(self), int(font), getattr(font, "title", int(font)), size, paint_scale)
            if canvas._text_measure_key != measure_key:
                canvas.set_text_measure(
                    text_measurer(font, size, paint_scale),
                    measure_key,
                )
            if getattr(canvas, "panel_layout", False) != self.panel_layout:
                canvas.panel_layout = self.panel_layout
                canvas.invalidate()
            # Resume before reflowing registered lists validates their parent.
            canvas.visible = True
            height = canvas.arrange(width)
        if record is None:
            token = self.bridge.next_token
            self.bridge.next_token += 1
            record = {
                "token": token,
                "canvas": canvas,
                "rect": None,
                "painted": False,
                "valid": False,
                "scene": context.scene.as_pointer(),
            }
            self.records[key] = record
            self.bridge.records[token] = lambda *rect: self._paint(key, *rect)
        elif (
            record["canvas"] is not canvas
            or record["scene"] != context.scene.as_pointer()
        ):
            from . import popup_layer
            popup_layer.detach(self, key, record)
            record["canvas"].park()
            record["canvas"] = canvas
            record["scene"] = context.scene.as_pointer()
        # Old native blocks can outlive a layout rebuild. Revoke their tokens.
        self.bridge.records.pop(record["token"], None)
        record["token"] = self.bridge.next_token
        self.bridge.next_token += 1
        self.bridge.records[record["token"]] = lambda *rect: self._paint(key, *rect)
        record["valid"] = False
        record["painted"] = False
        record["deferred"] = deferred
        record["resume"] = False
        record["layout_pixel_scale"] = paint_scale
        if not deferred:
            canvas.visible = True
            if (record.get("motion_canvas") is not canvas
                    or len(canvas._animation_parents) != 1
                    or canvas._animation_parents[0] is not self.animation):
                canvas.bind_animation((self.animation,), lambda: self._wake_animation(key))
                canvas._tooltip_wake = lambda delay: self._schedule_tooltip(key, delay)
                record["motion_canvas"] = canvas
        raw = getattr(layout, "raw", layout)
        return bool(
            self.bridge.library.bvt_probe_reserve(
                raw.column().as_pointer(),
                max(1, int(width * scale)),
                max(1, int(height * scale)),
                record["token"],
            )
        )

    def _paint(self, key, x0, y0, x1, y1):
        import bpy

        context = bpy.context
        if self.closed or context.region is None or self._key(context) != key:
            return
        record = self.records.get(key)
        if record is None or record["scene"] != context.scene.as_pointer():
            return
        region = context.region
        left = max(0, x0)
        bottom = max(0, y0)
        right = min(region.width, x1)
        top = min(region.height, y1)
        canvas = record["canvas"]
        if right <= left or top <= bottom:
            record["valid"] = False
            if canvas.visible:
                canvas.park()
            return
        if record.get("deferred"):
            # Native clipping is authoritative. Do not paint or interact with
            # cached RNA until the next native authoring pass has refreshed it.
            record["valid"] = False
            if not record.get("resume"):
                record["resume"] = True
                self._request_resume(key)
            return
        canvas.visible = True
        record["painted"] = True
        record["valid"] = True
        record["rect"] = (x0, y0, x1 - x0, y1 - y0)
        record["clip"] = (left, bottom, right - left, top - bottom)
        # Native panel tabs, borders and scroll gutters reduce the Extra button's
        # width independently of its reserved height. Reflow against that actual
        # width instead of compressing a wider canvas and clipping its text.
        gutter = panel_geometry.measured_gutter(
            region.width, x1 - x0, record["layout_pixel_scale"]
        )
        previous_gutter = record.get("native_gutter")
        if previous_gutter is None or gutter > previous_gutter or gutter < previous_gutter - 1:
            record["native_gutter"] = gutter
            record["resume"] = True
            canvas.invalidate()
            self._request_resume(key)
        # Native header text may still be queued before our framebuffer/clip changes.
        from ..gpu.typography import flush_text

        flush_text(self.font)
        backdrop = None
        if self.glass_enabled:
            from ..gpu import glass

            revision = (
                self.backdrop_revision(context)
                if self.backdrop_revision
                else (record["scene"], canvas.backdrop_revision)
            )
            backdrop = (id(self), key)
            if not glass.draw(
                backdrop,
                revision,
                record["rect"],
                canvas.theme.radius,
                self.bridge.library,
                capture_rect=record["clip"],
                stable_capture=True,
                scale=min(
                    record["rect"][2] / max(1, canvas._width),
                    record["rect"][3] / max(1, canvas.height),
                ),
                viewport_source=glass.viewport_source(context),
            ):
                backdrop = None
        record["backdrop"] = backdrop
        record["glass_error"] = (
            ""
            if backdrop is not None
            else (glass.error if self.glass_enabled else "Glass explicitly disabled")
        )
        from contextlib import nullcontext
        layer_pass = glass.popup_pass(self, key, record, revision) if self.glass_enabled else nullcontext()
        from . import popup_layer
        promoted = popup_layer.sync(self, context, key, record)
        with layer_pass:
            canvas.paint(
                record["rect"],
                record["clip"],
                preferences=context.preferences,
                font=self.font,
                backdrop=backdrop, overlays=not promoted,
            )

    def _tag_redraw(self, region, record):
        region.tag_redraw()

    def _request_resume(self, key):
        """One deferred redraw: a tag set during paint is cleared by Blender."""
        import bpy

        self._resume_keys.add(key)
        if not bpy.app.timers.is_registered(self._resume_callback):
            bpy.app.timers.register(self._resume_callback, first_interval=0.0)

    def _resume_layouts(self):
        import bpy

        keys, self._resume_keys = self._resume_keys, set()
        if self.closed:
            return None
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                for region in area.regions:
                    key = (window.as_pointer(), area.as_pointer(), region.as_pointer())
                    record = self.records.get(key) if key in keys else None
                    if record and record.get("resume"):
                        self._tag_redraw(region, record)
        return None

    def _after_draw(self):
        import bpy

        context = bpy.context
        if context.region is None:
            return
        record = self.records.get(self._key(context))
        if record:
            if record.get("popup_window"):
                record["popup_native_revision"] = record.get("popup_native_revision", 0) + 1
            record["valid"] = record["painted"]
            record["painted"] = False
            if not record["valid"] and record["canvas"].visible:
                from . import popup_layer
                popup_layer.detach(self, self._key(context), record)
                record["canvas"].park()

    def event(self, context, event):
        """Window modal adapter; input outside the clipped anchor passes through."""
        if self.closed:
            return False
        window = context.window
        for key, record in sorted(
            tuple(self.records.items()),
            key=lambda item: item[1]["canvas"].active_menu() is None,
        ):
            if key[0] != window.as_pointer():
                continue
            area = next(
                (a for a in window.screen.areas if a.as_pointer() == key[1]), None
            )
            region = (
                next((r for r in area.regions if r.as_pointer() == key[2]), None)
                if area
                else None
            )
            canvas = record["canvas"]
            hidden = (
                area is not None
                and area.type == "VIEW_3D"
                and region is not None
                and region.type == "UI"
                and not area.spaces.active.show_region_ui
            )
            if region is None or hidden or not record["valid"] or not record["rect"]:
                canvas.park()
                continue
            px = event.mouse_x - region.x
            py = event.mouse_y - region.y
            x, y, w, h = record["rect"]
            cx, cy, cw, ch = record["clip"]
            captured = (
                canvas.context_menu is not None
                or canvas.edit is not None
                or canvas.overlay is not None
                or canvas.widget_capture is not None
                or (
                    (
                        canvas.keyboard_focus is not None
                        and event.type in canvas.navigation_keys
                    )
                    or (
                        canvas.context_focus is not None
                        and (event.type == "APP" or event.type == "F10" and event.shift)
                    )
                )
            )
            if not captured and not (cx <= px < cx + cw and cy <= py < cy + ch):
                if (
                    event.type == "LEFTMOUSE"
                    and event.value == "PRESS"
                    and (
                        canvas.keyboard_focus is not None
                        or canvas.context_focus is not None
                    )
                ):
                    canvas.blur_focus()
                    canvas.context_focus = None
                    self._tag_redraw(region, record)
                if canvas.hover is not None:
                    canvas.hover = None
                    if canvas._motion_focus:
                        canvas._motion_focus.hover = None
                        canvas._motion_focus.pointer = None
                    self._tag_redraw(region, record)
                from ..tooltips import hide_all
                hide_all(canvas)
                continue
            sx = w / max(1.0, canvas._width)
            sy = h / max(1.0, canvas.height)
            clip = ((cx - x) / sx, (y + h - cy - ch) / sy, cw / sx, ch / sy)
            if ("context_region" not in record and not record.get("popup_window_error")
                    and hasattr(self.bridge.library, "bvt_probe_window_add")):
                from . import popup_layer
                canvas._popup_clip = popup_layer.logical((region.x+x, region.y+y, w, h), popup_layer.bounds(window), canvas)
            old_hover = canvas.hover
            old_overlay = canvas.overlay
            from ..gpu.paint import measure
            from ..gpu.typography import face

            with context.temp_override(
                window=window, area=area, region=record.get("context_region", region)
            ):
                consumed = canvas.event(
                    event,
                    (px - x) / sx,
                    (y + h - py) / sy,
                    clip,
                    clipboard=context.window_manager,
                    context=context,
                    menu_measure=lambda text, size: measure(
                        face(self.font, "body"), size, text
                    )[0],
                )
            if consumed or old_hover != canvas.hover or old_overlay is not canvas.overlay:
                self._tag_redraw(region, record)
            if consumed:
                if (
                    event.type in {"LEFTMOUSE", "RIGHTMOUSE", "APP", "F10"}
                    and event.value == "PRESS"
                ):
                    for other_key, other in self.records.items():
                        if other_key != key and other_key[0] == key[0]:
                            other["canvas"].blur_focus()
                            other["canvas"].close_context()
                            other["canvas"].context_focus = None
                return True
        return False

    def _schedule_tooltip(self, key, delay):
        import bpy

        if delay is None:
            self._wake_animation(key)  # One final redraw removes a visible description.
            self._tooltip_keys.discard(key)
            if (
                not self._tooltip_keys
                and not self._in_tooltip_callback
                and bpy.app.timers.is_registered(self._tooltip_callback)
            ):
                bpy.app.timers.unregister(self._tooltip_callback)
            return
        if self.closed or key not in self.records:
            return
        self._tooltip_keys.add(key)
        if not bpy.app.timers.is_registered(self._tooltip_callback):
            bpy.app.timers.register(self._tooltip_callback, first_interval=delay)

    def _reveal_tooltips(self):
        import bpy

        delays = []
        self._in_tooltip_callback = True
        try:
            for key in tuple(self._tooltip_keys):
                record = self.records.get(key)
                from ..tooltips import active
                menu = (record["canvas"].active_menu() or active(record["canvas"])) if record else None
                owner = next(
                    (
                        (w, a, r)
                        for w in bpy.context.window_manager.windows
                        for a in w.screen.areas
                        for r in a.regions
                        if (w.as_pointer(), a.as_pointer(), r.as_pointer()) == key
                    ),
                    None,
                )
                visible = (
                    owner and record and record["valid"] and record["canvas"].visible
                )
                if (
                    owner
                    and owner[1].type == "VIEW_3D"
                    and not owner[1].spaces.active.show_region_ui
                ):
                    visible = False
                if not visible or menu is None:
                    if menu:
                        menu.hide_tip()
                    self._tooltip_keys.discard(key)
                    continue
                window, area, region = owner
                with bpy.context.temp_override(window=window, area=area, region=region):
                    delay = menu.reveal_tip(bpy.context)
                self._tag_redraw(region, record)
                if delay is None:
                    self._tooltip_keys.discard(key)
                else:
                    delays.append(delay)
        finally:
            self._in_tooltip_callback = False
        return max(0.01, min(delays)) if delays else None

    def _wake_animation(self, key):
        if self.closed or key not in self.records:
            return
        import bpy

        self._animation_keys.add(key)
        if not bpy.app.timers.is_registered(self._animation_callback):
            bpy.app.timers.register(self._animation_callback, first_interval=0.0)

    def _animate(self):
        import bpy

        if self.closed:
            return None
        for key in tuple(self._animation_keys):
            record = self.records.get(key)
            window = next(
                (
                    w
                    for w in bpy.context.window_manager.windows
                    if w.as_pointer() == key[0]
                ),
                None,
            )
            area = (
                next((a for a in window.screen.areas if a.as_pointer() == key[1]), None)
                if window
                else None
            )
            region = (
                next((r for r in area.regions if r.as_pointer() == key[2]), None)
                if area
                else None
            )
            visible = (
                region is not None
                and record
                and record["valid"]
                and record["canvas"].visible
            )
            if (
                area
                and area.type == "VIEW_3D"
                and region is not None
                and region.type == "UI"
                and not area.spaces.active.show_region_ui
            ):
                visible = False
            if not visible:
                if record:
                    record["canvas"].park()
                self._animation_keys.discard(key)
                continue
            # One last redraw publishes exact rest when the last spring expires.
            self._tag_redraw(region, record)
            canvas = record["canvas"]
            x, y, w, h = record["rect"]
            cx, cy, cw, ch = record["clip"]
            sx, sy = w / max(1.0, canvas._width), h / max(1.0, canvas.height)
            clip = ((cx - x) / sx, (y + h - cy - ch) / sy, cw / sx, ch / sy)
            with bpy.context.temp_override(
                window=window, area=area, region=record.get("context_region", region)
            ):
                moving = canvas.advance_animations(clip, context=bpy.context)
            if not moving:
                self._animation_keys.discard(key)
        return 1 / 60 if self._animation_keys else None

    def invalidate(self):
        """Call from undo_pre/load_pre; never retain old RNA transactions."""
        from . import popup_layer
        for key, record in self.records.items():
            popup_layer.detach(self, key, record)
            record["canvas"].park()
            record["canvas"].set_text_measure(None, None)
            if self.bridge:
                self.bridge.records.pop(record["token"], None)
        from ..gpu import glass

        for key in list(glass._owners):
            if isinstance(key, tuple) and key and key[0] == id(self):
                glass._owners.pop(key, None)
        self.records.clear()
        self._resume_keys.clear()
        self._animation_keys.clear()
        self._tooltip_keys.clear()
        import bpy

        if bpy.app.timers.is_registered(self._resume_callback):
            bpy.app.timers.unregister(self._resume_callback)
        if bpy.app.timers.is_registered(self._animation_callback):
            bpy.app.timers.unregister(self._animation_callback)
        if bpy.app.timers.is_registered(self._tooltip_callback):
            bpy.app.timers.unregister(self._tooltip_callback)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.invalidate()
        if self.glass_enabled:
            from ..gpu import glass
            glass.unwatch_viewport(self.records)
        for space, handle, region in self.handlers:
            space.draw_handler_remove(handle, region)
        self.handlers.clear()
        if self.font >= 0:
            self.font.close()
            self.font = -1
        self.bridge = None
