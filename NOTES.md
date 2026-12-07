# 控制台开发：交接

## ▶ 下一个会话从这里开始（2026-12-01）
**现在的状态**（2026-12-07 晚）：又做完三件（每个项目 6 个任务会话、版本存档、结束项目的流程），和 12-01 的试点反馈合成一版。**新 skill `16e7221d9e4f82ba71f0d9805c4b7d43a324bd666ad0a92a0274a74d0fa35685`（来自 3f692bd）等分发**，版本号已发给研究服务台，由它和新的全局规则（`~/desk/rules/CLAUDE.2026-12-02-draft.md`）一起给用户看对照、一起分发；6 台装的还是 9550b984…。95a64cf4 不再单独分发。控制台 12-07 21:30 重启，跑的是 3f692bd 的代码；boardrun 从 b62f2bf 之后没改，不用再发布。详见下面「12-07 的三件」和「试点反馈」。在这之前：「问题树、结论卡、图表、节点复核」四批都做完并**上线了**（2026-12-01）。
- 提交 62d488a…3d80c6f（测试 302 个全过）。远程 master 在 ba5cc49；之后的提交（3a9fb8b 起）还在本地，要用户运行 `bash ~/desk/tools/push-with-github-token.sh ~/gpu-board` 才推得上去。
- skill `9550b98415328754a3108d800b3a489048226e2fa6e6b08a4ae3bdfbce5d9837`（来自 3d80c6f）：用户 12-01 在这个对话里同意并运行了分发脚本；我逐台核对过 6 台（版本、每个文件对清单、skills 目录里只有它）。钩子、配置、crontab 没动。
- boardrun 已发布到共享盘（SOURCE.txt 写 f802824，内容和 3d80c6f 的 skill 里那份相同）。新运行的记录带 `boardrun: 2`。
- 控制台跑的是最新代码；a100 的 reconcile / dispatch 在分发后的那一轮正常跑过。
- atlas-agent-eval 那条「核心实验缺方案清单」，它的会话当天自己补上了。

### 还要跟的
1. **试点**：monitor-bench 补问题树和第一张结论卡。用户 2026-12-01 已经把要求转给它的项目会话，那边在做（先拆子问题给用户看，审查怎么补成运行记录也要先问用户）。这边不盯进度，等用户带着问题回来。它会碰到：审查的 25/42、0/50 只在文档里、没有运行记录；旧运行没有分子分母、没有指纹、每个只留 20 条样本。第一张卡多半要用户「照样确认」。试点里发现的问题回到这里改。
2. **全局规则**那句「汇报结果时，总体图表和具体数据都要呈现」由研究服务台起草。skill 里对应的原句在 `brief-and-map.md`：「汇报结果时，总体图表和具体数据都要给」。加了之后在 rules.md 补一条带「来源」的规矩。
3. `~/desk/CLAUDE.md` 里记的 skill 当前版本我改成了 9550b984…（分发是在这个对话里做的，研究服务台的对话不知道）。
4. monitor-bench 有 82 个旧运行的 `run.json` 在结束约 13 小时后被改过；旧记录不会被报，新运行（`boardrun: 2`）再这样改会被报。

### 12-07 的三件（都由研究服务台转来，用户在这个对话里选的方案；提交 cbd1fb7、d53f554、3f692bd，测试 336 个全过）
**测试要知道的**：规矩清单 R15、R32 引用了新全局规则的两句。新规则装到 a100 之前，直接跑 `tests/test_rules.py` 会报这两句找不到；用 `RESEARCH_BOARD_GLOBAL_RULES=$HOME/desk/rules/CLAUDE.2026-12-02-draft.md` 对着草稿核对（全套 336 个就是这样跑过的）。新规则分发后这个变量就不用了。
- **每个项目 6 个任务会话**（用户 12-02 定：不设所有项目合计的上限；选方案 A）。`boardtool.session_project`：会话名 `task-<项目>-<任务>` 里项目名和任务名都有连字符，所以先按任务卡对，卡不在了取能对上的最长项目名；认不出项目的会话不算进任何项目。`busy_in` 给一个项目的会话。`_check_start` 只比本项目；`dispatch` 遇到满的项目跳过、继续下一个（以前是合计满了整轮停）。处理回复的会话照旧算进本项目。配置项名字和默认值不变。研究服务台为了不卡住 monitor-bench 把 6 台配置临时调成了 24，上线时由它改回 6。
- **结束项目的流程**（起因：12-07 一个会话把「你先归档吧」当成归档项目，用延时的后台命令关了入口，同一入口下两个正在干活的对话一起断了）。`board entry-sessions`（`entry_sessions`、`entry_sessions_text`）：列出工作目录在本项目里（含 worktree）、还活着、不是本会话的对话，以及各自挂在哪张进行中的卡上；读不到会话列表时报错，不当成「没有别的对话」。`close-or-pause-project.md`：先分清是归档对话、存档版本还是结束项目，没明说「项目」就问；关入口前先看这条命令，有别的对话就写待办问用户；不在后台延时关。规矩 R35。研究服务台另外改了 `~/bin/rc-loop`（入口重启后一律回服务模式）、加了 `~/bin/rc-reattach`；skill 里没有提到这些的地方。
- **版本存档**（monitor-bench 从 v0 转到 v1 后提的；用户选：由用户在控制台点，文档可以自己写 `version` 和 `status: 过期`）。
  - `scripts/versions.py`（新，纯函数）：`version_of` 顺着已有的链接算一条记录属于哪个版本，`annotate` 在扫描时给文档、图解、支线、尝试、子问题、结论卡写上 `version`；`archived_versions(d)` 读 `d["version_marks"]`，去掉当前版本和不存在的版本。`projects.read_version_marks` 读 `marks.jsonl` 里带 `version` 的行。
  - 是否存档在每次请求时现算，不存进扫描结果：用户点完马上生效（`ProjectCache.reload` 多读一份 `version_marks`）。只有记录检查（`checks`）是扫描时算的，点完要等下一轮扫描（一分钟内）才少掉那两条。
  - `claims.stale_ids` 现在不含存档版本的卡，记录检查、事实包、首页「上次看过之后」、今天页都用它；卡上的过期原因（`c["stale"]`）照样留着。`question_states(…, archived=)` 多一种状态「存档」，有卡等确认或有异议时不盖掉。
  - `server.post_mark` 多认 `{"project", "version", "mark": "存档" | null}`，当前版本返回 409。
  - 页面：`archSet`、`isArch`、`archTag`（app.js）。文档页把存档版本的文档和 `status: 过期` 的文档折叠在列表最后（`details.fold`，带 id 所以刷新后保持展开），不算进未看；问题树、首页地图同样折叠；版本页有开关（按钮用 `data-vmark`，不能用 `data-mark`，那个是文档标记的处理）。`ensureDetail` 的重画条件加了 `archived_versions`，漏了它点完按钮页面不变。
  - 和给用户的签名不同的地方：`archived_versions` 的参数是扫描结果 `d`（要知道当前版本和有哪些版本），不是 `marks.jsonl` 的行；逻辑放在新文件 `versions.py`，`projects` 里转出同名函数。
  - 用 monitor-bench 记录的副本试过：29 篇文档里 12 篇算到 v0、17 篇算不出（要项目会话按篇标 `version` 或 `status`）；v0 存档后两张卡不再被提醒，记录检查从 2 条变 0 条，5 个子问题显示「存档」。真实项目里还没有人点存档。
  - 没做：实验页的流程图不折叠存档版本的节点（只在版本页有标记）；论文清单不跟版本。
