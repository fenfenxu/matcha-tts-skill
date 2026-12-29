#!/usr/bin/env python3
"""Portable local Matcha TTS CLI. No third-party imports until inference."""
import argparse
import contextlib
import hmac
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
import threading
import time
import urllib.error
import urllib.request
import venv
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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
DEFAULT_CONFIG = {"mode": "auto", "idle_timeout": 600}
MODES = ("auto", "cold")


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


def state_file():
    return home() / "resident.json"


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
    check = ("import re, importlib.metadata as md; import sherpa_onnx, numpy, psutil; "
             "assert sherpa_onnx.OfflineTtsMatchaModelConfig; "
             "assert tuple(map(int, re.match(r'[0-9]+[.][0-9]+[.][0-9]+', md.version('sherpa-onnx')).group().split('.'))) "
             f">= {tuple(map(int, MIN_RUNTIME.split('.')))!r}")
    result = subprocess.run([str(py), "-c", check], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode == 0


def data_home():
    p = home()
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def config_file():
    return home() / "config.json"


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


def read_config():
    try:
        saved = json.loads(config_file().read_text(encoding="utf-8"))
        if not isinstance(saved, dict) or saved.keys() - DEFAULT_CONFIG.keys():
            raise ValueError
        cfg = {**DEFAULT_CONFIG, **saved}
        if cfg["mode"] not in MODES or type(cfg["idle_timeout"]) is not int or cfg["idle_timeout"] < 0:
            raise ValueError
        return cfg
    except FileNotFoundError:
        return DEFAULT_CONFIG.copy()
    except ValueError as exc:
        raise ValueError(f"Invalid {config_file()}. Run config --reset to restore defaults.") from exc


def write_json(path, value):
    fd, tmp = tempfile.mkstemp(prefix=path.stem + "-", dir=data_home())
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def config(args):
    changes = {k: getattr(args, k) for k in DEFAULT_CONFIG if getattr(args, k) is not None}
    if args.reset and changes:
        raise ValueError("Use --reset on its own.")
    if args.reset:
        config_file().unlink(missing_ok=True)
    cfg = read_config()
    if changes:
        cfg.update(changes)
        write_json(config_file(), cfg)
    retired = False
    if changes or args.reset:
        active, model = resident_info()
        if (active and model == MODEL and active.get("on_demand")
                and (cfg["mode"] == "cold" or active.get("idle_timeout") != cfg["idle_timeout"])):
            shutdown_service(active)
            retired = True
    emit({**cfg, "config_file": str(config_file()), "service_stopped": retired})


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
                        f"sherpa-onnx>={MIN_RUNTIME},<2", "numpy", "psutil"], check=True)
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


def read_state():
    try:
        p = json.loads(state_file().read_text(encoding="utf-8"))
        if isinstance(p, dict) and p.get("version") == 1 and type(p.get("port")) is int and 1 <= p["port"] <= 65535 and isinstance(p.get("token"), str):
            return p
    except (OSError, ValueError, TypeError):
        pass
    return None


def request(state, path, payload=None, timeout=120):
    # Avoid configured HTTP proxies and do not follow redirects away from localhost.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(f"http://127.0.0.1:{state['port']}{path}",
        headers={"Authorization": "Bearer " + state["token"], "Content-Type": "application/json"},
        data=None if payload is None else json.dumps(payload).encode("utf-8"))
    with opener.open(req, timeout=timeout) as response:
        return response.read()


def resident_info():
    """Discover either supported checkpoint by authenticating its health endpoint."""
    state = read_state()
    if state:
        try:
            msg = json.loads(request(state, "/health", timeout=2))
            model = msg.get("model") if isinstance(msg, dict) else None
            if model in (MODEL, LEGACY_MODEL):
                return state, model
        except (OSError, ValueError):
            pass
    return None, None


def current_resident():
    state, model = resident_info()
    if model == LEGACY_MODEL:
        raise RuntimeError("The old Mandarin-only model is still resident. Run stop before using the bilingual service, or use speak --cold.")
    return state


