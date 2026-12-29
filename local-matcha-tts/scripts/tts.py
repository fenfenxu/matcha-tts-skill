#!/usr/bin/env python3
"""Portable local Matcha TTS CLI. No third-party imports until inference."""
import argparse
import contextlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import venv
import wave

MODEL = "matcha-icefall-zh-en"
LEGACY_MODEL = "matcha-icefall-zh-baker"
VOCODER = "vocos-16khz-univ.onnx"
SAMPLE_RATE = 16000
RULE_FSTS = ("phone-zh.fst", "date-zh.fst", "number-zh.fst")
MIN_RUNTIME = "1.12.18"
RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
MAX_CHARS = 3000
SAMPLE = "你好，欢迎使用本地语音助手。This is a bilingual voice test，今天学习 Python 和 machine learning。"
SCRIPT = Path(__file__).resolve()
DEFAULT_THREADS = min(4, os.cpu_count() or 1)


def home():
    override = os.environ.get("MATCHA_TTS_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "local-matcha-tts"


def model_dir():
    return home() / "models" / MODEL


def runtime_python():
    return home() / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def emit(obj):
    print(json.dumps(obj, ensure_ascii=True), flush=True)


def log(message):
    print(message, file=sys.stderr, flush=True)


def valid_assets_at(d, vocoder):
    expected = {"model-steps-3.onnx": 50_000_000, "lexicon.txt": 1000, "tokens.txt": 100,
                **{n: 100 for n in RULE_FSTS},
                "espeak-ng-data/en_dict": 100, "espeak-ng-data/phondata": 100,
                "espeak-ng-data/phonindex": 100, "espeak-ng-data/phontab": 100}
    paths = [(d / n, size) for n, size in expected.items()] + [(vocoder, 30_000_000)]
    return all(p.is_file() and p.stat().st_size >= size for p, size in paths)


def valid_assets():
    d = model_dir()
    return valid_assets_at(d, d.parent / VOCODER)


def consent_file():
    return home() / f"{MODEL}-noncommercial-accepted.txt"


def valid_runtime():
    py = runtime_python()
    if not py.is_file():
        return False
    check = ("import re, importlib.metadata as md; import sherpa_onnx, numpy; "
             "assert sherpa_onnx.OfflineTtsMatchaModelConfig; "
             "assert tuple(map(int, re.match(r'[0-9]+[.][0-9]+[.][0-9]+', md.version('sherpa-onnx')).group().split('.'))) "
             f">= {tuple(map(int, MIN_RUNTIME.split('.')))!r}")
    result = subprocess.run([str(py), "-c", check], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode == 0


def data_home():
    p = home()
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def output_dir():
    return home() / "outputs"


def history(args):
    """List saved audio without maintaining a second index of user requests."""
    if args.limit < 1:
        raise ValueError("History limit must be positive.")
    folder = output_dir()
    files = []
    for path in folder.glob("*.wav"):
        if not path.name.startswith(".") and not path.is_symlink() and path.is_file():
            with contextlib.suppress(FileNotFoundError):
                info = path.stat()
                files.append((info.st_mtime_ns, path, info.st_size))
    files.sort(reverse=True)
    emit({"output_dir": str(folder), "total": len(files),
          "items": [{"output": str(path), "bytes": size,
                     "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ns / 1e9))}
                    for ns, path, size in files[:args.limit]]})


def download(url, target, limit=300_000_000):
    log("Downloading " + url)
    req = urllib.request.Request(url, headers={"User-Agent": "local-matcha-tts/1"})
    count = 0
    with urllib.request.urlopen(req, timeout=60) as r, target.open("wb") as f:
        if not r.geturl().startswith("https://"):
            raise RuntimeError("Non-HTTPS redirect refused")
        while chunk := r.read(1024 * 1024):
            count += len(chunk)
            if count > limit:
                raise RuntimeError("Unexpected download size")
            f.write(chunk)
    if count == 0:
        raise RuntimeError("Empty download")


def unpack(archive, destination):
    total = 0
    with tarfile.open(archive, "r:bz2") as tf:
        for member in tf:
            path = PurePosixPath(member.name)
            if (path.is_absolute() or not path.parts or path.parts[0] != MODEL
                    or any(p in ("..", ".") or "\\" in p or ":" in p for p in path.parts)):
                raise RuntimeError("Unexpected archive path: " + member.name)
            target = destination.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise RuntimeError("Unexpected archive entry type")
            total += member.size
            if total > 500_000_000:
                raise RuntimeError("Unexpected extracted size")
            target.parent.mkdir(parents=True, exist_ok=True)
            with tf.extractfile(member) as source, target.open("xb") as out:
                shutil.copyfileobj(source, out)


def setup(args):
    if not args.accept_noncommercial:
        raise RuntimeError("Commercial rights for this checkpoint and its training data have not been verified. Confirm non-commercial use before setup.")
    if sys.version_info < (3, 11):
        raise RuntimeError("Use native Python 3.11 or 3.12.")
    if sys.maxsize <= 2**32:
        raise RuntimeError("Use a 64-bit Python interpreter.")
    root = data_home()
    if not valid_runtime():
        log("Creating isolated Python environment and installing binary wheels")
        venv.EnvBuilder(with_pip=True).create(root / "venv")
        subprocess.run([str(runtime_python()), "-m", "pip", "install",
                        "--disable-pip-version-check", "--only-binary=:all:",
                        f"sherpa-onnx>={MIN_RUNTIME},<2", "numpy"], check=True)
    if not valid_assets():
        with tempfile.TemporaryDirectory(prefix="download-", dir=root) as work:
            temp = Path(work)
            archive = temp / "model.tar.bz2"
            download(f"{RELEASES}/tts-models/{MODEL}.tar.bz2", archive)
            unpack(archive, temp)
            download(f"{RELEASES}/vocoder-models/{VOCODER}", temp / VOCODER)
            if not valid_assets_at(temp / MODEL, temp / VOCODER):
                raise RuntimeError("Bilingual model, vocoder, lexicon, FST or eSpeak data failed validation")
            model_dir().parent.mkdir(exist_ok=True)
            if model_dir().exists():
                shutil.rmtree(model_dir())
            shutil.move(str(temp / MODEL), str(model_dir()))
            os.replace(temp / VOCODER, model_dir().parent / VOCODER)
    if not valid_assets() or not valid_runtime():
        raise RuntimeError("Setup validation failed; run doctor.")
    consent_file().write_text("Non-commercial testing of the bilingual checkpoint; commercial rights not verified.\n", encoding="utf-8")
    emit({"ready": True, "data_dir": str(root), "model": MODEL, "sample_rate": SAMPLE_RATE})


def ensure_ready():
    if not valid_assets() or not runtime_python().is_file() or not consent_file().is_file():
        raise RuntimeError("Run doctor to check the local installation. For non-commercial testing, "
                           "run setup --accept-noncommercial to install dependencies and download the models.")


def in_runtime():
    return Path(sys.prefix).resolve() == runtime_python().parent.parent.resolve()


def dispatch_runtime():
    ensure_ready()
    if not in_runtime():
        result = subprocess.run([str(runtime_python()), str(SCRIPT), *sys.argv[1:]])
        raise SystemExit(result.returncode)


def validate_input(text, speed):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_CHARS:
        raise ValueError(f"Text must contain 1–{MAX_CHARS} characters.")
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not math.isfinite(speed) or not 0.7 <= speed <= 1.4:
        raise ValueError("Speed must be between 0.7 and 1.4.")
    return text, float(speed)


def apply_pronunciations(text, path):
    """Apply only user-authorized literal spoken-form overrides (not phoneme injection)."""
    if path is None:
        return text
    p = Path(path)
    if p.stat().st_size > 64_000:
        raise ValueError("Pronunciation file is too large")
    mapping = json.loads(p.read_text(encoding="utf-8-sig"))
    if not isinstance(mapping, dict) or len(mapping) > 256:
        raise ValueError("Pronunciations must be a JSON object with at most 256 mappings")
    for term, spoken in mapping.items():
        if not isinstance(term, str) or not term.strip() or len(term) > 128 or not isinstance(spoken, str) or not spoken.strip() or len(spoken) > 256:
            raise ValueError("Each pronunciation requires a nonempty literal term and spoken-form string")
    if not mapping:
        return text
    alternatives = []
    for term in sorted(mapping, key=len, reverse=True):
        # ASCII boundaries permit mixed Chinese-English without matching a term inside a larger English word.
        left = r"(?<![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", term[0]) else ""
        right = r"(?![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", term[-1]) else ""
        alternatives.append(left + re.escape(term) + right)
    return re.sub("|".join(alternatives), lambda m: mapping[m.group(0)], text)


class Engine:
    def __init__(self, threads):
        import sherpa_onnx as so
        import numpy as np
        self.so, self.np = so, np
        d = model_dir()
        matcha = so.OfflineTtsMatchaModelConfig(acoustic_model=str(d / "model-steps-3.onnx"),
            vocoder=str(d.parent / VOCODER), lexicon=str(d / "lexicon.txt"), tokens=str(d / "tokens.txt"),
            data_dir=str(d / "espeak-ng-data"))
        config = so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(matcha=matcha, num_threads=threads,
            provider="cpu", debug=False), rule_fsts=",".join(str(d / n) for n in RULE_FSTS),
            max_num_sentences=1)
        if not config.validate():
            raise RuntimeError("Sherpa-ONNX rejected the model configuration")
        self.tts = so.OfflineTts(config)

    def synth(self, text, speed):
        text, speed = validate_input(text, speed)
        started = time.perf_counter()
        if hasattr(self.so, "GenerationConfig"):
            cfg = self.so.GenerationConfig()
            cfg.sid, cfg.speed = 0, speed
            audio = self.tts.generate(text, cfg)
        else:
            audio = self.tts.generate(text, sid=0, speed=speed)
        samples = self.np.asarray(audio.samples, dtype=self.np.float32)
        rate = int(audio.sample_rate)
        if not samples.size or rate != SAMPLE_RATE or not self.np.isfinite(samples).all():
            raise RuntimeError("Invalid or empty audio from the model")
        pcm = (self.np.clip(samples, -1, 1) * 32767).astype("<i2")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm.tobytes())
        return buf.getvalue(), time.perf_counter() - started


