import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from personal_machine import core  # noqa: E402


class MachineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.vault = self.root / "vault"
        self.data = self.root / "data"
        self.data.mkdir()
        (self.data / "notes.txt").write_text(
            "The blue bicycle leans against the garage wall.\n"
            "Water reached the garage floor at 2:14 in the morning.\n"
            "Grandma's soup needs more salt and a bay leaf.\n", encoding="utf-8")
        (self.data / "letter.md").write_text(
            "# Thank you\nDear Rosa, the train arrived late but the valley was gold.\n",
            encoding="utf-8")
        from PIL import Image
        img = Image.new("RGB", (16, 8), (30, 60, 200))
        for x in range(8, 16):
            for y in range(8):
                img.putpixel((x, y), (200, 40, 40))
        img.save(self.data / "yard.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_reads_text_and_photo(self):
        st = core.add_path(self.vault, self.data)
        self.assertEqual(st["added"], 3)
        self.assertEqual(st["texts"], 2)
        self.assertEqual(st["photos"], 1)
        st2 = core.add_path(self.vault, self.data)
        self.assertEqual(st2["added"], 0)          # unchanged files skipped
        self.assertEqual(st2["unchanged"], 3)

    def test_ask_answers_from_own_files_with_citation(self):
        core.add_path(self.vault, self.data)
        res = core.ask(self.vault, "What color is the bicycle?")
        self.assertIn("blue bicycle", res["answer"].lower())
        self.assertIn("notes.txt", res["answer"])
        self.assertEqual(res["read"], 3)

    def test_ask_unknown_is_honest(self):
        core.add_path(self.vault, self.data)
        res = core.ask(self.vault, "What is the phone number of the moon?")
        self.assertIn("found nothing", res["answer"])

    def test_photo_reading(self):
        core.add_path(self.vault, self.data)
        photos = core.list_photos(self.vault)
        self.assertEqual(len(photos), 1)
        ph = photos[0]["photo"]
        self.assertEqual((ph["width"], ph["height"]), (16, 8))
        self.assertTrue(ph["dominant_colors"])
        for c in ph["dominant_colors"]:
            num, den = c["share"].split("/")
            self.assertGreater(int(den), 0)
        desc = core.describe_photo(photos[0])
        self.assertIn("16x8", desc)
        self.assertIn("of the photo whole", desc)

    def test_search_and_summary(self):
        core.add_path(self.vault, self.data)
        hits = core.search(self.vault, "garage")
        self.assertTrue(any(h["name"] == "notes.txt" for h in hits))
        recs = core.load_records(self.vault)
        notes = next(r for r in recs if r["name"] == "notes.txt")
        summary = core.summarize_text(core.record_text(self.vault, notes))
        self.assertTrue(summary)


    def test_audio_reading_and_caption(self):
        import struct
        import wave
        media_dir = self.root / "media_data"
        media_dir.mkdir()
        with wave.open(str(media_dir / "phone.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            frames = b"".join(struct.pack("<h", 12000 if (i // 80) % 2 else -12000)
                              for i in range(4000))
            w.writeframes(frames)
        (media_dir / "phone.srt").write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nThe violet kite lives in the hall closet.\n",
            encoding="utf-8")
        st = core.add_path(self.vault, media_dir)
        self.assertEqual(st["media"], 1)
        rec = next(r for r in core.load_records(self.vault) if r["name"] == "phone.wav")
        self.assertEqual(rec["media"]["type"], "audio")
        self.assertEqual(rec["media"]["duration"], "1/2")
        self.assertIn("violet kite", rec.get("caption", "").lower())
        desc = core.describe_media(rec)
        self.assertIn("waveform peak", desc)
        res = core.ask(self.vault, "Where does the violet kite live?")
        self.assertIn("violet kite", res["answer"].lower())

    @unittest.skipUnless(__import__("shutil").which("ffmpeg") and
                         __import__("shutil").which("ffprobe"),
                         "ffmpeg/ffprobe not present")
    def test_video_reading(self):
        import shutil
        import subprocess
        media_dir = self.root / "video_data"
        media_dir.mkdir()
        clip = media_dir / "red-clip.mp4"
        subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y",
                        "-f", "lavfi", "-i", "color=c=red:s=64x48:d=1:r=25",
                        str(clip)], check=True, capture_output=True, timeout=120)
        st = core.add_path(self.vault, media_dir)
        self.assertEqual(st["media"], 1)
        rec = next(r for r in core.load_records(self.vault) if r["name"] == "red-clip.mp4")
        self.assertEqual(rec["media"]["type"], "video")
        frames = rec["media"].get("frames") or []
        self.assertTrue(frames)
        self.assertEqual((frames[0]["width"], frames[0]["height"]), (64, 48))
        self.assertTrue(frames[0]["dominant_colors"])
        num, den = frames[0]["dominant_colors"][0]["share"].split("/")
        self.assertGreater(int(den), 0)
        desc = core.describe_media(rec)
        self.assertIn("frame at", desc)
        self.assertIn("of the duration whole", desc)


if __name__ == "__main__":
    unittest.main()