- 测试夹具：`treefix.make_versioned`（v0 转 v1、确认过的卡过期了的项目）、`treefix.set_aside`。

### 试点反馈：做完了，和 12-07 的三件一起等分发（2026-12-01 晚）
原文：`/shared/ssd/dchen/monitor-bench/board/docs/2026-12-01-console-feedback.md`（10 条）。项目会话 monitor-bench2 发不了消息过来，用户让它写成文档；我用 SendMessage 回过它当时能答的几条。用户选了：小改动照建议做，第 6、7、8 条都选 A，第 3、5 条先放着；签名和关键测试用户确认过（「做吧」）。
- 提交 cc73e49（小改动）、62a74cf（数据集声明、补录）、b62f2bf（图跨测试集），测试 315 个全过，都只在本地（远程 master 在 ba5cc49）。
- skill 当时的版本是 95a64cf4…（来自 b62f2bf），**没有单独分发，已并进 16e7221d…**，下面这条分发命令作废；6 台装的还是 9550b984…。钩子、配置、crontab 不用动。分发命令：`bash ~/desk/rules/distribute-skill.sh b62f2bf 95a64cf4b405709aeede305614712fc924cd6734f9a48ce6c3f4a81ab25fe3a3 9550b98415328754a3108d800b3a489048226e2fa6e6b08a4ae3bdfbce5d9837 ~/desk/rules/research-board.config.json`，用户运行，之后逐台核对，并把 `~/desk/CLAUDE.md` 里记的版本改掉。
- 已经生效的：控制台 21:09 重启，跑的是新代码；boardrun 已发布到共享盘（SOURCE.txt 写 b62f2bf）。先发布 boardrun 再分发 skill 是有意的：新参数向后兼容，反过来的话文档会提到还不能用的参数。核对过：各台装的旧版记录检查读得了带 `datasets`、`backfill`、`samples_dropped` 的运行记录，不多报。
- 用 monitor-bench 记录的副本对照过改动前后：135 个运行，记录检查条数不变，卡 `sonnet-fa-label-share` 的七项检查和图上的数一样；「Sonnet 5.5」不再被报；页面上对照那格的标签是「correct50（对照）」。

做了什么：
- **名字**：`claims.known_names` 多给名字的后半截（以带字母的词开头、含数字）。「AUROC 0.91」照旧报；setup.json 里没有的名字照旧报。`one_line` 去掉反引号和加粗记号（列表、待办里没有东西渲染它们）；卡页标题用 `B.inline`，链接里用 `plainLine`（`plain` 这个名字 app.js 已经占了，各脚本合成一个文件，重名整页报错）。
- **字数**：`projects.shown_len`，一个 `{{…}}` 按 `REF_LEN`（6）算；一页纸两处和简报都用它。
- **对照标签**：`common.js` 的 `xLabel` 多一个 `tag`，一个横轴位置的格子全是对照时加「（对照）」；名字太长要截时保住这个标签。
- **boardrun 提示**：样本超过 `max_samples` 提示一次，结束时记 `samples_dropped`（运行页显示）；`ratio_hint`：一个分组里有 0 到 1 之间的小数、却没有任何一个配齐 `display.ratio` 的两列时，正常结束时提示一次。
- **数据集声明**：`Run(datasets=[…])`、`--dataset`，`fingerprints(only=)`；带编号的 id 能对上 setup.json 里的 `x{n}`；没有指纹的 id 只提示。带 `only` 的调用不清指纹缓存里别的数据集（否则交替跑会反复重读大文件）。`claims.run_datasets`：声明的，否则指标分组名。`cannot_tell` 多一种：运行有指纹，但用到的数据集没有。
- **补录**：`Run(backfill={at, commit, source, note})`、`--backfill-*`，`check_backfill` 在写任何东西之前校验。`claims.run_when` 只用在「同配置的新运行」的先后；「最新指纹」仍按 `started`。记录检查两条（读不出时间、比记录还晚）。运行表标「补录」，运行页有「补录自」「数据集」。
- **图跨测试集**：`group` 可以是列表，`charts.GROUP_KEY`（`@group`）可以当 x、color、facet，也能写进 where、baseline；`matches(r, where, group=None)`。结果多 `groups`，每格多 `group`。页面经 `chartOpts` 的 `label` 把测试集 id 显示成名字。

和确认过的方案不同或细化的地方（要告诉用户的都在最后的汇报里说了）：
- 命令行多了 `--backfill-note`；错的 `--backfill-at` 退出码 2，不运行命令。
- `backfill.at` 写了时间就必须是 `…Z` 的 UTC，和 `started` 同一种写法，才能比先后。
- 运行声明了 `datasets: []`（没用数据集）时不提示「查不了」。

没做的（用户同意先放着）：第 3 条结论卡的 `expect_skip`；第 5 条派生数据集。
测试里新的夹具：grid 项目的 g09 带 `backfill`、`datasets` 和第二个测试集 `ag_s4`，实验 `2026-11-25-other` 有一张跨测试集的图；tree 项目的卡 `thin` 的结论里有反引号和加粗。
看真实项目页面的做法：把项目的 `board/` 拷到临时目录当 `projects_root`，照 `tests/test_frontend.py` 的 `start_server` 写临时配置起服务再截图；不要直接指向真实项目（打开首页会往 `marks.jsonl` 写「看过」）。`cp -r` 会改文件时间，副本里带 `boardrun: 2` 的运行会被报「结束后又被改过」，那是拷贝造成的。

### 新会话怎么开始
这一轮的开发对话已经归档（上下文太长）。新对话读完本文件和 CLAUDE.md 就可以接：现在没有做到一半的代码，工作区是干净的。最可能的下一件事是分发新 skill（上面「试点反馈」）和试点的下一轮反馈；其次是下面「还没做、或者知道不够好的」里的项，都要先问用户做哪个。

### 做了什么（按批）
用户 2026-11-30 确认了方案（五处取舍都按推荐，28 条设计决定、签名和测试都同意），12-01 说「今晚尽量完成开发」。
- **第一批：问题树和结论卡**
  - `scripts/claims.py`（新，纯函数）：`bare_numbers`、`check_sample`、`claim_review`、`claim_states`、`question_states`、`live_answer`、`problems`、`claim_digest`。
  - `projects.py` 读 `questions/`、`claims/`、`<id>.samples.jsonl`；每张卡带 `samples`（各有 `check`）、`digest`、`charts`、`stale`、`cannot_tell`、`reviews`；`claim_reviews` 每次扫描现算。
  - `server.py`：`post_answer` 认 `c:<结论 id>`；`card_gate` / `review_gate` 把关（没过要 `override` 加原话，409 带 `failed`）；`api_project` 给 `claim_states`、`question_states`、`changes`。
  - `platform/tree.js`（新）：问题树、子问题页、结论卡页、路径、图表块、样本浏览、「上次看过之后」。有问题树的项目多一个「问题」页签，首页顺序是 简报 → 上次看过之后 → 问题树 → 等你 → 折叠的地图。
