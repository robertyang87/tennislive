# tennislive 🎾 · 网球时差

一个网球内容账号的**生产线**：从赛程赛果数据出发，选题、写稿、配音、剪辑、质检、
推送，整条链跑在 GitHub Actions 上。底层是一套 WTA / ATP 巡回赛的北京时间
赛程赛果 CLI——它现在是这条线的取数底座，不再是这个仓库的主业。

> ⚠️ **动手之前先读 [`docs/system/00-总纲.md`](docs/system/00-总纲.md)**（本仓唯一平台中立规范源：视觉、流水线 SOP、闸门、命名归档、资源分层与代码红线）。
> [`AGENTS.md`](AGENTS.md) / [`CLAUDE.md`](CLAUDE.md) 仅作各平台入口指针与操作约定；
> 这份 README 只回答一件事：**这个仓库里有什么，怎么跑起来。**

## 栏目

栏目名印在每张卡的片头、封面小标签和小红书落款上。它是**对读者的承诺**，
所以哪条片子归哪个栏目是内容问题，不是排版问题。锚点只有一个动作——**握手**：

| 栏目 | 相对握手 | 承诺 | 单位 | 生产线 |
|---|---|---|---|---|
| **赛场之上** | 打到握手为止 | 比赛本身：集锦画面 ＋ 配音讲清走势、转折和回应（含 Flash 变体） | 一场 | 集锦视频 |
| **网球有故事** | —— | 一个人人见过、没人讲得清的网球现象，讲清它的来历和现在（含嵌入采访段） | 一个现象 | 解说视频 |
| **vibeTennis** | —— | 网球背后的物理、生物力学与数据硬核科普（3D 渲染 + 双语） | 一个命题 | 3D 科普视频 |
| ~~**赛后开麦**~~ | 话筒递过来 | ~~打完的人自己怎么说~~ **2026-11-30 起停作独立栏目**，采访段并入「网球有故事」（`docs/system/02-流水线SOP.md`） | 一句话 | 嵌入采访段 |
| ~~**开球之前**~~ | 之前 | ~~还没开打的比赛，把两边这几年的来路摆在一起~~ **2026-08-17 起不做新的**（判据 `test_解说视频的栏目只剩网球有故事一个`） | 一场 | 解说视频 |

栏目怎么选、撤掉过哪些、为什么只留这几个，见 [`docs/columns.md`](docs/columns.md)；
日常运营口径见 [`docs/column-operations.md`](docs/column-operations.md)。

## 快速开始（本地 CLI）

```bash
pip install -e .

tennislive today                    # 今日总览：赛果 + 进行中 + 赛程（北京时间）
tennislive results --date yesterday # 昨日赛果
tennislive schedule --date tomorrow # 明日赛程
tennislive live                     # 进行中的比赛
tennislive coverage                 # 数据源与赛事覆盖报告（一张 coverage.txt）
tennislive brief                    # 网球热点简报：扫新闻 → 聚热点 → 一条推送
```

所有时间均为北京时间；`--date` 支持 `YYYY-MM-DD` / `today` / `yesterday` /
`tomorrow` / `±N`，`--json` 输出原始 JSON。渲卡片图要中文字体
（Ubuntu：`sudo apt install fonts-noto-cjk fonts-noto-color-emoji`）。

还有几条底层命令，日常不直接用：`topic-radar` / `flash-radar`（只出候选队列，
日常走 `brief`）、`explainer`（解说视频）、`publish`（发布）。

> `tennislive digest`、`content`、`flash-card`、`knowledge-adhoc` 已退场删除（见 `docs/system/sunset-registry.md` `SUN-2026-114`–`117`）。

## 三条视频生产线

片子的内容写在 `specs/` 里的一份 JSON（**spec 是内容的唯一真相**：窗口、旁白、
封面、比分、推送文案都在里面），工作流按 spec 出片。

