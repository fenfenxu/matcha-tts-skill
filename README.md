# Matcha TTS Skill

用一个固定音色在本地朗读中文、英文和中英混合文本。首次安装后可以离线合成，无需 API Key 或独立显卡。每次调用从磁盘加载模型，生成后退出。输出为 16 kHz、16 位、单声道 PCM WAV。

**Local Matcha TTS** is an offline Mandarin and English [Agent Skill](local-matcha-tts/SKILL.md) and Python CLI. It uses [Sherpa-ONNX](https://github.com/k2-fsa/sherpa-onnx) with the bilingual [Matcha checkpoint](https://huggingface.co/csukuangfj/matcha-icefall-zh-en). See the [English setup and CLI guide](local-matcha-tts/references/platforms.md).

## 快速试听

准备原生 64 位 Python 3.11 或 3.12。Apple Silicon 建议使用 arm64 Python。Windows x64 请把下方的 `python3` 换成 `py -3.12`。其他平台需要有对应的二进制依赖包。

```sh
git clone https://github.com/fenfenxu/matcha-tts-skill.git
cd matcha-tts-skill/local-matcha-tts
python3 scripts/tts.py doctor
```

`doctor` 只检查环境。如果是首次安装，先确认允许联网下载，且用途为非商用测试。模型和训练数据的商业授权尚未核实。

```sh
python3 scripts/tts.py setup --accept-noncommercial
python3 scripts/tts.py speak --text-file ../examples/voice-assistant.txt --play
```

安装程序会创建独立的 Python 环境，从 PyPI 安装依赖，从上游 GitHub Releases 下载声学模型、发音数据和 16 kHz 声码器。已就绪的安装可以直接复用。仅需音频文件时省略 `--play`，查看返回的 `output` 路径。

还可以试试 [AI 会议播客](examples/ai-podcast.txt) 和 [机器学习里的猫](examples/machine-learning.txt)。英文有口音，实测冠词 `a` 有时听起来像中文的“小”。脚本按原文传入，不自动音译。确实需要指定读法时可使用[自定义发音](local-matcha-tts/references/platforms.md#pronunciation-overrides)。

## 给 Agent 使用

将完整的 [local-matcha-tts](local-matcha-tts/) 目录复制到客户端的技能目录，保持文件夹名称不变。Codex 可使用 `~/.agents/skills/local-matcha-tts/`，Claude Code 可使用 `~/.claude/skills/local-matcha-tts/`。其他客户端见[安装说明](local-matcha-tts/references/platforms.md#skill-installation)。

在仓库内开发时，`.agents/skills/local-matcha-tts` 是指向源码的软链接。如果 Git 禁用了软链接，克隆后该入口会变成普通文本文件。上面的 CLI 和直接复制源码目录的安装方式都不受影响。macOS 或 Linux 用户如需项目级入口，可在首次克隆时只为该仓库启用软链接。

```sh
git clone -c core.symlinks=true https://github.com/fenfenxu/matcha-tts-skill.git
```

> 用 $local-matcha-tts 朗读下面的文字，保留原文里的英文，生成 WAV 文件。
>
> 今天的主题是 machine learning。How do computers learn from examples?

Agent 需要能在目标设备执行 Python 并访问数据目录。仅把技能上传至云端不会在个人电脑安装模型。

## 日常使用

模型和 Python 依赖只需安装一次。每次合成独立运行，退出后释放内存，不启动后台服务。

```sh
python3 scripts/tts.py speak --text "你好，AI。Hello, world!"
python3 scripts/tts.py speak --text-file passage.txt --output passage.wav
python3 scripts/tts.py history --limit 5
python3 scripts/tts.py bench --threads 4
```

从旧版升级时，已有双语模型和音频可以直接复用。旧的模式设置会被忽略。以前的命令如果包含 `--mode` 或 `--cold`，删除这些参数即可。旧版若还有进程在运行，可先用旧版脚本执行 `stop`。

## 文件和历史

| 系统 | 默认数据目录 |
| --- | --- |
| macOS | `~/Library/Application Support/local-matcha-tts/` |
| Windows | `%LOCALAPPDATA%\local-matcha-tts\` |
| Linux | `${XDG_DATA_HOME:-~/.local/share}/local-matcha-tts/` |

可用环境变量 `MATCHA_TTS_HOME` 指定其他可写的绝对路径。同一用户、同一数据目录下的多份技能共享模型、Python 环境和音频目录。

- `models/` 放声学模型、词典和声码器，`venv/` 放 Python 依赖。Apple Silicon 实测分别约 152 MiB 和 108 MiB，建议首次安装预留 1 GB 磁盘空间。
- `outputs/` 保存默认生成的 WAV，文件名包含时间和随机后缀。`python3 scripts/tts.py history --limit 10` 按修改时间列出最近文件。音频会保留到你移动或删除它。
- `--output /path/to/file.wav` 只写指定文件。目录外的文件不会出现在历史列表中。不会额外保存原文或建立朗读数据库。

## 测试

在仓库根目录运行。常规测试无需安装模型。真机测试使用临时目录，复用缓存的测试需要能创建符号链接。

```sh
python3 -m unittest discover -s tests -v
# 以下为 macOS 示例，复用已安装的模型
MATCHA_TEST_DATA="$HOME/Library/Application Support/local-matcha-tts" python3 -m unittest discover -s tests -v
# 在临时目录重新下载并安装模型，仅用于已授权的非商用测试
MATCHA_TEST_INSTALL=1 python3 -m unittest discover -s tests -k CleanInstall -v
```

## 许可

本项目的 Skill 代码和说明采用 [MIT](LICENSE) 许可。仓库不包含模型权重和声码器，第三方组件及数据的使用条件请单独核对[上游来源](local-matcha-tts/references/platforms.md#upstream-sources)。
