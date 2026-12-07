"""Original Blender SVG glyphs in one retained, theme-tinted atlas.

Generated offline; no RNA reads, files, image datablocks or allocations in draw.
"""

from pathlib import Path
import json, zlib

_texture = _shader = _batch = None
_entries = {}
_ink_bounds = {}
_dimensions = (1, 1)
_artwork = {}
_duotone = {}
_layer_pairs = {}
_layer_shader = _layer_batch = None


def register_artwork(owner, sources, entries):
    if owner in _artwork:
        raise ValueError('Artwork namespace already registered')
    if len(_artwork) >= 16 or len(sources) > 8 or len(entries) > 128:
        raise ValueError('Artwork registry capacity exceeded')
    _artwork[owner] = dict(sources=sources, entries=entries, textures={})
    if _texture is not None:
        try:
            _prepare_artwork()
        except Exception:
            unregister_artwork(owner)
            raise


def unregister_artwork(owner):
    global _layer_batch
    _artwork.pop(owner, None)
    if owner == "_bui_duotone":
        _layer_pairs.clear()
        _layer_batch = None


def _prepare_artwork():
    import gpu
    for pack in _artwork.values():
        for key, (width, height, raw) in pack['sources'].items():
            if key not in pack['textures']:
                # Pack bytes are bottom-up display-space RGBA, straight alpha.
                from array import array
                values = array('f', (v / 255 for v in raw))
                pack['textures'][key] = gpu.types.GPUTexture(
                    (width, height), format='RGBA8',
                    data=gpu.types.Buffer('FLOAT', len(values), values))


def _icon_shader(gpu, *, layered):
    interface = gpu.types.GPUStageInterfaceInfo("beyond_layered_icon_uv" if layered else "beyond_source_icon_uv")
    interface.smooth("VEC2", "uv")
    if layered:
        interface.flat("VEC4", "layer_color_value")
    info = gpu.types.GPUShaderCreateInfo()
    info.vertex_in(0, "VEC2", "pos")
    info.vertex_out(interface)
    info.fragment_out(0, "VEC4", "fragColor")
    info.sampler(0, "FLOAT_2D", "image")
    info.push_constant("MAT4", "ModelViewProjectionMatrix")
    info.push_constant("VEC4", "rect")
    info.push_constant("VEC4", "tint")
    if layered:
        info.vertex_in(1, "VEC4", "atlas_tile")
        info.vertex_in(2, "FLOAT", "layer_index")
        info.push_constant("VEC4", "second_tint")
        select = "layer_color_value=layer_index==0.?tint:second_tint;vec4 tile=atlas_tile;"
    else:
        info.push_constant("VEC4", "tile")
        info.push_constant("FLOAT", "colored")
        select = ""
    info.push_constant("VEC2", "sample_step")
    info.vertex_source(
        "void main(){" + select + "uv=tile.xy+pos*tile.zw;gl_Position=ModelViewProjectionMatrix*vec4(rect.xy+pos*rect.zw,0.,1.);}"
    )
    info.fragment_source(
        "void main(){vec4 c;"
        "if(sample_step.x>0.){vec4 sum=vec4(0.);"
        "for(int i=0;i<4;i++){for(int j=0;j<4;j++){"
        "vec4 s=texture(image,uv+(vec2(float(i),float(j))-1.5)*sample_step);"
        "sum+=vec4(s.rgb*s.a,s.a);}}"
        "c=vec4(sum.rgb/max(sum.a,0.000001),sum.a/16.);}"
        "else{c=texture(image,uv);}"
        + ("fragColor=vec4(layer_color_value.rgb,layer_color_value.a*c.a);}" if layered else
           "fragColor=vec4(mix(tint.rgb,c.rgb,colored),tint.a*c.a);}")
    )
    return gpu.shader.create_from_info(info)