| 线 | 工作流 | spec | mode |
|---|---|---|---|
| **赛场之上**（集锦复盘） | `match-reel.yml` | `specs/reels/<slug>.json` | `probe` 下源片出缩略图墙和死球切点 → `cover` 只出封面 → `narration` 只查旁白装不装得下 → `render` 出成片（渲完只改了注解/推送字段就 `reattest`：不重渲、重出质检凭证，先跑 `tools/reattest_check.py --slug <slug>`）→ `push` 推已落库的成片 |
| **网球有故事**（解说） | `explainer.yml` | `specs/explainers/<slug>.json` | 直接 `slug` 出片 |
| **vibeTennis**（3D 科普） | `vibetennis.yml` | `specs/vibetennis/<slug>.json` | Three.js 分段渲染 + 字幕叠加 + `finalize` / `release` / `push` |
| **赛后开麦**（存量/嵌入采访） | `interview-clip.yml` | `specs/interviews/<slug>.json` | `subs` 取字幕切行 → `cover` 扫封面候选 → `render` 验封面与转写后编码 → `push` |

配套的小红书正文是同名的 `.xhs.txt`（改文案不用重渲，它不在渲染那条哈希链上）。

出片之前**先在本地把便宜的闸跑满**，别拿 runner 当第一道检查：

```bash
python3 tools/build_match_reel.py render --spec specs/reels/<slug>.json --outdir /tmp/tennislive-check --dry-run
python3 tools/build_match_reel.py render --spec specs/reels/<slug>.json --outdir /tmp/tennislive-check --check-narration
python3 tools/production_test_scopes.py --base origin/main --head HEAD --outdir /tmp/production-test-scope
mapfile -t targets < /tmp/production-test-scope/pytest-args.txt
PYTHONPATH=src pytest "${targets[@]}" -q -n auto --dist loadfile       # 按实际改动选择产线
```

⚠️ `--dry-run` 报「第 N 段落在估算的误差里」＝**判不了**，不是没问题——那时必须
补跑 `--check-narration`。一趟 render 是 7~15 分钟，本地这几秒买的是不用重来。
整条快路的账（为什么慢的是趟数不是渲染）见
[`docs/thirty-minute-pipeline.md`](docs/thirty-minute-pipeline.md) 和
[`docs/video-production-fast-path.md`](docs/video-production-fast-path.md)。

2026-10-13：普通赛场之上默认保留现场原声大小，移除响度处理、源片/成片响度扫描及增益对比。音轨存在与时长、配音读音、字幕和发布凭据继续检查。说明见 [原声与检查策略](docs/reel-preserve-source-audio.md)。

配音预检现在可导出真实 MP3 与词边界，正式渲染严格复用相同字节；工作流自动传输小快照，避免下载整部影片再审音。调用与失效规则见 [配音快照使用说明](docs/reel-frozen-tts-bundle.md)。

三条主线的代码/运行记录审查、已实施减负与验证边界见
[2026-10-04 流水线审查](docs/review-video-pipelines-2026-10-04.md)。

### Edge TTS 调用

2026-10-12 实测：`edge-tts 7.2.8` 的旧合成端点返回 403，加载仓库的新端点适配后可以正常生成音频。当前需要显式加载适配文件；仅设置 `TENNISLIVE_TTS_BACKEND=edge` 不会切换连接端点。

在仓库根目录运行：

```bash
python -m pip install edge-tts==7.2.8
PYTHONPATH=tools/alcaraz_voice_review/runtime \
python -m edge_tts --voice zh-CN-YunjianNeural --rate=+6% --pitch=+0Hz \
  --text "阿卡的反扑，停在抢七最后关头。" --write-media test.mp3
```

如果当前环境需要 `HTTPS_PROXY` 代理，给上面的命令额外加上 `--proxy "$HTTPS_PROXY"`；CLI 默认的 `proxy=None` 会覆盖适配文件的代理默认值。适配文件虽然存放在阿卡审音目录中，这条直接合成命令可以使用任意文本。文件配音、原生旁白检查、代理与验证边界见 [Edge TTS 使用说明](docs/edge-tts-usage.md)。

