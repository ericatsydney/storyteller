# storyteller

把讲解思路变成约 2 分钟的普通话竖屏知识视频。

## 制作一支视频

1. 把思路告诉 Claude Code，它会核实资料，写出 `videos/<编号>-<名称>/script.json`。
2. 检查稿子，并生成方便阅读的 `script.md`：

   ```
   python -m storyteller check videos/001-first-principles
   ```

3. 审定稿子后，先用占位图看节奏，再生成正式版：

   ```
   python -m storyteller build videos/001-first-principles --draft
   python -m storyteller build videos/001-first-principles
   ```

4. 上传 `final.mp4` 和 `cover.png`，文案在 `post.md`。

改稿后重新 `build`，只会重做改动过的配音和插画。

## 用现成录像做短视频

在 `script.json` 加 `footage`，每个分镜写 `at`（从录像第几秒开始念），不写 `visual`，也不需要 `style`：

```json
"footage": {"path": "J:/My Drive/rednote/IMG_1946.MOV", "cover_at": 80},
"scenes": [{"at": 13, "lines": [{"text": "……"}]}]
```

横屏录像会转成竖屏：完整画面放在正中，上下用模糊画面填满；去掉原声，只留旁白。
`check` 会估算每段能否在下一个 `at` 之前念完；`build --draft` 只合成前 12 秒，并估计整片要多久。
例子：`videos/002-gp02`。

## 准备

需要 Python 3.12 以上、Pillow、FFmpeg（`winget install Gyan.FFmpeg`）和 ai-env 里的 `genimg`。
Azure 语音密钥放在 `~/.config/storyteller/.env`：

```
AZURE_SPEECH_KEY=
AZURE_SPEECH_REGION=
```

用 `python -m storyteller doctor` 检查是否齐全。
