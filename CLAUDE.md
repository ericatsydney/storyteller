# storyteller 工作规则

规格：`docs/superpowers/specs/2026-11-15-idea-to-video-design.md`
进度：`docs/progress.md`

## 写稿

- 用户的原话存进 `brief.md`，按用户的讲述顺序写 `script.json`，总长约 500–560 字。
- 人物、数据和引言先核实再写，并在 `sources` 里附链接。二手来源要注明。
- 每句最多两行，每行 14 个字。需要指定换行位置时用 `\n`。读音不对时用 `say`。
- 不生成真人的仿真形象。插画里不放文字，文字交给图解。
- 写完运行 `check`，把 `script.md` 给用户审。**用户确认后才 `build`。**
- 正式 `build` 会消耗 ChatGPT 生图额度，先告诉用户要生成几张。

## 密钥

密钥只放在 `~/.config/storyteller/.env`，不读取、不显示其内容。

## 验证

```
python -m unittest discover -s tests -t .
python -m storyteller doctor
gitleaks dir . --no-banner
```

未经用户要求，不提交、不推送。
