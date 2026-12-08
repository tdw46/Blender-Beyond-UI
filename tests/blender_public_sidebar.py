import bpy
import gpu
import json
import os
import sys
import time
import traceback
import statistics
from pathlib import Path
from types import SimpleNamespace
from dataclasses import replace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from beyond_ui import AddonUI
from beyond_ui.hosts import panel
from beyond_ui.hosts.bridge import BridgeUnavailable

STATE = {"phase": 0, "commits": 0, "scroll": 0, "observations": {}}


class SIDEBAR_TEST_PT_neighbor(bpy.types.Panel):
    bl_label = "Native neighbor"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Sidebar test"
    bl_order = 0

    def draw(self, context):
        self.layout.prop(context.scene.render, "film_transparent")


class SIDEBAR_TEST_PT_controls(bpy.types.Panel):
    bl_label = "Public embedded controls"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Sidebar test"
    bl_order = 1

    def draw(self, context):
        self.layout.prop(context.scene.render, "use_file_extension", text="Test toggle")
        self.layout.prop(
            context.scene.render.image_settings, "file_format", text="Format"
        )
        for i in range(35):
            self.layout.prop(
                context.scene.render, "resolution_percentage", text=f"Resolution {i}"
            )


class SIDEBAR_TEST_PT_grouped(bpy.types.Panel):
    bl_label = "Tab manager wrapper"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Grouped test"

    def draw(self, context):
        self.layout.prop(context.scene.render, "film_transparent")
        STATE["runtime"].draw(SIDEBAR_TEST_PT_controls, self.layout.box(), context)
        self.layout.label(text="Native content below custom controls")


def finish(error=None):
    runtime = STATE.get("runtime")
    presenter = getattr(runtime, "sidebar_presenter", None)
    if presenter:
        STATE["observations"]["scan_median_ms"] = (
            statistics.median(STATE["scan_ms"]) if STATE["scan_ms"] else None
        )
        STATE["observations"]["full_scans"] = presenter.full_scans
        STATE["observations"]["strip_scans"] = presenter.strip_scans
    result = dict(
        passed=error is None,
        error=error,
        observations=STATE["observations"],
        version=bpy.app.version_string,
        backend=gpu.platform.backend_type_get(),
        errors=runtime.errors if runtime else {},
    )
    Path(os.environ["BEYOND_UI_TEST_RESULT"]).write_text(json.dumps(result, indent=2))
    bpy.ops.wm.quit_blender()


def event_at(record, control=None, kind="LEFTMOUSE", value="PRESS"):
    region = STATE["region"]
    x, y, w, h = record["rect"]
    if control:
        a, b, c, d = control.rect
        px = x + (a + c / 2) * w / record["canvas"]._width
        py = y + h - (b + d / 2) * h / record["canvas"].height
    else:
        a, b, c, d = record["clip"]
        px, py = a + 4, b + d / 2
    return SimpleNamespace(
        type=kind,
        value=value,
        mouse_x=int(region.x + px),
        mouse_y=int(region.y + py),
        mouse_prev_x=int(region.x + px),
        mouse_prev_y=int(region.y + py),
        shift=False,
        ctrl=False,
        alt=False,
        oskey=False,
        unicode="",
        ascii="",
        is_repeat=False,
    )


def setup():
    try:

        def unknown():
            raise BridgeUnavailable("Unknown build fixture")

        from beyond_ui.hosts.public_sidebar import SidebarPresenter

        original = SidebarPresenter.layout_draw
        STATE["scan_ms"] = []

        def measured(self):
            start = time.perf_counter()
            try:
                return original(self)
            finally:
                STATE["scan_ms"].append((time.perf_counter() - start) * 1000)

        SidebarPresenter.layout_draw = measured
        panel.load = unknown

        def commit(*args):
            STATE["commits"] += 1

        bpy.utils.register_class(SIDEBAR_TEST_PT_neighbor)
        ui = AddonUI("sidebar_test", commit=commit, defer_panel_input=True)
        ui.theme = replace(
            ui.theme, panel_scale=float(os.environ.get("BUI_SIDEBAR_SCALE", "1"))
        )
        ui.register(SIDEBAR_TEST_PT_controls)
        runtime = ui._runtime
        bpy.utils.register_class(SIDEBAR_TEST_PT_grouped)
        runtime.start()
        host = runtime.hosts[SIDEBAR_TEST_PT_controls]
        assert host.public_api and host.embedded
        area = next(a for a in bpy.context.window.screen.areas if a.type == "VIEW_3D")
        area.spaces.active.show_region_ui = True
        region = next(r for r in area.regions if r.type == "UI")
        STATE.update(
            ui=ui,
            runtime=runtime,
            host=host,
            area=area,
            region=region,
            before=bpy.context.scene.render.use_file_extension,
        )
        area.tag_redraw()
        bpy.app.timers.register(check, first_interval=0.5)
    except Exception:
        finish(traceback.format_exc())


