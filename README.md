# Beyond UI for Blender

Blender **4.2+** remains the compatibility target. See the [current platform/build qualification matrix](docs/COMPATIBILITY.md); implementation and actual GPU validation are tracked separately.

**BVT liquid glass, bouncy controls, and Blender-style panel code.**
Vendor one package into your add-on. Keep your operators and properties; author
custom panels with familiar `self.layout.prop()`, `row()`, `menu()` and `popover()`
calls. No pip install or separate UI add-on required.

[Quick integration guide](docs/INTEGRATION.md) · [Copy-ready add-on](examples/single_line.py) ·
[Current visual review](docs/design/qa/core-review-v2/index.html) ·
[Feature overview](docs/design/qa/overview/index.html)

## Make it your own

Opt into reusable presets for colors, opacity, sizes, glass cards and motion.
Unspecified colors still follow Blender. Keep ordinary panel code and owner menus.

```python
from ._vendor.beyond_ui import integrate, StyleSheet
studio = StyleSheet(colors={"accent": "#F17C67"},
                    motion={"enabled": True, "strength": 0.7, "speed": 1.0})
integrate(globals(), stylesheet=studio, popup_tint=0.15)
```

`popup_tint` is an optional add-on-wide setting. Right-click menus, dropdowns,
help popovers and dialogs blend the resolved accent color into their glass
background at 15% by default. The accent follows Blender’s theme or your
stylesheet override. Set `popup_tint=0` for the original glass color, or choose
a value up to `1` for a stronger tint. Tint changes the color of the sheet;
the glass still refracts and blurs the viewport, Blender sidebar and lower BUI
menus behind it. Popup shells use stronger blur and a brighter rim than panels.
[Compare the popup glass in Blender](docs/design/qa/popup-composition-v1/index.html).

For an expandable section, style its disclosure immediately after drawing it.
`highlight_expanded=False` keeps the resting header plain when open. The entire
button, including its trailing icon, toggles the section.

```python
row.prop(settings, "expanded", text="Baking", emboss=False,
         icon="TRIA_DOWN" if settings.expanded else "TRIA_RIGHT")
bui.style(row, highlight_expanded=False, text_align="left",
          trailing_icon="SHAPEKEY_DATA", trailing_icon_align="end")
```

[Styling guide](docs/STYLING.md) · [Copy-ready presets](examples/theme_presets.py) ·
[CamKeys Studio JSON](examples/themes/camkeys-studio.json) ·
[CamKeys references vs Blender renders](docs/design/qa/camkeys-studio-v7/index.html)

The CamKeys consumer preview includes a live Appearance dialog. These recordings
show actual Blender renders; generated-reference acceptance remains open.

| Live customization | Branded panel |
| --- | --- |
| ![CamKeys Studio live appearance snapshots](docs/media/panels/camkeys-studio-v7-appearance.gif) | ![CamKeys Studio panel change motion](docs/media/panels/camkeys-studio-v7-camkeys_main.gif) |

## Guided setup and animated examples

Compose native-safe `bui.wizard`, `bui.choice`, `bui.badge`, `bui.segmented` and
`bui.media` helpers. Consumers own validation and undo; the library owns reusable
layout, shared motion and visible-only media playback.

[Integration and lifetime contract](docs/WIZARD_MEDIA.md) ·
[CamKeys reference comparisons](docs/design/qa/camkeys-onboarding-v2/index.html)

![CamKeys Demo First wizard — actual Blender stage snapshots](docs/media/panels/camkeys-onboarding-v2.gif)

[Live effect setup and viewport-first Dolly review](docs/design/qa/onboarding-live-v1/index.html):
real property previews, source-aware camera selection and aligned help accessories.

![Live effect wizard — updated stage snapshots](docs/media/panels/onboarding-live-v1.gif)

These are actual Metal component renders, not a live-sidebar recording or a
pixel-perfect acceptance claim. The supplied clips loop without transport chrome.

## One extra line of styling

Keep native Blender calls and add reusable styles after them:

