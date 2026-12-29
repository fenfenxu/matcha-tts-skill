"""Exercise the public CLI with isolated user data."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave


CLI = Path(__file__).resolve().parents[1] / "local-matcha-tts" / "scripts" / "tts.py"


class CliCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "TTS data"

    def invoke(self, *args, timeout=30, success=True, stdin=None):
        result = subprocess.run(
            [sys.executable, str(CLI), *args],
            env={**os.environ, "MATCHA_TTS_HOME": str(self.root), "PYTHONUTF8": "1"},
            capture_output=True, input=stdin, encoding="utf-8", timeout=timeout,
        )
        if not success:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.strip().splitlines()[-1])


class FirstUse(CliCase):
    def test_doctor_has_no_setup_side_effects(self):
        report = self.invoke("doctor")
        for flag in ("model_ready", "runtime_ready", "noncommercial_accepted"):
            self.assertFalse(report[flag])
        self.assertNotIn("config", report)
        self.assertNotIn("resident", report)
        self.assertFalse(self.root.exists())

    def test_setup_requires_consent_and_speak_explains_first_install(self):
        self.assertIn("non-commercial", self.invoke("setup", success=False))
        error = self.invoke("speak", "--text", "你好，AI", "-o", str(self.root.parent / "demo.wav"),
                            success=False)
        self.assertIn("setup --accept-noncommercial", error)
        self.assertFalse(self.root.exists())

    def test_empty_history_does_not_create_files(self):
        history = self.invoke("history")
        self.assertEqual(history["items"], [])
        self.assertEqual(Path(history["output_dir"]), self.root / "outputs")
        self.assertEqual(self.invoke("doctor")["output_dir"], history["output_dir"])
        self.assertFalse(self.root.exists())


@unittest.skipUnless(os.getenv("MATCHA_TEST_INSTALL") == "1", "needs authorized downloads")
class CleanInstall(CliCase):
    def test_install_and_speak_from_empty_home(self):
        self.assertFalse(self.invoke("doctor")["model_ready"])
        self.assertTrue(self.invoke("setup", "--accept-noncommercial", timeout=900)["ready"])
        report = self.invoke("doctor")
        for flag in ("model_ready", "runtime_ready", "noncommercial_accepted"):
            self.assertTrue(report[flag])
        wav = self.root / "first.wav"
        self.invoke("speak", "--text", "第一次测试，Hello AI.", "-o", str(wav))
        with wave.open(str(wav)) as audio:
            self.assertEqual(audio.getparams()[:3], (1, 2, 16000))
            self.assertGreater(audio.getnframes(), 1000)


@unittest.skipUnless(os.getenv("MATCHA_TEST_DATA"), "needs a configured model cache")
class RealSpeech(CliCase):
    """Reuse only installed assets and keep test outputs isolated."""
    def setUp(self):
        super().setUp()
        cache = Path(os.environ["MATCHA_TEST_DATA"]).resolve()
        self.root.mkdir()
        for name in ("venv", "models", "matcha-icefall-zh-en-noncommercial-accepted.txt"):
            source = cache / name
            self.assertTrue(source.exists(), str(source))
            (self.root / name).symlink_to(source, target_is_directory=source.is_dir())

    def test_speak_ignores_old_settings_and_creates_only_the_requested_wav(self):
        (self.root / "config.json").write_text('{"mode": "auto", "idle_timeout": 5}', encoding="utf-8")
        before = set(self.root.iterdir())
        target = self.root / "hello.wav"
        report = self.invoke("speak", "--stdin", "-o", str(target), stdin="你好，Hello AI.")
        self.assertEqual(set(self.root.iterdir()) - before, {target})
        self.assertEqual(report["output"], str(target))
        with wave.open(str(target)) as audio:
            self.assertEqual(audio.getparams()[:3], (1, 2, 16000))
            self.assertGreater(audio.getnframes(), 1000)
        self.assertIn("exists", self.invoke("speak", "--text", "Hello", "-o", str(target), success=False))

    def test_history_lists_only_default_files_and_tracks_removal(self):
        first, second = [Path(self.invoke("speak", "--text", "你好，machine learning。")["output"])
                         for _ in range(2)]
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, self.root / "outputs")
        self.invoke("speak", "--text", "Hello", "-o", str(self.root / "custom.wav"))
        self.assertEqual(self.invoke("history", "--limit", "1")["items"][0]["output"], str(second))
        self.assertEqual(self.invoke("history")["total"], 2)
        second.unlink()
        self.assertEqual([item["output"] for item in self.invoke("history")["items"]], [str(first)])
        self.assertEqual(list(first.parent.iterdir()), [first])
