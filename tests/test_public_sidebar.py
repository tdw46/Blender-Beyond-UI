import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from beyond_ui.hosts.public_sidebar import SidebarPresenter


class PublicSidebarCaptureTests(unittest.TestCase):
    def presenter(self):
        presenter = object.__new__(SidebarPresenter)
        presenter.pending = set()
        presenter.hosts = set()
        presenter.source_revision = 1
        presenter.check_callback = presenter.check_presenter
        return presenter

    def test_unreadable_window_uses_region_capture_without_retrying_window(self):
        presenter = self.presenter()
        source = NS(capture=Mock(return_value=None), error="ValueError: Trying to read color outside the extent of the framebuffer")
        state = dict(source=source, revision=1, standby=False, seen=1, draw_generation=1)
        presenter.regions = {"sidebar": state}
        timers = NS(is_registered=Mock(return_value=False), register=Mock())
        context = NS(region=NS(x=100, y=20, width=300, height=400))
        with patch.dict("sys.modules", {"bpy": NS(app=NS(timers=timers))}):
            presenter.paint(context, "sidebar", state)
        self.assertTrue(state["region_capture"])
        timers.register.assert_called_once_with(presenter.check_callback, first_interval=0)
        presenter.check_presenter()
        self.assertTrue(state["standby"])
        self.assertFalse(presenter.pending)

    def test_other_capture_errors_remain_visible(self):
        presenter = self.presenter()
        source = NS(capture=Mock(return_value=None), error="RuntimeError: shader failed")
        state = dict(source=source, revision=1)
        context = NS(region=NS(x=100, y=20, width=300, height=400))
        with self.assertRaisesRegex(RuntimeError, "shader failed"):
            presenter.paint(context, "sidebar", state)
        self.assertNotIn("region_capture", state)

    def test_working_window_presenter_stays_active(self):
        presenter = self.presenter()
        state = dict(standby=False, seen=1, draw_generation=1)
        presenter.regions = {"sidebar": state}
        presenter.pending.add("sidebar")
        presenter.check_presenter()
        self.assertFalse(state["standby"])
