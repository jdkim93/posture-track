import ctypes
import unittest
from unittest.mock import patch

from posture_track.screen_power import DisplaySetting, PBT_POWERSETTINGCHANGE, SESSION_DISPLAY, ScreenPower


class ScreenPowerTests(unittest.TestCase):
    def test_display_and_screen_saver_must_both_allow_capture(self):
        monitor = ScreenPower.__new__(ScreenPower)
        monitor.display_on = None
        monitor.next_check = 0
        monitor.saver_running = True
        saver = False

        def query(action, unused, result, flags):
            ctypes.cast(result, ctypes.POINTER(ctypes.wintypes.BOOL))[0] = saver
            return True

        monitor.query = query
        update = DisplaySetting()
        update.guid[:] = SESSION_DISPLAY
        update.length = 4

        def display(state):
            update.state = state
            monitor._display_changed(None, PBT_POWERSETTINGCHANGE, ctypes.pointer(update))

        with patch('posture_track.screen_power.time.monotonic', side_effect=range(1, 10)):
            self.assertTrue(monitor.paused())
            display(1)
            self.assertFalse(monitor.paused())
            saver = True
            self.assertTrue(monitor.paused())
            display(0)
            self.assertTrue(monitor.paused())
            display(1)
            self.assertTrue(monitor.paused())
            saver = False
            self.assertFalse(monitor.paused())
            display(0)
            self.assertTrue(monitor.paused())
            display(2)
            self.assertFalse(monitor.paused())