def wav_duration(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SAMPLE_RATE or not w.getnframes():
            raise RuntimeError("Unexpected WAV format")
        if len(w.readframes(w.getnframes())) != w.getnframes() * 2:
            raise RuntimeError("Truncated WAV")
        return w.getnframes() / w.getframerate()


def doctor():
    emit({"platform": platform.platform(), "architecture": platform.machine(),
          "python": platform.python_version(), "data_dir": str(home()), "model": MODEL,
          "sample_rate": SAMPLE_RATE, "model_dir": str(model_dir()), "output_dir": str(output_dir()),
          "model_ready": valid_assets(), "runtime_ready": valid_runtime(),
          "noncommercial_accepted": consent_file().is_file(),
          "legacy_model_cached": (home() / "models" / LEGACY_MODEL).is_dir()})


def playback(path):
    if sys.platform == "darwin":
        subprocess.run(["afplay", str(path)], check=True)
    elif os.name == "nt":
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME)
    else:
        player = shutil.which("aplay") or shutil.which("ffplay")
        if not player:
            raise RuntimeError("WAV saved; no aplay/ffplay player available.")
        cmd = [player, str(path)] if Path(player).name == "aplay" else [player, "-nodisp", "-autoexit", "-loglevel", "error", str(path)]
        subprocess.run(cmd, check=True)


