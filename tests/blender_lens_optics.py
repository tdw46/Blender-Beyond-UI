"""Render optical controls over one retained, patterned backdrop."""
import ctypes
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
from time import perf_counter_ns
import traceback

import bpy
import gpu
import numpy as np
from mathutils import Matrix

sys.path.insert(0, os.environ.get("BEYOND_UI_TEST_PACKAGE_ROOT", str(Path(__file__).resolve().parents[1])))
from beyond_ui import GlassOptics, StyleSheet
from beyond_ui.gpu import glass
from beyond_ui.gpu.paint import gpu_state


def check_panel(key, size):
    from beyond_ui import Canvas
    from beyond_ui.widgets.preview_icon import PreviewIcons
    from beyond_ui.gpu import icons
    from beyond_ui.gpu.panel_painter import native_painter
    from beyond_ui.gpu.typography import Fonts

    painter = native_painter()
    assert painter is not None, "Windowed Windows native panel painter unavailable"
    canvas = Canvas()
    canvas.panel_layout = True
    canvas.preview_icons = PreviewIcons(lambda: ())
    canvas.icon_renderer = canvas.preview_icons.draw_icon
    canvas.prefer_native_panel_paint = True
    canvas.static_panel_operators = {"bui.test_button"}
    icons.prepare()
    row = canvas.row()
    for name in ("ADD", "REMOVE"):
        row.button(name, "", lambda: None, icon=name, operator_id="bui.test_button")
    canvas.arrange(size)
    canvas.invalidate()
    canvas.arrange(size)
    assert len(canvas._static_buttons) == 2
    canvas.height = size
    canvas._style_cards = [(12, 10, 100, 80), (130, 10, 102, 80),
                           (12, 110, 99, 85), (126, 110, 102, 85)]
    fonts = Fonts()
    fb = gpu.state.active_framebuffer_get()
    timings = {"native": [], "python": []}
    max_delta = 0
    changed = 0
    try:
        for options in (GlassOptics(), GlassOptics(dispersion=0, zoom=1.6, saturation=.6)):
            canvas.glass_optics = options
            references = {}
            for repeat in range(12):
                for native in ((False, True) if repeat%2 == 0 else (True, False)):
                    canvas.prefer_native_panel_paint = native
                    fb.clear(color=(0, 0, 0, 0))
                    started = perf_counter_ns()
                    canvas.paint((0, (0, 6, -3)[repeat % 3], size, size), (0, 0, size, size), preferences=bpy.context.preferences,
                                 font=fonts, backdrop=key, overlays=False)
                    pixels = np.asarray(fb.read_color(0, 0, size, size, 4, 0, 'UBYTE')).reshape(size, size, 4).copy()
                    if repeat:
                        timings["native" if native else "python"].append((perf_counter_ns()-started)/1e6)
                    references[native] = pixels
                delta = np.abs(references[True].astype(np.int16)-references[False].astype(np.int16))
                max_delta = max(max_delta, int(delta.max()))
                assert not np.any(delta), (options, int(np.any(delta,axis=2).sum()), int(delta.max()))
            if options == GlassOptics():
                first = references[True]
            else:
                changed = int(np.any(first != references[True],axis=2).sum())
                assert changed > 0
        renderer = canvas._panel_card_surfaces
        assert renderer and renderer.frame == 24 and renderer.layout_builds == 1 and renderer.button_draws == 24
        return dict(native=painter.__module__, draws=renderer.frame, button_draws=renderer.button_draws, layout_builds=renderer.layout_builds,
                    changed=changed, max_delta=max_delta, completed_median_ms={k:float(np.median(v)) for k,v in timings.items()})
    finally:
        fonts.close()


def exercise():
    dest = Path(os.environ["BEYOND_UI_TEST_RESULT"])
    result = dict(passed=False, backend=gpu.platform.backend_type_get(), gpu=gpu.platform.renderer_get(),
                  build=bpy.app.build_hash.decode(), pid=os.getpid(), module_path=glass.__file__)
    if sys.platform == "win32":
        session = ctypes.c_uint()
        kernel = ctypes.windll.kernel32
        assert kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
        result.update(session=session.value, console=kernel.WTSGetActiveConsoleSessionId(),
                      foreground_window=ctypes.windll.user32.GetForegroundWindow())
    target = None
    try:
        size = 256
        y, x = np.indices((size, size))
        pattern = np.stack((x ^ ((y // 16 % 2) * 63), y ^ ((x // 8 % 2) * 127),
                            ((x + y) // 8 % 2) * 190 + 32, np.full_like(x, 255)), axis=-1).astype(np.uint8)
        tex = gpu.types.GPUTexture((size, size), format='RGBA8',
                                   data=gpu.types.Buffer('FLOAT', pattern.shape, pattern.astype(np.float32)/255))
        target = gpu.types.GPUOffScreen(size, size)
        key = 'optics-pattern'
        assert glass.prepare_texture(key, 1, tex, (0, 0, size, size), scale=0.5)
        with target.bind(), gpu_state(), gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
            fb = gpu.state.active_framebuffer_get()
            gpu.state.viewport_set(0, 0, size, size)
            gpu.state.scissor_set(0, 0, size, size)
            gpu.matrix.load_matrix(Matrix.Identity(4))
            gpu.matrix.load_projection_matrix(Matrix(((2/size,0,0,-1),(0,2/size,0,-1),(0,0,1,0),(0,0,0,1))))
            defaults = StyleSheet().glass
            assert defaults == GlassOptics()
            def snapshot(optics, *, lift=0):
                fb.clear(color=(0, 0, 0, 0))
                assert glass.lens(key,(48,48,160,160),80,optics=optics,lift=lift), glass._lens_error
                data = fb.read_color(0,0,size,size,4,0,'UBYTE')
                return np.asarray(data).reshape(size,size,4).copy()
            rest = snapshot(defaults)
            changed = {}
            for name, val in dict(depth=0, bend=0, dispersion=0, zoom=1, blur_px=3,
                                  saturation=0, rim_shine=0).items():
                pixels = snapshot(replace(defaults, **{name:val}))
                changed[name] = int(np.any(rest != pixels, axis=2).sum())
                assert changed[name] > 0, name
                assert np.array_equal(rest[:,:,3], pixels[:,:,3]), name
                if name == 'dispersion':
                    assert np.array_equal(rest[122:134,122:134],pixels[122:134,122:134])
            held = snapshot(defaults,lift=1)
            assert (held[:,:,3] > 127).sum() > 1.1 * (rest[:,:,3] > 127).sum()
            assert np.array_equal(snapshot(defaults), rest)
            for name,pixels in (('rest',rest),('held',held),('backdrop',pattern)):
                np.save(dest.with_name(name+'.npy'),pixels)
            if sys.platform == "win32" and bpy.app.build_hash == b"d13f752e3b9c":
                result["native_panel"] = check_panel(key, size)
            owner = glass._owners[key]
            assert owner["productions"] == 1 and owner.get("strong_productions",0) == 0
            result.update(passed=True,changed_pixels=changed,rest_alpha_pixels=int((rest[:,:,3]>127).sum()),
                          held_alpha_pixels=int((held[:,:,3]>127).sum()),shared_captures=owner["productions"],
                          Gaussian_passes=0, repeat_mismatches=0)
    except Exception:
        result['error'] = traceback.format_exc()
    finally:
        glass.clear()
        if target:
            target.free()
        dest.write_text(json.dumps(result,indent=2))
        bpy.ops.wm.quit_blender()


bpy.app.timers.register(exercise,first_interval=0.5)
