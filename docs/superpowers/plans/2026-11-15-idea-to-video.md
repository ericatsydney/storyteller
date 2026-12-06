# 实施计划：讲解思路 → 竖屏视频

规格：`docs/superpowers/specs/2026-11-15-idea-to-video-design.md`
规则：先看到测试失败，再写代码；未经用户要求不提交。

## 验证命令

| 检查 | 命令 | 预期 |
|---|---|---|
| 测试 | `python -m unittest discover -s tests -t .` | 全部通过 |
| 环境 | `python -m storyteller doctor` | 全部 OK |
| 密钥扫描 | `gitleaks dir . --no-banner`；有提交后再加 `gitleaks detect --source . --no-banner` | 无发现 |
| 试跑 | `python -m storyteller build videos/001-first-principles --draft` | 输出 `draft.mp4` |

## 任务 0：准备环境

- 经用户同意后运行 `winget install Gyan.FFmpeg`，确认 `ffmpeg` 和 `ffprobe` 可用。
- 新建 `.gitignore`（`.env*`、`__pycache__/`、`videos/*/assets/`、`videos/*/*.mp4`、`videos/*/cover.png`）、`CLAUDE.md`、`README.md`。
- 用 `genimg` 试生成一张 9:16 插画，确认比例和画风。

## 任务 1：第一支稿子

文件：`videos/001-first-principles/brief.md`、`script.json`、`post.md`

- 核实亚里士多德的原始说法、马斯克的公开表述和火箭成本数据，记录来源。
- 写出约 500–560 字的分镜稿，**交用户审稿**。此任务不依赖代码，可与任务 2–4 同时进行。

## 任务 2：读取和检查稿子

文件：`storyteller/script.py`、`tests/test_script.py`

先写测试：合格稿子通过；超过 28 字、空分镜、未知画面类型、引用不存在的来源分别报错并指出位置；时长估算正确。

## 任务 3：配音

文件：`storyteller/config.py`、`storyteller/voice.py`、`tests/test_voice.py`

先写测试（模拟网络请求）：
- 环境变量优先于密钥文件；缺少密钥或区域格式不对时报错，且错误信息不含密钥。
- 文字中的 `&`、`<` 在 SSML 中正确转义；有 `say` 时用它配音。
- 相同内容使用缓存；改动一句只请求一次。
- 429 会重试，401 不重试。

## 任务 4：画面

文件：`storyteller/visuals.py`、`storyteller/images.py`、`tests/test_visuals.py`、`tests/test_images.py`

先写测试：
- 四种图解输出 1080×1920，文字不超出边界，`show` 控制显示项数。
- 字幕按 14 字换行，标点不出现在行首。
- 插画命令参数正确；已有缓存不再调用；比例不符时裁切；`--draft` 不调用 `genimg`。

## 任务 5：合成

文件：`storyteller/render.py`、`tests/test_render.py`

先写测试：
- 50 句不同时长的配音累计后，音画误差不超过一帧。
- 用占位素材合成短片，用 `ffprobe` 核对尺寸、帧率、编码和时长。
- FFmpeg 失败时显示错误末尾，且不留下 `final.mp4`。

## 任务 6：命令行

文件：`storyteller/__main__.py`、`tests/test_cli.py`

先写测试：`doctor`、`check`、`build` 的正常和失败情况；稿子不合格时 `build` 不产生任何网络请求或生图。

## 任务 7：验收

1. 运行全部验证命令。
2. 用户确认稿子后先跑 `--draft`，检查节奏和字幕同步。
3. 告知用户需要生成的插画数量，确认后正式 `build`。
4. 抽取各分镜画面检查错字和溢出，并逐条核对规格第 9 节。
5. 对工作区改动做代码审查，修复 Critical 和 Important 问题后重新验证。
6. 把成片发给用户，更新 `docs/progress.md`。