def speak(args):
    dispatch_runtime()
    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8-sig")
    elif args.stdin:
        text = sys.stdin.buffer.read().decode("utf-8-sig")
    else:
        text = args.text
    # Pass user text verbatim unless the user explicitly supplied a spoken-form mapping file.
    text, speed = validate_input(text, args.speed)
    text, speed = validate_input(apply_pronunciations(text, args.pronunciation_file), speed)
    if args.output is None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = output_dir() / f"speech-{stamp}-{secrets.token_hex(4)}.wav"
    else:
        target = Path(args.output).expanduser().resolve()
    if target.suffix.lower() != ".wav":
        raise ValueError("Output must have a .wav extension")
    if target.exists() and not args.overwrite:
        raise FileExistsError(f"Output exists: {target}; use --overwrite intentionally.")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    begin = time.perf_counter()
    audio, _ = Engine(args.threads).synth(text, speed)
    duration = wav_duration(audio)
    fd, tmp_name = tempfile.mkstemp(prefix=".matcha-", suffix=".wav", dir=target.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(audio)
        if target.exists() and not args.overwrite:
            raise FileExistsError(f"Output exists: {target}")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    elapsed = time.perf_counter() - begin
    emit({"output": str(target), "model": MODEL, "sample_rate": SAMPLE_RATE,
          "duration_s": round(duration, 3), "elapsed_s": round(elapsed, 3),
          "rtf": round(elapsed / duration, 3)})
    if args.play:
        playback(target)


def bench(args):
    dispatch_runtime()
    begin = time.perf_counter()
    engine = Engine(args.threads)
    load = time.perf_counter() - begin
    audio, synth = engine.synth(SAMPLE, 1.0)
    duration = wav_duration(audio)
    emit({"platform": platform.platform(), "machine": platform.machine(), "model": MODEL,
          "sample_rate": SAMPLE_RATE, "threads": args.threads, "load_s": round(load, 3),
          "synth_s": round(synth, 3), "duration_s": round(duration, 3),
          "elapsed_s": round(load + synth, 3), "rtf": round((load + synth) / duration, 3)})


def thread_count(value):
    value = int(value)
    if not 1 <= value <= 32: raise argparse.ArgumentTypeError("threads must be 1–32")
    return value


def main():
    parser = argparse.ArgumentParser(description="Offline bilingual Mandarin-English Matcha TTS")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Check the local runtime and model files")
    install = sub.add_parser("setup", help="Install dependencies and download the bilingual model")
    install.add_argument("--accept-noncommercial", action="store_true")
    recent = sub.add_parser("history", help="List recent WAV files in the default output directory")
    recent.add_argument("--limit", type=int, default=10, help="Number of files to show (default 10)")
    benchmark = sub.add_parser("bench", help="Time model loading and one sample synthesis")
    speech = sub.add_parser("speak", help="Generate a WAV file and exit")
    for command in (speech, benchmark):
        command.add_argument("--threads", type=thread_count, default=DEFAULT_THREADS)
    text = speech.add_mutually_exclusive_group(required=True)
    text.add_argument("--text")
    text.add_argument("--text-file")
    text.add_argument("--stdin", action="store_true")
    speech.add_argument("--output", "-o", help="WAV path (default: a unique file in the outputs directory)")
    speech.add_argument("--speed", type=float, default=1.0)
    speech.add_argument("--pronunciation-file", help="Optional user-authorized JSON pronunciation mapping")
    speech.add_argument("--overwrite", action="store_true")
    speech.add_argument("--play", action="store_true")
    args = parser.parse_args()
    if args.command == "doctor":
        doctor()
    else:
        {"setup": setup, "history": history, "bench": bench, "speak": speak}[args.command](args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as e:
        log("Error: " + str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
