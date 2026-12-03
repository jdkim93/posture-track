import ctypes
import unittest
from unittest.mock import Mock, patch

from posture_track.screen_power import DisplaySetting, PBT_POWERSETTINGCHANGE, SESSION_DISPLAY, ScreenPower, SessionInfoPrefix


class ScreenPowerTests(unittest.TestCase):
    def test_only_an_active_unlocked_session_allows_capture(self):
        monitor = ScreenPower.__new__(ScreenPower)
        monitor.wts = Mock()
        info = SessionInfoPrefix(level=1)

        def query(server, session, kind, result, length):
            result._obj.value = ctypes.addressof(info)
            length._obj.value = ctypes.sizeof(info)
            return True

        monitor.wts.WTSQuerySessionInformationW.side_effect = query
        for state, flags, allowed in [(0, 1, True), (0, 0, False), (0, -1, False), (4, 1, False)]:
            info.connection_state, info.session_flags = state, flags
            self.assertEqual(monitor._session_is_unlocked(), allowed)
        self.assertEqual(monitor.wts.WTSFreeMemory.call_count, 4)
        monitor.wts.WTSQuerySessionInformationW.side_effect = None
        monitor.wts.WTSQuerySessionInformationW.return_value = False
        self.assertFalse(monitor._session_is_unlocked())

    def test_display_and_screen_saver_must_both_allow_capture(self):
        monitor = ScreenPower.__new__(ScreenPower)
        monitor.display_on = None
        monitor.next_check = 0
        monitor.saver_running = True
        saver = False
        unlocked = True
        monitor._session_is_unlocked = lambda: unlocked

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
            unlocked = False
            self.assertTrue(monitor.paused())
            display(0)
            self.assertTrue(monitor.paused())
            display(1)
            self.assertTrue(monitor.paused())
            unlocked = True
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