```python
from ._vendor import beyond_ui as bui

row.prop(camera, "lens")
bui.style(row, units="mm", precision=1, value_width=78, padding=(3, 8))
```

The helper is a no-op on native Blender layouts. Compose dictionaries for spacing,
alignment, dimensions, colors, typography, motion and numeric presentation.
[Inline styling guide and supported options](docs/INLINE_STYLES.md).

## Drop it in

From this repository's checkout:

```sh
python tools/vendor.py /path/to/my_addon/_vendor
```

Add **one line** at the bottom of your add-on's `__init__.py`, after its existing
`register()` / `unregister()` definitions and before any script-run guard:

```python
from ._vendor.beyond_ui import integrate; integrate(globals())
```

Keep your existing `bpy.types.Panel` classes, `self.layout` calls and registration
code. Manual registration, aliased registration functions, Blender's
`register_classes_factory`, and delegating module loaders all use the same hook.
No class-base search-and-replace is needed. Exclude `_vendor` from recursive
module discovery if your loader scans dependencies.

Supported N-panel and Properties-panel bodies use the custom renderer. Conditional
rows update on normal Blender layout draws; unchanged commands retain their
canvases and motion state. The helper owns input startup, undo boundaries,
shortcuts and teardown, scoped to your package.

Owned operator callbacks route property dialogs/popups, confirmations, enum
search, callback menus/pies and `wm.call_menu*` through the custom UI. Existing
shortcuts targeting your registered menus are adapted too—even in menu-only
add-ons. Operator state, cancellation, `check()` and undo are preserved.

**This is not an automatic replacement of every native surface.** Panel headers,
auto-executing redo popups, indirect helper calls and unsupported layout modes
remain explicit limits. `__beyond_ui_integration__.status` reports detected routes,
rendering fallbacks and errors. Exact-build host requirements still apply below.

**Consumer-tested:** CamKeys' tested panels, lists and three brush-falloff popovers
now run through the custom controls on Blender 5.1.2/5.2.2. The integration assigns
persistent collection row IDs outside drawing. CamKeys keeps brush preparation
and undo in its own lifecycle hooks. [Consumer results and limits](docs/CAMKEYS_MIGRATION.md).

[Single-line example](examples/single_line.py) ·
[Integration and limits](docs/INTEGRATION.md) ·
[Explicit lifecycle alternative](examples/panels.py)

## Current controls in motion

Actual Blender GPU captures with current core styling. Synthetic light/purple
fixtures demonstrate theme roles; they are not installed presets.

| Sliders, switches and numeric entry | Menus, search and component fields |
| --- | --- |
| ![Current core sliders, switches and numeric entry](docs/media/panels/core-review-scalars-v2.gif) | ![Current host context actions and searchable component popups](docs/media/panels/core-review-components-v2.gif) |
| **Actions and confirmation popovers** | **Theme support** |
| ![Current held menus and confirmation popovers](docs/media/panels/core-review-actions-v2.gif) | ![Theme support: native dark and synthetic light/purple captures](docs/media/panels/theme-support-v2.gif) |

| Searchable menus | Color picker |
| --- | --- |
| ![Current searchable format menu](docs/design/qa/core-review-v2/reference-menu.png) | ![Current color picker with external labels](docs/design/qa/core-review-v2/external-color-fields.png) |
| **Curve fields** | **Color ramp fields** |
| ![Current curve fields](docs/design/qa/core-review-v2/external-curve-fields.png) | ![Current ramp fields](docs/design/qa/core-review-v2/external-ramp-fields.png) |

### CamKeys consumer review

Actual list and brush captures from the isolated consumer branch. These retain the
shared renderer, glass, motion and owner menus. Real embedded N-panel captures now cover the text batching defect that offscreen tests missed. Original source icons, compact action rails and narrow status rows are included; exact-reference acceptance remains pending.
[Review the responsive Forced Perspective panel, generated reference and width comparisons](docs/design/qa/forced-perspective-v2/index.html).

![Forced Perspective native panel and right-click states](docs/media/panels/forced-perspective-v2.gif)

