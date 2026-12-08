import bpy
import gpu
import json
import os
import sys
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from beyond_ui import AddonUI
from beyond_ui.hosts import panel
from beyond_ui.hosts.bridge import BridgeUnavailable

STATE = {'phase': 0, 'start': time.monotonic(), 'commits': 0}


class PUBLIC_TEST_PT_controls(bpy.types.Panel):
    bl_label = 'Public controls test'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Public test'

    def draw(self, context):
        self.layout.prop(context.scene.render, 'use_file_extension', text='Test toggle')
        self.layout.prop(context.scene.render.image_settings, 'file_format', text='Format')
        for i in range(60):
            self.layout.prop(context.scene.render, 'resolution_percentage', text=f'Resolution {i}')


def finish(error=None):
    result = dict(passed=error is None,error=error, observations=STATE.get('observations', {}),
                  version=bpy.app.version_string,backend=gpu.platform.backend_type_get())
    Path(os.environ['BEYOND_UI_TEST_RESULT']).write_text(json.dumps(result,indent=2))
    bpy.ops.wm.quit_blender()


def event_at(record, control=None, kind='LEFTMOUSE', value='PRESS'):
    region=STATE['region']
    x,y,w,h=record['rect']
    if control:
        a,b,c,d=control.rect
        px=x+(a+c/2)*w/record['canvas']._width
        py=y+h-(b+d/2)*h/record['canvas'].height
    else:
        a,b,c,d=record['clip']
        px,py=a+4,b+d/2
    return SimpleNamespace(type=kind,value=value,mouse_x=region.x+px,mouse_y=region.y+py,
                           mouse_prev_x=region.x+px,mouse_prev_y=region.y+py, shift=False,ctrl=False,alt=False,oskey=False,
                           unicode='',ascii='',is_repeat=False)


def setup():
    try:
        def unknown():
            raise BridgeUnavailable('Unknown build fixture')
        panel.load=unknown
        def commit(*args):
            STATE['commits']+=1
        ui=AddonUI('public_test',commit=commit,defer_panel_input=True)
        ui.register(PUBLIC_TEST_PT_controls)
        runtime=ui._runtime
        runtime.start()
        from beyond_ui.hosts.public_panel import PublicPanelHost
        runtime.hosts[PUBLIC_TEST_PT_controls].close()
        host=PublicPanelHost(runtime,PUBLIC_TEST_PT_controls,'Explicit viewport host fixture')
        runtime.hosts[PUBLIC_TEST_PT_controls]=host
        assert host.start()
        assert host.public_api
        area=next(a for a in bpy.context.window.screen.areas if a.type=='VIEW_3D')
        area.spaces.active.show_region_ui=True
        origin=next(r for r in area.regions if r.type=='UI')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(area=area,region=origin):
            host.open(bpy.context)
        STATE.update(ui=ui,runtime=runtime,host=host,area=area,origin=origin,region=region,
                     before=bpy.context.scene.render.use_file_extension)
        bpy.app.timers.register(check,first_interval=.5)
    except Exception:
        finish(traceback.format_exc())


