# 实施计划：用现成录像做竖屏短视频

规格：`docs/superpowers/specs/2026-12-06-footage-video-design.md`
规则：先看到测试失败，再写代码；未经用户要求不提交。

## 验证命令

| 检查 | 命令 | 预期 |
|---|---|---|
| 测试 | `python -m unittest discover -s tests -t .` | 全部通过 |
| 环境 | `python -m storyteller doctor` | 全部 OK |
| 旧稿不受影响 | `python -m storyteller check videos/001-first-principles` | 与改动前输出相同 |
| 新稿 | `python -m storyteller check videos/002-gp02` | 没有问题 |
| 试片 | `python -m storyteller build videos/002-gp02 --draft` | 12 秒 `draft.mp4`，打印用时 |
| 成片 | `python -m storyteller build videos/002-gp02` | `final.mp4`，ffprobe 核对规格 |
| 密钥扫描 | `gitleaks dir . --no-banner` | 无发现 |

开始前先记下 `check videos/001-first-principles` 的输出，作为对照。

## 任务 1：稿子格式（`storyteller/script.py`、`tests/test_script.py`）

1. 写失败测试：
   - 有 `footage` 时，分镜缺 `at`、`at` 不递增、`at` 为负、分镜带 `visual` → 各报一条问题；
   - `footage.path` 缺失 → 报问题；`cover_at` 不是数字 → 报问题；
   - 有 `footage` 时不要求 `style`；没有 `footage` 时仍要求；
   - 现有稿子的测试不改动、仍通过。
2. 在 `validate` 里加 `footage` 分支，实现到测试通过。
3. 加 `scene_seconds(lines, rate)`：按 4.7 字/秒和停顿规则估算一个分镜的长度，供 `check` 用。先写测试。

## 任务 2：录像合成（新文件 `storyteller/footage.py`、`tests/test_footage.py`）

1. `probe(path)`：用 ffprobe 读长度，失败抛 `RenderError("读不出录像长度…")`。测试：不存在的文件。
2. `anchored_timeline(scenes, lengths)`：返回每句开始的采样位置。测试：首句从 `at` 开始；同分镜各句按 `render._pause` 接续；撞上下一个 `at` 或录像结尾 → `RenderError`，信息含分镜号和超出秒数。
3. `caption_windows(cues, lengths, total)`：每句字幕的 (开始, 结束) 秒数。测试：到下一句开始或念完后 0.5 秒，取较早者。
4. `command(...)`：组装 FFmpeg 参数（模糊背景、依次 overlay、头尾淡入淡出、`-map` 只取旁白、`-t` 截断试片）。测试：解析参数，核对每个 `between(t,a,b)`、没有 `0:a` 映射、试片时有 `-t 12`。
5. `video(data, wavs, out, seconds=None)`：写旁白 WAV 和字幕 PNG 到临时目录，执行命令，`.part` 成功才替换。把 `render.encode` 里运行 FFmpeg、读日志的部分抽成共用函数，两边都用，先跑现有渲染测试确认没变。
6. 集成测试：用 `testsrc` + `sine` 生成 3 秒 1920×1080 带声小片，合成后用 ffprobe 核对 1080×1920、长度、只有一条音轨。

## 任务 3：命令行（`storyteller/__main__.py`、`tests/test_cli.py`）

1. 写失败测试：录像稿 `check` 输出不含目标时长提示、显示“录像 N 秒起”；估算撞车时列为问题；`build --draft` 调用合成时 `seconds=12`。
2. `load_checked` 遇到 `footage` 时跳过图解检查，调用 `probe` 检查 `at` 不超出录像，并用估算检查撞车。
3. `describe`、`write_readable` 支持录像分镜。
4. `build` 走录像分支：配音 → `footage.video` → 封面取 `cover_at` 秒的截图加标题 → `post.md`。`--draft` 打印用时和按比例估算的整片用时。

## 任务 4：第一支录像稿（`videos/002-gp02/script.json`）

1. 把已审的 `draft.md` 转成 `script.json`：分镜 `at` 先用估计值，读音写进 `say`，来源写进 `sources`。
2. 写发布文案 `post`（标题不超过 20 字），**交用户审**。
3. 抽 13–26 秒逐秒截图，确认镜头到腰部的准确秒数，调整 `at`。
4. `check` 通过后删除 `draft.md`（内容已进 `script.json` 和自动生成的 `script.md`）。

## 任务 5：试片、成片和验收

1. 跑全部验证命令。
2. `build --draft`，把试片和截图给用户看，确认布局和字幕位置。
3. 用户确认后 `build`，用 ffprobe 核对规格，抽几帧截图核对字幕时间。
4. 代码审查（code-review 技能），修完重要问题后重跑测试。
5. 更新 `docs/progress.md` 和 `README.md`（录像稿的写法）。

## 风险

- **合成慢**：HEVC 1080p 解码加 1080×1920 编码，在 i5-3470S 上可能要几分钟。试片会报估计用时；太慢时把 `libx264` 预设从 `medium` 改为 `faster`。
- **Drive 文件只在云端**：首次读取要等下载 140 MB。
