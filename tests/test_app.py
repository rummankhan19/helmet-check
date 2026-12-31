"""Tests for everything around the models, using a stand-in detector.

Run from the helmet-check folder: python -m unittest discover tests
"""

import io
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import create_app
from detector import ALLOWED, BLOCKED, CHECK, decide, match_workers


class FakeDetector:
    """Reads the answer from the photo's colour: red means no helmet."""

    def check(self, image):
        red, green, _ = image.getpixel((5, 5))
        if red < 50 and green < 50:
            return []
        score = 0.05 if red > green else 0.95
        return [{"box": (20, 20, 80, 180), "head": (35, 20, 65, 50),
                 "score": score, "decision": decide(score)}]


def photo(colour, taken=None):
    out, exif = io.BytesIO(), Image.Exif()
    if taken:
        exif[0x0132] = taken
    Image.new("RGB", (100, 200), colour).save(out, "JPEG", exif=exif)
    out.seek(0)
    return out


class AppTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.client = create_app(FakeDetector(), self.folder.name).test_client()

    def upload(self, *files):
        return self.client.post("/check", data={"photos": list(files)},
                                follow_redirects=True)

    def test_third_of_five_has_no_helmet(self):
        files = [(photo("red" if n == 3 else "green"), f"worker{n}.jpg")
                 for n in range(1, 6)]
        html = self.upload(*files).text
        self.assertIn("1 not allowed", html)
        self.assertIn("4 allowed", html)
        blocked = html.split('<article class="blocked">')[1].split("</article>")[0]
        self.assertIn("worker3.jpg, Worker 3", blocked)
        for n in range(1, 6):
            self.assertIn(f"worker{n}.jpg, Worker {n}<", html)
        self.assertIn("not allowed to enter", blocked)
        self.assertRegex(blocked, r"Checked: <time>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
        source = blocked.split('src="')[1].split('"')[0]
        with self.client.get(source) as response:
            self.assertEqual(response.status_code, 200)
        self.assertIn("worker3.jpg", self.client.get("/log").text)
        self.assertNotIn("worker1.jpg", self.client.get("/log").text)
        self.assertIn("worker1.jpg", self.client.get("/log.csv").text)

    def test_photo_time_is_shown(self):
        html = self.upload((photo("red", "2026:12:30 08:15:00"), "a.jpg")).text
        self.assertIn("2026-12-30 08:15:00", html)

    def test_bad_file_and_empty_photo_are_never_allowed(self):
        html = self.upload((io.BytesIO(b"not a photo"), "x.jpg"),
                           (photo("black"), "wall.jpg")).text
        self.assertIn("2 need a check", html)
        self.assertIn("0 allowed", html)

    def test_file_name_is_escaped(self):
        self.assertNotIn("<img src=x", self.upload((photo("red"), "<img src=x>.jpg")).text)

    def test_clear_stopped_workers(self):
        self.upload((photo("red"), "bad.jpg"), (photo("green"), "good.jpg"),
                    (io.BytesIO(b"not a photo"), "broken.jpg"))
        images = Path(self.folder.name, "images")
        self.assertEqual(len(list(images.iterdir())), 2)
        for origin in ({}, {"Origin": "http://other.example"}):
            self.assertEqual(self.client.post("/log/clear", headers=origin).status_code, 403)
        self.assertIn("bad.jpg", self.client.get("/log").text)

        html = self.client.post("/log/clear", headers={"Origin": "http://localhost"},
                                follow_redirects=True).text
        self.assertIn("No stopped workers on record", html)
        self.assertNotIn("Clear stopped workers", html)
        log = self.client.get("/log.csv").text
        self.assertNotIn("bad.jpg", log)
        self.assertNotIn("broken.jpg", log)
        self.assertIn("good.jpg", log)
        self.assertEqual(len(list(images.iterdir())), 1)

    def test_no_file(self):
        self.assertEqual(self.client.post("/check").status_code, 400)


class RulesTest(unittest.TestCase):
    def test_decisions(self):
        self.assertEqual([decide(s) for s in (None, 0.2, 0.6, 0.9)],
                         [CHECK, BLOCKED, CHECK, ALLOWED])

    def test_each_person_gets_their_own_head(self):
        a, b = (0, 0, 100, 300), (200, 0, 300, 300)
        ha, hb = (30, 5, 70, 45), (230, 5, 270, 45)
        self.assertEqual(match_workers([(b, .9), (a, .9)], [(hb, .8), (ha, .8), (ha, .7)]),
                         [(a, ha), (b, hb)])

    def test_close_up_head_counts_as_worker(self):
        self.assertEqual(match_workers([], [((0, 0, 50, 50), .9)]),
                         [(None, (0, 0, 50, 50))])

    def test_missed_head_is_not_guessed(self):
        self.assertEqual(match_workers([((0, 0, 100, 300), .9)], []),
                         [((0, 0, 100, 300), None)])


if __name__ == "__main__":
    unittest.main()
