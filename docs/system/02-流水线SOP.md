# docs/system/02 流水线 SOP

> 效力：硬规（阶段、入口、闸门）+ 约定（时限目标）。管三条主题线：
> 赛场之上（reel）、网球有故事（explainer）、vibeTennis。
> 赛后开麦（interview）自 2026-11-30 起不再独立成线：受版权限制渐少，
> 改为穿插进网球有故事的原声工段（见 10 册 §6）；下表 interview 列
> 即该工段的流水线口径，不再独立排产。
> 判据：各阶段闸门见 03；成片落库以 `tools/check_*_landed.py` 的独立
> 记录为准，不以执行者自述为准。

## 1. 总原则

1. 发布顺序不可反：**渲（push=false）→ 质检 → 合进 main → 自动推送**。
   Pages 只服务 main，分支上验证推送页必然 404，不算证据。
2. **spec 是内容的唯一真相**：窗口、旁白、封面、比分、推送文案全在
   spec 里。三线无一例外——explainer 的代码内嵌脚本（`_SCRIPTS`）
   是存量欠账，按 06 迁入 `specs/explainers/` 后本条才算全线成立。
3. 慢的不是机器是趟数：每多一趟 Actions 往返约 +8–10 分钟。能本地
   跑满的便宜闸不许拿 runner 当第一道检查；编码参数已实测到顶
   （x264 满核），不许再以「优化编码」立项。
4. 每阶段只有一个唯一入口（见 §2 表）。同功能出现第二个入口，
   按 06 的重复实现处理，不许平行再写一份。
5. 长任务必须分段落盘、断点续跑：失败从最近检查点恢复，
   不整趟重来；进度外部可读（已完成量/总量、当前阶段、最近产出时间）。
6. 每条线每集只有一个执行人；开工三件套（任务、入口、ETA 估计）
   在一个巡检周期内回执，缺一视为未接单。

## 2. 共用阶段（十段，三线同构）

| # | 阶段 | 唯一入口 | 输入 | 输出 | 闸门（03 编号） |
|---|---|---|---|---|---|
| ① | 发现/选题 | `tools/orchestrate.py`（每 10 min）+ `tennislive brief/topic-radar` | 赛程赛果、热点信号 | 候选清单+打分；达标场次认领记 `data/probe_claims/` | G-认领：同场只许一个认领 |
| ② | 取材/事实 | `tools/match_feed.py`、`match_stat_hooks.py`、`find_turning_points.py`、`tactical_research.py` | 逐分 id、官方战报、授权统计 | spec 证据键（`_match/stats/_hit_data/_turning_points`），每数有出处 | G-事实：无出处数字不入 spec |
| ③ | 预制/写稿 | `tools/assemble_spec.py`、`draft_spec.py`；字卡先渲 `render_beat_card.py` | ②事实包 | 除窗口外全字段就绪的 spec 草稿（pending/）、旁白全稿、.xhs.txt、push 元数据 | 离线语速回归估时长 |
| ④ | 源片发现 | `tools/oncourt_feed.py` 等发现件；采访 `collect_oncourt_interviews.py` | 官方频道/WTA 官网/Tennis TV | 源片 URL + 时长/分辨率核验（只要 1080p，同场双剪辑先核 duration） | G-源片：分辨率与时长核验记录 |
| ⑤ | probe | reel：`build_match_reel.py probe`；interview：`build_interview_clip.py subs`（本地） | 源片 URL | 缩略图墙（带时间码）+ scene_cuts + 死球点 + 静音区；采访出双语 ASS 草稿；源片按 sha 内容寻址缓存，跨趟复用 | G-认领校验 |
| ⑥ | 写 spec 定稿 | `build_match_reel.py --dry-run / --check-narration`；封面本地渲 `render_cover_local.py`；`check_polyphones.py` | ③草稿 + ⑤墙/切点 | 正式 spec，**`push.auto` 必须在渲之前写好**；pending 转正走 `promote_reel_draft.py` | G-spec：dry-run 形状闸 + 多音字预检 |
| ⑦ | render | 三线各一条 workflow（见 §3） | 正式 spec + 源片（优先缓存） | 成片 mp4 + render.json 凭证 → Release（L1）；只改注解/推送字段走 reattest，不重渲 | G-产物：见 03 §4 推送前清单 |
| ⑧ | 质检/落库核查 | `pytest -q -n auto` + `tools/check_*_landed.py` + `pipeline_health.py` | 成片、Release、Pages、spec | 绿/红 + 证据落盘；红则回对应段重跑，不整趟重来 | 0 项不合格才算绿 |
| ⑨ | 合并+推送 | 合 main → `auto-push-*.yml` + `tools/auto_push_*_gate.py` → `push_reel.py`（两段式 page→push）→ `publish/pushplus.py` | 已落库成片链接、.xhs.txt | 微信推送 + Pages 复制页/看板更新；账记 `data/*_publish_ledger/` | G-推送：闸全绿才执行推送动作 |
| ⑩ | 发布后 | `reel-cover-upgrade.yml`（每 20 min）→ `tools/cover_upgrade.py` | 48h 内已发片 + 官方图渠道 | 官方图到且机器闸全过 → 换封面重渲重推（默认重推） | 同 ⑦ 产物闸 |

