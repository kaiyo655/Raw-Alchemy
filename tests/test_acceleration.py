import os
import sys
import unittest
from concurrent.futures import Future
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from raw_alchemy import metal, orchestrator, utils
from raw_alchemy.acceleration import AccelerationSettings


class SettingsTests(unittest.TestCase):
    def test_save_restore_and_invalid_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "nested" / "acceleration.json"
            with patch("raw_alchemy.acceleration.settings_path", return_value=path):
                self.assertEqual(AccelerationSettings.load(), AccelerationSettings())
                settings = AccelerationSettings("Metal GPU", False, True)
                settings.save()
                self.assertEqual(AccelerationSettings.load(), settings)
                self.assertEqual(settings.preview_mode, "CPU")
                self.assertEqual(settings.export_mode, "Metal GPU")
                for value in ("{", "null", '{"mode": "unknown", "export": "false"}'):
                    path.write_text(value, encoding="utf-8")
                    self.assertEqual(AccelerationSettings.load(), AccelerationSettings())

    def test_independent_sessions(self):
        settings = AccelerationSettings("Auto", True, False)
        preview = metal.RenderSession(settings.preview_mode)
        export = metal.RenderSession(settings.export_mode)
        raw = np.zeros((3, 4, 3), dtype=np.uint16)
        with patch.object(metal, "compute", return_value=raw.astype(np.float32)) as dispatch:
            metal.load_linear(raw, session=preview)
            linear = metal.load_linear(raw, session=export)
            utils.preview_rgb(linear, session=export)
            dispatch.assert_called_once()
        self.assertEqual(preview.status, "Metal")
        self.assertEqual(export.status, "CPU")

    def test_auto_avoids_busy_device_and_explicit_mode_reports_fallback(self):
        with metal._lock, patch.object(metal, "compute", return_value=None) as dispatch:
            auto = metal.RenderSession("Auto")
            explicit = metal.RenderSession("Metal GPU")
            raw = np.zeros((3, 4, 3), dtype=np.uint16)
            metal.load_linear(raw, session=auto)
            dispatch.assert_not_called()
            metal.load_linear(raw, session=explicit)
            dispatch.assert_called_once()
            self.assertEqual(auto.status, "CPU")
            self.assertEqual(explicit.status, "CPU (fallback)")

    def test_single_and_batch_forward_mode(self):
        with TemporaryDirectory() as folder, patch.object(orchestrator.core, "process_image") as job:
            path = Path(folder) / "sample.dng"
            path.touch()
            kwargs = dict(output_path=folder, log_space="F-Log", lut_path=None, exposure=0,
                          lens_correct=False, custom_db_path=None, metering_mode=None, jobs=1,
                          logger_func=lambda msg: None, acceleration_mode="CPU")
            orchestrator.process_path(input_path=str(path), **kwargs)
            self.assertEqual(job.call_args.kwargs["acceleration_mode"], "CPU")
            with patch("concurrent.futures.ProcessPoolExecutor") as pool:
                submit = pool.return_value.__enter__.return_value.submit
                submit.return_value = Future()
                submit.return_value.set_result(None)
                orchestrator.process_path(input_path=folder, **kwargs)
                self.assertEqual(submit.call_args.kwargs["acceleration_mode"], "CPU")


@unittest.skipIf(sys.platform.startswith("linux") and not os.getenv("DISPLAY"), "Requires Tk display")
class GuiTests(unittest.TestCase):
    def test_toggles_status_and_restart(self):
        import tkinter as tk
        from raw_alchemy.gui import GuiApplication

        with TemporaryDirectory() as folder, patch(
            "raw_alchemy.acceleration.settings_path", return_value=Path(folder) / "settings.json"
        ), patch.object(metal, "device_status", return_value="Test GPU"):
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = GuiApplication(root)
            root.update()
            app.gpu_checks[1].invoke()
            app.mode_menu.set("CPU")
            app.mode_menu.event_generate("<<ComboboxSelected>>")
            self.assertTrue(app.gpu_checks[0].instate(["disabled"]))
            app.mode_menu.set("Metal GPU")
            app.mode_menu.event_generate("<<ComboboxSelected>>")
            self.assertEqual(app.acceleration.preview_mode, "Metal GPU")
            self.assertEqual(app.acceleration.export_mode, "CPU")
            app.gui_queue.put(dict(type="acceleration", source="preview", backend="Metal"))
            app.process_gui_queue()
            self.assertIn("Test GPU", app.gpu_status.get())
            self.assertIn("Last preview: Metal", app.gpu_status.get())
            app.destroy()
            restored = GuiApplication(root)
            self.assertEqual(restored.mode_var.get(), "Metal GPU")
            self.assertTrue(restored.preview_gpu_var.get())
            self.assertFalse(restored.export_gpu_var.get())