- **第二批：图表**
  - `scripts/charts.py`（新，纯函数）：`parse_chart_specs`（正文里的 `chart` 代码块）、`chart_data`、`rule_problems`、`auto_specs`、`color_order`、`wilson`。
  - 图表数据在 Python 里算，放进项目 JSON；`common.js` 的 `B.plot` / `B.plotTable` 只画。8 个系列色是 dataviz skill 里验证过的那一组（CSS 变量 `--s1…--s8`，深色另有一组），对照组画灰色。
  - 每个实验都有自动图（旧项目也有，这是唯一改变旧项目页面的地方）。
  - `/api/samples/<项目>/<运行>`：只读，翻页和筛选一次运行留下的样本；结论卡的样本链接带 `?sid=` 直接定位。
- **第三批：指纹、过期、上次看过**
  - boardrun 的 `fingerprints`：按 `setup.json` 的 `datasets[].path` 和 `metric_code` 算 sha256，写进 `run.json` 的 `pins`；每个文件的哈希按路径、大小、修改时间记在 `~/.local/state/research-board/pins/`，大数据集只读一遍。什么都没写时不读不记。
  - `claim_stale`：同配置的新运行（`display.settings`）、数据指纹变了、指标代码指纹变了。只标不改；已确认的卡显示「过期，待复核」，子问题显示「过期」。
  - `marks.jsonl` 多一种行 `{"seen": "home"}`；`changes_since` 列新结论、过期结论、新完成的运行。
- **第四批：核心实验**
  - 「方案清单」四项（计划中、进行中的核心实验）；下结论前的检查 `attempt_review`（一页纸数字有出处、有例子、图里有误差范围）；控制台给「照样确认：成功 / 部分成功」。
  - `claims/<id>.review.jsonl`：给以后的复核会话留的位置，现在只读出来显示。

### 和方案不同或细化的地方（都告诉过用户）
- 「有意见」只对当时那一版的卡算数：回复里也记 `digest`，卡一改，意见失效，卡重新等确认。
- 裸数字的豁免：反引号里的、紧挨字母的（v1.5）、`95% 区间`、`setup.json` 里模型 / 数据集 / 方法的名字。
- 结论卡的 `evidence` 只写运行编号，依据的实验由运行带出来；`data_version`、`code_commit` 不手写（写了会被检查指出）。
- 「运行结束后记录被改」只查带 `boardrun: 2` 的记录，否则 monitor-bench 一上线就多 82 条旧账。
- 核心实验的检查只在「待确认且建议成功 / 部分成功」时进记录检查，不追溯已经下过结论的旧实验。
- 散点图里一个点要横纵两个数都有的运行才算。

### 还没做、或者知道不够好的
- 文档和论文的 `about` 还不能指向子问题或结论卡；正文里也没有 `{{q:…}}`、`{{c:…}}` 这种引用。
- 时间线和设计思路页（`design.js`）没有加问题树的内容。
- 图上的提示只有鼠标悬停的文字（SVG `<title>`），没有十字线；深色那组颜色没在控制台自己的深色底上重新校验（校验脚本要 node，机器上没有，是在无头浏览器里跑的，深色那次没拿到报告）。
- 页签又多了一个，1500 px 宽也会横向滚动。
- 指纹的缓存按「路径、大小、修改时间」认文件：同一秒内改了内容、大小又没变的文件会认不出来（测试里碰到过，实际数据集很难撞上）。
- boardrun 每个运行最多留 200 条样本；结论卡要引用的样本必须在这 200 条里。
- 复核会话还没有：`review.jsonl` 只定了格式。

### 测试要知道的
- 有问题树的项目不放进 fixtures，由 `tests/treefix.py` 的 `make_tree` / `add_card` 在测试副本里现建。`test_server.py` 拆出了 `ServerCase`（可带 `prepare`）。
- 夹具和文档的例子里不要出现真实项目里的名字：导出扫描拦过一次（board-format.md 的例子用了一个真实的策略名）。
- 修了 `test_tasks.TaskBegin.test_8_command_line`：它会数到本机真实的任务会话（那晚正好 4 个，撞上默认上限）。
- 偶发失败照旧：`test_frontend.Interactions.test_clicks` 的 `fig_probes` 为空（这次 6 遍全套出现 2 次，单独重跑都过）。

## 可靠性关卡（方案 A，研究服务台 2026-11-27 转来，需求原文 `~/desk/requests/2026-11-27-reliability-gates.md`）
用户的原则：只在顺序固定、出过事的地方用代码把关；每道关卡都有出口（用户明确说跳过就记下理由，不卡死人）。分三批做。

### 第一批做完（2026-11-27，提交 5f158b1…87c20d8，已推送，测试 181 个以上全过；控制台已重启）
用户 2026-11-27 同意了接口和关键测试（「同意吧」）。
- **关卡 3 等批准**：`board waiting --hook`（Notification，只认 `permission_prompt`）在本机 `~/.local/state/research-board/waiting/<会话 id>.json` 记下会话、开始时间、Claude 进程号、项目、任务卡、tmux、「等什么」。`board waiting --clear --hook` 挂在 PostToolUse（不限工具）、PostToolUseFailure、UserPromptSubmit、Stop、SessionEnd 上，会话往下走就删掉。控制台的显卡轮询顺带收集（`parse_waiting`，只留进程还活着的），「今天」页顶部红条，标题「(n 等批准)」，会话页标「等批准」。
  - 决定：Bash 只记它自带的 description，不记命令；文件工具记路径；网页只记主机名。
  - 决定：Claude Code 没有「用户批准了」这个事件，所以在会话往下走的五个时机都清一次。代价是每次调用工具都跑一个钩子：包装脚本看到目录是空的就直接退出，不起 python。
  - 决定：会话被杀后留下的文件，控制台按进程号不显示；本机下次写状态、列出或开新会话时删掉。
  - 放弃的备选：状态文件放共享盘（用户定了放每台本地）；另开一路 ssh 收集（h100、h200 拒绝频繁连接）。
  - 顺带修了：nvidia-smi 失败时（6k01 驱动坏了）远程脚本以前 exit 3，整份输出被丢掉。现在照样带回等批准记录，显卡标「nvidia-smi 出错：<原文>」。
- **关卡 1 预期**：尝试标 `core: true` 后，boardrun 在一页纸「预期」为空或以「用户没写」开头时拒绝启动（`NoExpectation`，命令行退出码 4），什么都不写；字段区 `expect_skip: <理由>` 放行。冒烟测试（`kind="smoke"`）、运行没关联尝试、尝试文件不存在，这三种情况不查。`core` 写成不认识的值，按核心对待。记录检查加三条（核心实验在计划中/进行中却没有预期；`core` 的值不认识；`expect_skip` 是空的）。控制台一页纸上标「核心实验」，跳过的显示理由。
  - 决定：boardrun 自己解析字段区和一页纸，不引用 projects.py。测试保证两边在全部夹具和几种刁钻写法上读出来一样；monitor-bench 的真实尝试文件也核对过一致。
  - 放弃的备选：要求「预期」里写明「用户」二字来证明是用户说的。monitor-bench 有一条预期正文里本来就有「用户」，这个办法分不出来，所以不做。代码只查有没有写，查不了是谁写的。
