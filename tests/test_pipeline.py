import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.episode_parse import clean_dialogue, parse_scenes, parse_title, seo_section
from scripts.build_episode_video import index_visuals, srt_time, wrap_caption
from scripts.generate_telugu_audio import load_voices, voice_for

ROOT = Path(__file__).resolve().parent.parent
PKG = """# TELUGU DEVOTEE - Episode 7: పరీక్ష
Generated now | model x | scenes 1-2

## Beat plan
1. RAMA | A | x

### SCENE 1 | RAMA | AYODHYA
IMAGE PROMPT: img one
MOTION PROMPT: m
DIALOGUE: [PARAPHRASE] రామా, సిద్ధంగా ఉండు.
LIP-SYNC: 0-3s

### SCENE 2 | sita | MITHILA
IMAGE PROMPT: img two
DIALOGUE: నమస్కారం
more words
LIP-SYNC: 0-3s

## SEO and packaging
Best title here
"""


class ParseTests(unittest.TestCase):
    def test_scenes_speakers_dialogue(self):
        s = parse_scenes(PKG)
        self.assertEqual([x["number"] for x in s], [1, 2])
        self.assertEqual(s[0]["speaker"], "RAMA")
        self.assertEqual(s[1]["speaker"], "SITA")  # upper-cased
        self.assertEqual(s[0]["dialogue"], "రామా, సిద్ధంగా ఉండు.")
        self.assertEqual(s[1]["dialogue"], "నమస్కారం more words")
        self.assertEqual(s[1]["place"], "MITHILA")
        self.assertNotIn("SEO", s[1]["dialogue"])

    def test_title_and_seo(self):
        self.assertEqual(parse_title(PKG), ("7", "పరీక్ష"))
        self.assertEqual(seo_section(PKG), "Best title here")

    def test_clean_dialogue(self):
        self.assertEqual(clean_dialogue("[VERIFY 1.20] హలో"), "హలో")
        self.assertEqual(clean_dialogue("RAMA: హలో"), "హలో")
        self.assertEqual(clean_dialogue("\"హలో\""), "హలో")
        self.assertEqual(clean_dialogue("హలో: మిత్రమా"), "హలో: మిత్రమా")

    def test_real_episode_package_parses(self):
        text = (ROOT / "output" / "episode_package.md").read_text(encoding="utf-8")
        s = parse_scenes(text)
        self.assertEqual(len(s), 60)
        self.assertTrue(all(x["dialogue"] for x in s))


class VoiceTests(unittest.TestCase):
    def test_every_queue_speaker_style_has_default(self):
        default, quality, voices = load_voices()
        self.assertIn("Lalitha", voice_for("SITA", default, quality, voices))
        self.assertIn("Prakash", voice_for("RAMA", default, quality, voices))
        self.assertEqual(voice_for("nobody", default, quality, voices), f"{default} {quality}")

    def test_voices_json_valid(self):
        data = json.loads((ROOT / "skills/yt-script/voices.json").read_text(encoding="utf-8"))
        self.assertIn("default", data)
        self.assertTrue(all(isinstance(v, str) for v in data["voices"].values()))


class VideoHelperTests(unittest.TestCase):
    def test_srt_time(self):
        self.assertEqual(srt_time(3661.5), "01:01:01,500")

    def test_wrap(self):
        self.assertEqual(wrap_caption("aaa bbb ccc", width=7), "aaa bbb\nccc")

    def test_index_visuals_prefers_video(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for name in ("S01.png", "S01.mp4", "scene_002.jpg", "notes.txt", "S3_v2.png"):
                (d / name).write_bytes(b"x")
            found = index_visuals([d])
            self.assertEqual(found[1].suffix, ".mp4")
            self.assertEqual(set(found), {1, 2, 3})


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class BuildEndToEnd(unittest.TestCase):
    def test_build_two_scenes(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "audio").mkdir(); (d / "vis").mkdir()
            (d / "pkg.md").write_text(PKG, encoding="utf-8")
            for n in (1, 2):
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2",
                                str(d / "audio" / f"scene_{n:03d}.wav")], check=True)
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=640x360:d=1",
                                "-frames:v", "1", str(d / "vis" / f"S{n:02d}.png")], check=True)
            r = subprocess.run(
                ["python3", str(ROOT / "scripts/build_episode_video.py"), "--package", str(d / "pkg.md"),
                 "--audio", str(d / "audio"), "--visuals", str(d / "vis"), "--output", str(d / "o.mp4"),
                 "--srt", str(d / "o.srt"), "--seconds", "3"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            report = json.loads((d / "build_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["scenes"], 2)
            self.assertEqual(report["placeholder_scenes"], [])
            self.assertIn("రామా", (d / "o.srt").read_text(encoding="utf-8"))

    def test_missing_visual_fails(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "pkg.md").write_text(PKG, encoding="utf-8")
            r = subprocess.run(
                ["python3", str(ROOT / "scripts/build_episode_video.py"), "--package", str(d / "pkg.md"),
                 "--audio", str(d), "--visuals", str(d), "--output", str(d / "o.mp4")],
                capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("no picture/clip", r.stderr + r.stdout)


class UploadSafetyTests(unittest.TestCase):
    def run_upload(self, *args):
        return subprocess.run(["python3", str(ROOT / "scripts/upload_to_youtube.py"), *args],
                              capture_output=True, text=True)

    def test_public_requires_confirmation_and_dry_run_is_safe(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "v.mp4").write_bytes(b"x")
            (d / "m.json").write_text(json.dumps({"title": "t", "description": "d"}), encoding="utf-8")
            base = ["--video", str(d / "v.mp4"), "--metadata", str(d / "m.json"), "--report", str(d / "none.json")]
            r = self.run_upload(*base, "--privacy", "public", "--dry-run")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--confirm-public", r.stderr + r.stdout)
            r = self.run_upload(*base, "--dry-run")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("DRY RUN", r.stdout)
            (d / "bad.json").write_text(json.dumps({"placeholder_scenes": [3]}), encoding="utf-8")
            r = self.run_upload("--video", str(d / "v.mp4"), "--metadata", str(d / "m.json"),
                                "--report", str(d / "bad.json"), "--dry-run")
            self.assertNotEqual(r.returncode, 0)


class QueueTests(unittest.TestCase):
    def test_queue_is_valid(self):
        q = json.loads((ROOT / "episodes/queue.json").read_text(encoding="utf-8"))["episodes"]
        nums = [e["number"] for e in q]
        self.assertEqual(nums, sorted(set(nums)))
        for e in q:
            self.assertTrue(e["title"] and len(e["outline"]) > 100)


if __name__ == "__main__":
    unittest.main()
