# Matcha TTS Skill

让你的 AI Agent 在本地离线朗读中文，并生成 WAV 音频。无需 API Key，也无需独立显卡。

## 音色和语言

- 音色：固定的温柔女声，只有这一种音色。
- 语言：适合朗读中文，也能读出中文里夹杂的英文单词，比如 API、Python、GitHub。

## 安装

```sh
npx skills add fenfenxu/matcha-tts-skill -g
```

按提示选择你使用的 Agent 即可。

## 使用

直接对 Agent 说：

> 用 local-matcha-tts 朗读下面的文字，生成 WAV 文件。
>
> 今天我们用 Python 写一个小工具，通过 API 获取天气信息。

## 首次使用

上面的安装命令只安装 skill 本身。第一次朗读时，还需要联网下载模型：

1. Agent 会先询问你是否同意下载，并确认用于非商用测试。
2. 同意后，它会安装 Python 依赖，再从 GitHub 下载约 130 MB 的模型文件。
3. 下载模型时没有进度提示，Agent 可能几分钟都没有新输出，这是正常现象，请耐心等待。具体耗时取决于网络速度。
4. 安装完成后，Agent 会接着生成音频。

这一步只需要做一次，之后就可以离线使用。如果下载失败或被中断，重新让 Agent 朗读即可再次安装。

## 注意事项

- 需要 Python 3.11 或 3.12，建议预留 1 GB 磁盘空间。
- Agent 需要能在你的电脑上运行命令。
- 模型目前仅供非商用测试。

## 许可

本项目代码和说明采用 [MIT](LICENSE) 许可。模型和第三方组件的使用条件见[上游来源](local-matcha-tts/references/platforms.md#upstream-sources)。

想参与开发，请看[开发说明](DEVELOPMENT.md)。