旁路（不进主链）：图文线（knowledge 等；晨报 deck 与快讯卡已于 2026-12-01 整层删除，见 sunset-registry SUN-2026-114～117，共用底座在 render/web_assets）
与授权中文化线（`video-localize.yml`，权利清单前置、无下载器）；
两条旁路的存续状态（现役/冻结/退役）由 Robert 裁定后回写本册。

## 3. 各线差异（只列与共用阶段不同的部分）

| 项 | 赛场之上 reel | 赛后开麦 interview | 网球有故事 explainer |
|---|---|---|---|
| 入口 | `tools/build_match_reel.py`（probe/render）+ `match-reel.yml` | `tools/build_interview_clip.py`（subs/sheet/verify/render）+ `interview-clip.yml` | `src/tennislive/video/explainer.py` + `explainer.yml`（按 slug）；本地看卡 `render_explainer_local.py` |
| spec | `specs/reels/<slug>.json`；顶层=正式、pending/=草稿、waiting-cover/=等封面（目录即状态） | `specs/interviews/<slug>.json`；含转写工件（双 ASR、`en_fixed`、`_request_origin` 哈希链） | 存量在代码 `_SCRIPTS`；目标 `specs/explainers/<slug>.json`（迁移见 06） |
| 特有阶段 | 冷开场=赢球那一刻；逐段 `cx` 横裁 3:4 | verify：runner 第二份 ASR（medium.en）与官网引语交叉校验；verify 与封面扫描并行 | 字卡先行：六屏卡本地看版式再出片 |
| 字幕 | 烧录，中英双语（英小上/中大下底栏口径） | 双语 ASS，逐行修正入 spec | 照原版 ASS 定版（01 §4.3） |
| 声音 | 云健默认，Azure 备选、edge-tts 兜底；原声「说话压、不说话放」 | 原声为主 | 云健；无 BGM（01 §8） |
| 时限目标 | ≤30 分钟端到端 | ≤60 分钟（差值在双 ASR 核验） | 按集登记 |
| 封面 | `versus_poster.py` 固定海报 + 找图链（见 §4） | `interview_cover_scan.py` + 内嵌 cover mode | 封面即首屏卡 |

### 3.1 Flash 栏目（reel 线的无旁白原声集锦形态，2026-12-04 所有者立项）

Flash 不是新线，是 reel 线的一个栏目形态，所有者 2026-12-04 亲定
栏目名并下令首集推送。形态定义（`tools/flash_audio_mode.py` 为准）：

| 项 | Flash |
|---|---|
| 形态 | 无旁白、原声＋BGM、短集锦；成片在所有者自有制作线定版后以母带导入（import-approved，profile=simple / qc=native-rerun） |
| spec | `specs/reels/<slug>.json`；`sources` 只登记母带自身（`approved_master`），segments 是母带时间轴的无缝平铺窗口；`original_audio_mode=flash_registered_master`＋所有者批准号，缺一即 fail-closed |
| 声音 | 母带自带现场声＋解说原声＋BGM（spec.music 登记曲目身份）；无 TTS、无底部字幕轨，角标为画面内嵌图形 |
| 审听 | 改登记口径：逐窗对母带本体审听（ASR 交叉核对），前景人声逐字登记在 `data/audio_reviews/<slug>.json`（schema `tennislive.flash-audio-review.v1`），不要求烧双语字幕；语音质量闸按无旁白身份放行（两项豁免登记 EX-2026-014） |
| 标题 | 微信标题走共用格式 `日期Flash\|主题`（主题 ≤10 字）；所有者定版全标题落 Release 标题位 |

## 4. 封面链（横切三线，收口为单入口）

现状四路并存（找图、选图、合成、换图各线各写一份）为存量欠账；
目标：**找图走 `find_cover_photo.py` 聚合链、合成各线只许调用共用
封面组件、换图只走 `cover_upgrade.py`**。新增封面实现前先查本节，
已有入口能参数化覆盖的，不许新写。封面视觉规格见 01 §7。

## 5. 基础设施风险（列入巡检，不许等爆了再说）

- `YT_COOKIES_TXT` 过期 = 三线 + frame-grab + 编排器一起停摆，
  报错伪装成「视频要登录」：以 `source-health.yml` +
  `tools/yt_cookie_check.sh` 巡检，`mode=cookies` 51 秒诊断法定版。
- GitHub schedule 事件会被平台丢弃：关键节拍不许只靠 schedule，
  巡检须验「最近一次真实运行时间」，不是验配置在册。
- 源片重复下载是第二税：probe/render/换帧各下一遍的历史到此为止，
  一律走 ⑤ 的内容寻址缓存。

## 6. 时限与度量

每集在 publish.json 记：各阶段起止、趟数、机器时间占比。
季度复盘只看两个数：**端到端时长**与**趟数**；机器时间占比
低于三成时，优化对象是趟数不是代码。
