# Public viewport panel host

Unknown native-adapter builds automatically try PublicPanelHost. Qualified native hosts retain their embedded panels and native capture; admission fingerprints remain unchanged by this route.

The public host opens from **Open Custom Controls** in the native panel. Controls occupy the visible viewport, outside overlapping native sidebars. Header arrows select other available extension panels. This does not reproduce embedded native panel placement, native button contributions, or arbitrary overlap above Blender popups.

## Capture and performance

WindowManager.draw_cursor_add runs after viewport composition. SpaceView3D POST_PIXEL alone sees an overlay buffer in affected renderers, so it only tracks source revisions. Public capture samples the full-resolution panel crop through GPUFrameBuffer.read_color, uploads retained GPUStorageBuf data into a retained RGBA8 texture, then uses existing shared glass, fonts, controls and motion. No renderer-specific texture hook or private memory address is used.

Viewport revisions invalidate capture. UI-only redraws reuse it. Crops, buffers, shader, batches and blur allocations remain retained until dimensions change. Popup backdrops use the same public capture with bounded owners. No permanent refresh timer is added. When cursor presentation is absent, a cached region drawing keeps controls visible; its backdrop remains frozen until public presentation resumes. This recovery avoids capturing previously painted controls.

Current public upload requires GPUStorageBuf (present in tested Blender 5.3, absent in tested 5.2.2). Earlier supported stock releases retain qualified native paths. Unknown older builds are not newly qualified by this implementation.

## Verification — 2026-12-07

Disposable no-focus Metal tests on Blender 5.3:

- Forced native-adapter refusal opened real custom controls: toggle committed once, 62-control scrolling, enum glass, floating tooltip glass, presenter absence/recovery, deferred input startup and teardown passed.
- UI-only redraw added zero viewport revisions and zero framebuffer captures.
- Actual CamKeys glass followed red/green Beyond NPR output with retained allocations and no native capture. This verifies renderer independence for that engine, not every third-party renderer.
- Matched 840×1110, 20-control CamKeys workload: cached native/public CPU submission medians 0.463/0.439 ms, p95 0.551/0.551 ms. Changed-source medians 0.489/1.313 ms, p95 0.608/1.948 ms. Public/native final pixels matched exactly. These are submission timings, not whole-viewport FPS or GPU-only duration.
- Stock 5.3 and 5.2.2 native/custom preference roundtrips, attention pixels and finite animation remained working. Unit suite: 530 tests, one skipped; 18 packaged native adapter checks passed.

K-Cycles 5.3 Windows Vulkan and Windows OpenGL remain untested on hardware. Its executable is unavailable. The customer package reports public capability availability and selected host. Do not claim Windows timings or universal build compatibility from Metal evidence.

Reproduce host checks with `tools/run_blender_tests.py --windowed --macos-noactivate --fixture tests/blender_public_interaction.py`. CamKeys owns `tests/blender_public_npr_glass.py`, `tests/blender_ui_preferences.py` and `legal/local-builds/public-cursor-probe/` compact result/build records.

API references: [WindowManager](https://docs.blender.org/api/5.3/bpy.types.WindowManager.html), [GPU types](https://docs.blender.org/api/5.3/gpu.types.html), [GPU state](https://docs.blender.org/api/5.3/gpu.state.html).

## Scroll retention and localization

Native panel captures keep a viewport-bounded size while panels cross clipping edges. Hidden controls remain culled; hidden panels remain parked. This avoids replacing GPU targets on every clipped-height change. Actual CamKeys Subject Size panels on Metal 5.3 and 5.2.2: 60 scroll steps, 38 new allocations before versus zero after warm-up, zero layout rebuilds, 4–43 of 99 controls visible. CPU tails varied between runs, so this establishes removed allocation churn, not universal FPS gains.

Public panel chrome uses the current UI locale, including retained titles after language changes. Consumers supply their normal translation catalog. CamKeys verifies 307 messages in English plus eleven translated locales, through interface/tooltip contexts on Blender 5.3 and 5.2.2. Native/custom switch labels name the destination, translate before uppercase, and leave a 0.35 UI-unit trailing gap in panel headers.
