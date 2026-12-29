# Platform and agent integration

## Requirements

- Use a native 64-bit Python 3.11 or 3.12 interpreter. On Apple Silicon use arm64 Python rather than x86_64 under Rosetta. CPU-only native wheels are preferred; no compiler, Docker, CUDA, or GPU is required when a matching wheel exists.
- Windows x64: use the Python launcher (`py -3.12`) or an installed native `python`. Windows ARM64 and Linux distributions without a compatible wheel are not guaranteed. Do not silently build an unsupported dependency from source.
- Provide approximately 1 GB free storage for the virtual environment, models and temporary downloads, and about 1 GB available memory as an initial budget, not a measured minimum.
- Default shared data directory: macOS `~/Library/Application Support/local-matcha-tts`, Windows `%LOCALAPPDATA%/local-matcha-tts`, Linux `${XDG_DATA_HOME:-~/.local/share}/local-matcha-tts`. Set `MATCHA_TTS_HOME` to an absolute writable path to override. Copies that use the same data directory share the model, Python environment and default outputs.
- The installer uses an isolated venv, official PyPI binary wheels and the upstream GitHub asset URLs; it does not modify the system Python. A temporary archive is extracted with path and file-type validation. No official model checksum was located; downloads use HTTPS and expected file sizes/structure. If a model download is blocked, ask the user to allow the documented URLs on their own machine or use a previously authorized complete local cache; do not bypass network policies.
- The exact bilingual checkpoint and complete training-data rights have not been verified. Use for non-commercial testing unless separately cleared. Do not infer commercial rights from the license of the inference code or a related model.

## Upgrading

Run `doctor` to check the exact bilingual model and runtime. A ready installation can be reused directly. For a Mandarin-only installation, run setup after confirming the non-commercial scope and initial download. The new model, eSpeak data, Chinese normalization rules and 16 kHz vocoder are cached separately from the legacy 22.05 kHz model. Do not pair the new model with the old vocoder.

## Skill installation

Copy the entire portable folder, naming it `local-matcha-tts` even if an export renamed it, into the appropriate skill directory; the folder must include `SKILL.md`, `scripts/` and `references/`. Examples:

| Client | Location |
| --- | --- |
| Claude Code | `~/.claude/skills/local-matcha-tts/` or `.claude/skills/local-matcha-tts/` in a project |
| Codex | User or project agent skills directory (commonly `~/.agents/skills/local-matcha-tts/`) |
| OpenClaw | `~/.agents/skills/local-matcha-tts/` or the local workspace's `skills/local-matcha-tts/` |
| Other Agent Skills-compatible clients, including Cursor | Their configured skill directory; consult their current official docs |

On Windows, `~` denotes the user profile (PowerShell: `$HOME`). Grant only required execution and file access. A client that uses a different format can still execute the Python CLI with its ordinary shell/tool interface; discovery is not automatic unless it implements Agent Skills. Cloud, web or sandboxed clients may require an authorized local execution bridge.

## Commands

Run examples from the skill directory. On Windows replace `python3` with `py -3.12`. Run setup only after approval for the initial download and non-commercial testing.

```sh
python3 scripts/tts.py doctor
python3 scripts/tts.py setup --accept-noncommercial
python3 scripts/tts.py speak --text "你好，欢迎体验 local voice assistant。"
python3 scripts/tts.py history --limit 5
python3 scripts/tts.py speak --text-file passage.txt --output passage.wav
python3 scripts/tts.py bench --threads 4
```

Each synthesis loads the cached model, writes one WAV and exits. The CLI never starts a background service. The benchmark loads the model once and measures one sample, including audio conversion. Its real-time factor is the sum of loading and synthesis times divided by the clip duration.

## Storage and history

The data directory contains `models/matcha-icefall-zh-en/`, `models/vocos-16khz-univ.onnx`, `venv/`, a setup marker and any default outputs. Do not share that directory. A clean Apple Silicon install measured about 152 MiB of models and 108 MiB of Python files. Sizes vary by platform and version.

`speak` produces a 16 kHz mono PCM WAV. Without `--output`, it writes a uniquely named file under `outputs/`. `history` lists the newest ten WAVs there by modification time. Files stay until moved or removed. A custom output path writes only that file. No extra transcript, index, or copy of the audio is kept. Specify `--overwrite` to replace an existing file intentionally. Playback uses afplay on macOS, winsound on Windows, or aplay/ffplay on Linux.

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