def doctor():
    active, live_model = resident_info()
    emit({"platform": platform.platform(), "architecture": platform.machine(),
          "python": platform.python_version(), "data_dir": str(home()), "model": MODEL, "sample_rate": SAMPLE_RATE,
          "config": read_config(), "config_file": str(config_file()), "model_dir": str(model_dir()),
          "output_dir": str(output_dir()),
          "model_ready": valid_assets(), "runtime_ready": valid_runtime(), "noncommercial_accepted": consent_file().is_file(),
          "legacy_model_cached": (home() / "models" / LEGACY_MODEL).is_dir(),
          "resident": active is not None, "resident_model": live_model, "resident_compatible": live_model == MODEL})


class SpeechServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = False
    timeout = 0.25
    def __init__(self, *args):
        super().__init__(*args)
        self.synth_lock = threading.Lock()
        self.activity_lock = threading.Lock()
        self.active_requests = 0
    def get_request(self):
        s, addr = super().get_request()
        s.settimeout(10)
        return s, addr


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, status, data, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode("utf-8"),
                                   ("Bearer " + self.server.token).encode("utf-8")):
            self.respond(401, b'{"error":"unauthorized"}')
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        if self.path == "/health":
            self.respond(200, json.dumps({"model": MODEL, "sample_rate": SAMPLE_RATE, "threads": self.server.threads}).encode())
        else:
            self.respond(404, b'{}')

    def do_POST(self):
        if not self.authorized():
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 100_000 or self.headers.get_content_type() != "application/json":
                raise ValueError("invalid request")
            payload = json.loads(self.rfile.read(n))
            if self.path == "/shutdown":
                self.server.finished = True
                self.respond(200, b'{"stopping":true}')
            elif self.path == "/speak":
                text, speed = validate_input(payload.get("text"), payload.get("speed", 1.0))
                with self.server.activity_lock:
                    self.server.active_requests += 1
                    self.server.last_work = time.monotonic()
                try:
                    with self.server.synth_lock:
                        audio, _ = self.server.engine.synth(text, speed)
                    self.respond(200, audio, "audio/wav")
                finally:
                    with self.server.activity_lock:
                        self.server.active_requests -= 1
                        self.server.last_work = time.monotonic()
            else:
                self.respond(404, b'{}')
        except (ValueError, TypeError, AttributeError, json.JSONDecodeError):
            self.respond(400, b'{"error":"invalid input"}')
        except Exception as exc:
            log("Resident request failed: " + type(exc).__name__)
            with contextlib.suppress(OSError):
                self.respond(500, b'{"error":"synthesis failed"}')


@contextlib.contextmanager
def service_lock(name="resident.lock", *, wait=False):
    root = data_home()
    with (root / name).open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0, os.SEEK_END)
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
            except OSError as e:
                raise RuntimeError("A resident service is starting or running.") from e
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as e:
                raise RuntimeError("A resident service is starting or running.") from e
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def serve(args):
    dispatch_runtime()
    with service_lock():
        serve_locked(args)


def serve_locked(args):
    if current_resident():
        raise RuntimeError("A resident service already exists. Stop it before starting another.")
    engine = Engine(args.threads)
    # Warm up once before publishing the service, so the first real request avoids warm-up overhead.
    engine.synth("你好，hello。", 1.0)
    with SpeechServer(("127.0.0.1", 0), Handler) as server:
        server.token = secrets.token_urlsafe(32)
        server.threads, server.engine = args.threads, engine
        server.last_work, server.finished = time.monotonic(), False
        state = {"version": 1, "port": server.server_port, "token": server.token,
                 "threads": args.threads, "idle_timeout": args.idle_timeout, "on_demand": args.on_demand}
        write_json(state_file(), state)
        log("Resident service ready; loopback only.")
        try:
            while not server.finished:
                with server.activity_lock:
                    idle = not server.active_requests and time.monotonic() - server.last_work
                if args.idle_timeout and idle >= args.idle_timeout:
                    break
                server.handle_request()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()  # Wait for active requests before clearing published state.
            if read_state() == state:
                state_file().unlink(missing_ok=True)


