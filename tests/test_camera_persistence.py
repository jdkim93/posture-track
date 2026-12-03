import argparse
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from posture_track.app import App
from posture_track.cameras import CameraDevice
from posture_track.config import Settings
from posture_track.domain import Profiles
from posture_track.worker import Worker


class CameraPersistenceTests(unittest.TestCase):
    def worker(self, directory):
        worker = Worker(directory, Settings.load(directory / 'settings.json'))
        worker.recorder = Mock()
        worker.profiles = Profiles(directory / 'profiles.json')
        return worker

    def test_pause_is_saved_and_process_stop_does_not_enable_camera(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            worker = self.worker(directory)
            worker.cap = Mock()
            camera = worker.cap
            worker.submit('pause')
            worker.submit('stop')
            worker.handle_commands()
            camera.release.assert_called_once()
            self.assertFalse(Settings.load(directory / 'settings.json').camera_enabled)
            self.assertFalse(self.worker(directory).settings.camera_enabled)

    def test_resume_and_unrelated_settings_keep_user_choice(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            worker = self.worker(directory)
            worker.submit('pause')
            worker.handle_commands()
            updated = copy.deepcopy(worker.settings)
            updated.performance = 'High'
            worker.submit('settings', updated)
            worker.handle_commands()
            self.assertFalse(Settings.load(directory / 'settings.json').camera_enabled)
            worker.submit('start')
            worker.submit('stop')
            worker.handle_commands()
            self.assertTrue(Settings.load(directory / 'settings.json').camera_enabled)

    def test_save_error_is_reported_and_camera_still_stops(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = self.worker(Path(folder))
            worker.running = True
            with patch.object(Settings, 'save', side_effect=PermissionError('read only')):
                worker.submit('pause')
                worker.handle_commands()
            self.assertFalse(worker.running)
            self.assertTrue(any(event[0] == 'error' for event in worker.events.queue))

    def test_legacy_settings_retain_existing_startup_default(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'settings.json'
            path.write_text(json.dumps({'camera': 1}), encoding='utf-8')
            self.assertTrue(Settings.load(path).camera_enabled)

    def test_screen_pause_releases_devices_and_only_resumes_requested_camera(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            worker = self.worker(directory)
            worker.submit('start')
            worker.handle_commands()
            worker.cap = camera = Mock()
            worker.models = models = Mock()
            worker.set_screen_paused(True)
            worker.set_screen_paused(True)
            camera.release.assert_called_once()
            models.close.assert_called_once()
            self.assertFalse(worker.running)
            self.assertTrue(Settings.load(directory / 'settings.json').camera_enabled)
            worker.set_screen_paused(False)
            self.assertTrue(worker.running)

            worker.set_screen_paused(True)
            worker.submit('pause')
            worker.handle_commands()
            worker.set_screen_paused(False)
            self.assertFalse(worker.running)
            worker.set_screen_paused(True)
            worker.set_screen_paused(False)
            self.assertFalse(worker.running)

    def test_start_while_screen_is_off_waits_for_wake(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = self.worker(Path(folder))
            worker.set_screen_paused(True)
            worker.submit('start')
            worker.handle_commands()
            self.assertFalse(worker.running)
            worker.set_screen_paused(False)
            self.assertTrue(worker.running)

    def app(self, directory, background=False):
        args = argparse.Namespace(data_dir=str(directory), demo=False,
                                  release_alerts=False, validation_capture=False,
                                  ui_smoke=False, background=background)
        app = App(args)
        app.worker.recorder = Mock()
        app.worker.profiles = Profiles(directory / 'profiles.json')
        return app

    def test_switch_and_tray_pause_survive_normal_and_background_relaunch(self):
        # Build the real UI with an enumerated camera, but never start its thread
        # or open hardware. Exercise the same handlers used by the tray menu.
        with tempfile.TemporaryDirectory() as folder, \
             patch('posture_track.cameras.connected_cameras', return_value=[CameraDevice(0, 'Test camera')]), \
             patch('posture_track.onboarding.FirstUseGuide'), \
             patch.object(App, 'start_worker'), \
             patch('cv2.VideoCapture', side_effect=AssertionError('Camera must stay closed')):
            directory = Path(folder)
            app = self.app(directory)
            try:
                app.worker.handle_commands()
                self.assertTrue(app.worker.running)
                app.observation_enabled.set(False)
                app.toggle_observation()
                app.worker.handle_commands()
                self.assertFalse(app.settings.camera_enabled)
            finally:
                app.root.destroy()

            for background in (False, True):
                app = self.app(directory, background)
                try:
                    app.worker.handle_commands()
                    self.assertFalse(app.worker.running)
                    self.assertFalse(app.observation_enabled.get())
                    self.assertEqual(app.observation_switch.label, '카메라 꺼짐')
                    app.ui_actions.put('start')
                    app.poll()
                    app.worker.handle_commands()
                    self.assertTrue(app.settings.camera_enabled)
                    self.assertTrue(app.worker.running)
                    app.ui_actions.put('pause')
                    app.poll()
                    app.worker.handle_commands()
                    self.assertFalse(app.settings.camera_enabled)
                    self.assertFalse(Settings.load(directory / 'settings.json').camera_enabled)
                finally:
                    app.root.destroy()