def check():
    try:
        host=STATE['host'];runtime=STATE['runtime']
        assert not runtime.errors, runtime.errors
        assert not runtime.input_errors, runtime.input_errors
        assert bpy.context.window.as_pointer() in runtime.running, runtime.failed_inputs
        key, record=next(iter(host.records.items()))
        assert record['valid'] and record.get('backdrop'), host.reason
        canvas=record['canvas']
        with bpy.context.temp_override(area=STATE['area'],region=STATE['origin']):
            if STATE['phase']==0:
                toggle=next(c for c in canvas.controls.values() if c.label=='Test toggle')
                assert host.event(bpy.context,event_at(record,toggle))
                host.event(bpy.context,event_at(record,toggle,value='RELEASE'))
                STATE['phase']=1
                return .3
            if STATE['phase']==1:
                assert bpy.context.scene.render.use_file_extension != STATE['before']
                assert STATE['commits']==1, STATE['commits']
                assert host.event(bpy.context,event_at(record,kind='WHEELDOWNMOUSE'))
                STATE['phase']=2
                return .3
            if STATE['phase']==2:
                assert host.sessions[key]['offset']>0
                STATE['observations']=dict(commits=STATE['commits'],offset=host.sessions[key]['offset'],
                    controls=len(canvas.controls),allocations=host.sessions[key]['backdrop'].allocations)
                host.sessions[key]['offset']=0
                STATE['area'].tag_redraw()
                STATE['phase']=3
                return .3
            if STATE['phase']==3:
                field=next(c for c in canvas.controls.values() if c.label=='Format')
                host.event(bpy.context,event_at(record,field))
                host.event(bpy.context,event_at(record,field,value='RELEASE'))
                STATE['phase']=4
                return .3
            if STATE['phase']==4:
                assert canvas.overlay or canvas.context_menu, 'Enum did not open'
                assert record.get('popup_source') == 'PUBLIC_COMPOSITE', record
                assert record.get('popup_backdrop'), host.reason
                host.event(bpy.context,event_at(record,kind='ESC'))
                STATE['phase']=5
                return .3
            assert not canvas.overlay and not canvas.context_menu
        if STATE['phase']==5:
            STATE['captures_before']=host.sessions[key]['backdrop'].captures
            STATE['source_before']=host.source_revisions.get(key,0)
            STATE['phase']=6
            STATE['origin'].tag_redraw()
            return .3
        if STATE['phase']==6:
            STATE['observations']['ui_only_capture_delta']=host.sessions[key]['backdrop'].captures-STATE['captures_before']
            STATE['observations']['ui_only_source_delta']=host.source_revisions.get(key,0)-STATE['source_before']
            assert STATE['observations']['ui_only_capture_delta']==0, STATE['observations']
            bpy.types.WindowManager.draw_cursor_remove(host.cursor_handle)
            host.cursor_handle=None
            STATE['region'].tag_redraw()
            STATE['phase']=7
            return .4
        if STATE['phase']==7:
            assert host.sessions[key]['standby'], host.sessions[key]
            assert record['valid'] and record['backdrop'], host.reason
            STATE['observations']['presenter_absence_cached']=True
            host.cursor_handle=bpy.types.WindowManager.draw_cursor_add(host._cursor_draw, ())
            region=STATE['region']
            bpy.context.window.event_simulate(type='MOUSEMOVE',value='NOTHING',x=region.x+region.width//2,y=region.y+region.height//2)
            STATE['region'].tag_redraw()
            STATE['phase']=8
            return .4
        if STATE['phase']==8:
            assert not host.sessions[key]['standby'], host.sessions[key]
            STATE['observations']['presenter_return_recovered']=True
            from beyond_ui.hosts import floating
            from beyond_ui import Layout
            from beyond_ui.tooltips import active
            floating.load=lambda: (_ for _ in ()).throw(BridgeUnavailable('Unknown popup fixture'))
            with bpy.context.temp_override(area=STATE['area'],region=STATE['origin']):
                popup=floating.FloatingHost('public-popup',bpy.context)
                ui=Layout(popup.canvas,bpy.context)
                ui.prop(bpy.context.scene.render,'film_transparent')
                popup.canvas.arrange(400)
                popup.size()
                control=next(c for c in popup.canvas.controls.values() if c.binding is not None)
                x,y,w,h=control.rect
                popup.canvas.event(SimpleNamespace(type='MOUSEMOVE',value='NOTHING'),x+w/2,y+h/2,popup.clip,context=bpy.context)
                assert active(popup.canvas) is not None
            STATE['popup']=popup
            STATE['phase']=9
            return 1.0
        popup=STATE['popup']
        assert popup.public_api and popup.records[popup.key].get('backdrop'), popup.reason
        STATE['observations']['floating_popup_glass']=True
        popup.close()
        STATE['ui'].unregister()
        assert host.closed and not host.handlers and not host.sessions
        finish()
    except Exception:
        finish(traceback.format_exc())
    return None
def bootstrap():
    area=next(a for a in bpy.context.window.screen.areas if a.type=='VIEW_3D')
    region=next(r for r in area.regions if r.type=='WINDOW')
    bpy.context.window.event_simulate(type='ESC',value='PRESS')
    bpy.context.window.event_simulate(type='ESC',value='RELEASE')
    bpy.context.window.event_simulate(type='MOUSEMOVE',value='NOTHING',x=region.x+region.width//2,y=region.y+region.height//2)
    bpy.app.timers.register(setup,first_interval=.5)
    return None
bpy.app.timers.register(bootstrap,first_interval=.5)
