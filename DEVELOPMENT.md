# 开发说明

本项目基于 [Sherpa-ONNX](https://github.com/k2-fsa/sherpa-onnx) 和中英双语 [Matcha 模型](https://huggingface.co/csukuangfj/matcha-icefall-zh-en)。输出为 16 kHz、16 位、单声道 PCM WAV。每次调用从磁盘加载模型，生成后退出。

## 目录结构

- `local-matcha-tts/`：可分发的 skill。`SKILL.md` 是给 Agent 的指令，`scripts/tts.py` 是命令行实现，`references/platforms.md` 记录平台要求、数据目录和命令说明。
- `examples/`：示例文本。
- `tests/`：命令行测试。

## 项目级 skill 入口

`.agents/skills/local-matcha-tts` 是指向 `local-matcha-tts/` 的软链接，方便在仓库内直接调试。如果 Git 禁用了软链接，克隆后该入口会变成普通文本文件。macOS 或 Linux 上可以只为该仓库启用软链接：

```sh
git clone -c core.symlinks=true https://github.com/fenfenxu/matcha-tts-skill.git
```

## 手动运行

Windows x64 请把 `python3` 换成 `py -3.12`。

```sh
cd local-matcha-tts
python3 scripts/tts.py doctor
python3 scripts/tts.py setup --accept-noncommercial
python3 scripts/tts.py speak --text-file ../examples/voice-assistant.txt --play
python3 scripts/tts.py history --limit 5
python3 scripts/tts.py bench --threads 4
```

`setup` 只在首次安装时需要，并且仅用于已授权的非商用测试。更多参数见[命令说明](local-matcha-tts/references/platforms.md#commands)。

## 测试

在仓库根目录运行。常规测试无需安装模型。真机测试使用临时目录，复用缓存的测试需要能创建符号链接。

```sh
python3 -m unittest discover -s tests -v
# 以下为 macOS 示例，复用已安装的模型
MATCHA_TEST_DATA="$HOME/Library/Application Support/local-matcha-tts" python3 -m unittest discover -s tests -v
# 在临时目录重新下载并安装模型，仅用于已授权的非商用测试
MATCHA_TEST_INSTALL=1 python3 -m unittest discover -s tests -k CleanInstall -v
```

## 从旧版升级

已有双语模型和音频可以直接复用。旧的模式设置会被忽略。以前的命令如果包含 `--mode` 或 `--cold`，删除这些参数即可。旧版若还有进程在运行，可先用旧版脚本执行 `stop`。
