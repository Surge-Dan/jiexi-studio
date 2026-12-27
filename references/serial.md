# 接续一部戏

助手按用户给的样本和已确认作品整理资料。无需创作者写数据。单次模仿或改一句时直接读稿，不建库。系列另用一个SQLite库，按作者和作品分开，影音工程继续用原库。

初次参考[样本格式](../evals/serial/seed.json)整理title、author、samples、choices。样本注明出处、原文和accepted、pending或rejected，只从作者明确采用的样本统计，以“角色名：台词”逐行，动作独占一行。选择记录who、rule、source、decision（keep、avoid、pending），单集例外加episode。先让具体字词、节奏和动作决定声音，不复印例句。写入工作目录，保留原稿私密性。以下命令均由助手执行，路径按安装位置调整。

1. `python scripts/serial.py init show.sqlite seed.json`产生首个草稿。仅在用户认可时用`python scripts/project.py confirm show.sqlite --expected 1`。后续确认同理，用返回的draft号。未确认时不继承。
2. `python scripts/serial.py next show.sqlite`从确认版获取前情、角色已知、未兑现线索、来源集和当集笔法。先从角色立场想他凭什么这么说。观众知道不等于角色知道，猜错或撒谎可写进summary但不要写成已知真相。写完一场只交正文。
3. 内部另存单集JSON。必需episode（从1连续）、text（正文）、summary（本集改变和仍未解决的问题）。causes列直接前因集号。before和set是开场依赖、收场变更，按稳定键和精确文本记录，如“原件持有人”。uses列本集开场就用到的“角色@事实”。learn将新获得的“角色@事实”映射到具体来源；同集才发现的内容放learn并另查先后。plant把伏笔名映射到detail与due（预计回收集号），pay把同一名称映射到实际改变的结果。无需字段可省略。未确认决定不入账。
4. `python scripts/serial.py check show.sqlite ep.json`试算。核对正文与声明是否一致，消除无意穿帮。风格偏离或逾期只提醒，保留有理由的例外。`python scripts/serial.py draft show.sqlite ep.json --expected 版本号`按based_on写草稿。没有授权不代替作者确认。每次写后再读下一集。

## 切换对话、更新作者习惯和改前文

先对一下两端的动作。递出去和对方接住不同，撕掉底页不会让上页同时消失。涉及不同副本、登记簿或物件正反面时分别命名。上集若把钥匙交给甲，本集乙开门就得先有一次交还。剧情有意误导观众时分开记真相与人物猜想。伏笔兑现靠一个决定改变，不能靠结尾临时增加先前从未可见的证据。

发现未确认草稿时先核对版本。要继续修改这份草稿，用project.py show读取并按原版号另存。只有明确要求放弃当前方向，才在draft、feedback或replace中保留`--expected 确认版号`并加`--supersede 最新草稿号`从确认版另起稿。旧稿保留在历史里。

续写时先看上一集末尾原句last_beats和动作摘录check_props，把会改变下一场的动作变成明确状态。例如昨天撕碎的纸今天只能拿碎片来拼。摘录是关键词提示，不能证明物件现在属于谁。有疑问回看原文。`next show.sqlite --episode 5`只回放前四集事件，作者偏好仍用当前确认版。要复原当时偏好查对应历史快照。长篇可重复加`--focus 陆淮 --focus 箱钥`收窄检索，临期伏笔仍显示，omitted说明省略量。未显示不代表不存在。全量检查不受筛选影响。

作者纠正了口吻，先在当前场改好。只要求改一次不记长期偏好。作者决定沿用后，`python scripts/serial.py feedback show.sqlite update.json --expected 版本号`另存草稿。文件填原title、author及要追加的samples或choices。样本按source替换，同一来源改为rejected会撤销该样本的统计。用不同来源名保留两段。偏好按who和rule识别，单集高于通用，最近明确决定优先。avoid可加phrase提示原词复现。仅当作者明确允许当集改变说话节奏时加`"relax_voice":true`。取样文本和项目库留在工作区，导出前检查隐私。

统计的是每行发言去标点后的长度中位数、问句比例和重复开头。不要将人物都拧成相同句长。样本不足三句不报语气偏移。只依据样本约束选择，不把助手生成的正文自动回灌成作者样本。

