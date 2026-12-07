"""Small opt-in consumer lifecycle; importing creates no Blender side effects."""

from .animation import AnimationSettings


class AddonUI:
    """Register normal Panel definitions with a retained custom ``self.layout``.

    Use a unique extension package as owner. Register data/operators first, then
    panels here. Do not also register these panel definitions with bpy directly.
    """

    def __init__(
        self,
        owner,
        *,
        commit=None,
        context_menu=None,
        animation=None,
        stylesheet=None,
        layout_options=None,
        native_fallback=False,
        defer_panel_input=False,
        popup_tint=0.15,
    ):
        if not isinstance(owner, str) or not owner:
            raise ValueError("Use your extension's unique __package__ as owner")
        from .canvas import Theme

        self.theme = Theme(popup_tint=popup_tint)
        self.owner = owner
        self.defer_panel_input = defer_panel_input
        self.native_fallback = bool(native_fallback)
        self.commit = commit
        self.context_menu = context_menu
        from .stylesheet import StyleSheet

        if callable(stylesheet):
            stylesheet = stylesheet()
        if stylesheet is not None and not isinstance(stylesheet, StyleSheet):
            raise TypeError("stylesheet must be a StyleSheet")
        self.stylesheet = stylesheet
        if stylesheet is not None:
            stylesheet._owners.add(self)
        self.animation = animation or (
            stylesheet.animation if stylesheet else AnimationSettings()
        )
        self.layout_options = dict(layout_options or {})
        if set(self.layout_options) - {
            "resolve",
            "source",
            "pointer_sources",
            "id_actions",
            "list_identity",
            "list_property_aliases",
            "list_row_revisions",
            "popup_header",
            "popup_confirm_style",
            "popup_action_style",
            "disclosure_style",
        }:
            raise ValueError("Unknown Layout integration option")
        self._runtime = None

    def register(self, *panels):
        if self._runtime is not None:
            if tuple(panels) != self._runtime.definitions:
                raise RuntimeError("Unregister before changing panel definitions")
            return
        from .hosts.addon import Runtime

        runtime = Runtime(self, panels)
        try:
            runtime.register()
        except Exception:
            runtime.close()
            raise
        self._runtime = runtime

    def unregister(self):
        runtime, self._runtime = self._runtime, None
        if runtime is not None:
            runtime.close()

    def refresh(self):
        """Rebuild conditional layout after the current input transaction finishes."""
        if self._runtime is not None:
            self._runtime.schedule_refresh()

    @property
    def status(self):
        if self._runtime is None:
            return {"registered": False, "panels": {}}
        return self._runtime.status()
