---
name: local-matcha-tts
description: Convert Mandarin Chinese, English, and mixed Chinese-English text into speech using a single fixed bilingual voice with fast offline Matcha-TTS (Sherpa-ONNX). Use for local Chinese or English TTS, mixed-language reading of technical terms, acronyms and proper nouns, creating WAV audio, benchmarking inference, or a reusable low-latency local speech service on macOS, Windows or Linux.
---

# Local Matcha TTS

Use the bundled Python CLI, `scripts/tts.py`, and its default bilingual checkpoint `matcha-icefall-zh-en`. It supports Apple Silicon (priority), Intel Mac, Windows x64 and Linux where native Sherpa-ONNX wheels are available. Read [platforms and setup](references/platforms.md) for migration, installation, and agent integration.

## Workflow

1. Resolve the skill folder and use an absolute script path (or run from that folder). Use native Python 3.11 or 3.12. On Windows substitute `py -3.12` or `python` for `python3`.
2. Run `python3 scripts/tts.py doctor` to check the exact bilingual model, runtime, and any resident service. This never downloads or starts anything. If `resident_model` indicates the legacy Mandarin-only checkpoint, run `stop` before starting/reusing a resident service. Do not send mixed-language text to the legacy checkpoint. The old cache is preserved.
3. If the bilingual model or runtime is missing, explain that setup will download the new acoustic model, its matching 16 kHz vocoder and any missing dependencies. Commercial rights for the exact checkpoint and training data have not been verified; use it for non-commercial testing unless separately cleared. Confirm non-commercial use and download authorization, then run `python3 scripts/tts.py setup --accept-noncommercial`. The prior Python installation is reused if compatible.
4. Generate a WAV from the user's original text:
   - Preserve all words, spelling, capitalization, punctuation, English acronyms, identifiers and names exactly. Pass the original input to the model; do not translate English, convert it to Chinese phonetic approximations, skip unfamiliar words, expand acronyms, insert spaces, or silently replace terms.
   - Use UTF-8 input files for arbitrary text: `python3 scripts/tts.py speak --text-file /path/input.txt --output /path/output.wav`.
   - For a fixed benign mixed-language example: `python3 scripts/tts.py speak --text "你好，欢迎体验 local voice assistant。" --output speech.wav`.
   - If the user reports a mispronunciation, first test the term as supplied and distinguish a model pronunciation limitation from a text transformation. Only if the user explicitly approves a spoken form, use `--pronunciation-file` with their provided literal JSON term-to-spoken-form mappings. Never create mappings or phonetic substitutions on the user's behalf without permission. See [pronunciation overrides](references/platforms.md#pronunciation-overrides).
   - Use `--speed 1.0` for normal speech or adjust 0.7–1.4 as requested. Avoid arbitrary user text in shell code. For long documents, split at sentence boundaries into chunks of at most 3,000 characters without changing wording.
   - For explicit local playback, add `--play`. Do not play automatically if the user only requested a file.
5. For repeated requests, offer optional model residency: `python3 scripts/tts.py start --threads 4 --idle-timeout 600` after user authorization for a background process. Subsequent `speak` commands reuse only the authenticated bilingual service. It listens on 127.0.0.1 with a random bearer token and exits after 10 minutes idle by default. `status` checks it; `stop` gracefully shuts down either legacy or current service. Do not start it for one-off files. The foreground `serve` command is suitable for an agent managing process lifetime.
6. For speed or resource measurements, run `python3 scripts/tts.py bench --threads 4` on the target machine. Report initialization, cold and warm synthesis, idle CPU and RSS, sampled peak RSS, RTF and hardware. CPU percent is process-wide; 100% means one fully utilized logical core.
7. Verify the actual output is a nonempty 16 kHz mono PCM WAV. Return the actual path and report errors honestly. A nonempty file alone does not establish that every word was pronounced correctly; listen or ask the user to verify when pronunciation matters.

All inference is local; initial setup alone uses the network. No cloud credentials, GPU, or voice cloning is required. The bilingual checkpoint has one fixed voice and uses eSpeak phonemization for English. Unusual names, acronyms and code identifiers may still be imperfect; never claim universal correct pronunciation. The skill produces complete WAVs, not streamed chunks. Remote agents need an authorized local execution bridge to use the user's physical computer. Do not bypass sandbox or execution approvals.
