# Platform and agent integration

## Requirements

- Use a native 64-bit Python 3.11 or 3.12 interpreter. On Apple Silicon use arm64 Python rather than x86_64 under Rosetta. CPU-only native wheels are preferred; no compiler, Docker, CUDA, or GPU is required when a matching wheel exists.
- Windows x64: use the Python launcher (`py -3.12`) or an installed native `python`. Windows ARM64 and Linux distributions without a compatible wheel are not guaranteed. Do not silently build an unsupported dependency from source.
- Provide approximately 1 GB free storage for the virtual environment, models and temporary downloads, and about 1 GB available memory as an initial budget, not a measured minimum.
- Default shared data directory: macOS `~/Library/Application Support/local-matcha-tts`, Windows `%LOCALAPPDATA%/local-matcha-tts`, Linux `${XDG_DATA_HOME:-~/.local/share}/local-matcha-tts`. Set `MATCHA_TTS_HOME` to an absolute writable path to override. Separate copies of this skill will share the model and service on the same account/host.
- The installer uses an isolated venv, official PyPI binary wheels and the upstream GitHub asset URLs; it does not modify the system Python. A temporary archive is extracted with path and file-type validation. No official model checksum was located; downloads use HTTPS and expected file sizes/structure. If a model download is blocked, ask the user to allow the documented URLs on their own machine or use a previously authorized complete local cache; do not bypass network policies.
- The exact bilingual checkpoint and complete training-data rights have not been verified. Use for non-commercial testing unless separately cleared. Do not infer commercial rights from the license of the inference code or a related model.

## Upgrade from the Mandarin-only version

Run `doctor` to check the model ID, runtime and resident compatibility. If the old service is running, run `stop` (the updated command authenticates and gracefully shuts down either version). Run setup after confirming the non-commercial scope and initial download. The new acoustic model, eSpeak data, Chinese normalization rules and 16 kHz vocoder are cached under a separate model directory; the old 22.05 kHz model and cache are not deleted. The compatible existing virtual environment is reused. Do not pair the new acoustic model with the former 22 kHz vocoder. Do not fall back to the old checkpoint.

## Skill installation

Copy the entire portable folder, naming it `local-matcha-tts` even if an export renamed it, into the appropriate skill directory; the folder must include `SKILL.md`, `scripts/` and `references/`. Examples:

| Client | Location |
| --- | --- |
| Claude Code | `~/.claude/skills/local-matcha-tts/` or `.claude/skills/local-matcha-tts/` in a project |
| Codex | User or project agent skills directory (commonly `~/.agents/skills/local-matcha-tts/`) |
| OpenClaw | `~/.agents/skills/local-matcha-tts/` or the local workspace's `skills/local-matcha-tts/` |
| Other Agent Skills-compatible clients, including Cursor | Their configured skill directory; consult their current official docs |

On Windows, `~` denotes the user profile (PowerShell: `$HOME`). Grant only required execution and file access. A client that uses a different format can still execute the Python CLI with its ordinary shell/tool interface; discovery is not automatic unless it implements Agent Skills. Cloud, web or sandboxed clients may require an authorized local execution bridge. Do not bind the optional HTTP server to a non-loopback interface.

## Commands

Run examples from the skill directory. Windows users may use `py -3.12 scripts/tts.py` in place of `python3 scripts/tts.py`.

```sh
python3 scripts/tts.py doctor
python3 scripts/tts.py setup --accept-noncommercial
python3 scripts/tts.py speak --text "你好，欢迎体验 local voice assistant。" --output speech.wav
python3 scripts/tts.py start --threads 4 --idle-timeout 600
python3 scripts/tts.py status
python3 scripts/tts.py speak --text-file passage.txt --output passage.wav
python3 scripts/tts.py stop
python3 scripts/tts.py bench --threads 4
```

`speak` uses only the compatible bilingual resident service when available; otherwise it runs one-off. If the legacy service is still running, stop it or explicitly choose `--cold`. Use `--cold` to deliberately avoid the service. `--threads` only affects cold synthesis or server creation; stop and restart to change the resident thread count. Use `--overwrite` only when replacing an intended output. `serve` starts the same service in the foreground; Ctrl+C stops it. Idle timeout 0 means explicitly requested indefinite residency. Existing service state is checked by an authenticated health request instead of blindly terminating PIDs. No incoming text is written to server logs. On Windows use PowerShell or CMD to launch the Python CLI; output paths should be quoted when needed. On macOS playback uses afplay, Windows uses winsound, and Linux requires an appropriate local player.

Outputs are 16,000 Hz mono PCM WAV. The new checkpoint includes an English phonemization data directory and matching Chinese FST text normalization rules. The text is passed unchanged by default. No automatic start at OS login, no remote transmission, no external API, and no persistent synthesis history. Benchmarking measures this implementation and fixed short sample on the current host; do not generalize the figures to other devices. Peak memory uses sampled RSS, which is approximate.

## Pronunciation overrides

The bilingual model receives the exact original text by default. Never change terms just because pronunciation may be uncertain. If the user explicitly authorizes a particular spoken form, create a UTF-8 JSON object mapping literal terms to that form and use the optional CLI flag:

```json
{"API":"A P I"}
```

```sh
python3 scripts/tts.py speak --text-file passage.txt --pronunciation-file approved-pronunciations.json --output passage.wav
```

Mappings are case-sensitive, use whole ASCII identifier boundaries, and apply only to that request. This is optional literal spoken-form substitution, not guaranteed phoneme-level tuning or an automatic transliteration dictionary. Do not store user-specific mappings inside the Skill; keep them in user-provided files and never use an override without approval. If pronunciation remains wrong, disclose it rather than silently modifying text.

## Upstream sources

- Agent Skills standard: https://agentskills.io/
- Upstream bilingual checkpoint: https://modelscope.cn/models/dengcunqin/matcha_tts_zh_en_20251010
- Bilingual model card: https://huggingface.co/csukuangfj/matcha-icefall-zh-en
- Audio samples: https://k2-fsa.github.io/sherpa/onnx/tts/all/Chinese-English/matcha-icefall-zh-en.html
- Sherpa ONNX Python API example: https://github.com/k2-fsa/sherpa-onnx/blob/master/python-api-examples/offline-tts.py
- Runtime: https://github.com/k2-fsa/sherpa-onnx
- Official assets:
  - https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/matcha-icefall-zh-en.tar.bz2
  - https://github.com/k2-fsa/sherpa-onnx/releases/download/vocoder-models/vocos-16khz-univ.onnx