## 无人值守编排

`orchestrate.yml` 每 10 分钟扫一次赛果赛程，打分、路由、去重，再自动 dispatch
probe 并备料；候选报告写进 job summary，不用翻日志。往下接
`reel-auto-ready.yml`（草稿转正）、`auto-push.yml`（合进 main 之后按 `push.auto`
统一自动推送各栏目）。发出去之后，`reel-cover-upgrade.yml`
每 20 分钟查一次近 48 小时的抽帧封面：官方图一到、机器闸全过就换图重渲重推
（`tools/cover_upgrade.py`，账在 `data/cover_upgrades.json`）。

状态看板和复制页共用一个 GitHub Pages 部署（`pages.yml`），
观测口径见 [`docs/orchestration-observability.md`](docs/orchestration-observability.md)。

其余工作流覆盖健康巡检与探测（`source-health.yml`、`pipeline-health.yml`、
`fetch-media.yml`、`voice-review.yml`、`import-source.yml` 等，详见 `.github/workflows/`）。

## 发布链路

一条片子的默认终点是**发出去**，不是等指示：

    渲（push=false，在分支上）→ 质检 → 合进 main → 自动推送微信

顺序不能反：**推必须排在合并之后**，GitHub Pages 只服务 `main`，复制页那个按钮
在分支上永远是 404。质检清单（`check_reel_landed` 0 项不合格、当前产线 CI 绿、旁白装得下、
切词没假词、成片链接探得到）写在 `CLAUDE.md`「渲完 → 质检 → 直接推微信」那一节。

制作返工、慢测试实测和已修复的前置检查见 [视频制作耗时复盘](docs/reel-speed-review-2026-10-12.md)。审听文件按 review index 的真实路径核验：`python tools/reel_review_files.py --slug <slug>`；在任何暂存或推送之前先排除证据缺失与变更。

最新[制作效率与质量优化](docs/video-production-efficiency-2026-10-13.md)记录图片与字宽缓存实测、编码前字幕检查、原生输入归档，以及下一期从素材到微信回执的执行顺序。

[产线测试分层](docs/production-test-scopes.md)说明比赛、采访、讲解和新闻视频的自动选择范围；跨线公共检查照跑，未知与基础改动、每日及手动检查走全量。

[逐帧比分板缓存与字幕预览](docs/reel-mask-caption-preview.md)说明如何复用动态蒙版，以及在整片编码前用真实帧核对字幕与破发点、盘点等提示条的位置。

[交付前并行探活](docs/reel-delivery-readiness.md)说明复制页与视频同时等待、图片地址去重及最多四路检查，附可复现 HTTP 计时；原有发送门禁继续执行。

[拼接与最终编码衔接](docs/reel-encode-startup.md)说明如何减少一次全尺寸中间编码，保持原有音频截止与最终画质，并记录重复依赖安装的实测。

字幕位置调整见[逐段字幕下锚](docs/reel-caption-bottom-windows.md)；保留已有原音轨、组合已核原生画面见[原生流合成](docs/native-reel-stream-composition.md)。[微信交付计时](docs/reel-delivery-sla.md)从收到素材计到实际回执，不能把渲染完成当成交付完成。

产物各走各的通道，别混：

| 东西 | 去哪儿 | 为什么 |
|---|---|---|
| 成片 mp4 | **GitHub Release** | 不进 git（仓库里 0 个 mp4）；git 的 100 MiB 限制不该拿片长去换 |
| 卡片图 / 海报 | **jsDelivr**（`src/tennislive/cdn.py`） | 钉在 commit 上、永久可取；主机名一个地方定，用 `TENNISLIVE_JSDELIVR_HOST` 换镜像 A/B |
| 复制页 / 看板 | **GitHub Pages** | 手机上一键复制标题和正文 |