改前文先用`python scripts/serial.py revise show.sqlite replacement.json`预演。传完整替换集。conflicts列出状态等硬矛盾，check_causes表示需要重读的因果下游。只修改文字也得确认有无语义变化。通过后可用`replace show.sqlite replacement.json --expected 版本号`保存草稿。多个集要同时修时在副本中同步修改serial.episodes和对应Serial编号的items，再校验保存。检查无法理解未登记的剧情、角色谎言或隐喻，交付前再读接缝。

## 接着写与修改确认稿

助手用`python scripts/route.py --db show.sqlite 接着写`按确认版定位。next默认约4800字符，保留冲突、到期及未来两集的伏笔，必要时会超出。omitted非零时，用具体物件或事实名再查。用`next show.sqlite --full`不带筛选可取全量。近期伏笔可能和当前角色无关，不能据此让角色提前知情。

check返回check_events时，把新增物件变化和原句核对。revise给出增删证据、涉及的后集和直接依赖状态的check_state。再读前后场，尤其核对代词、否定、谎话、画外声和被删掉的承诺。助手把实际变化写回set、learn等字段后重跑。程序只识别部分动作及同名事实，空结果不代表正文无误。

有正文复核项时，先用`python scripts/project.py review show.sqlite`，按任务id逐一记下action（fixed或keep）及why。确认时带该次--reviewed令牌和--decisions决定文件。不要把“待核实”标成已解决。新版本能读取旧库，旧程序不能读新连载快照，升级前保留副本。

## 从作者改稿中学习

revise的edit_candidates只是候选。作者明确选定长期偏好且修改稿已经确认后，将选中的一对放进feedback的edits数组，补唯一source和作者认可的why。比如原句“陆淮：我很担心。”改成“他悄悄往她手里塞了个暖炉。”，why写“陆淮担心时先替人办事”。反馈会核对采用句属于对应集。用同source的rejected样本可撤销。style.edits保留人物、两稿与理由，逐场找相似情境试写，再读台词是否合乎人物当下的处境。程序能提示旧句复现，不能判定近义改写或自动推断动机。

## 连续几场怎么接

当作者提供成对的取舍或中段反复时，助手把选择和原因交给story_choices.py。角色名、地点、道具不要从样稿搬进新故事。先看下一场承受哪笔代价，试两条短走向，用compare对照后才写正文。只给读者呈现有用的差别。

给每集加可选beats数组。每场记录move（同类动作沿用同名，如查证）、driver（推动者）、goal（具体所求）、turn（局面改变）、quote（正文中的直接证据），另选reveal（观众先知/同时揭晓/角色先知）、agency（独立选择/协助/旁观）、pace（加压/停顿/转向）。从确认稿和实质动作提取，缺资料不补猜。连续两场同一行动，优先考虑让此前只能配合的人做一件有代价的事。停顿也要改变关系或行动条件。

作者明确采用后，feedback的decisions数组每条写source、status（accepted或pending）、axis（reveal、agency或pace）、before、after、why、from和to（改前后该维度的标签数组，可跨多场）。同source可更正，withdraw撤销。who限定角色，after_move限定上场行动，默认全局。next用--cast逐个带上本场人物，读取story。compare接收以方案名为键的场次数组，暂不需要quote。程序比较已采用与舍弃的模式、重复动作、谁在做主和具体后果。读why核实场景是否适合，别按命中数量选稿，也不必场场反转。

把相同位置的改前和改后场次交给revise，decision_candidates会提取有正文依据的变化。与作者确认后再补source、why和适用范围，改为accepted写回。若只是换了标签、台词没改，或两种走向并非同一场的备选，不作为学习证据。跨集比较也检查上一集末场与候选开场的衔接。若作者想反常处理，先满足当前要求。

定稿前用check或revise看cut_review，再核对每场推动者是否真的改变了选择，观众在误会发生前到底看到了什么。程序仅按重复字串和已标动作提示，人物名和反复出现的意象也可能命中。涉及时间、空间、物件操作时，按演员顺序走一遍，写清初始条件、每一步与剩余量。两条方案都成立时，优先选动作容易读懂的那条。