- **任务会话不再开任务会话**：`task_start` 启动会话前导出 `RESEARCH_BOARD_TASK=<项目>/<卡>`。另外，会话 id（Claude Code 给命令的 `CLAUDE_CODE_SESSION_ID`）只要还在某张「进行中/等运行/等你/可以继续」的卡的 sessions 里，就算任务会话。任务会话调 `task-start` 被拒绝；`task-begin` 不让一个会话接第二张卡，接回自己那张照常。cron 和项目会话不受影响。测试里清掉这两个变量，在任务会话里跑测试结果也一样。

### 第一批已上线（2026-11-27）
研究服务台核对过：6 台都是 skill 8a651f2f…（来自 87c20d8），钩子是完整那份（7 类事件），permissions.deny 加了 CronCreate、ScheduleWakeup、send_later。boardrun 我已发布（共享盘的 SOURCE.txt 写着 69f8e18，内容和 87c20d8 相同），monitor-bench 在 a100 上的环境导入的就是这份。研究服务台在 `~/desk/rules/research-board.hooks.json` 维护完整的钩子配置，以后给它增量就行。6k01 一块显卡都看不到，像是硬件问题，研究服务台已告诉用户。

### 第二批做完（2026-11-27，用户说「你做吧」，按方案 a；提交 5064c0a、840eb05，测试 199 个全过，已推送）
- **关卡 4 失败也要记**（`failure_todos`，在 reconcile 里）：一次运行失败或被中断、结束超过 30 分钟，引用它的尝试文件在那之后没改过，就写一条待办（id `run-failed-<运行>`，`by: board reconcile`，选项「记进尝试 / 不用记」）。每个尝试同时只开一条，挂在最近那次失败上，正文写明还有哪几次。尝试一改，待办自动标完成。「不用记」一直有效，直到之后又有新的失败。只看上线后结束的运行：reconcile 的状态文件里第一次记下 `failed_since`，之前的一概不管。
  - 局限：只看修改时间。monitor-bench 的实验文件全都是 11-25 07:31 被一次批量改动碰过，这种和失败无关的改动也会被当成「已经记了」。需求原文就是「在那之后没更新」，我照原文做。要更严，可以改成要求尝试正文提到那次运行的编号。
  - 用 monitor-bench 只读预演过：三天里 6 次中断，对应的实验都在那之后改过，所以一条待办都不写。
- **关卡 2 收尾检查**（`board stop-check --hook`，Stop）：接卡时（task-begin、task-start）在本机 `~/.local/state/research-board/handoff/` 记下交接的指纹。任务会话两种情况拦：卡已经是完成、等你、可以继续或等运行，交接却还是接卡时的样子；卡还是进行中，接卡后提交过代码或启动过运行，交接却没动。其他在项目里的会话：本会话用 Write、Edit 改过 board/（从会话记录里读），而 NOTES.md 已经超过 2 小时没更新，就拦，每 2 小时最多一次。派活程序开的处理回复会话带 `RESEARCH_BOARD_REPLY`，不查。stop_hook_active 时不拦；同一种情况不拦第二次（`~/.local/state/research-board/stop/<会话>.json`）。上线前接的卡没有指纹，一律不拦。
  - 用 monitor-bench 只读预演过：一个 13MB 的会话记录 0.07 秒扫完；有个会话改过 6 个 board/ 文件，而 NOTES.md 已经 56 小时没更新，钩子装上后它会被拦一次。
  - 测试注意：`task_begin`、`task_start` 会写指纹，测试要把 `T.STATE_HOME` 换成临时目录；子进程的测试给 `HOME=<临时目录>`。

### 第二批已上线（2026-11-28）
研究服务台核对过 6 台：skill 都是 985bef61…（来自 8ebeba5），Stop 里有 `board stop-check --hook`，清除 waiting 的那项保留。它的 install-settings.sh 加了版本检查：哪台 skill 不是指定版本，就不装这条钩子。原因是旧 skill 没有这个子命令，会以退出码 2 退出，而 Stop 钩子退出 2 会被当成「拦下」。我在 a100 上也核对过：版本对；reconcile.json 有 `failed_since`（2026-11-28 起算）；在项目外空跑 stop-check，安静退出 0。
另外：用户重新打开了 jev-authz（用 trsi、dpolicy 微调 elephant-1、mammoth-1，顺带检验这两个 skill）。它的项目会话 jev-authz-4c 如果有 harness 或 board 的需求，会经研究服务台转来。

### 关卡 6 做完（2026-11-28，用户说「都可以做」；提交 7a1233a，skill d9c4b9a6…，还没分发，打算和关卡 5 一起发）
- `references/rules.md`：27 条硬规矩（R01–R27），每条写来源（全局规则原句）、文档（文件和原句）、代码（函数）和测试。`tests/test_rules.py` 逐条核对：文件在、函数在（测试函数要有 `def`）、原句在（比较时去掉空白、反引号和 `*`）、编号连续、每条至少有文档或代码、有代码就要有测试。全局规则的原句只在本机有 `~/.claude/CLAUDE.md` 时核对。原句里不要用嵌套的「」，也不要写个人路径（导出扫描会拦）。
- SKILL.md 的表里加了 rules.md；`test_skill` 里参考文档的数量从 7 改成 8。

### 关卡 5 做完（2026-11-28，用户选了「修正后的 A」：起停服务、一定收尾、接力开卡，不做预算；提交 3925509、624f79a，skill c31a4b79…，测试 224 个全过）
- `scripts/services.py`（`board serve`，cron 在 a100 每 5 分钟跑）：
  - 申请写在 `board/services/<名字>.json`，只能有 template、model、served_name、max_model_len、gpus、server、task、hours、note 这几项，不能写命令。`.status.json` 由程序写；`.done` 由申请方写；收尾后三个文件一起移进 `closed/`。
  - 命令来自个人配置 `services` 里的模板，填进去的值都加 shell 引号。rbconfig 读配置时把每个模板试填一遍；命令里本来就有的花括号要写成 `{{ }}`。
  - 占卡只在最新一条已采纳的决定写的 `gpu_limit` 以内，项目正在跑的运行也算在内。没有这样的决定就不起，写待办 `svc-no-gpu-limit`。
  - 申请方的会话在等权限批准时状态记「暂缓」；没有空卡或到了上限时记「排队」，并写明原因。
  - 一定收尾：`.done`、申请删了、卡变成完成/放弃/暂停、超过 hours、进程没了（另写待办）、启动 15 分钟还不健康，任一情况都关掉。
  - 只关自己起的 `svc-*` tmux。每台服务器每轮只 ssh 一次；没人申请时一次都不连。用文件锁防止两轮重叠。
  - 「空卡」指显存占用小于 1GB；a100 现在 8 张卡都有人用，所以起不来，会如实排队。
  - 在 a100 用无害模板真跑过一次：引号和日志都对。这次发现一个问题：模板里有多条命令时，以前只有最后一条进日志，现在用 `{ …; }` 把整条包起来。
  - monitor-bench 那晚用的命令改写成模板 `vllm-qwen3` 后试填，结果和原命令逐字相同。