def check():
    try:
        host = STATE["host"]
        runtime = STATE["runtime"]
        region = STATE["region"]
        phase = STATE["phase"]
        if phase == 0 and region.active_panel_category != "Sidebar test":
            region.active_panel_category = "Sidebar test"
            region.tag_redraw()
            return 0.2
        assert not runtime.errors, runtime.errors
        assert not runtime.input_errors, runtime.input_errors
        if (
            phase == 0
            and bpy.context.window.as_pointer() not in runtime.running
            and STATE.get("startup_wait", 0) < 5
        ):
            STATE["startup_wait"] = STATE.get("startup_wait", 0) + 1
            return 0.2
        assert bpy.context.window.as_pointer() in runtime.running, runtime.failed_inputs
        key, record = next(iter(host.records.items()))
        if phase not in (7, 8):
            assert record["valid"] and record.get("backdrop"), (
                record.get("valid"),
                host.reason,
            )
        canvas = record["canvas"]
        presenter = runtime.sidebar_presenter
        state = presenter.regions[key]
        with bpy.context.temp_override(
            area=STATE["area"],
            region=next(r for r in STATE["area"].regions if r.type == "WINDOW")
            if phase in (6, 7)
            else region,
        ):
            if phase == 0:
                STATE.update(
                    top=record["rect"][1] + record["rect"][3], rect=record["rect"]
                )
                assert (
                    record["rect"][0] >= 0
                    and record["rect"][0] + record["rect"][2] <= region.width
                )
                assert STATE["top"] < region.height - 100, (
                    "Custom canvas overlaps native neighbor"
                )
                toggle = next(
                    c for c in canvas.controls.values() if c.label == "Test toggle"
                )
                assert host.event(bpy.context, event_at(record, toggle))
                host.event(bpy.context, event_at(record, toggle, value="RELEASE"))
                STATE["phase"] = 1
                return 0.3
            if phase == 1:
                assert bpy.context.scene.render.use_file_extension != STATE["before"]
                assert STATE["commits"] == 1, STATE["commits"]
                field = next(c for c in canvas.controls.values() if c.label == "Format")
                host.event(bpy.context, event_at(record, field))
                host.event(bpy.context, event_at(record, field, value="RELEASE"))
                STATE["phase"] = 2
                return 0.3
            if phase == 2:
                assert canvas.overlay or canvas.context_menu, "Enum did not open"
                assert record.get("popup_source") == "PUBLIC_COMPOSITE", record.get(
                    "popup_source"
                )
                assert record.get("popup_backdrop"), host.reason
                host.event(bpy.context, event_at(record, kind="ESC"))
                STATE["phase"] = 3
                return 0.3
            if phase == 3:
                assert not canvas.overlay and not canvas.context_menu
                if STATE["scroll"] < 25:
                    bpy.ops.view2d.scroll_down()
                    STATE["scroll"] += 1
                    return 0.04
                assert record["rect"][1] + record["rect"][3] > STATE["top"] + 100
                STATE["observations"].update(
                    commits=STATE["commits"],
                    scroll_shift=record["rect"][1] + record["rect"][3] - STATE["top"],
                    native_neighbor_preserved=True,
                    popup_glass=True,
                    embedded=True,
                    controls=len(canvas.controls),
                )
                STATE.update(
                    phase=4,
                    allocations=state["source"].allocations,
                    layout=canvas.layout_count,
                    identity=id(canvas),
                )
                return 0.08
            if phase == 4:
                if STATE["scroll"] > 0:
                    bpy.ops.view2d.scroll_up()
                    STATE["scroll"] -= 1
                    return 0.04
                assert state["source"].allocations == STATE["allocations"]
                assert id(canvas) == STATE["identity"]
                STATE["observations"]["scroll_texture_reallocations"] = (
                    state["source"].allocations - STATE["allocations"]
                )
                STATE["phase"] = 5
                return 0.5
            if phase == 5:
                STATE.update(
                    phase=6,
                    scans=presenter.full_scans + presenter.strip_scans,
                    captures=state["source"].captures,
                )
                return 0.5
            if phase == 6:
                STATE["observations"]["idle_scan_delta"] = (
                    presenter.full_scans + presenter.strip_scans - STATE["scans"]
                )
                STATE["observations"]["idle_capture_delta"] = (
                    state["source"].captures - STATE["captures"]
                )
                assert STATE["observations"]["idle_scan_delta"] == 0
                assert STATE["observations"]["idle_capture_delta"] == 0
                STATE["area"].spaces.active.show_region_ui = False
                STATE["observations"]["hidden_immediate"] = not STATE[
                    "area"
                ].spaces.active.show_region_ui
                STATE["phase"] = 7
                return 0.2
            if phase == 7:
                if (
                    STATE["area"].spaces.active.show_region_ui
                    and STATE.get("hide_wait", 0) < 10
                ):
                    STATE["hide_wait"] = STATE.get("hide_wait", 0) + 1
                    return 0.1
                assert not host.event(
                    bpy.context, event_at(record, kind="MOUSEMOVE", value="NOTHING")
                )
                assert not canvas.visible, dict(
                    hidden=not STATE["area"].spaces.active.show_region_ui,
                    key=key,
                    window=bpy.context.window.as_pointer(),
                    same=canvas is record["canvas"],
                    width=region.width,
                )
                STATE["area"].spaces.active.show_region_ui = True
                STATE["phase"] = 8
                return 0.3
            if phase == 8:
                bpy.types.WindowManager.draw_cursor_remove(presenter.cursor)
                presenter.cursor = None
                region.tag_redraw()
                STATE["phase"] = 9
                return 0.3
            if phase == 9:
                assert state["standby"] and record["valid"]
                presenter.cursor = bpy.types.WindowManager.draw_cursor_add(
                    presenter.present, ()
                )
                bpy.context.window.event_simulate(
                    type="MOUSEMOVE",
                    value="NOTHING",
                    x=region.x + region.width // 2,
                    y=region.y + region.height // 2,
                )
                region.tag_redraw()
                STATE["phase"] = 10
                return 0.3
            assert not state["standby"]
            if phase == 10:
                toggle = next(c for c in canvas.controls.values() if c.label == "Test toggle")
                assert runtime.dispatch_event(None, bpy.context, event_at(record, toggle)) == {"RUNNING_MODAL"}
                runtime.dispatch_event(None, bpy.context, event_at(record, toggle, value="RELEASE"))
                STATE["phase"] = 10.5
                return 0.3
            if phase == 10.5:
                assert bpy.context.scene.render.use_file_extension == STATE["before"]
                assert STATE["commits"] == 2
                STATE["observations"]["click_after_scroll"] = True
                STATE["original_left"] = record["rect"][0]
                region.active_panel_category = "Grouped test"
                region.tag_redraw()
                STATE["phase"] = 11
                return 0.3
            assert region.active_panel_category == "Grouped test"
            assert record["valid"] and record["rect"][0] > STATE["original_left"]
            STATE["observations"]["tab_manager_wrapper"] = True
        STATE["observations"].update(hide_show=True, presenter_recovery=True)
        STATE["observations"].update(
            scan_median_ms=statistics.median(STATE["scan_ms"]),
            scan_p95_ms=sorted(STATE["scan_ms"])[int(0.95 * len(STATE["scan_ms"]))],
            full_scans=presenter.full_scans,
            strip_scans=presenter.strip_scans,
            scale=STATE["ui"].theme.panel_scale,
        )
        STATE["ui"].unregister()
        assert (
            host.closed
            and not host.records
            and not presenter.handlers
            and not presenter.regions
        )
        assert not bpy.app.timers.is_registered(presenter.check_callback)
        bpy.utils.unregister_class(SIDEBAR_TEST_PT_grouped)
        bpy.utils.unregister_class(SIDEBAR_TEST_PT_neighbor)
        STATE["observations"]["cleanup"] = True
        finish()
    except Exception:
        finish(traceback.format_exc())
    return None


def bootstrap():
    area = next(a for a in bpy.context.window.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    bpy.context.window.event_simulate(type="ESC", value="PRESS")
    bpy.context.window.event_simulate(type="ESC", value="RELEASE")
    bpy.context.window.event_simulate(
        type="MOUSEMOVE",
        value="NOTHING",
        x=region.x + region.width // 2,
        y=region.y + region.height // 2,
    )
    bpy.app.timers.register(setup, first_interval=0.5)


bpy.app.timers.register(bootstrap, first_interval=0.5)
