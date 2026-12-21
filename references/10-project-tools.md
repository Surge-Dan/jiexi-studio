# 本地项目、影响检查与试剪工具

使用 Python 3.9+。将用户项目放在获准写入的路径，脚本路径指向本 Skill 的目录。仅做一句台词或一个提示词时直接答。

## 从分镜建工程

创作者要保留分镜继续制作时，助手把已写好的单场内容排成[夜归示例](../examples/door.md)的Markdown表，直接运行`python scripts/scene.py board.md draft.json`。标题为场名，每行一个稳定镜号，秒数最多三位小数。素材按“、”分开，同名共用，版本不同要写明。无对白留空，不用横线代替台词。最后一列可整体省略，有值时是相对该镜头的起止秒数。原文竖线写成`\|`。

按原句建立说话人、对白、逐字字幕、配音占位和镜头依赖。未给对白秒段时暂按整镜计时，助手需在交接时提示校时。用`python scripts/project.py subtitles draft.json draft.srt`可另出字幕。无实片时仍是占位项目，别报告成片。保存和确认按下表分开做。

只用它新建单场草稿。多句重叠、画外音跨镜或已有工程时，直接沿用原项目和下方多轨格式，别为套表格切断台词。用户要求局部修改时保留原ID和媒体路径，另存新稿，再比较影响。没有Python权限时交同一张分镜表即可。

## 项目字段

练习一次局部改稿，可把[柜台原稿](../examples/counter.md)和[改后分镜](../examples/counter-revision.md)分别转成两个新工程，再用下方的`impact`比较。两份示例都没有真实媒体，改的是第三镜台词。核对时应该看到对白、录音、字幕和同一镜头的口型提醒，其他镜头时码保持不变。实际工程已经绑定实片时，直接在工程副本上改，避免丢失路径。

- 项目 JSON 使用 `title` 和 `items`。对象使用稳定的 `id` 和 `kind`。kind 可用 episode、scene、fact、character、asset、shot、dialogue、subtitle、audio、candidate、edit、job、issue。
- 每个对象可附正文、源位置、模型和计费、`approved` 布尔值及其他必要字段。被确认的决定才标为批准。
- 子对象 `depends` 为依赖列表。例如 `[{"id":"F02","fields":["text"]}]` 表示读取上游事实的 text。省略 fields 表示依赖该完整对象。实际使用的字幕、镜头、成片和作业都可登记。关联不全时，报告待查范围，项目级字段或时间线变更要单独核对。
- 可选 `timeline`。每行包含已有 shot ID、track、start_ms、end_ms、可选 path、source_ms、duration_ms。画面轨为 video，声音轨为 audio 或 audio-角色名的 ASCII 标识。重叠的声音用不同轨道；同轨不重叠。时间均为整数毫秒。相对路径以项目 JSON 所在目录计算，另建议记录素材来源和使用许可。无 path 的行表示占位。

## 操作

| 命令 | 用途 |
|---|---|
| `python scripts/project.py validate project.json` | 检查对象、引用、循环依赖、时间范围和同轨重叠。 |
| `python scripts/project.py handoff project.json --ffmpeg` | 返回文件状态，用 FFmpeg 核对实际范围是否可解码。也可用 `--ffmpeg 可执行文件`。省略该项时只检查存在性和已有指纹。 |
| `python scripts/project.py save project.sqlite project.json --expected 0` | 首次保存。后续用实际读取到的版本号作为 expected。版本冲突时重新读取并核对改动。 |
| `python scripts/project.py confirm project.sqlite --expected 1` | 仅在用户确认采用第 1 版时，将仍处于最新的第 1 版设为确认版。保存新草稿不会改变此指针。 |
| `python scripts/project.py show project.sqlite --confirmed --output confirmed.json` | 单独读取确认版。早期工程首次显式确认前没有确认版。输出文件放在原工程目录可沿用相对媒体路径。 |
| `python scripts/project.py show project.sqlite --version 1 --output old.json` | 读历史快照并导出到新文件。保留项目相对路径时放在同一目录。省略 version 读最新版。回退时以现版本为 expected，把旧快照保存为新版本。 |
| `python scripts/project.py impact old.json proposed.json` | 提交前比较被编辑对象、依赖影响、未命中的对象、项目字段与时间线。实际复用仍核对源片和覆盖情况。 |
| `python scripts/preview.py project.json preview.mp4` | 使用本地 FFmpeg 拼出粗剪，默认 540×960，25 帧每秒。也可通过 `--ffmpeg` 明确选择；`--width`、`--height` 设置画布。 |
| `python scripts/preview.py confirmed.json cut.mp4 --final` | 执行渲染时拒绝占位行和可见空档。该技术检查之外，还要审看完整作品、音轨和授权。 |
| `python scripts/project.py subtitles confirmed.json cut.srt` | 将带 `start_ms`、`end_ms` 和 `text` 的 subtitle 条目导出 SRT，拒绝超出时轴或重叠的条目。外挂字幕可在播放器或编辑器中载入。 |
| `python scripts/project.py freeze confirmed.json timeline.zip` | 复制该 JSON 引用的时间线媒体并记录 SHA-256，输出可搬运的压缩包。解压后以包内 `project.json` 为入口。 |

可复制[人物转折分析](../examples/turning-point.json)到工作区。正式交片、改稿复查和逐字字幕关联按[改稿与交片](delivery.md)执行。命令中的 scripts 路径按实际安装位置使用。

预览会标出画面空缺和音频占位。需要视频原声时，在音频轨引用同一源片的对应范围。输出为新 MP4，非 Windows 系统的输出卷需支持硬链接。缺 FFmpeg 或编解码器时使用交接表。交接中的 `present_unchecked` 表示文件存在，`verified_bytes` 表示与冻结指纹匹配，只有解码检查通过才额外出现 `decodable: true`。

画面以25fps对齐切点，并保留源素材的显示比例。长时间线会把滤镜设置单独写进临时文件。Windows上如果光是素材路径就超出启动限制，可缩短路径或按场次出粗剪。

确认版本保存 JSON 和路径。要保住该时刻的媒体字节，应在其仍可用时另外执行 freeze。冻结包复制时间线引用的文件。条目正文中的路径、资产库未采用的文件、SRT 和 MP4 需要按交付范围另外整理；项目 JSON 会随包保留，分享前检查其中的说明和隐私信息。返工单里的 `unaffected` 仅指已登记关系未命中，可复用情况仍需看片判断。

自动生成作业如由宿主或已有适配器执行，保存供应商作业 ID 和对应版本。响应中断时先查状态，避免重复扣费。过期版本的结果仍可留作候选，交用户决定是否采用。无已连通端点时只交手动制作包。