def ensure_service(threads, idle_timeout, *, on_demand=False):
    existing = current_resident()
    if existing:
        return existing, False
    # Other callers may arrive before the first worker finishes warming up.
    with service_lock("startup.lock", wait=True):
        existing = current_resident()
        if existing:
            return existing, False
        return launch_service(threads, idle_timeout, on_demand), True


def launch_service(threads, idle_timeout, on_demand):
    root = data_home()
    kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS} if os.name == "nt" else {"start_new_session": True}
    command = [str(runtime_python()), str(SCRIPT), "serve", "--threads", str(threads), "--idle-timeout", str(idle_timeout)]
    if on_demand:
        command.append("--on-demand")
    with (root / "resident.log").open("ab") as logs:
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=logs, stderr=logs, **kwargs)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        active = current_resident()
        if active:
            return active
        if proc.poll() is not None:
            raise RuntimeError(f"Service failed to start. Check {root / 'resident.log'} or try speak --cold.")
        time.sleep(0.25)
    proc.terminate()
    raise RuntimeError("Startup timed out; check resident.log.")


def start(args):
    ensure_ready()
    active, started = ensure_service(args.threads, args.idle_timeout)
    emit({"resident": True, "model": MODEL, "already_running": not started,
          "threads": active.get("threads"), "idle_timeout": active.get("idle_timeout")})


def stop():
    active, live_model = resident_info()
    if not active:
        emit({"resident": False, "already_stopped": True})
        return
    shutdown_service(active)
    emit({"resident": False, "stopped": True, "stopped_model": live_model})


def shutdown_service(active):
    request(active, "/shutdown", {}, timeout=15)
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if read_state() != active:
            return
        time.sleep(.1)
    raise RuntimeError("Shutdown was requested but not yet confirmed.")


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
    ensure_ready()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    begin = time.perf_counter()
    cfg = read_config()
    started = False
    if (args.mode or cfg["mode"]) == "auto":
        service, started = ensure_service(args.threads, cfg["idle_timeout"], on_demand=True)
        audio = request(service, "/speak", {"text": text, "speed": speed})
        mode = "resident"
    else:
        if not in_runtime():
            # Forward only normalized text as a UTF-8 file, including input obtained from stdin.
            with tempfile.TemporaryDirectory(prefix="matcha-input-") as wd:
                p = Path(wd) / "input.txt"
                p.write_text(text, encoding="utf-8")
                cmd = [str(runtime_python()), str(SCRIPT), "speak", "--cold", "--text-file", str(p),
                       "--output", str(target), "--speed", str(speed), "--threads", str(args.threads)]
                if args.overwrite: cmd.append("--overwrite")
                if args.play: cmd.append("--play")
                raise SystemExit(subprocess.run(cmd).returncode)
        engine = Engine(args.threads)
        audio, _ = engine.synth(text, speed)
        mode = "cold"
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
    emit({"output": str(target), "model": MODEL, "sample_rate": SAMPLE_RATE, "mode": mode,
          "started": started, "duration_s": round(duration, 3), "elapsed_s": round(elapsed, 3),
          "rtf": round(elapsed / duration, 3)})
    if args.play:
        playback(target)


