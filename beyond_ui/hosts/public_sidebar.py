import math
import sys
from types import ModuleType, SimpleNamespace

from .panel import PanelHost
from .. import panel_geometry
from ..gpu.public_backdrop import PublicBackdrop


def _ids():
    name = "_beyond_ui_public_anchor_ids_v1"
    state = sys.modules.get(name)
    if state is None:
        state = ModuleType(name)
        state.next = 1024
        state.free = []
        sys.modules[name] = state
    return state


class SidebarPresenter:
    def __init__(self, runtime):
        import bpy
        import bpy.utils.previews

        self.runtime = runtime
        self.hosts = set()
        self.markers = {}
        self.previews = bpy.utils.previews.new()
        self.regions = {}
        self.pending = set()
        self.check_callback = self.check_presenter
        add_cursor = getattr(bpy.types.WindowManager, "draw_cursor_add", None)
        self.cursor = add_cursor(self.present, ()) if callable(add_cursor) else None
        self.handlers = [
            (
                bpy.types.SpaceView3D.draw_handler_add(
                    self.layout_draw, (), "UI", "POST_PIXEL"
                ),
                "UI",
            ),
            (
                bpy.types.SpaceView3D.draw_handler_add(
                    self.source_draw, (), "WINDOW", "POST_PIXEL"
                ),
                "WINDOW",
            ),
        ]
        self.source_revision = 0
        self.full_scans = 0
        self.strip_scans = 0
        self.shader = None
        self.erase_batch = None

    def marker(self, host, index):
        import numpy as np

        key = host, index
        existing = self.markers.get(key)
        if existing is not None:
            return existing
        ids = _ids()
        if not ids.free and ids.next >= 32768:
            raise RuntimeError("Public sidebar marker capacity exceeded")
        if ids.free:
            token = ids.free.pop()
        else:
            token = ids.next
            ids.next += 1
        preview = self.previews.new(str(token))
        values = np.empty((16, 16, 4), dtype=np.uint8)
        values[:, :8] = (token & 255, token >> 8, 251, 255)
        inverse = 65535 - token
        values[:, 8:] = (inverse & 255, inverse >> 8, 251, 255)
        preview.image_size = preview.icon_size = (16, 16)
        packed = values.view(np.int32).reshape(-1).tolist()
        preview.image_pixels = packed
        preview.icon_pixels = packed
        self.markers[key] = token, preview
        return token, preview

    def source_draw(self):
        self.source_revision += 1

    def _read(self, region, ranges, state):
        import gpu
        import numpy as np

        buffers = state.setdefault("buffers", {})
        output = []
        active = set()
        for left, right in ranges:
            width = right - left
            size = left, width, region.height
            active.add(size)
            if size not in buffers:
                buffers[size] = gpu.types.Buffer("UBYTE", width * region.height * 4)
            raw = buffers[size]
            gpu.state.active_framebuffer_get().read_color(
                left, 0, width, region.height, 4, 0, "UBYTE", data=raw
            )
            output.append((left, np.asarray(raw).reshape((region.height, width, 4))))
        for size in tuple(buffers):
            if size not in active:
                del buffers[size]
        return output

    def _detect(self, samples, tokens, scale, region):
        import numpy as np

        points = {}
        for left, values in samples:
            mask = (values[:, :, 2] == 251) & (values[:, :, 3] == 255)
            yy, xx = np.nonzero(mask)
            if not len(xx):
                continue
            encoded = values[yy, xx, 0].astype(np.uint16) + (
                values[yy, xx, 1].astype(np.uint16) << 8
            )
            ids = np.minimum(encoded, 65535 - encoded)
            for token in np.unique(ids):
                token = int(token)
                if token not in tokens:
                    continue
                use = ids == token
                ys, xs = yy[use], xx[use]
                row_groups = np.split(
                    np.unique(ys), np.flatnonzero(np.diff(np.unique(ys)) > 1) + 1
                )
                for rows in row_groups:
                    lo, hi = int(rows[0]), int(rows[-1])
                    if lo <= 0 or hi >= region.height - 1 or hi - lo < 10 * scale:
                        continue
                    columns = np.unique(xs[(ys >= lo) & (ys <= hi)])
                    for cols in np.split(
                        columns,
                        np.flatnonzero(np.diff(columns) > max(3, 4 * scale)) + 1,
                    ):
                        x0, x1 = int(cols[0]), int(cols[-1])
                        if x0 <= 0 or x1 >= values.shape[1] - 1 or x1 - x0 < 10 * scale:
                            continue
                        if abs((hi - lo) - (x1 - x0)) > 1:
                            continue
                        cy = (lo + hi + 1) / 2
                        a = values[int(cy), x0 + max(1, (x1 - x0) // 4)]
                        b = values[int(cy), x1 - max(1, (x1 - x0) // 4)]
                        if (
                            int(a[0]) + 256 * int(a[1]) != token
                            or int(b[0]) + 256 * int(b[1]) != 65535 - token
                        ):
                            continue
                        color = tuple(
                            float(v) / 255 for v in values[int(cy), max(0, x0 - 4)]
                        )
                        points.setdefault(token, []).append(
                            (
                                left + (x0 + x1 + 1) / 2,
                                cy,
                                left + x0,
                                left + x1 + 1,
                                color,
                            )
                        )
        return points

    def _detect_columns(self, samples, columns, tokens, scale, region):
        import numpy as np

        points = {}
        for left, values in samples:
            valid = (values[:, 1, 2] == 251) & (values[:, 1, 3] == 255)
            encoded = values[:, :, 0].astype(np.uint16) + (
                values[:, :, 1].astype(np.uint16) << 8
            )
            valid &= encoded[:, 0] != encoded[:, 1]
            for token in np.unique(encoded[valid, 1]):
                token = int(token)
                if token not in tokens:
                    continue
                rows = np.flatnonzero(valid & (encoded[:, 1] == token))
                for group in np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1):
                    lo, hi = int(group[0]), int(group[-1])
                    if lo <= 0 or hi >= region.height - 1 or hi - lo < 10 * scale:
                        continue
                    cx, x0, x1, color = columns[left]
                    if abs((hi - lo + 1) - (x1 - x0)) > 1:
                        continue
                    points.setdefault(token, []).append(
                        (cx, (lo + hi + 1) / 2, x0, x1, color)
                    )
        return points

    def layout_draw(self):
        import bpy
        import gpu
        from gpu_extras.batch import batch_for_shader
        from ..gpu.paint import gpu_state

        context = bpy.context
        if context.region is None or context.region.type != "UI":
            return
        region = context.region
        key = PanelHost._key(context)
        records = [(h, h.records[key]) for h in self.hosts if key in h.records]
        if not records:
            return
        if key not in self.regions and len(self.regions) >= 64:
            from ..gpu import glass

            oldest = next(iter(self.regions))
            glass.release((id(self), oldest))
            self.regions.pop(oldest)
        state = self.regions.setdefault(
            key, dict(source=PublicBackdrop(), revision=0, seen=-1, standby=False)
        )
        state["draw_generation"] = state.get("draw_generation", 0) + 1
        try:
            scale = panel_geometry.pixel_scale(
                region, context.preferences.system.ui_scale
            )
            tokens = {
                token: (host, record, offset)
                for host, record in records
                for token, offset in record["markers"]
            }
            ranges = (
                state.get("ranges")
                if state.get("dimensions") == (region.width, region.height, scale)
                else None
            )
            columns = state.get("columns", {})
            if ranges:
                samples = self._read(region, ranges, state)
                points = self._detect_columns(samples, columns, tokens, scale, region)
                self.strip_scans += 1
            else:
                points = {}
            expected = state.get("visible_tokens", set())
            if (
                not ranges
                or not points
                or (expected and not expected.intersection(points))
            ):
                samples = self._read(region, [(0, region.width)], state)
                points = self._detect(samples, tokens, scale, region)
                self.full_scans += 1
            anchors = {}
            erasers = []
            columns = {}
            for token, marks in points.items():
                if len(marks) != 2:
                    continue
                marks.sort()
                first, last = marks
                if abs(first[1] - last[1]) > 1:
                    continue
                host, record, offset = tokens[token]
                paint_scale = record["scale"]
                left = (3 * first[0] - last[0]) / 2
                right = (3 * last[0] - first[0]) / 2
                anchors.setdefault(host, []).append(
                    (offset, left, right - left, first[1])
                )
                for cx, cy, x0, x1, color in marks:
                    pad = 10 * paint_scale
                    erasers.append(((cx - pad, cy - pad, 2 * pad, 2 * pad), color))
                    column = int(x0 - 1)
                    columns[column] = (cx, x0, x1, color)
            bounds = {}
            for host, marks in anchors.items():
                record = host.records[key]
                scale_key = region.width, region.height, record["scale"]
                if record.get("anchor_scale_key") == scale_key:
                    scale_y = record["anchor_scale"]
                else:
                    scale_y = record["scale"]
                rect, scale_y = panel_geometry.measured_sidebar_rect(
                    marks, record["height"], scale_y
                )
                record.update(anchor_scale_key=scale_key, anchor_scale=scale_y)
                bounds[host] = rect
            state.update(
                ranges=[(x, x + 2) for x in sorted(columns)],
                columns=columns,
                dimensions=(region.width, region.height, scale),
                visible_tokens=set(points),
            )
            geometry = tuple(
                (h.definition.__name__, tuple(round(v, 2) for v in rect))
                for h, rect in sorted(
                    bounds.items(), key=lambda pair: pair[0].definition.__name__
                )
            )
            if state.get("geometry") != geometry:
                state["revision"] += 1
                state["geometry"] = geometry
            with gpu_state():
                gpu.state.blend_set("NONE")
                if self.shader is None:
                    self.shader = gpu.shader.from_builtin("UNIFORM_COLOR")
                    self.erase_batch = batch_for_shader(
                        self.shader,
                        "TRIS",
                        {"pos": ((0, 0), (1, 0), (1, 1), (0, 1))},
                        indices=((0, 1, 2), (0, 2, 3)),
                    )
                for (x, y, w, h), color in erasers:
                    with gpu.matrix.push_pop():
                        gpu.matrix.translate((x, y, 0))
                        gpu.matrix.scale((w, h, 1))
                        self.shader.bind()
                        self.shader.uniform_float("color", color)
                        self.erase_batch.draw(self.shader)
            for host, record in records:
                rect = bounds.get(host)
                record["valid"] = rect is not None and not record.get("deferred")
                if rect is not None and record.get("deferred"):
                    record["resume"] = True
                    host._request_resume(key)
                    continue
                if rect is None:
                    record["canvas"].park()
                    continue
                x, y, w, h = rect
                clip = (
                    max(0, x),
                    max(0, y),
                    max(0, min(region.width, x + w) - max(0, x)),
                    max(0, min(region.height, y + h) - max(0, y)),
                )
                record.update(rect=rect, clip=clip, painted=True)
                record["canvas"].visible = True
                gutter = panel_geometry.measured_gutter(
                    region.width, w, record["scale"]
                )
                previous_gutter = record.get("native_gutter")
                if (
                    previous_gutter is None
                    or gutter > previous_gutter
                    or gutter < previous_gutter - 1
                ):
                    record["native_gutter"] = gutter
                    record["canvas"].invalidate()
                    record["resume"] = True
                    host._request_resume(key)
            if self.cursor is None:
                with gpu_state():
                    self.paint(context, key, state, cached=True)
                return
            if state["standby"]:
                self.paint(context, key, state, cached=True)
            self.pending.add(key)
            if not bpy.app.timers.is_registered(self.check_callback):
                bpy.app.timers.register(self.check_callback, first_interval=0)
        except Exception:
            import traceback

            self.runtime.errors["PublicSidebar"] = traceback.format_exc()
            for host, record in records:
                record["valid"] = False
                record["canvas"].park()

    def check_presenter(self):
        pending, self.pending = self.pending, set()
        for key in pending:
            state = self.regions.get(key)
            if state is None:
                continue
            standby = state.get("region_capture", False) or state["seen"] != state.get("draw_generation", 0)
            if standby != state["standby"]:
                state["standby"] = standby
                for host in self.hosts:
                    record = host.records.get(key)
                    if record:
                        record["resume"] = True
                        host._request_resume(key)
        return None

    def present(self, mouse):
        import bpy
        from ..gpu.paint import gpu_state

        ctx = bpy.context
        for key, state in tuple(self.regions.items()):
            if ctx.window is None or key[0] != ctx.window.as_pointer():
                continue
            area = next(
                (a for a in ctx.window.screen.areas if a.as_pointer() == key[1]), None
            )
            region = (
                next((r for r in area.regions if r.as_pointer() == key[2]), None)
                if area
                else None
            )
            if (
                region is None
                or region.width <= 1
                or not area.spaces.active.show_region_ui
            ):
                for host in self.hosts:
                    record = host.records.get(key)
                    if record:
                        record["valid"] = False
                        if record["canvas"].visible:
                            record["canvas"].park()
                if region is None:
                    from ..gpu import glass

                    glass.release((id(self), key))
                    self.regions.pop(key, None)
                continue
            state["seen"] = state.get("draw_generation", 0)
            if state["standby"]:
                self.pending.add(key)
                if not bpy.app.timers.is_registered(self.check_callback):
                    bpy.app.timers.register(self.check_callback, first_interval=0)
                continue
            try:
                with ctx.temp_override(area=area, region=region), gpu_state():
                    self.paint(ctx, key, state)
            except Exception:
                import traceback

                self.runtime.errors["PublicSidebar"] = traceback.format_exc()

    def paint(self, context, key, state, cached=False):
        from contextlib import nullcontext
        from ..gpu import glass
        from .popup_layer import logical, bounds

        region = context.region
        backdrop = (id(self), key)
        ox, oy = (0, 0) if cached else (region.x, region.y)

        def translated(rect):
            x, y, w, h = rect
            return x + ox, y + oy, w, h

        if not cached:
            crop = (region.x, region.y, region.width, region.height)
            texture = state["source"].capture(
                crop, (self.source_revision, state["revision"])
            )
            if texture is None and state["source"].error == "ValueError: Trying to read color outside the extent of the framebuffer":
                state["region_capture"] = True
                self.pending.add(key)
                import bpy
                if not bpy.app.timers.is_registered(self.check_callback):
                    bpy.app.timers.register(self.check_callback, first_interval=0)
                return
            if texture is None or not glass.prepare_texture(
                backdrop, state["source"].revision, texture, crop
            ):
                raise RuntimeError(state["source"].error or glass.error)
        owner = glass._owners.get(backdrop)
        if cached and (owner is None or self.cursor is None or state.get("region_capture")):
            crop = (0, 0, region.width, region.height)
            texture = state["source"].capture(crop, ("region", state["revision"], self.source_revision))
            if texture is not None and glass.prepare_texture(
                backdrop, state["source"].revision, texture, crop
            ):
                owner = glass._owners[backdrop]
                owner["sample_rect"] = (region.x, region.y, region.width, region.height)
        if not owner:
            return
        sample = owner["sample_rect"]
        if cached:
            owner["sample_rect"] = (
                sample[0] - region.x,
                sample[1] - region.y,
                *sample[2:],
            )
        try:
            visible = [
                (host, host.records[key])
                for host in self.hosts
                if key in host.records and host.records[key]["valid"]
            ]
            visible.sort(
                key=lambda pair: bool(
                    pair[1]["canvas"].active_menu() or pair[1]["canvas"].overlay
                )
            )
            for host, record in visible:
                canvas = record["canvas"]
                canvas._popup_clip = logical(
                    translated(record["rect"]), bounds(context.window), canvas
                )
                record["backdrop"] = backdrop
                record["glass_error"] = ""
                with (
                    nullcontext()
                    if cached and self.cursor is not None
                    else glass.popup_pass(
                        host,
                        key,
                        record,
                        (
                            state["revision"],
                            self.source_revision,
                            canvas.backdrop_revision,
                        ),
                    )
                ):
                    canvas.paint(
                        translated(record["rect"]),
                        translated(record["clip"]),
                        font=host.font,
                        preferences=context.preferences,
                        backdrop=backdrop,
                    )
        finally:
            owner["sample_rect"] = sample

    def close(self):
        import bpy
        import bpy.utils.previews
        from ..gpu import glass

        if self.cursor is not None:
            bpy.types.WindowManager.draw_cursor_remove(self.cursor)
        self.cursor = None
        for handle, region in self.handlers:
            bpy.types.SpaceView3D.draw_handler_remove(handle, region)
        self.handlers.clear()
        if bpy.app.timers.is_registered(self.check_callback):
            bpy.app.timers.unregister(self.check_callback)
        for key in self.regions:
            glass.release((id(self), key))
        self.regions.clear()
        bpy.utils.previews.remove(self.previews)
        self.shader = self.erase_batch = None


class PublicSidebarHost(PanelHost):
    public_api = True
    embedded = True
    rendering = False

    def __init__(self, runtime, definition, native_reason):
        super().__init__(
            runtime.config.owner + ":" + definition.__name__,
            animation=runtime.config.animation,
        )
        self.runtime = runtime
        self.definition = definition
        self.native_reason = native_reason
        self.menu_adapter_reason = "Public API: native button contributions unavailable"
        self.menu_context_reason = self.menu_adapter_reason

    def start(self):
        from ..gpu.typography import Fonts

        if self.bridge is not None:
            return True
        self.font = Fonts()
        presenter = getattr(self.runtime, "sidebar_presenter", None)
        if presenter is None:
            presenter = self.runtime.sidebar_presenter = SidebarPresenter(self.runtime)
        self.presenter = presenter
        presenter.hosts.add(self)
        self.bridge = SimpleNamespace(records={}, library=SimpleNamespace())
        self.reason = ""
        return True

    def defer_draw(self, layout, context, canvas):
        return super().defer_draw(layout, context, canvas)

    def draw(self, layout, context, canvas, *, deferred=False):
        from ..gpu.typography import text_measurer

        if context.region.type != "UI":
            return False
        key = self._key(context)
        record = self.records.get(key)
        scale = (
            panel_geometry.pixel_scale(
                context.region, context.preferences.system.ui_scale
            )
            * canvas.theme.panel_scale
        )
        width = panel_geometry.available_width(
            context.region.width,
            scale,
            record.get("native_gutter", 20) if record else 20,
        )
        if not deferred:
            canvas.visible = True
        canvas.panel_layout = True
        measure_key = (id(self), scale, canvas.theme.font_size)
        if canvas._text_measure_key != measure_key:
            canvas.set_text_measure(
                text_measurer(self.font, canvas.theme.font_size, scale), measure_key
            )
        height = max(
            20, math.ceil(canvas.height if deferred else canvas.arrange(width))
        )
        if record is None:
            record = dict(token=-1, valid=False, rect=None, painted=False)
            self.records[key] = record
        if record.get("canvas") is not canvas:
            if record.get("canvas") is not None:
                record["canvas"].park()
            canvas.bind_animation((self.animation,), lambda: self._wake_animation(key))
            canvas.bind_context_tooltips(
                lambda delay: self._schedule_tooltip(key, delay)
            )
        chunks = []
        remaining = height
        step = max(20, min(128, int(context.region.height / max(1, scale) / 2)))
        while remaining:
            size = min(step, remaining)
            if 0 < remaining - size < 20:
                size = remaining
            chunks.append(size)
            remaining -= size
        if len(chunks) > 256:
            raise RuntimeError("Public sidebar canvas exceeds marker capacity")
        body = layout.column(align=True)
        offset = 0
        markers = []
        for index, size in enumerate(chunks):
            token, preview = self.presenter.marker(self, index)
            row = body.row(align=True)
            row.ui_units_y = size * canvas.theme.panel_scale / 20
            for _ in range(2):
                row.column().template_icon(
                    icon_value=preview.icon_id, scale=canvas.theme.panel_scale
                )
            markers.append((token, offset))
            offset += size
        record.update(
            canvas=canvas,
            markers=markers,
            height=height,
            scale=scale,
            scene=context.scene.as_pointer(),
            context_region=context.region,
            deferred=deferred,
            resume=False,
        )
        return True

    def close(self):
        if self.closed:
            return
        presenter = getattr(self, "presenter", None)
        super().close()
        if presenter is not None:
            presenter.hosts.discard(self)
            for key in tuple(presenter.markers):
                if key[0] is self:
                    token, preview = presenter.markers.pop(key)
                    del presenter.previews[str(token)]
                    _ids().free.append(token)
            if not presenter.hosts:
                presenter.close()
                self.runtime.sidebar_presenter = None
