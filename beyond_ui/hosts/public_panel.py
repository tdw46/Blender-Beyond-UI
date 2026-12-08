from types import SimpleNamespace

from .panel import PanelHost
from ..canvas import Canvas
from ..i18n import iface
from ..gpu.public_backdrop import PublicBackdrop
from ..scroll import SCROLL_EVENTS, scroll_delta


class _Messages:
    def __init__(self):
        self.messages = []

    def label(self, *, text='', **kwargs):
        self.messages.append(text)


def visible_bounds(area, region):
    left, bottom, right, top = 0, 0, region.width, region.height
    for other in area.regions:
        if other == region or other.width <= 1 or other.height <= 1:
            continue
        x, y = other.x - region.x, other.y - region.y
        if other.type in {'UI', 'TOOLS'} and y < top and y + other.height > bottom:
            if x <= left < x + other.width:
                left = x + other.width
            elif x < right <= x + other.width:
                right = x
        if other.type in {'HEADER', 'TOOL_HEADER'} and x < right and x + other.width > left:
            if y <= bottom < y + other.height:
                bottom = y + other.height
            elif y < top <= y + other.height:
                top = y
    return left, bottom, max(0, right-left), max(0, top-bottom)


class PublicPanelHost(PanelHost):
    public_api = True

    def __init__(self, runtime, definition, native_reason):
        super().__init__(runtime.config.owner + ':' + definition.__name__, animation=runtime.config.animation)
        self.runtime = runtime
        self.definition = definition
        self.native_reason = native_reason
        self.sessions = {}
        self.rendering = False
        self.frame = 0
        self.source_revisions = {}
        self.presenter_pending = set()
        self.presenter_callback = self._check_presenter
        self.menu_adapter_reason = 'Public API: native button contributions unavailable'
        self.menu_context_reason = self.menu_adapter_reason

    @staticmethod
    def _key(context):
        region = next(r for r in context.area.regions if r.type == 'WINDOW')
        return context.window.as_pointer(), context.area.as_pointer(), region.as_pointer()

    def start(self):
        if self.bridge is not None:
            return True
        import bpy
        from ..gpu.typography import Fonts
        try:
            self.font = Fonts()
        except RuntimeError as error:
            self.reason = str(error)
            return False
        self.bridge = SimpleNamespace(records={}, library=SimpleNamespace())
        add_cursor = getattr(bpy.types.WindowManager, 'draw_cursor_add', None)
        self.cursor_handle = add_cursor(self._cursor_draw, ()) if callable(add_cursor) else None
        for space in (bpy.types.SpaceView3D, bpy.types.SpaceProperties):
            handle = space.draw_handler_add(self._source_draw, (), 'WINDOW', 'POST_PIXEL')
            self.handlers.append((space, handle, 'WINDOW'))
        self.reason = ''
        return True

    def launcher(self, layout, context):
        row = layout.row()
        row.scale_y = 1.5
        op = row.operator(self.runtime.public_id, text='Open Custom Controls', icon='WINDOW')
        op.panel = self.definition.__name__

    def open(self, context):
        key = self._key(context)
        for host in self.runtime.hosts.values():
            if isinstance(host, PublicPanelHost):
                host.dismiss(key)
        if len(self.sessions) >= 8:
            self.dismiss(next(iter(self.sessions)))
        self.sessions[key] = dict(origin=context.region.as_pointer(), offset=0.0, backdrop=PublicBackdrop(), standby=False, seen_source=-1)
        context.area.tag_redraw()

    def dismiss(self, key):
        self.sessions.pop(key, None)
        self.source_revisions.pop(key, None)
        self.presenter_pending.discard(key)
        record = self.records.pop(key, None)
        if record:
            record['canvas'].park()
            record['chrome'].park()
        self._animation_keys.discard(key)
        self._tooltip_keys.discard(key)
        from ..gpu import glass
        for source_key in tuple(getattr(self, 'public_popup_sources', {})):
            if source_key[1] == key:
                self.public_popup_sources.pop(source_key)
                glass.release(source_key)
        glass.release((id(self), key))
        self.runtime.redraw()

    def navigate(self, context, direction):
        choices = [d for d, h in self.runtime.hosts.items() if isinstance(h, PublicPanelHost)
                   and d.bl_space_type == context.area.type and (not hasattr(d, 'poll') or d.poll(context))]
        if not choices:
            self.dismiss(self._key(context))
            return
        index = choices.index(self.definition) if self.definition in choices else -1
        self.runtime.hosts[choices[(index + direction) % len(choices)]].open(context)

    def defer_draw(self, layout, context, canvas):
        return False

    def draw(self, layout, context, canvas, *, deferred=False):
        import bpy
        from ..gpu.typography import text_measurer
        key = self._key(context)
        session = self.sessions.get(key)
        if session is None:
            return False
        region = next(r for r in context.area.regions if r.type == 'WINDOW')
        scale = max(.5, context.preferences.system.ui_scale) * canvas.theme.panel_scale
        l, b, w, h = visible_bounds(context.area, region)
        if min(w, h) < 80 * scale:
            return False
        width = min(420 * scale, w - 24 * scale)
        left = l + w - width - 12 * scale
        top = b + h - 12 * scale
        header = 40 * scale
        canvas.visible = True
        canvas.panel_layout = True
        canvas.set_text_measure(text_measurer(self.font, canvas.theme.font_size, scale), (id(self), scale, canvas.theme.font_size))
        height = canvas.arrange(width / scale) * scale
        clip_height = min(height, h - header - 24 * scale)
        session['offset'] = max(0., min(session['offset'], height-clip_height))
        rect = (left, top-header-height+session['offset'], width, height)
        clip = (left, top-header-clip_height, width, clip_height)
        record = self.records.get(key)
        if record is None:
            chrome = Canvas(canvas.theme, shortcut_registry=self.runtime.registry)
            row = chrome.row()
            row.button('previous', '', lambda: self.navigate(bpy.context, -1), icon='TRIA_LEFT', width=28, tooltip='Previous Panel')
            row.label('title', iface(self.definition.bl_label) if self.definition.bl_label else iface('Custom Controls'))
            row.button('next', '', lambda: self.navigate(bpy.context, 1), icon='TRIA_RIGHT', width=28, tooltip='Next Panel')
            row.button('close', '', lambda: self.dismiss(key), icon='X', width=28, tooltip='Close Controls')
            chrome.bind_animation((self.animation,), lambda: self._wake_animation(key))
            record = dict(token=-1, chrome=chrome)
            self.records[key] = record
        else:
            title = iface(self.definition.bl_label) if self.definition.bl_label else iface('Custom Controls')
            if record['chrome'].controls['title'].label != title:
                record['chrome'].controls['title'].label = title
                record['chrome'].invalidate()
        if record.get('canvas') is not None and record.get('canvas') is not canvas:
            record['canvas'].park()
        if record.get('motion_canvas') is not canvas:
            canvas.bind_animation((self.animation,), lambda: self._wake_animation(key))
            canvas.bind_context_tooltips(lambda delay: self._schedule_tooltip(key, delay))
            record['motion_canvas'] = canvas
        record.update(canvas=canvas, scene=context.scene.as_pointer(), rect=rect, clip=clip,
                      valid=True, painted=True, context_region=context.region,
                      chrome_rect=(left, top-header, width, header), maximum=height-clip_height,
                      scale=scale, capture=(int(left), int(top-header-clip_height), int(width), int(header+clip_height)))
        from .popup_layer import logical
        canvas._popup_clip = logical(rect, (l,b,w,h), canvas)
        return True

    def _source_draw(self):
        import bpy
        context = bpy.context
        if context.area is None or context.region is None:
            return
        key = self._key(context)
        if key in self.sessions:
            self.source_revisions[key] = self.source_revisions.get(key, 0) + 1
            if self.cursor_handle is None:
                from ..gpu.paint import gpu_state
                with gpu_state():
                    self._render(cached=True)
                return
            if self.sessions[key]['standby']:
                from ..gpu.paint import gpu_state
                with gpu_state():
                    self._render(cached=True)
            self._queue_presenter_check(key)

    def _queue_presenter_check(self, key):
        import bpy
        self.presenter_pending.add(key)
        if not bpy.app.timers.is_registered(self.presenter_callback):
            bpy.app.timers.register(self.presenter_callback, first_interval=0)

    def _check_presenter(self):
        import bpy
        keys, self.presenter_pending = self.presenter_pending, set()
        for key in keys:
            session = self.sessions.get(key)
            if session is None:
                continue
            standby = session['seen_source'] != self.source_revisions.get(key, 0)
            if standby == session['standby']:
                continue
            session['standby'] = standby
            record = self.records.get(key)
            if record:
                record['standby'] = standby
            window = next((w for w in bpy.context.window_manager.windows if w.as_pointer() == key[0]), None)
            area = next((a for a in window.screen.areas if a.as_pointer() == key[1]), None) if window else None
            region = next((r for r in area.regions if r.as_pointer() == key[2]), None) if area else None
            if region:
                region.tag_redraw()
        return None

    def _tag_redraw(self, region, record):
        target = region if record.get('standby') else record.get('context_region', region)
        if target.width <= 1 or target.height <= 1:
            target = region
        target.tag_redraw()

    def _cursor_draw(self, mouse):
        import bpy
        from ..gpu.paint import gpu_state
        context = bpy.context
        window = context.window
        for key in tuple(self.sessions):
            if window is None or key[0] != window.as_pointer():
                continue
            area = next((a for a in window.screen.areas if a.as_pointer() == key[1]), None)
            region = next((r for r in area.regions if r.as_pointer() == key[2]), None) if area else None
            if region is None or area.type != self.definition.bl_space_type:
                self.dismiss(key)
                continue
            session = self.sessions[key]
            session['seen_source'] = self.source_revisions.get(key, 0)
            if session['standby']:
                self._queue_presenter_check(key)
                continue
            with gpu_state(), context.temp_override(area=area, region=region):
                self._render()

    def _render(self, *, cached=False):
        import bpy
        from ..gpu import glass
        context = bpy.context
        if self.closed or context.area is None or context.region is None:
            return
        key = self._key(context)
        session = self.sessions.get(key)
        if session is None:
            return
        origin = next((r for r in context.area.regions if r.as_pointer() == session['origin']), None)
        if origin is None:
            self.dismiss(key)
            return
        messages = _Messages()
        try:
            with context.temp_override(region=origin):
                if hasattr(self.definition, 'poll') and not self.definition.poll(context):
                    self.navigate(context, 1)
                    return
                self.rendering = True
                try:
                    self.runtime.draw(self.definition, messages, context)
                finally:
                    self.rendering = False
            record = self.records.get(key)
            if not record or not record['valid']:
                self.reason = '; '.join(messages.messages)
                return
            self.frame += 1
            ox, oy = context.region.x, context.region.y
            def translated(rect):
                x,y,w,h = rect
                return rect if cached else (x+ox,y+oy,w,h)
            backdrop = (id(self), key)
            local = self.cursor_handle is None
            if not cached or local:
                capture = translated(record['capture'])
                source_revision = self.source_revisions.get(key, 0)
                texture = session['backdrop'].capture(capture, source_revision)
                if texture is None or not glass.prepare_texture(backdrop, session['backdrop'].revision, texture, capture, scale=record['scale']):
                    record['glass_error'] = session['backdrop'].error or glass.error
                    backdrop = None
                else:
                    record['glass_error'] = ''
                record['backdrop'] = backdrop
            else:
                backdrop = record.get('backdrop')
            owner = glass._owners.get(backdrop)
            previous_rect = owner.get('sample_rect') if owner else None
            if cached and not local and previous_rect:
                x,y,w,h = previous_rect
                owner['sample_rect'] = (x-ox,y-oy,w,h)
            canvas = record['canvas']
            from contextlib import nullcontext
            try:
                with nullcontext() if cached and not local else glass.popup_pass(self, key, record, (self.source_revisions.get(key, 0), canvas.backdrop_revision, session['offset'], self.frame if canvas._moving else 0)):
                    canvas.paint(translated(record['rect']), translated(record['clip']), font=self.font, preferences=context.preferences, backdrop=backdrop)
                chrome = record['chrome']
                chrome.set_text_measure(canvas.text_measure, canvas._text_measure_key)
                chrome.arrange(record['chrome_rect'][2]/record['scale'])
                chrome.paint(translated(record['chrome_rect']), translated(record['chrome_rect']), font=self.font, preferences=context.preferences, backdrop=backdrop)
            finally:
                if cached and not local and previous_rect:
                    owner['sample_rect'] = previous_rect
            self.reason = ''
        except Exception as error:
            import traceback
            self.reason = f'{type(error).__name__}: {error}'
            self.runtime.errors[self.definition.__name__] = traceback.format_exc()
            if key in self.records:
                self.records[key]['valid'] = False

    def event(self, context, event):
        from ..gpu.paint import measure
        from ..gpu.typography import face
        for key, record in tuple(self.records.items()):
            if key[0] != context.window.as_pointer() or not record['valid']:
                continue
            area = next((a for a in context.window.screen.areas if a.as_pointer() == key[1]), None)
            region = next((r for r in area.regions if r.as_pointer() == key[2]), None) if area else None
            if region is None:
                self.dismiss(key)
                continue
            px, py = event.mouse_x-region.x, event.mouse_y-region.y
            x,y,w,h = record['chrome_rect']
            if x <= px < x+w and y <= py < y+h:
                chrome = record['chrome']
                with context.temp_override(area=area, region=record['context_region']):
                    consumed = chrome.event(event, (px-x)*chrome._width/w, (y+h-py)*chrome.height/h,
                        (0,0,chrome._width,chrome.height), context=context, clipboard=context.window_manager,
                        menu_measure=lambda text,size: measure(face(self.font,'body'),size,text)[0])
                if consumed:
                    self._tag_redraw(region, record)
                    return True
            x,y,w,h = record['clip']
            inside = x <= px < x+w and y <= py < y+h
            canvas = record['canvas']
            if inside and event.type == 'ESC' and event.value == 'PRESS' and not (canvas.edit or canvas.overlay or canvas.context_menu):
                self.dismiss(key)
                return True
            if super().event(context, event):
                return True
            if inside and event.type in SCROLL_EVENTS:
                self.sessions[key]['offset'] = max(0., min(record['maximum'], self.sessions[key]['offset'] + scroll_delta(event, 48*record['scale'])))
                self._tag_redraw(region, record)
                return True
        return False

    def _animate(self):
        for key in tuple(self._animation_keys):
            record = self.records.get(key)
            if record and record['valid']:
                record['chrome'].advance_animations()
        result = super()._animate()
        for key, record in self.records.items():
            if record['valid'] and record['chrome']._moving:
                self._animation_keys.add(key)
        return 1/60 if self._animation_keys else result

    def invalidate(self):
        for record in self.records.values():
            record['chrome'].park()
        self.public_popup_sources = {}
        super().invalidate()

    def close(self):
        import bpy
        handle = getattr(self, 'cursor_handle', None)
        if handle is not None:
            bpy.types.WindowManager.draw_cursor_remove(handle)
            self.cursor_handle = None
        if bpy.app.timers.is_registered(self.presenter_callback):
            bpy.app.timers.unregister(self.presenter_callback)
        self.presenter_pending.clear()
        self.sessions.clear()
        super().close()