![CamKeys compact list tools and centered icons](docs/media/panels/camkeys-panel-v5.gif)

[Review generated list target, actual embedded captures and before/after comparisons](docs/design/qa/camkeys-visual-v4/index.html).

| Tracked-object list | Brush falloff |
| --- | --- |
| ![CamKeys list selection, scrolling and context menu](docs/media/panels/camkeys-lists-v4.gif) | ![CamKeys brush opening, point drag and context menu](docs/media/panels/camkeys-brush-v4.gif) |

[Full review and capture provenance](docs/design/qa/core-review-v2/index.html) ·
[Historical feature recordings](docs/FEATURE_GALLERY.md)

## What you get

- Layouts, labels/icons, buttons, switches, sliders and editable text/numbers.
- Searchable enums, data selectors, lists, menus, popovers and pie menus.
- Color pickers, ramps, curves and other specialized controls with explicit limits.
- Owner-aware right-click actions, keyboard interaction, shortcuts and nested menus.
- Shared liquid glass, active Blender theme colors and configurable source motion.
- Independent extension-local imports, bundled assets and a recorded vendor manifest.

## Compatibility and scope

**Blender 4.2+ is the target.** Exact stock builds from 4.2 through 5.2 have
macOS arm64 and Windows x64 native-action packages. Metal and software
OpenGL/Vulkan renderer checks pass; Windows/NVIDIA visual QA remains pending.
Other patches, Intel macOS and Linux embedded hosts are not automatically qualified.
See the [build and backend matrix](docs/COMPATIBILITY.md).

The toolkit targets third-party N-panels, Properties panels and their reusable
controls—not Blender's built-in modifier stacks or editor interfaces. Full
right-click and visual parity still have [documented gaps](docs/CORE_CONTEXT_AUDIT.md).
Current styling is ready for use/review; exact generated-reference matching and
all platform/state combinations are not certified.

## Advanced integration and development

`AddonUI` is optional. Use `Layout`, `Canvas`, `PanelHost`, bindings and
`ShortcutRegistry` independently when integrating an existing renderer/modal.
Importing the library performs no registration, compilation, timers or scene edits.

[Integration](docs/INTEGRATION.md) · [Animation](docs/ANIMATION.md) ·
[Theming](docs/THEMING.md) · [Context menus](docs/CONTEXT_MENUS.md) ·
[API inventory](docs/api_inventory.json) · [Parity ledger](docs/CUSTOM_PARITY.json)

```sh
uv run python -m unittest discover -s tests -p 'test_*.py'
uv run ruff check beyond_ui tests tools
```

## Liquid glass

Use a stylesheet to tune all its glass surfaces. Sizes and radii come from the
existing control layout. The default optical profile is also available directly
as `beyond_ui.GlassOptics()`.

```python
ui_style = StyleSheet(glass=dict(depth=0.55, bend=1.7, dispersion=1.4,
                                 zoom=1.29, blur_px=0, saturation=1, rim_shine=0.8))
```

Depth is the refracting fraction of the shorter half-axis. Bend sets the pull
in units of that depth. Set dispersion to zero for a single RGB lookup on the
clear lens. Blur is measured in backdrop pixels. Menus can additionally select
their shared frosted sheet level. Theme surfaces supply their tint. A direct
`glass.lens` draw defaults to 3% white. Pass `optics=` for a single lens.

Holding a control eases the zoom up by 0.16, the diameter up by 6%, and the rim
toward full shine. Release reverses from the current lift. Logical hit bounds
stay fixed. Reduced-motion settings suppress the lift animation.

## License

GPL-3.0-or-later. Preserve the bundled [license](LICENSE),
[notice](beyond_ui/NOTICE) and font licenses when vendoring.
Derived from Beyond VTuber Tools' Effect Layers UI; see [provenance](docs/PROVENANCE.md).

### Brand artwork

Add transparent logos and section icons with native-safe `bui.header()` and `bui.heading()` helpers. [Artwork setup and reusable layout API](docs/ARTWORK.md).
