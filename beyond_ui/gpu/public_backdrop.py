class PublicBackdrop:
    def __init__(self):
        self.rect = None
        self.stamp = None
        self.revision = 0
        self.texture = None
        self.error = ''
        self.captures = 0
        self.allocations = 0
        self.shader = None
        self.dimensions = None
        self.failed = False

    def capture(self, rect, revision):
        import gpu
        from gpu_extras.batch import batch_for_shader
        from .paint import gpu_state

        if self.failed:
            return None
        rect = tuple(int(v) for v in rect)
        stamp = (rect, revision)
        if self.texture is not None and stamp == self.stamp:
            return self.texture
        _, _, width, height = rect
        if min(width, height) < 1:
            return None
        use_storage = (hasattr(gpu.types, 'GPUStorageBuf')
                       and hasattr(gpu.types.GPUShaderCreateInfo, 'storage_buf'))
        try:
            if use_storage:
                self._capture_storage(gpu, batch_for_shader, gpu_state, rect)
            else:
                self._capture_texture(gpu, rect)
            self.rect = rect
            self.stamp = stamp
            self.revision += 1
            self.captures += 1
            self.error = ''
            return self.texture
        except Exception as error:
            self.failed = use_storage and self.shader is None
            self.error = f'{type(error).__name__}: {error}'
            return None

    def _capture_texture(self, gpu, rect):
        _, _, width, height = rect
        size = (width, height)
        if self.dimensions != size:
            self.buffer = gpu.types.Buffer('FLOAT', width * height * 4)
            self.dimensions = size
        gpu.state.active_framebuffer_get().read_color(*rect, 4, 0, 'FLOAT', data=self.buffer)
        self.texture = gpu.types.GPUTexture(size, format='RGBA8', data=self.buffer)
        self.allocations += 1

    def _capture_storage(self, gpu, batch_for_shader, gpu_state, rect):
        _, _, width, height = rect
        if self.shader is None:
            info = gpu.types.GPUShaderCreateInfo()
            info.vertex_in(0, 'VEC2', 'position')
            info.storage_buf(0, 'uint', 'pixels[]', qualifiers={'READ'})
            info.push_constant('INT', 'width')
            info.fragment_out(0, 'VEC4', 'color')
            info.vertex_source('void main(){gl_Position=vec4(position,0.0,1.0);}')
            info.fragment_source('void main(){int i=int(gl_FragCoord.y)*width+int(gl_FragCoord.x); color=unpackUnorm4x8(pixels[i]);}')
            self.shader = gpu.shader.create_from_info(info)
            self.batch = batch_for_shader(self.shader, 'TRIS', {'position': ((-1,-1),(1,-1),(1,1),(-1,1))}, indices=((0,1,2),(0,2,3)))
        if self.texture is None or self.dimensions != (width, height):
            self.buffer = gpu.types.Buffer('UBYTE', width * height * 4)
            self.storage = gpu.types.GPUStorageBuf(self.buffer)
            self.texture = gpu.types.GPUTexture((width, height), format='RGBA8')
            self.framebuffer = gpu.types.GPUFrameBuffer(color_slots=self.texture)
            self.dimensions = (width, height)
            self.allocations += 1
        gpu.state.active_framebuffer_get().read_color(*rect, 4, 0, 'UBYTE', data=self.buffer)
        self.storage.update(self.buffer)
        with gpu_state(), self.framebuffer.bind():
            gpu.state.viewport_set(0, 0, width, height)
            gpu.state.scissor_set(0, 0, width, height)
            gpu.state.blend_set('NONE')
            self.shader.bind()
            self.shader.uniform_int('width', width)
            self.shader.storage_block('pixels', self.storage)
            self.batch.draw(self.shader)


def prepare_popup(host, key, revision, rect, scale):
    import math
    import gpu
    from . import glass

    _, _, width, height = gpu.state.viewport_get()
    x, y, w, h = rect
    pad = math.ceil(20*scale)
    left, bottom = max(0, math.floor(x)-pad), max(0, math.floor(y)-pad)
    right, top = min(width, math.ceil(x+w)+pad), min(height, math.ceil(y+h)+pad)
    if right <= left or top <= bottom:
        return None
    sources = getattr(host, 'public_popup_sources', None)
    if sources is None:
        sources = host.public_popup_sources = {}
    if key not in sources:
        if len(sources) >= 8:
            old = next(iter(sources))
            sources.pop(old)
            glass.release(old)
        sources[key] = PublicBackdrop()
    source = sources[key]
    crop = left, bottom, right-left, top-bottom
    texture = source.capture(crop, revision)
    if texture is not None and glass.prepare_texture(key, source.revision, texture, crop, scale=scale):
        glass._owners[key]['popup'] = True
        return key
    host.reason = source.error or glass.error
    return None