- 接力：`relay` 挂在 `board dispatch` 里。卡写了 `start: auto`、状态是待开始、`after` 里的卡都完成了，就用 task_start 开，仍受上限约束；它的 tmux 已经在跑就跳过。
- 记录检查加两条：`start` 不是 auto；`gpu_limit` 有看不懂的项。规矩清单加了 R28，R09、R18 补上了代码和测试。
- 测试和示例里不要写真实的服务器名、真实的任务或记录 id（导出扫描会拦）：用 gpu-a100、eval-batch2、small-9b 这类名字。
- 上线清单已发研究服务台：①分发 skill c31a4b79 和加了 `services.vllm-qwen3` 的配置；②a100 crontab 加 `board serve`；③转告 monitor-bench：起草带 `gpu_limit` 的新候选决定（`replaces: overnight-gpu-limits`，用户在控制台采纳），申请改用 `board/services/`，从状态文件读 url，接力的卡写 `start: auto`。`~/.venvs/vllm-serve` 是各台本地的环境，请研究服务台查哪几台有。
- 推送：624f79a 以前的几个提交推送失败（GitHub 认证不过），要用户运行 `bash ~/desk/tools/push-with-github-token.sh ~/gpu-board`。

### 第三批已上线（2026-11-28，研究服务台核对过 6 台；我在 a100 上也复核过）
skill c31a4b79…，配置 9d03541b…（带 `vllm-qwen3` 模板），a100 crontab 已有 `*/5 board serve`。迁移已经转给 monitor-bench2。`~/.venvs/vllm-serve`（vllm 0.19.0）只有 xtraa100 有。
- 之后又做了：模板可以写 `servers`（有它环境的服务器），调度只在这几台里挑；申请指定了别的服务器就拒绝（研究服务台提议，用户 2026-11-28 同意，选的是 A：写在配置里；放弃的 B 是去探测命令里的程序在不在）。提交 11ea2fd，skill fd958443…，2026-11-30 已上线（配置 cc11d0c6…）。

### 可靠性关卡全部做完。以后可以做的
- 控制台显示服务状态（目前只能在 GPU 页看到 vLLM 进程）。
- 关卡 4 改成要求尝试正文提到运行编号（现在只看文件修改时间）。
- 预算提醒（等有第二个项目要用时再做）。
- 修心跳测试偶尔失败的问题（见「踩过的坑」）。

## 拆成 skill 和 platform（2026-11-26，用户选了方案 1，代码部分做完，等切换）
- 提交 5c05927…00a8a81，测试 155 个左右全过（偶发的图解探测失败照旧）。设计见下面「方案」一节；实际做法和方案一致，几处细化：
  - `servers` 可以是空列表（只看记录、不轮询显卡），`home_server` 这时为空。
  - 导出用 Python（`scripts/export.py`），拷的是被 git 跟踪的文件的当前内容；扫描的词来自本机配置、项目根目录下的项目文件夹名、git 作者，另可选 `~/.config/research-board/private-words.txt`。
  - `board` 包装脚本用 `python3 -B`，装好的 skill 里不会多出 `__pycache__`。
  - `publish-board.sh` 停用：共享盘上那份 boardtool 要新配置，等 h100 的钩子改用装好的 skill 后就不需要了。
  - 使用说明（`platform/docs/guide.md`）和设计思路页一样算私人内容，导出时替换。
- a100 的 `~/.config/research-board/config.json` 研究服务台已放好（sha256 9c96a588…），控制台、crontab、钩子都已经在用它（经根目录的转接文件）。
- skill 当前版本：MANIFEST.sha256 的 sha256 = 1d96a6531f02c18fe995983ee222369dbe3fc19c756cba60883c02e2a3683a84（VERSION `2026-11-26 1d96a6531f02`）。之后改 skill 要重跑 make-manifest，版本号会变。
- **切换已完成（2026-11-26）**：6 台装了 skill（版本 5eedb52b…）和配置（1463e586…，max_task_sessions 6），全局规则新版（3b6b67f8…）；a100、h100 钩子和 a100 的 crontab、`~/bin/board` 都改用装好的 skill；控制台直接跑 `platform/server.py`；根目录转接文件已删。共享盘 `_shared/tools/board` 没人用了，研究服务台问用户后再删。
- （以下是切换前的计划，留作记录）**待切换**（清单已发研究服务台）：用户看 SKILL.md 和 references（研究服务台和新规则一起给用户对照）→ 同意后研究服务台装 skill 到 6 台、其余 5 台放配置、改 crontab 和 `~/bin/board` → 用户改两台的 `settings.json` 钩子 → 我把 tmux gpuboard 改成直接跑 `platform/server.py`、删转接文件 → 用户运行推送脚本。
- 偶发失败：图解探测（`fig_probes` 为空）到现在约 30 遍全套出现 4 次，越来越常见，切换完后查。

## 方案（用户已选方案 1）：整套做法做成 skill，仓库分 platform/ 和 skill/（2026-11-25，研究服务台转来）

需求原文：`~/desk/requests/2026-11-25-skill-and-repo.md`。用户已定：仓库选 A（`~/gpu-board` 里放 platform/ 和 skill/）；skill 通用、不含个人信息；个人设置集中在一个配置文件；全局规则只留原则和红线。下面是要用户选的方案，选定后再动手。

### 查到的事实
- 全局规则约 5,400 字（不算空白）。按步骤做的几节（项目进度记录 1,039、会话分工 619、项目与会话 333、新建项目 662、长任务 366、结束或暂停 393）约 3,400 字，占六成多，都可以搬进 skill。
- 仓库里的个人信息：`servers.json`（6 台主机全名）；`CLAUDE.md`、`NOTES.md`（项目名、路径、经历）；`design.js`（设计思路页，含真实项目和统计）；代码里写死的 `/shared/ssd/dchen` 和 `/home/dchen/bin/board`（boardtool.py 5 处、server.py、app.js、work.js、boardrun 各 1–2 处）；`docs/guide.md` 里的主机名；测试里的 xtra 主机名；页面标题「CD的研究控制台」。git 历史 90 多个提交里都有。
- 机器上是 Python 3.10，标准库读不了 TOML，所以配置用 JSON。
- monitor-bench 的 `pyproject.toml` 已经按路径依赖共享盘上发布的 boardrun（`_shared/tools/boardrun`），这个发布位置要保留。

### 三种方案（差别在：工具放哪、skill 拆几个）
- **方案 1：一个 skill，自带工具（推荐）。** `skill/research-board/` 里有 `SKILL.md`、`references/`（流程和格式）、`scripts/`（board 命令和 boardrun 的源码）。platform/ 只放控制台，复用 skill 里的 `projects.py`（一份代码，不复制）。各台装好 skill 后，钩子、`~/bin/board`、收尾和派活都指向 skill 里的 board；boardrun 照旧发布到配置里的共享工具目录，项目的依赖路径不变。
  - 好：别人装一个 skill 就能用（流程 + 格式 + 命令），不必装控制台；工具和文档同一处、同一个版本；h100 的钩子不再依赖共享盘上的副本。
  - 代价：platform 依赖 skill 的目录结构；skill 里有代码，分发时要连代码一起同步。
