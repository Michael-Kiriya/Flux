import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from main import Window, application


class WindowTest(unittest.TestCase):
    def test_batch(self):
        app = application()
        w = Window()
        w.show()
        with tempfile.TemporaryDirectory() as d:
            w.folder = Path(d)
            src = w.folder / "sample.png"
            Image.new("RGB", (30, 40), "red").save(src)
            w.tabs.setCurrentIndex(2)
            w.add([src, src])
            self.assertEqual(len(w.paths), 1)
            w.action.click()
            self.assertTrue(w.worker.wait(10000))
            app.processEvents()
            self.assertFalse(w.busy)
            self.assertTrue((w.folder / "sample_flux.webp").exists())
            self.assertTrue(w.table.item(0, 2).text().startswith("✓"))
            w.tabs.setCurrentIndex(1)
            self.assertFalse(w.paths)
        w.close()