def prepare():
    global _texture, _shader, _batch, _entries, _ink_bounds, _dimensions
    if _texture is not None:
        _prepare_artwork()
        return
    import gpu
    from gpu_extras.batch import batch_for_shader

    root = Path(__file__).resolve().parents[1] / "assets/icons"
    spec = json.loads((root / "atlas.json").read_text())
    width, height = spec["dimensions"]
    raw = zlib.decompress((root / "atlas.rgba.zlib").read_bytes())
    assert len(raw) == width * height * 4
    texture = gpu.types.GPUTexture(
        (width, height),
        format="RGBA8",
        data=gpu.types.Buffer("FLOAT", len(raw), [v / 255 for v in raw]),
    )
    shader = _icon_shader(gpu, layered=False)
    batch = batch_for_shader(
        shader,
        "TRIS",
        {"pos": ((0, 0), (1, 0), (0, 1), (1, 1))},
        indices=((0, 1, 2), (2, 1, 3)),
    )
    _entries = spec["entries"]
    _ink_bounds = spec.get("ink_bounds", {})
    _dimensions = (width, height)
    _texture, _shader, _batch = texture, shader, batch
    # One bundled atlas, loaded with other icons before painting. Two retained
    # alpha layers per glyph inherit the current host's semantic accents.
    duo = root / 'duotone'
    spec = json.loads((duo / 'atlas.json').read_text())
    dw, dh = spec['dimensions']
    raw = zlib.decompress((duo / 'atlas.rgba.zlib').read_bytes())
    if len(raw) != dw * dh * 4:
        raise ValueError('Duotone atlas size mismatch')
    global _layer_shader, _layer_batch
    corners, tiles, layers_index, indices = [], [], [], []
    try:
        _layer_shader = _icon_shader(gpu, layered=True)
    except (RuntimeError, ValueError):
        _layer_shader = None
    for glyph, layers in spec['layers'].items():
        if len(layers) != 2:
            continue
        (first, first_role), (second, second_role) = layers
        src0, (a, b, w, h), tint0 = spec['entries'][first]
        src1, (a1, b1, w1, h1), tint1 = spec['entries'][second]
        if src0 == src1 == 'atlas' and tint0 and tint1 and (w, h) == (w1, h1):
            first_element = len(indices) * 3
            for layer_index, (left, top) in enumerate(((a, b), (a1, b1))):
                offset = len(corners)
                corners.extend(((0, 0), (1, 0), (0, 1), (1, 1)))
                tiles.extend([(left/dw, 1-(top+h)/dh, w/dw, h/dh)] * 4)
                layers_index.extend([layer_index] * 4)
                indices.extend(((offset, offset+1, offset+2), (offset+2, offset+1, offset+3)))
            _layer_pairs[glyph] = (w, h, first_element, first_role, second_role)
    if _layer_shader is not None and indices:
        try:
            _layer_batch = batch_for_shader(_layer_shader, "TRIS", {"pos": corners, "atlas_tile": tiles,
                                           "layer_index": layers_index}, indices=indices)
        except (RuntimeError, ValueError, MemoryError):
            _layer_batch = None
    _duotone.update(spec['layers'])
    _artwork['_bui_duotone'] = dict(sources={'atlas': (dw, dh, raw)},
                                   entries=spec['entries'], textures={})
    _prepare_artwork()


def layer_color(palette, role, color):
    palette = palette or {}
    fallback = palette.get('toggle_on', color) if role == 'accent_2' else color
    tint = palette.get(role, fallback)
    return (*tint[:3], color[3])


def atlas_quad(name, x, y, size):
    """Geometry and UVs for a single existing monochrome atlas glyph."""
    entry = _entries.get(name)
    if entry is None or name in _duotone or _texture is None:
        return None
    a, b, w, h = entry
    left, top, right, bottom = _ink_bounds.get(name, (0, 0, w, h))
    ink_w, ink_h = right - left, bottom - top
    draw_w, draw_h = size * ink_w / w, size * ink_h / h
    a, b, w, h = a + left, b + top, ink_w, ink_h
    tw, th = _dimensions
    return ((x - draw_w / 2, y - draw_h / 2, draw_w, draw_h),
            (a / tw, 1 - (b + h) / th, w / tw, h / th))


def full_artwork_texture(token):
    """Resolve the current GPU image only for an entry spanning its full source."""
    pack = _artwork.get(token.partition(":")[0])
    entry = pack["entries"].get(token) if pack else None
    if entry:
        source, bounds, _ = entry
        width, height, _ = pack["sources"][source]
        if tuple(bounds) == (0, 0, width, height):
            return pack["textures"].get(source)
    return None


