# Public API panel hosts

Unknown native-adapter builds use `PublicSidebarHost` for VIEW_3D/UI panels. Custom controls stay inside their native sidebar blocks, with Blender retaining panel order, headers, collapse, categories, scrolling and neighboring native controls. Qualified builds retain the original native adapter path and admission checks.

Properties-editor panels still use `PublicPanelHost`: **Open Custom Controls** opens a custom viewport window. This separate route does not provide embedded Properties-editor placement. Neither public route restores native-button contributions or guarantees drawing above arbitrary Blender popups.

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

## Embedded sidebar anchoring — 2026-12-08

Forced adapter refusal reproduced the customer’s missing-sidebar workflow on stock Blender 5.3 without K-Cycles. The previous launcher-and-floating-window design caused that behavior; it was not proof of a tab-manager defect.

The new host reserves native layout rows containing paired, uniquely colored ImagePreview markers. A UI-region POST_PIXEL callback finds their actual framebuffer positions, checks the pair and square dimensions, then removes the markers before composition. The custom canvas uses those measured bounds. Repeated markers support partially clipped tall panels without guessing their offset among native neighbors. Native preview allocation uses the public `template_icon` and `ui_units_y` APIs; no Panel/UILayout memory offsets are accessed.

After initial discovery, retained two-pixel columns validate both marker edges and their vertical position. Region resizing, zoom changes or missing anchors trigger discovery again. Markers clipped at the top/bottom are rejected rather than misinterpreted as complete anchors. Preview IDs, read buffers, eraser batch and shared backdrop are retained and bounded; teardown releases them. Offscreen panels park their bindings and refresh before becoming interactive again. Measurement hooks live in test fixtures, not production drawing.

The public window presenter captures the composed sidebar for real glass, shared across its panels. The UI-region callback also provides cached presentation when the window cursor callback is absent. Initial inactive-window presentation can use the available region surface; full viewport glass resumes when window presentation becomes available.

Verified in disposable, nonactivating Blender 5.3 Metal processes:

- Real sidebar toggle committed once; enum popup used composited glass.
- Native neighboring controls and a simulated tab-manager wrapper remained outside the custom drawing bounds.
- Native scrolling, 1.5× and 2× panel scaling, hide/show, presenter absence/recovery and complete teardown passed.
- Actual CamKeys: 90 native scroll steps visited multiple panels, parked offscreen panels, allocated no additional backdrop textures and performed no scans/captures while idle. Scan median/p95: 1.02/6.00 ms; public painting median/p95: 1.36/3.11 ms. These separate callback distributions include CPU/GPU synchronization, are not additive percentiles or whole-viewport FPS, and do not establish parity with native-adapter speed.
- Actual Beyond NPR red/green renderer changes reached the embedded sidebar’s glass. Retained glass allocations did not change.
- The stock 5.3 native/custom preference roundtrip, attention animation and settled native painting still passed.

Reproduce with BUI `tests/blender_public_sidebar.py` (`BUI_SIDEBAR_SCALE=1.5` or `2` for scale cases), and CamKeys `tests/blender_ui_public_sidebar.py` and `BUI_PUBLIC_TEST=1 tests/blender_public_npr_glass.py`, through the approved windowed test runner. Compact results live in CamKeys `legal/local-builds/public-sidebar-api/`.

K-Cycles, its particular N-SubTab configuration, Windows Vulkan and Windows OpenGL remain untested on hardware. This removes the exact-build adapter requirement for the supported public sidebar route; it is not universal qualification of every Blender fork or API version. Older public builds without GPUStorageBuf retain the previously documented limitation.

## Trackpad input follow-up — 2026-12-08

Sidebar scroll gestures retain Blender's native keymap/operator handling. While that gesture owns the region, generated mouse-move events skip redundant canvas hover work; explicit actions or gesture expiry restore normal interaction. Tooltips and old hover targets clear when native scrolling begins. No permanent timer, framebuffer readback, or resource allocation was added.

A tested Python operator-batching experiment was removed: calling `bpy.ops.view2d.pan` from Python forces dependency-graph updates, and live feedback still reported hitches. Synthetic operator-driven benchmarks did not establish improvement over native physical input. The retained patch must not be described as a complete hitch fix. In the loaded animated Surfbone scene, custom painting was approximately 1 ms, CamKeys polling approximately 0.28 ms, and graph evaluation approximately 22 ms; physical input still showed occasional longer paint gaps. Springs, visual settings, and renderer code were unchanged.

Regression coverage: `tests/test_scroll_ownership.py` checks hover suppression, expiry, explicit actions and list ownership; `tests/blender_public_sidebar.py` exercises native scrolling followed by a control click, retained texture allocation, idle capture, popup glass, tab grouping and teardown. CamKeys owns the additional viewport-versus-sidebar navigation filter.
