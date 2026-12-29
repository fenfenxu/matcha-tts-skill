"""Exercise the public CLI with isolated user data."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import wave


CLI = Path(__file__).resolve().parents[1] / "local-matcha-tts" / "scripts" / "tts.py"


class CliCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "TTS data"

    def invoke(self, *args, timeout=30, success=True):
        result = subprocess.run(
            [sys.executable, str(CLI), *args],
            env={**os.environ, "MATCHA_TTS_HOME": str(self.root), "PYTHONUTF8": "1"},
            capture_output=True, encoding="utf-8", timeout=timeout,
        )
        if not success:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.strip().splitlines()[-1])


class FirstUse(CliCase):
    def test_first_run_shows_defaults_without_installing_or_starting(self):
        report = self.invoke("doctor")
        for flag in ("model_ready", "runtime_ready", "noncommercial_accepted", "resident"):
            self.assertFalse(report[flag])
        config = self.invoke("config")
        self.assertEqual(config["mode"], "auto")
        self.assertEqual(config["idle_timeout"], 600)
        self.assertEqual(Path(config["config_file"]), self.root / "config.json")
        self.assertFalse(self.root.exists())

    def test_preferences_survive_new_processes_and_can_be_reset(self):
        self.invoke("config", "--mode", "cold", "--idle-timeout", "90")
        self.assertEqual(self.invoke("config")["mode"], "cold")
        self.invoke("config", "--mode", "auto")
        self.assertEqual(self.invoke("config")["idle_timeout"], 90)
        self.invoke("config", "--idle-timeout", "-1", success=False)
        self.assertEqual(self.invoke("doctor")["config"], {"mode": "auto", "idle_timeout": 90})
        self.invoke("config", "--reset")
        self.assertEqual(self.invoke("config")["idle_timeout"], 600)
        self.assertFalse(self.invoke("status")["resident"])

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

    def test_reset_recovers_invalid_settings_without_starting_a_worker(self):
        self.root.mkdir()
        (self.root / "config.json").write_text('{"idle_timeout": false}', encoding="utf-8")
        self.assertIn("config --reset", self.invoke("config", success=False))
        self.assertEqual(self.invoke("config", "--reset")["mode"], "auto")
        self.assertFalse(self.invoke("status")["resident"])


@unittest.skipUnless(os.getenv("MATCHA_TEST_INSTALL") == "1", "needs authorized downloads")
class CleanInstall(CliCase):
    def test_install_and_speak_from_empty_home(self):
        self.assertFalse(self.invoke("doctor")["model_ready"])
        self.assertTrue(self.invoke("setup", "--accept-noncommercial", timeout=900)["ready"])
        report = self.invoke("doctor")
        for flag in ("model_ready", "runtime_ready", "noncommercial_accepted"):
            self.assertTrue(report[flag])
        wav = self.root / "first.wav"
        self.invoke("speak", "--cold", "--text", "第一次测试，Hello AI.", "-o", str(wav))
        with wave.open(str(wav)) as audio:
            self.assertEqual(audio.getparams()[:3], (1, 2, 16000))
            self.assertGreater(audio.getnframes(), 1000)
        self.assertFalse(self.invoke("status")["resident"])


@unittest.skipUnless(os.getenv("MATCHA_TEST_DATA"), "needs a configured model cache")
class RealSpeech(CliCase):
    """Keep outputs, configuration and service state separate from the user's."""
    def setUp(self):
        super().setUp()
        cache = Path(os.environ["MATCHA_TEST_DATA"]).resolve()
        self.root.mkdir()
        for name in ("venv", "models", "matcha-icefall-zh-en-noncommercial-accepted.txt"):
            source = cache / name
            self.assertTrue(source.exists(), str(source))
            (self.root / name).symlink_to(source, target_is_directory=source.is_dir())
        self.addCleanup(self.invoke, "stop")

    def speak(self, name, *args):
        return self.invoke("speak", "--text", "你好，Hello AI.", "-o", str(self.root / name), *args)

    def test_auto_starts_once_reuses_then_exits_after_inactivity(self):
        self.invoke("config", "--idle-timeout", "2")
        first = self.speak("first.wav")
        self.assertEqual(first["mode"], "resident")
        self.assertTrue(first["started"])
        status = self.invoke("status")
        self.assertTrue(status["resident"])
        self.assertEqual(status["idle_timeout"], 2)
        second = self.speak("second.wav")
        self.assertEqual(second["mode"], "resident")
        self.assertFalse(second["started"])
        deadline = time.monotonic() + 6
        while self.invoke("status")["resident"]:
            self.assertLess(time.monotonic(), deadline, "Status checks must not extend residency")
            time.sleep(0.25)

    def test_single_request_can_override_either_mode_without_resaving(self):
        self.invoke("config", "--mode", "cold", "--idle-timeout", "20")
        self.assertEqual(self.speak("once.wav")["mode"], "cold")
        self.assertFalse(self.invoke("status")["resident"])
        self.assertTrue(self.speak("warm.wav", "--mode", "auto")["started"])
        self.assertEqual(self.speak("again.wav")["mode"], "cold")
        self.assertEqual(self.invoke("config")["mode"], "cold")
        self.invoke("config", "--mode", "auto")
        self.assertEqual(self.speak("force.wav", "--cold")["mode"], "cold")
        self.assertEqual(self.invoke("config")["mode"], "auto")
        self.assertTrue(self.invoke("stop")["stopped"])

    def test_changing_preferences_retires_an_auto_service(self):
        self.speak("auto.wav")
        self.invoke("config", "--idle-timeout", "30")
        self.assertTrue(self.speak("reconfigured.wav")["started"])
        self.assertEqual(self.invoke("status")["idle_timeout"], 30)
        self.invoke("config", "--mode", "cold")
        self.assertFalse(self.invoke("status")["resident"])

    def test_history_lists_only_default_files_and_tracks_removal(self):
        first, second = [Path(self.invoke("speak", "--text", "你好，machine learning。")["output"])
                         for _ in range(2)]
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, self.root / "outputs")
        self.speak("custom.wav")
        self.assertEqual(self.invoke("history", "--limit", "1")["items"][0]["output"], str(second))
        self.assertEqual(self.invoke("history")["total"], 2)
        second.unlink()
        self.assertEqual([item["output"] for item in self.invoke("history")["items"]], [str(first)])
        self.assertEqual(list(first.parent.iterdir()), [first])

    def test_simultaneous_first_calls_share_one_service(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = list(pool.map(self.speak, ("left.wav", "right.wav")))
        self.assertEqual([c["mode"] for c in calls], ["resident", "resident"])
        self.assertCountEqual([c["started"] for c in calls], [True, False])

    def test_manual_start_reports_effective_timeout_and_stops_cleanly(self):
        self.invoke("start", "--idle-timeout", "60")
        self.invoke("config", "--mode", "cold", "--idle-timeout", "90")
        status = self.invoke("status")
        self.assertTrue(status["resident"])
        self.assertFalse(status["on_demand"])
        self.assertEqual(status["idle_timeout"], 60)
        self.assertTrue(self.invoke("stop")["stopped"])
        self.assertTrue(self.invoke("stop")["already_stopped"])