def bench(args):
    dispatch_runtime()
    import psutil
    process = psutil.Process()
    begin = time.perf_counter()
    engine = Engine(args.threads)
    load = time.perf_counter() - begin
    cold, cold_s = engine.synth(SAMPLE, 1.0)
    # Settled idle, not the session startup spin-up period.
    time.sleep(.75)
    process.cpu_percent(None)
    idle_cpu = process.cpu_percent(1.0)
    idle_rss = process.memory_info().rss
    peak = [idle_rss]
    ended = threading.Event()
    def monitor():
        while not ended.wait(.01):
            peak[0] = max(peak[0], process.memory_info().rss)
    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    c0 = process.cpu_times()
    start_t = time.perf_counter()
    try:
        warm, warm_s = engine.synth(SAMPLE, 1.0)
    finally:
        ended.set()
        thread.join()
    elapsed = time.perf_counter() - start_t
    c1 = process.cpu_times()
    peak[0] = max(peak[0], process.memory_info().rss)
    duration = wav_duration(warm)
    emit({"platform": platform.platform(), "machine": platform.machine(), "model": MODEL, "sample_rate": SAMPLE_RATE,
        "logical_cores": os.cpu_count(),
        "threads": args.threads, "load_s": round(load, 3), "first_synth_s": round(cold_s, 3),
        "first_audio_s": round(wav_duration(cold), 3), "warm_synth_s": round(warm_s, 3),
        "warm_audio_s": round(duration, 3), "warm_rtf": round(warm_s/duration, 3),
        "idle_rss_mib": round(idle_rss / 2**20, 1), "warm_peak_sampled_rss_mib": round(peak[0] / 2**20, 1),
        "idle_cpu_percent": round(idle_cpu, 1),
        "warm_cpu_percent_one_core_100": round(100 * ((c1.user+c1.system)-(c0.user+c0.system))/max(elapsed, .001), 1)})


def thread_count(value):
    value = int(value)
    if not 1 <= value <= 32: raise argparse.ArgumentTypeError("threads must be 1–32")
    return value


def idle_seconds(value):
    value = int(value)
    if value < 0: raise argparse.ArgumentTypeError("idle timeout must be >= 0")
    return value


def main():
    p = argparse.ArgumentParser(description="Offline bilingual Mandarin-English Matcha TTS")
    sub = p.add_subparsers(dest="command", required=True)
    install = sub.add_parser("setup")
    install.add_argument("--accept-noncommercial", action="store_true")
    prefs = sub.add_parser("config", help="Show or change local preferences")
    prefs.add_argument("--mode", choices=MODES, help="auto loads on demand, cold exits after each file")
    prefs.add_argument("--idle-timeout", type=idle_seconds, metavar="SECONDS",
                       help="Exit after this many idle seconds (default 600, 0 disables expiry)")
    prefs.add_argument("--reset", action="store_true", help="Restore built-in defaults")
    recent = sub.add_parser("history", help="List WAV files in the default output directory, newest first")
    recent.add_argument("--limit", type=int, default=10, help="Number of files to show (default 10)")
    for cmd in ("doctor", "status", "stop"):
        sub.add_parser(cmd)
    for cmd in ("serve", "start", "bench", "speak"):
        a = sub.add_parser(cmd)
        a.add_argument("--threads", type=thread_count, default=DEFAULT_THREADS)
        if cmd in ("serve", "start"):
            a.add_argument("--idle-timeout", type=idle_seconds)
        if cmd == "serve":
            a.add_argument("--on-demand", action="store_true", help=argparse.SUPPRESS)
        if cmd == "speak":
            text = a.add_mutually_exclusive_group(required=True)
            text.add_argument("--text")
            text.add_argument("--text-file")
            text.add_argument("--stdin", action="store_true")
            a.add_argument("--output", "-o", help="WAV path (default: a unique file in the outputs directory)")
            a.add_argument("--speed", type=float, default=1.0)
            a.add_argument("--pronunciation-file", help="Optional user-authorized JSON term-to-spoken-form mapping")
            mode = a.add_mutually_exclusive_group()
            mode.add_argument("--mode", choices=MODES, help="Override the saved mode for this request")
            mode.add_argument("--cold", dest="mode", action="store_const", const="cold",
                              help="Shortcut for --mode cold")
            a.add_argument("--overwrite", action="store_true")
            a.add_argument("--play", action="store_true")
    args = p.parse_args()
    if args.command in ("start", "serve") and args.idle_timeout is None:
        args.idle_timeout = read_config()["idle_timeout"]
    if args.command == "status":
        active, live_model = resident_info()
        emit({"resident": bool(active), "model": live_model, "compatible": live_model == MODEL,
              "threads": active.get("threads") if active else None,
              "on_demand": bool(active and active.get("on_demand")),
              "idle_timeout": active.get("idle_timeout") if active else None})
    elif args.command in ("doctor", "stop"):
        globals()[args.command]()
    else:
        globals()[args.command](args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as e:
        log("Error: " + str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
