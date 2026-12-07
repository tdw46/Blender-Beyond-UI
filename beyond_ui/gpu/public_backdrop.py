import time


class PublicBackdrop:
    def __init__(self):
        self.rect = None
        self.last_capture = -1.0
        self.revision = 0
        self.texture = None
        self.error = ''
        self.captures = 0
        self.allocations = 0

    def capture(self, rect, *, now=None):
        import gpu
        import numpy as np
        from gpu_extras.batch import batch_for_shader
        from .paint import gpu_state

        now = time.monotonic() if now is None else now
        rect = tuple(int(v) for v in rect)
        if self.texture is not None and rect == self.rect and now - self.last_capture < 1 / 15:
            return self.texture
        x, y, width, height = rect
        if min(width, height) < 1:
            return None
        try:
            if self.texture is None:
                info = gpu.types.GPUShaderCreateInfo()
                info.vertex_in(0, 'VEC2', 'position')
                info.typedef_source('struct Pixels { uvec4 values[1024]; };')
                info.uniform_buf(0, 'Pixels', 'pixels')
                info.fragment_out(0, 'VEC4', 'color')
                info.vertex_source('void main(){gl_Position=vec4(position,0.0,1.0);}')
                info.fragment_source('void main(){int i=int(gl_FragCoord.y)*64+int(gl_FragCoord.x); color=unpackUnorm4x8(pixels.values[i/4][i%4]);}')
                self.shader = gpu.shader.create_from_info(info)
                self.batch = batch_for_shader(self.shader, 'TRIS', {'position': ((-1,-1),(1,-1),(1,1),(-1,1))}, indices=((0,1,2),(0,2,3)))
                self.packed = np.zeros(4096, dtype=np.uint32)
                self.uniform = gpu.types.GPUUniformBuf(self.packed)
                self.texture = gpu.types.GPUTexture((64, 64), format='RGBA8')
                self.framebuffer = gpu.types.GPUFrameBuffer(color_slots=self.texture)
                self.allocations += 1
            if self.rect != rect:
                self.buffer = gpu.types.Buffer('UBYTE', width * height * 4)
                xx = np.minimum(width - 1, ((np.arange(64) + .5) * width / 64).astype(np.intp))
                yy = np.minimum(height - 1, ((np.arange(64) + .5) * height / 64).astype(np.intp))
                self.indices = (yy[:, None] * width + xx[None, :]).ravel()
                self.rect = rect
            gpu.state.active_framebuffer_get().read_color(x, y, width, height, 4, 0, 'UBYTE', data=self.buffer)
            np.take(np.frombuffer(self.buffer, dtype=np.uint32), self.indices, out=self.packed)
            self.uniform.update(self.packed)
            with gpu_state(), self.framebuffer.bind():
                gpu.state.viewport_set(0, 0, 64, 64)
                gpu.state.scissor_set(0, 0, 64, 64)
                gpu.state.blend_set('NONE')
                self.shader.bind()
                self.shader.uniform_block('pixels', self.uniform)
                self.batch.draw(self.shader)
            self.last_capture = now
            self.revision += 1
            self.captures += 1
            self.error = ''
            return self.texture
        except Exception as error:
            self.error = f'{type(error).__name__}: {error}'
            return None
