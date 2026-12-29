import subprocess
import tempfile
import unittest
from pathlib import Path
from threading import Event

from PIL import Image

from engine import FF, FORMATS, Cancelled, Settings, convert, probe


class TestFlux(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.video = cls.root / "Москва 01.mp4"
        cls.pic = cls.root / "test.png"
        Image.new("RGBA", (640, 320), "orange").save(cls.pic)
        subprocess.run(
            [
                FF,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=480x270:rate=24",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440",
                "-t",
                "3",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                str(cls.video),
            ],
            check=True,
        )

    def test_formats(self):
        for mode, formats in enumerate(FORMATS):
            for ext in formats:
                with self.subTest(ext=ext):
                    path = convert(
                        self.pic if mode == 2 else self.video,
                        self.root,
                        Settings(mode, ext, edge=320),
                    )
                    if mode == 2:
                        with Image.open(path) as img:
                            img.load()
                            self.assertEqual(img.size, (320, 160))
                    else:
                        length, audio = probe(path)
                        self.assertTrue(audio)
                        self.assertAlmostEqual(length, 3, delta=0.2)
                        subprocess.run(
                            [
                                FF,
                                "-v",
                                "error",
                                "-xerror",
                                "-i",
                                str(path),
                                "-map",
                                "0:v" if mode == 0 else "0:a",
                                "-f",
                                "null",
                                "-",
                            ],
                            check=True,
                        )

    def test_limit(self):
        result = convert(self.video, self.root, Settings(0, "mp4", limit=0.13))
        self.assertLessEqual(result.stat().st_size, 130000)
        with self.assertRaises(ValueError):
            convert(self.video, self.root, Settings(0, "mp4", limit=0.001))

    def test_cancel(self):
        stop = Event()
        stop.set()
        with self.assertRaises(Cancelled):
            convert(self.video, self.root, Settings(0, "mp4"), stop)

    def test_collision(self):
        first = convert(self.pic, self.root, Settings(2, "png"))
        second = convert(self.pic, self.root, Settings(2, "png"))
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())