- **方案 2：skill 只放流程和格式，工具留在 platform/。** skill 里只有 `SKILL.md` 和 `references/`；board 命令、boardrun 留在 platform/，照现在的方式发布到共享盘；`SKILL.md` 写「board 命令在配置的 tools_dir」。
  - 好：改动最小，路径基本不变，控制台和工具一起测。
  - 代价：别人只装 skill 用不了，还得装 platform；skill 和工具可能不同步。
- **方案 3：两个 skill。** `research-workflow`（只有原则和流程，谁都能用，不依赖任何工具）+ `research-board`（board 格式和工具，配控制台用）。
  - 好：不写 board 记录的人也能用流程部分；格式文档（580 行，最大的一块）只在写记录时才加载。
  - 代价：两个 skill 的边界要维护；触发条件更难写准，漏加载一个就缺东西。方案 1 把格式放进 `references/`、用到时才读，也能拿到大部分好处。

### 不论选哪种都一样的设计
- **skill 名字**：`research-board`（方案 3 另有 `research-workflow`）。
- **加载**（研究服务台补充）：只有 a100 和 h100 有 SessionStart 钩子，所以瘦身后的全局规则里留一句「在有 board/ 的项目里工作、新建/结束/暂停项目、启动长任务时，先加载 skill research-board」；`SKILL.md` 的触发描述用同一句话，两边一致。
- **分发和核对**（研究服务台补充）：skill 搬走了规则的大部分，改 skill 等于改规则，所以走规则的老流程：各台装本地副本，研究服务台给用户看改动，用户同意后运行脚本分发、逐台核对；不用指向共享盘的符号链接（那样一改就在所有机器上生效，绕过了用户确认）。skill 目录里放 `MANIFEST.sha256`（每个文件一行，`sha256sum` 格式，按路径排序，由 `scripts/make-manifest` 生成）和 `VERSION`（日期 + 生成时的 commit）。`MANIFEST.sha256` 自己的 sha256 就是这份 skill 的版本号：distribute.sh 先核对目标机器上的这个值等于预期的旧值，分发后在目标机器上跑 `sha256sum -c MANIFEST.sha256`（每个文件都对）并核对新值。boardrun 在共享盘的副本是项目代码依赖的库，照旧由控制台开发测试通过后发布，不属于这条流程。
- **SKILL.md**（约 1–2 屏）：什么时候加载（在有 `board/` 的项目里工作、新建 / 结束 / 暂停项目、启动长任务、写或改记录、开工做任务卡）；总的做法（讨论 → 方案 → 任务卡 → 运行 → 记录 → 结论由用户确认 → 回写方案 → 简报）；遇到哪件事读哪份 reference；从配置文件读路径和服务器。
- **references/**（按需读）：`board-format.md`（现在的格式文档，去掉个人路径）、`new-project.md`、`close-or-pause-project.md`、`long-runs.md`（boardrun、tmux、checkpoint、换服务器）、`task-sessions.md`（任务卡、开工、并行、worktree、合并）、`shared-resources.md`（模型和数据集先查再下、SOURCE.json）、`brief-and-map.md`（简报、一页纸、怎么让用户看懂）。
- **事实包**：提醒里加一句「做法和格式见 skill research-board」，保证在项目里开的会话会加载它，不只靠模型自己判断。
- **配置文件**：`~/.config/research-board/config.json`（各台本地一份，由研究服务台随规则分发；也可以用环境变量 `RESEARCH_BOARD_CONFIG` 指到别处）。仓库里只放 `config.example.json`。项目：
  ```json
  {"projects_root": "/shared/<you>/projects",
   "shared_dir": "/shared/<you>/projects/_shared",
   "tools_dir": "/shared/<you>/projects/_shared/tools",
   "models_index": "_shared/models/MODELS.md", "datasets_index": "_shared/datasets/DATASETS.md",
   "servers": [{"name": "gpu1", "host": "gpu1.example.edu", "gpus": 8}],
   "home_server": "gpu1",
   "claude_bin": "~/.local/bin/claude",
   "secrets_dir": "~/.config/secrets",
   "max_task_sessions": 6,
   "console": {"name": "研究控制台", "socket": "~/research-console/run/board.sock", "port": 28765,
               "state_dir": "~/research-console/state", "interval_seconds": 30}}
  ```
  控制台、board 命令、boardrun 都读这一份；读不到时报错并指向示例，不再悄悄用某个人的路径。
- **全局规则怎么拆**（研究服务台据此起草；个人环境事实留在规则里，因为规则本来就是私人的，skill 要通用）：

  | 节 | 处理 |
  |---|---|
  | 协作方式（语言、核心代码、一次性代码、不确定时） | 留 |
  | 共享 GPU 服务器 | 留（红线：占卡先问、独占不超过一半） |
  | 服务器环境 | 拆：留原则（项目放共享盘、环境本地重建、checkpoint 可恢复且原子写、要推远程）和本机事实（哪几台、CUDA 上限、非交互 ssh 没有 PATH）；做法搬 skill |
  | 共享盘上的可复用资源 | 拆：留「先查再下、放共享目录、不放 home、大件删前问」；SOURCE.json、索引怎么写搬 skill |
  | 项目进度记录 | 搬 skill；留三句：状态以 board/ 为准；开支线、定版本、下结论由用户确认；board/ 私人，不进团队仓库 |
  | 会话分工 | 拆：留原则（三层、最多 6 个、不守着、失败 3 次停下问、同一项目一个会话改代码）；任务卡、开工、worktree、合并的做法搬 skill |
  | 项目与会话（常驻入口） | 搬 skill；主机名进配置 |
  | 新建项目 | 搬 skill（留一句：信任提问由用户答，不要绕过） |
  | 长任务的启动与记录 | 搬 skill；留一句：训练在 tmux 里、用 boardrun 启动 |
  | 结束或暂停项目 | 搬 skill |
  | 帮我理解项目 | 留（这是用户的偏好：先给样例、核心实验先写预期） |
  | 密钥和 token | 留（红线） |

  估计规则剩约 2,000 字，每个会话少带约 3,400 字。
- **platform/ 里的个人信息**：
  - `servers.json` → 移出仓库，改读配置文件；仓库里留 `config.example.json`。
  - 代码里写死的路径 → 一律读配置；页面上显示的路径和名字由服务端从配置里给。
  - `CLAUDE.md`、`NOTES.md`（控制台开发的交接）→ 留在私有仓库里，但移到 `private/`，导出时排除。
  - `design.js`（设计思路页）→ 页面框架留下，正文（真实项目、统计）改成从 `private/` 读，导出时换成一份通用的说明。
  - 测试里的主机名、项目名 → 改成 gpu1、demo 这类通用名字。
- **git 历史**：现在的仓库保持私有，照常用。要分享时用一个导出脚本（`scripts/export.sh`），把 platform/ 和 skill/ 拷成一个全新的仓库、只有一个提交，导出前扫一遍个人信息（主机名、路径、邮箱、项目名），扫到就停。不建议改写现有历史：会破坏已有的克隆，也容易漏。
- **目录搬动**：运行时文件（`run/`、`state/`、`server.log`）留在 `~/gpu-board` 根目录（gitignore），Mac 的隧道和日志位置不变。搬完后交给研究服务台的清单：crontab 三行、`~/bin/board`、`~/.claude/settings.json` 两个钩子、tmux gpuboard 的启动命令、发布脚本的源路径（具体路径取决于选哪个方案，选定后列出）。

## 交接（2026-11-24，从旧服务台会话拆出来）

### 今天做完的（都已提交，测试全过）
记录格式第 2 版（一页纸、任务卡、决定、纪要、术语、`{n}` 指标）→ 运行心跳和收尾 → 事实包和两个钩子 → 控制台重构（今天、项目头、研究 / 工作两组页签、会话页、时间线、记录维护）→ 任务会话和派活 → 使用说明 → 待办按处理进度分组 → 设计思路页（可导出单个 HTML）→ 收尾只关带心跳的运行 → 暂停、归档的项目不进「今天」。设计思路页（`#/design`）写了整套做法和取舍。

### 论文清单（2026-11-24 做完，提交 47e3a21…a90d231，格式和 boardtool 已发布，控制台已重启）
- 用户要的：方案讨论时每个项目有论文列表，显示在控制台上，读完了能打勾。用户选了方案 A（项目里一个 `board/papers.jsonl`，由会话追加），另两个放弃了：B 论文清单写成一篇文档、用勾选列表（条目靠解析，勾会错位，没法挂到步骤上）；C 全组共用一个论文库（控制台要写共享目录，几个会话会改同一个文件）。
- 数据：`papers.jsonl` 一篇一行，必写 id / title / url / why；同一个 id 以最后一行为准、整行替换；`"dropped": true` 去掉。`checked` 只在会话亲自打开链接、核对过标题后才写，没写的显示「未核实」（不算检查问题）。
- 读过：控制台在 `marks.jsonl` 追加 `{"paper", "mark": "读过" 或 null}`，和文档的 file 行分开读（`read_paper_marks`；`_Board.cached` 加了 `tag` 参数，同一个文件可以读两遍）。写接口 `POST /api/paper-mark`，只接受清单上的论文。
- 跨项目：`paper_key` 按 arXiv 号 / DOI / 去掉协议的链接认同一篇；`papers_read_elsewhere` 只提示「在 X 勾过」，不算读过。
- 页面：研究组「论文」页签（按 about 分组，组内未读、必读在前，`papers/<id>` 定位到那一行）；版本、支线、尝试、方法步骤、任务卡、决定的详情里有「这一步的论文」；项目头一行计数；实验页「项目概况」多一张统计卡。
- 顺手修了原来的小问题：文档的 `about` 现在也认 `k:` / `d:`（任务卡和决定下面能挂文档了）；文档页和论文页共用 `groupByPlace` 分组；`ensureDetail` 只有勾变了时也会重画。
- 事实包加了「论文」一节（读过哪些、必读未读哪些，最先被截短）和一句提醒；记录检查钩子现在也报 `papers.jsonl · <id>` 这类按行的问题，提示里带上 id。
- **还没做**：全局规则加一句，原文已交给用户，由用户决定是否转给研究服务台去分发（见下面「要接着做的」）。在那之前，事实包的提醒已经告诉各项目会话要记论文。
- 已知：项目页签多了一个，1200 px 宽的窗口里页签一行放不下，出现横向滚动条（原来就允许滚动）。

### 项目首页（简报 + 地图）、实验标题和方法、资料页签、数据集样例（2026-11-25，提交 c65236f…7d1c82f，格式和 boardtool 已发布，控制台已重启）
- 起因：用户离开一晚（monitor-bench 夜里 38 次提交、5 张卡、100 多个运行）后不知道从哪看、实验名看不懂。用户选了 C：会话写的简报 + 控制台从记录生成的地图。
- 首页（`home.js`，新文件，server 的 STATIC 里加了）：最上面最新的简报（docs 里 kind 简报，按 date）→ 项目地图（研究问题、方法骨架带实验数和「可能过时」、按支线分块的实验卡：标题/想回答/所以/改的是哪一步/数据/文档/运行链接，「新」按上次来的时间）→ 等你（卡着的 → 待确认结论 → 决定 → 不急）→ 正在进行。原来的概况页（变化流水、最近的一页纸）拿掉了。
- 记录：实验必须有 `title`（≤20 字）和 `method`（项目有 method/ 时），格式里以前没有这两项，28 个实验一个标题都没有。简报四节、≤1500 字。正文里 `{{a:|t:|v:|m:|k:|d:<id>}}` 显示成记录名和链接。
- 「可能过时」（`methodStale`）用文件修改时间近似：步骤关联的实验已下结论、且实验文件比步骤文件新。
- 页签：研究组 首页/方法/实验/运行/文档/资料；资料下三页 实验设置/数据与样例/论文，旧网址照用（`navTab`）。
- 数据集样例：`board/examples/data/<数据集 id>.<jsonl|csv|tsv|txt>`，≤10 条、≤1 MB，原样；`samples_from`、`samples_note`；缺样例会被记录检查列出。
- monitor-bench 已补齐标题、method、样例、测试集拆分（authgate_s200 / s80 / block350 / block175 / smoke{n}）、主指标（authgate 配对全对率）；第一篇简报已请它写。jev-authz（48 条检查）、jev-fraud（16 条）用户说先不管。
- **接下来（用户同意的顺序，P1）**：地图上直接确认结论（同意 / 有意见，可一次确认多个）；文档里能链接控制台视图（例如 `{{view:runs?att=…&view=pivot}}`），会话不再手写结果表。都要先给用户设计决定。
- 训练进度：用户说先不管。GitHub 推送：a100 上没有不依赖 VS Code 的凭据，要研究服务台配；在那之前提交都只在本地。

### 运行表和交叉表（2026-11-25，提交 74e9549…，格式已发布）
- 用户要的：运行页看结果不方便，想要一张能按列排序的表，再加一个更直接的显示方式（看 monitor-bench 时提的）。选了 A（通用大表）+ B（交叉表）都做，放弃了只修柱状图（C）。
- 起因（真实数据）：monitor-bench 没设主指标，柱状图画的是「条数」，104 根都是 700，把表格挤到两三屏以下；条件、策略、模型只在 config 里，表里看不到；项目会话只好手写 5 篇「…-tables.md」。
- `common.js` 纯函数：`settingColumns`（哪些 config 键做列）、`sortRows`、`pivot`、`scale`，单元测试在 `frontend_unit.html`。
- **挑设置列的规则改过一次**：先按「取值种类最少的 6 个」，在 monitor-bench 上挑出了 vllm_url、vllm_gpus（只有 Qwen 的运行才有，有/无正好两种）。现在是：八成以上运行都有、取值不同、大多数值不长、4 个以上运行时不是每个都不同（流水账），按记录顺序取前 6 个；`display.settings` 可以指定。这个修正已告诉用户。
- 页面状态全在网址里（`runsQuery` / `runsLink`）：view（'' / pivot / data）、g（测试集，`~` 表示顶层数字那一组）、sort/desc、where（`k:v;k:v`，各段 URI 编码）、att、track、st、all、rows/cols/metric。原来的 `ui.runView` 去掉了。
- 交叉表：行默认取值最多的设置，列取接下来两个（乘积不超过 12），格子默认主指标；同格多运行取平均（抽查不算，除非全是抽查），按方向着色，点一格跳回筛好的表格。
- 测试：`tests/test_frontend.py` 的 `RunsTable` 用 `make_grid` 在测试副本里建一个 10 个运行的 grid 项目（`start_server(..., prepare=)`），不放进 fixtures，免得影响别的测试的项目列表。
- 训练进度（boardrun 报进度、控制台显示）的方案已给用户（推荐 B：`run.progress`，写进心跳），用户还没选。

### Markdown 嵌套列表、boardrun 改动检查（2026-11-24 晚，提交 61f6026、d0eca96，boardrun 和格式已发布）
- 渲染器的列表原来是平的：所有列表行进一个列表、有序列表总从 1 编号。现在 `common.js` 的 `list()` 按缩进分层：一项拥有它下面缩进更深的行（子列表、续行，再交给 `md()`），嵌套列表里紧跟着的缩进行算续行；有序列表保留起始数字（`<ol start>`）。两位数编号不再伸出左边，任务卡正文加了内边距。起因是用户截图：monitor-bench 的 label-spec-pilot 卡。
- boardrun 检查未提交改动时只看代码，排除 `board`、`NOTES.md`、`REPORT.md`、`CLAUDE.md`（`NOT_CODE`，git pathspec）。

### 会话页（2026-11-24，提交 34aa477）
- 用户要的：已结束的会话不再标「上下文大，建议换新」，整行变灰（`tr.ended`，半透明）；开着的照旧标黄。

### 图解（2026-11-24 做完，提交 b08ee3b…0201395，格式和 boardtool 已发布，控制台已重启）
- 后端：`projects.read_figure_head` 只读 `board/figures/*.html` 开头 8 KB（到 `<body>` 或 `<svg>` 为止）取 title / about / question，扫描结果里单独一个 `figures` 列表；指向 `figures/` 之外的链接不列（和 `/files/` 一致）。检查：开头 8 KB 没有 title、about 指不到、超过 10 MB、链接指向别处。
- 服务：`/files/` 的 `.html` 只放行 `figures/` 下一层，用 `FIGURE_HEADERS` 的 CSP；`legacy-site/` 等旧 HTML 照旧 404。`post_mark` 接受 figures。
- 页面：文档页的一类「图解」，id 是文件名；详情是 `sandbox="allow-scripts"` 的 iframe（固定高度约一屏）加「在新窗口打开」。`setMain` 在每分钟重画时保留同一张图（同文件、同 mtime）的 iframe，图里的操作不丢。
- 测试夹具 `demo/board/figures/lr-warmup.html` 里有一段探测脚本，点击测试靠它验证读不到父页面、localStorage、API，且重画后只加载一次。

### 任务会话改在项目文件夹里开（2026-11-24 做完，提交 42c4650、4fbdd47，格式和 boardtool 已发布）
- 起因：App 按常驻入口分文件夹，`task-start` 开的会话落在「No folder」。用户要一个项目的对话都在项目文件夹里。
- 现在：项目会话写好卡，请用户在项目文件夹里新开对话说「做 <任务 id>」。事实包开头有「本会话 id」（SessionStart 钩子的 session_id），提醒里写着先运行 `board task-begin <任务 id> --session <id>`。
- `task_begin`：和 `task_start` 共用 `_check_start`（卡的状态、一张卡一个对话、最多 4 个、一个项目一张改代码的卡）和 `_prepare_worktree`，打印同一份 `task_prompt`（多一句：对话开在主目录，代码要在 worktree 里改）。不改任务卡。
- 数上限的 `busy_tasks`：tmux 的 task-*/reply-*，加上 `claude agents --json` 里活着、且被一张「进行中」的卡的 sessions（id 或名字）点名的对话；同一张卡只算一次。`task_start`、`dispatch` 也用它。卡已完成的闲置对话不算。
- 控制台任务卡详情有「开工」一行和复制「做 <任务 id>」的按钮。格式、使用说明、设计思路页都改了；全局规则「会话分工」那句的新原文已交给研究服务台（desk-bd），由它给用户看、再分发。
- `task-start` 保留：自动派活、或用户明确要后台开时用。