def artwork_surface(token, rect, radius, *, contain=False):
    """Stretch a whole, previously uploaded artwork source over a real button."""
    pack = _artwork.get(token.partition(':')[0])
    entry = pack['entries'].get(token) if pack else None
    if not entry:
        return False
    key, bounds, _ = entry
    width, height, _ = pack['sources'][key]
    texture = pack['textures'].get(key)
    if texture is None or tuple(bounds) != (0, 0, width, height):
        return False
    if contain:
        x, y, w, h = rect
        scale = min(w / width, h / height)
        dw, dh = width * scale, height * scale
        rect = (x + (w-dw)/2, y + (h-dh)/2, dw, dh)
    from . import style
    style.preview(texture, *rect, radius, display_space=True)
    return True


def draw(name, x, y, size, color, *, palette=None):
    if name in _duotone:
        pair = _layer_pairs.get(name)
        if pair is not None and _layer_batch is not None and _layer_shader is not None:
            pack = _artwork.get('_bui_duotone')
            texture = pack['textures'].get('atlas') if pack else None
            if texture is not None:
                import gpu
                w, h, first_element, first_role, second_role = pair
                tw, th, _ = pack['sources']['atlas']
                ratio = size / max(w, h)
                gpu.state.blend_set('ALPHA')
                _layer_shader.bind()
                _layer_shader.uniform_sampler('image', texture)
                _layer_shader.uniform_float('rect', (x-w*ratio/2, y-h*ratio/2, w*ratio, h*ratio))
                _layer_shader.uniform_float('tint', layer_color(palette, first_role, color))
                _layer_shader.uniform_float('second_tint', layer_color(palette, second_role, color))
                _layer_shader.uniform_float('sample_step', (1/(tw*ratio*4), 1/(th*ratio*4)))
                _layer_batch.draw_range(_layer_shader, elem_start=first_element, elem_count=12)
                return True
        for token, role in _duotone[name]:
            draw(token, x, y, size, layer_color(palette, role, color))
        return True
    if isinstance(name, str) and ':' in name:
        pack = _artwork.get(name.split(':', 1)[0])
        if pack is not None and name in pack['entries']:
            key, (a,b,w,h), tint = pack['entries'][name]
            texture = pack['textures'].get(key)
            if texture is None or _shader is None:
                return False
            import gpu
            tw, th, _ = pack['sources'][key]
            ratio = size / max(w,h)
            gpu.state.blend_set('ALPHA')
            _shader.bind()
            _shader.uniform_sampler('image', texture)
            _shader.uniform_float('rect', (x-w*ratio/2,y-h*ratio/2,w*ratio,h*ratio))
            _shader.uniform_float('tile', (a/tw,1-(b+h)/th,w/tw,h/th))
            _shader.uniform_float('tint', color)
            _shader.uniform_float('colored', 0.0 if tint else 1.0)
            _shader.uniform_float('sample_step', (1/(tw*ratio*4),1/(th*ratio*4)))
            _batch.draw(_shader)
            return True
    entry = _entries.get(name)
    if entry is None or _texture is None:
        return False
    import gpu

    a, b, w, h = entry
    left, top, right, bottom = _ink_bounds.get(name, (0, 0, w, h))
    ink_w, ink_h = right - left, bottom - top
    draw_w, draw_h = size * ink_w / w, size * ink_h / h
    a, b, w, h = a + left, b + top, ink_w, ink_h
    tw, th = _dimensions
    gpu.state.blend_set("ALPHA")
    _shader.bind()
    _shader.uniform_sampler("image", _texture)
    _shader.uniform_float("rect", (x - draw_w / 2, y - draw_h / 2, draw_w, draw_h))
    _shader.uniform_float("tile", (a / tw, 1 - (b + h) / th, w / tw, h / th))
    _shader.uniform_float("tint", color)
    _shader.uniform_float("colored", 0.0)
    _shader.uniform_float("sample_step", (0.0, 0.0))
    _batch.draw(_shader)
    return True


def clear():
    global _texture, _shader, _batch
    _texture = _shader = _batch = None
    _entries.clear()
    _ink_bounds.clear()
    global _layer_shader, _layer_batch
    _layer_shader = _layer_batch = None
    _duotone.clear()
    _layer_pairs.clear()
    for pack in _artwork.values():
        pack['textures'].clear()
