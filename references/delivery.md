# 一次改稿怎么走到交片

## 创作者只需做选择

问一句、写一段就直接交稿。已经在剪、录音、交接或准备花钱时，助手整理工程。优先沿用用户原稿和文件名，缺少版本就从当前材料建立基线，说明无法追溯此前改动。只要变更建议时不要生成交付包。

1. 先给最小修改。改词时保留原话、试读时长、谁在说和嘴是否入画。改揭晓位置时区分观众与场内人物。镜头变短时检查跨切点的声音和文字，允许有意错位。
2. 用 `impact` 的 `changed` 与 `timeline_changed` 确定直接改动，`review` 按原文、镜号、时码翻成“要改、待查、可先留”。同一镜的多条提醒合并。`impacted` 只记录显式依赖，`unaffected` 只说明已登记关系未命中。覆盖不全时注明未知。
3. 逐字字幕有旧词就按批准的原句更新。意译或双语字幕单独核对。语义不变也要实读核时。没有录音就说待录，听过才判断能否沿用。只变外挂字幕且原声画可沿用时先用 `subtitles` 单独导出。
4. 需要交片时，向用户呈现剩余决定，确认采用之后再执行确认操作。已变更且沿用旧批准标志的对象，在启用 delivery 的工程里保存时自动改为未批准。整版确认与单项批准分开。待办令牌只防止用错版本，无法证明人已看片。

## 由助手维护的最少数据

复制[人物戏](../examples/turning-point.json)或[家书](../examples/letter.json)的相关部分。以下字段按需使用。

| 要追踪的关系 | 怎样记录 |
|---|---|
| 事实与后文 | 用 `depends` 指向上游字段。事实可另填 `anchors`，取有辨识度的旧文短语。更改事实时搜索其他正文的原样残留。改写、同义词和隐喻需人工检查 |
| 对白与制品 | 在字幕、录音条目和配音时间线行上写 `line` 指向 dialogue ID。画面出现口型时给对应 shot 或 issue 加同一 `line`。画外音不用虚构口型检查。`line` 是关联标记，跨集传播仍写 `depends` |
| 字幕与声音 | 逐字字幕加 `verbatim: true`，意译省略或设 false。需检查切点的 subtitle、audio 写整数 `start_ms`、`end_ms` |
| 交付目标 | 顶层 `delivery` 例 `{"audio":"dialogue","subtitles":true}`。dialogue 按每句核对 audio-dialogue 轨或其分轨的 line，明确不录的对白可设 `omit_audio: true`。required 只要求有声，silent 要求无音轨。subtitles 表示是否交外挂字幕。旧项目无此字段时仍可保存和粗剪 |

## 助手操作顺序

### 从分镜草稿接到实片

[分镜转换](10-project-tools.md)产生的画面、声音都只是时段，普通`audio`占位也没有录音。保留原草稿，按实片替换。要求逐句对白交付时，把每个占位换成带真实路径的`audio-dialogue`或`audio-dialogue-角色代号`轨道行，保留对应`line`和`shot`。同一人说两句也要分别关联。普通的音乐或环境声轨不能代替它。角色代号使用英文字母、数字、下划线或短横线。原片自带的对白也要明确引用声音，防止一份原声叠两遍。

先拿到录音的实际入出点，再对齐配音条目、时间线、字幕和口型。原定2秒只够放一半时，可以切到听者继续听，不能把源文件的前2秒算成完整录音。已批准的例外单独说明。检查授权和委托范围后再准备确认快照，另存用户可带走的交付清单，不将内部工程直接当客户包。相关决定见[委托与返修](commission.md)。

### 交付约定随项目保存

- 开启字幕时默认每句对白都要关联字幕。两句合译可在同一 subtitle 中写 `"lines":["D1","D2"]`，不再同时写 line，不开逐字校验。单句故意不打字幕，在该 dialogue 写 `subtitle_exemption` 及原因。只要重点字幕时在 delivery 写 `"subtitle_scope":"selected"`。旧工程若缺关联，先补关系或核实是否确实只要部分字幕。
- 在 delivery 同时写 width、height 可选横屏、竖屏、方形画布，两边均须为 16–4096 的偶数，保持素材显示比例，必要时补边。未设置默认 540×960。输出固定 25fps，其他帧率交剪辑器。handoff 的 context 会保留原始来源、创作选择和其他顶层数据，给外部协作者前核对敏感信息。
- 新协作项目建议在 delivery 启用 `"item_review":true`。有待办时，助手把实际决定写成文件，键为 review 返回的每个 id，如 `{"T2":{"action":"fixed","why":"字幕已按批准原句更新"},"S1":{"action":"keep","why":"保留音先画后的转场"}}`。confirm 时加 `--decisions 决定.json` 和当前令牌。未解决的项目留在草稿，不代替用户认可。最终确认的记录跟版本保存在 SQLite。旧版未启用逐项检查时可沿用令牌确认。切勿使用同一批空泛理由批量关闭。
- `python scripts/project.py resume project.sqlite` 读确认版、最近草稿版本号与该次逐项决定。加 `--version 2` 可查历史版本，历史快照未必被确认。不要用 review 的空列表替代历史记录。没有确认版时先 show 查看草稿。

在项目工作目录中运行，以下 scripts 路径换成 Skill 的真实路径。例中假设数据库原先为第 1 版，实际使用刚读到的版本号。相对路径工程的快照保存在原目录。每次换用未占用的输出名。

```text
python scripts/project.py impact before.json edited.json
python scripts/release.py pin edited.json pinned.json
python scripts/project.py save project.sqlite pinned.json --expected 1
python scripts/project.py review project.sqlite
```

先补齐真实媒体。pin 重新计算当前文件的指纹，必须先核对替换是否有意。review 比较最后确认版和当前草稿。若改动需要修正，另存新稿再复查。用户确认采用且已逐项处理时才用返回的 token。无待办可省略 --reviewed。

```text
python scripts/project.py confirm project.sqlite --expected 2 --reviewed TOKEN
python scripts/project.py show project.sqlite --confirmed --output checked.json
python scripts/release.py deliver project.sqlite checked.json review-cut --expected 2
```

deliver 需要本地 FFmpeg、FFprobe。按确认快照校验指纹，在临时目录中用副本渲染，核对画幅、轨道和时长，输出 cut.mp4、可选 cut.srt 和 manifest.json。仅用于交付前审看。原片留在内部，未自动上传或发布。若要求其他帧率，先交接时间线给剪辑器。旧 `preview.py --final` 仍只负责拒绝占位与可见缺口。

需要声音时，导出会解码检查整轨数字静音并记录峰值。微弱噪声、音乐盖对白、缺少半句台词仍需试听。交付后抽查切点、全片听对白、用目标播放器加载字幕，确认许可和渠道规格。脚本无法证明音轨里说的是正确台词，也无法判断表演、节奏和翻译质量。没有实际看过就保留“待审片”。