### 入口合并（2026-11-24，用户确认）
- 只保留 desk 入口：控制台开发的对话也在 App 的 desk 文件夹里开，开场先读 ~/gpu-board/CLAUDE.md 和本文件，代码只在 ~/gpu-board 里改。`rc-gpu-board` 由研究服务台停掉、并从启动名单和规则里去掉。

### 要接着做的
1. **训练进度**（用户 2026-11-24 同意方向：任务卡不做进度清单，只在训练时做）：boardrun 记总步数和每次 log 的时间，控制台显示步数、百分比、预计剩余。前提是各项目的训练改用 boardrun 启动：2026-11-24 查过，三个项目 128 个运行里带心跳的 0 个、写了曲线的 2 个（jev-authz）；用外部框架的（jev-fraud）要在回调里调 `run.log`，由项目会话改、研究服务台协调。控制台和 boardrun 这部分是核心代码，先给用户方案。
2. 全局规则加论文清单那一句：用户 2026-11-24 同意加，原文已发给研究服务台（desk-bd），由它在自己的对话里给用户看改动、分发。monitor-bench 的 54 篇论文已由项目会话搬进清单（5922454）。
3. 以后可以做的（设计思路页第 18 节）：会话页看到其他服务器的会话、手机上看进度、自动回收闲置会话、记录维护的定时轮次、模型分级、迁移辅助。都要先和用户确认。