### PushPlus 推送到微信

1. 在 [pushplus.plus](https://www.pushplus.plus) 微信扫码注册，复制 token
2. 仓库 Settings → Secrets and variables → Actions → 新建 Secret：`PUSHPLUS_TOKEN`
3. 仓库 Settings → Pages 选择 `main` 分支根目录发布（复制页要它）

⚠️ **不要配 `PUSHPLUS_SECRET_KEY`**（这里原来教人配，是反的）。配上它就走 PushPlus
自己的图床，而那条路：①图片 **30 天后自动删**，老推送到期变裂图；②要会员；
③开放接口默认禁用，开完还有一道安全 IP 白名单，而 GitHub runner 的出口 IP 每趟
都不一样。实测配着它反而每趟先吃一个 `code=401`，再退回 jsDelivr。
不配＝直接走 jsDelivr，严格更好。判据 `test_不许再给工作流配PUSHPLUS_SECRET_KEY`。

### 公众号 API（可选，存草稿 / 发布）

**前提**：已认证的公众号（个人未认证订阅号没有草稿/发布接口权限）。

| Secret | 说明 |
|---|---|
| `WECHAT_APPID` / `WECHAT_APPSECRET` | 公众号 AppID / AppSecret |
| `WECHAT_API_PROXY` | 固定出口 IP 的 HTTP 代理，如 `http://user:pass@1.2.3.4:8080`（见下） |
| `ATP_PROTENNISLIVE_TOKEN` | ATP ProTennisLive Bearer JWT（需 Tournament Claims），用于官方逐场技术统计 |
| `SPORTRADAR_API_KEY` | Sportradar Tennis API key，技术统计备用源 |

Variables：`WECHAT_MODE` = `off`（默认，只生成文件）/ `draft` / `publish`（慎用）；
`SPORTRADAR_ACCESS_LEVEL`（试用账号默认 `trial`）；`TENNISLIVE_VISUAL_FETCH` =
`on`（默认，多源检索图片，授权信息仅记录）/ `off`。

> ⚠️ **IP 白名单**：微信取 access_token 要求调用方 IP 在公众号后台白名单内，而
> GitHub Actions 出口 IP 不固定。两种解法：①自建固定 IP 代理，配
> `WECHAT_API_PROXY` 并把代理 IP 加进白名单；②不走 API——用 PushPlus，或直接把
> `wechat.html` 粘进公众号编辑器（1 分钟的事）。

### 小红书

小红书**没有对个人创作者开放发帖 API**，第三方自动发帖有封号风险，所以这里只生成
「复制即发」的内容包：`xiaohongshu.txt` 第一行是标题、其余是正文，`cards/` 里的
竖版图按顺序配图。不使用模拟登录或第三方群控。
写法口径见 [`docs/xiaohongshu-playbook.md`](docs/xiaohongshu-playbook.md)。

## 数据源

| 源 | 角色 | 说明 |
|---|---|---|
| ESPN 公开比分接口 | **赛程赛果主源** | 无需鉴权，聚合 ATP/WTA；适合在 Actions 里跑 |
| flashscore feed | **逐分与赛果交叉源** | 一次请求管两个巡回赛；比赛用时不要只信它（实测偏长过） |
| WTA / ATP 官方接口 | **排名、签表、技术统计** | WTA `players/ranked`（参数少一个就 400）、ATP 走 protennislive posting |
| 大满贯官方 feed | **轮次、场地** | `tools/slam_feed.py`——编排器 dispatch 之前用它补齐 round/court（flashscore 不给这两个字段）。runner 上通，**沙箱恒 403**，别拿沙箱的结果下结论 |
| TNNS Live | **统计补源** | 单独一档，不塞进常规链 |
| SofaScore | 赛程赛果备用 | 数据较全但可能限制数据中心 IP；失败原因进覆盖报告 |
| Sportradar Tennis v3 | 授权技术统计 | 配了 key 才启用，补总得分、发球、Ace/双误、破发点 |
| Google News 官方域名索引 | 媒体热点信号 | 只读官方域名与白名单媒体的标题、来源、时间，不复制正文 |
| Google Trends / 中文平台热搜 | 搜索升温信号 | 用于加权选题，不作为比赛事实 |

程序会聚合可用的比分源，按球员、项目和北京时间日期跨源去重。`coverage.txt` 列出
各级别赛事命中场次、每个源的健康状态、专业统计有没有授权——**不静默降级**。

⚠️ **空结果 ≠ 不存在**：限流、分类名猜错、解析层级写错，看起来和「没有」一模一样。
查空要先自证是真空，判据和踩过的坑在 `.claude/skills/tennis-media-sources/`。

本项目不在 Actions 里自动抓取 ATP、WTA、TDI 或大满贯的**网站页面**。官网适合人工
核查，批量自动访问需遵守各站条款；要稳定可发布的逐场技术统计，请配置有使用权的
供应商 API。

### 源片：YouTube 的登录态 `YT_COOKIES_TXT`

源片全来自 YouTube，而机房 IP 一律被按机器人挡掉——唯一的通行证是仓库 Secret
`YT_COOKIES_TXT` 里那份登录态 cookie（Netscape 格式的 cookies.txt 原样粘进去）。
**它会过期**，过期之后赛场之上、赛后开麦、场上采访、frame-grab、编排器一起停摆。

⚠️ 滚到眼前的报错是 `Sign in to confirm you're not a bot`，**读起来像视频本身要登录**，
其实指向三件事里的某一件：这份 cookie 真的死了、这一阵子被限流、或者缺
`yt-dlp[default]`（那条见「开发」那节）。别猜——`match-reel` 的 `mode=cookies`
什么都不产、**51 秒**，它真取 3 秒媒体流并按日志替你分因。
⚠️ **也别急着重导**：2026-09-19 有过四趟全红、secret 一个字没改、五小时后自己好了。

重新导出和更新的步骤在 [`docs/youtube-cookies-refresh.md`](docs/youtube-cookies-refresh.md)。

## 模型通道（已移除）

2026-10-12 起模型通道整体移除，仓库不再调用任何外部 LLM，也不需要任何
模型密钥。`tennislive brief` 只做扫新闻、聚热点、抓正文与热度排序，不再
生成中译和要点，产物里会照实写明；采访与解说的草稿、翻译改由人工撰写、
审定后落 spec，确定性闸照常读 spec 把关。

⚠️ **译名以译名表为准**（见下面「中文化」）：比如 Rybakina 是**莱巴金娜**，
不许凭印象或机器翻译写成别的译法。

## 中文化

- 球员译名 **1126 条**：`zh/player_names_top500.json`（ATP/WTA 各 500，
  按官方排名快照生成，**它说了算**）＋ `zh/players.py` 的 `PLAYER_ZH` 452 条兜底
- 赛事中文名 **225 站**、级别 219 条（大满贯 / 1000 / 500 / 250，合办站按巡回赛区分）
- 轮次、场地、项目术语，国家中文名与旗帜 emoji
- 未收录的名字自动回退英文原名，不影响运行；欢迎 PR 补充

⚠️ **写稿时人名不要手打，先查表**；改译名**两张表都要看**，判断改没改对直接调
`player_zh()`，别看文件内容。判据 `test_人名要以译名表为准`。

## 项目结构

```
src/tennislive/
├── cli.py            # 命令行入口
├── models.py         # 统一数据模型
├── timeutil.py       # 北京时间工具
├── cdn.py            # jsDelivr 主机名（一个地方定）
├── qa.py             # 质检
├── sources/          # ESPN / flashscore / SofaScore / TNNS / 官方赛程与统计 / 排名
├── zh/               # 中文化：球员 / 赛事 / 轮次 / 国家
├── research/         # 新闻聚类、正文抓取、选题雷达、配图检索
├── render/           # 终端表格 / 公众号 / 小红书 / 卡片图 / 推送 / 封面
├── video/            # 解说视频、TTS、字幕、示意图、水印、片尾
└── publish/          # 公众号草稿 API / PushPlus

specs/                # 片子的内容真相：reels / explainers / vibetennis / interviews / stories
tools/                # 出片、探测、质检、编排脚本（别每次现搓）
tests/                # 全仓规范、合同与行为判据测试集
docs/system/          # 唯一平台中立规范源（00–11、exceptions、sunset-registry）
docs/                 # 栏目、快路、版式、取材、复盘档案
.claude/skills/       # 主题档案，按需加载
.github/workflows/    # 生产线、自动推送、编排、探测与自检工作流
.github/actions/      # 共用 CI Composite Actions（setup-tennislive）
```

## 开发

```bash
pip install -e ".[dev,webrender,visualqa]" "yt-dlp[default]"   # 和 ci.yml 那行对齐
pytest -q -n auto
```

`ruff` 不用单独跑：它是**由测试调起来的**（`test_match_reel.py` 里那条
`ruff check --select F821`，整个仓库不许有未定义的名字）。`pytest` 就是唯一入口。

⚠️ `pytest -n auto` 的**退出码会骗人**——判据是输出最后那行统计
（`N failed, M passed`），不是 `exited with code 0`。

⚠️ `yt-dlp` 必须装 `[default]`，它才带 `yt-dlp-ejs`。少了它不报「装少了」，而是
`n challenge solving failed` + `Only images are available`，**看起来像「这个视频没有
格式」或者「cookie 过期了」**。判据 `test_装yt_dlp一律要带default`。

Claude Code on the web 的一次性容器由 `.claude/hooks/session-start.sh` 自动配齐
（项目依赖、中文字体、ffmpeg），装的东西和 `ci.yml` 对齐，判据
`test_会话启动钩子装的东西要和CI对齐`。

**规则要落成测试，别只写在文档里**——而且写完要**反向验证**：把错误放回去，确认
那条测试真的会红。恒真的断言和绿灯长得一模一样。

## 权利与合规

**图片**：来源以来源自己的描述/分类为准，**不靠看图推断**；时间、地点、人物三样都要
对得上。许可名、作者、来源 URL 全程记录（缺失记 `unknown` / `unverified`），检索不以
授权状态过滤，发布前的权利判断由人工检验环节负责。画面上不烧录署名，出处记在
`assets/**/credits.json` 和 `visual_sources.json`。

**外媒内容**采用「研究后入库、Action 只消费」：只保存标题、媒体名、发布日期、原文
链接、报道角度，以及可核验的共识 / 分歧 / 数据点，**不保存媒体文章正文**。

**视频中文化**不改变原视频的版权状态。只有自有素材、明确书面授权、公共领域素材，或
许可条款明确允许改编并在目标平台再发布的素材，才可以进入流程；每条在处理前留下权利
记录（原始链接、权利人、取得方式、许可名称与适用范围、是否允许下载/改编/翻译/再发布、
必须展示的署名与限制）。权利不清时只输出原创文字摘要和原文链接，不下载、不烧字幕、
不导出成片。ATP/WTA、赛事方、转播商和媒体账号「公开可看」不等于「允许搬运」，翻译和
加字幕也不能替代授权。

授权确认后，在仓库里准备视频、原文 SRT 和授权清单，手动跑
`.github/workflows/video-localize.yml`；它会生成中文字幕、带字幕成片、署名文本和
`rights-audit.json`。清单格式与本地命令见
[`docs/video-localization.md`](docs/video-localization.md)。**该工作流没有下载器**，
也不会绕过平台水印或访问控制。

## 免责声明

公开比分仅供个人学习与资讯参考，请以赛事官方信息为准；技术统计仅在配置授权 API 后
启用。发布到社交平台时请遵守平台规则、供应商许可与数据来源的使用条款。