### 踩过的坑
- 全套测试的偶发失败（2026-11-24 抓到了，11-24 到 11-25 跑了十几遍全套出现 2 次）：`test_frontend.Interactions.test_clicks` 里 `fig_probes` 为空，也就是图解框里的探测脚本偶尔没把消息发回来（`fig_kept` 等其他项都正常）。单独重跑都能过；大约十几次出现一次。原因没查。跑全套时把输出存到文件（不要只看 `| tail`），再遇到可以从这里查：是框没加载完、还是消息被丢了。
- 测试串 `| tail` 后面接 `&& git commit` 时，要先 `set -o pipefail`，否则失败也会提交（今天发生过两次，后来补了提交）。
- h100、h200 拒绝频繁 ssh：收尾程序每台每轮只连一次。
- 另一个偶发失败（2026-11-27 出现 1 次，前后各重跑 6 次都过）：`test_boardrun.Boardrun.test_heartbeat_advances_and_cli_records_exit_code`。原因：心跳线程刚醒来、`finish()` 就执行了，于是在收尾之后又碰了一下 heartbeat 文件。运行结束后控制台只看状态、不看心跳，所以对结果没有影响；要修的话，在 `_beat` 里先看 `_stop` 再写。
- 截图注入假数据：`getJSON` 是 `const`，改不了；要在 `site.js` 之前插脚本替换 `window.fetch`。
- 手写的运行记录「进程不在」不等于被中断：今天收尾程序误标了 jev-fraud 的 4 个运行，其中 3 个其实跑完了，后来已改成只关带心跳的运行。
