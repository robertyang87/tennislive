# P1 收尾预备：tools 孤儿退场包（现行 main 重核）

- **核查基准**：`robertyang87/tennislive` 现行 main = `32de49e2b11acf08dbf19ad57dc70637970a2646`（2026-11-30，P1 第三刀落地提交），本地部分克隆稀疏检出后逐文件实读，非仅 API 计数。
- **范围**：`tools/*.py` 顶层共 **271 件**（基线 248 件，净增 23）。子包内模块（`tools/alcaraz_voice_review/`、`tools/eala_voice_review/`、`tools/alternate_anims/` 等包内文件）不在本包范围。
- **判定口径（从严）**：一件工具判孤儿须同时满足——① 无任何 py import（真 import 语句，含同目录 `from X import` 与 importlib 路径装载）；② 无 workflow 引用；③ 无 docs/脚本/数据字符串引用。提及分级计：`docs/system/`、`docs/review/` 的治理与评审文档提及**不算**使用引用；`tests/test_repo_hygiene.py` 的 `_SUNSET_STOCK` 底册提及**不算**使用引用（那是退场登记快照）；CLAUDE.md / `.claude/skills/` / 活工具 docstring 的操作性提及算「弱引用」，不判死、转登记观察或存疑。
- **扫描语料**：工作区 5,592 个文本文件（tools/src/tests/.github/docs/.claude/specs/requests/papers/dashboard/skills/staging/.omx/demos/import-zv/video-review/workspace + 根目录文件），逐文件做标识符 token + `tools/<name>.py` 路径 + import 语句三路检索；活引用再做传递闭包（被活文件 import 的不判孤儿）。未落盘目录（data/、research/、assets/、output/）对 A 批另以 GitHub 全仓代码搜索补验（见 A 批证据列）。
- **过程纠错（留痕）**：首轮扫描因目录剪枝条件误伤 `.github/`（`.github` 被 `.git` 前缀误判），workflow 引用全漏，曾误报 6 件零引用；已修复并全量重扫，本文件全部数字为修复后口径。修复后 `check_production_writes`、`openai_editorial_check`、`import_approved_rybakina_almaty`、`import_approved_sabalenka` 四件各有 1 条 workflow 引用，**均非孤儿**（后两件是 import 家族 11-29/11-30 新添的成套件，各带专属 workflow）。

## 总账（基线 34 → 现行 38）

| 项 | 件数 |
|---|---|
| 基线分册孤儿（02 分册 §3.2） | 34 |
| 其中现行 main 已不存在（已删，见 §E） | −2 |
| 其中现行已非孤儿（import 链尾端有专属测试，见 §E） | −2 |
| 基线孤儿在现行仍为孤儿 | 30 |
| 基线后新增孤儿（新工具无引用/旧工具失引用） | +8 |
| **现行孤儿候选合计** | **38** |
| 处置：A 直接删（本包 deletions.txt） | 10 |
| 处置：B 已在 sunset 登记、按登记退场（不重复计） | 13 |
| 处置：C 先登记观察一期再删 | 10 |
| 处置：D 存疑、不进删除批 | 5 |

---

## A. 直接删批（10 件，证据齐全 → deletions.txt）

证据列口径：import / workflow / src / 非底册 tests 四路均为 ∅；docs/other/tools 提及除评审分册外为 ∅；末列为 GitHub 全仓代码搜索（含 data/、research/）的 total_count，其中除本文件外仅命中评审分册 `docs/review/2026-11-30-full-review/01|02`。

| # | 文件 | 证据（四路 ∅ + 其余提及） | 全仓代码搜索 |
|---|---|---|---|
| A1 | `tools/check_published_covers.py` | 仅评审分册 01/02 提及 | total=2（仅分册） |
| A2 | `tools/commons_category_grab.py` | 仅评审分册 02 提及 | total=1（仅分册） |
| A3 | `tools/grab_named.py` | 仅评审分册 02 提及 | total=1（仅分册） |
| A4 | `tools/grab_shortlist.py` | 仅评审分册 01/02 提及 | total=2（仅分册） |
| A5 | `tools/oncourt_hot.py` | 仅评审分册 01/02 提及 | total=3（仅分册，含本文件） |
| A6 | `tools/preview_html.py` | 仅评审分册 01/02 提及；同族 preview_* 其余件各有引用，唯独此件无。本地预览类，基线曾提示手工使用可能——现行全仓（含 CLAUDE.md/skills）零提及，按证据判删 | total=3（仅分册，含本文件） |
| A7 | `tools/probe_card_redesign.py` | 仅评审分册 01/02 提及；废弃通道探针，基线已点名 | total=2（仅分册） |
| A8 | `tools/reel_quality_reference.py` | 仅评审分册 02 提及；基线列为「仅工具间引用」灰区，现行重核工具间 import 亦为 ∅（灰区已澄清） | total=1（仅分册） |
| A9 | `tools/render_asiad_draws.py` | 仅评审分册 01/02 提及 | total=2（仅分册） |
| A10 | `tools/render_china_local.py` | 仅评审分册 01/02 提及；本地预览类，同 A6 口径 | total=2（仅分册） |

删除方式：git rm，git 历史可找回；10 件均不在 sunset 登记表、不在 hygiene 底册，删除不触发任何登记/判据连带修改。

## B. 已在 sunset 登记的孤儿（13 件，不进 deletions.txt、不重复计）

以下 13 件与 A 批同样通过孤儿三路核查（其 tests 提及全部来自 `test_repo_hygiene.py` 的 `_SUNSET_STOCK` 底册，非使用引用），但退场已由 `docs/system/sunset-registry.md` 登记在案（退场日一律 **2027-02-28**，退场动作「删除（git 历史可找回）」），本包只对齐编号、确认证据，执行时按登记表走、删后在登记备注列销账。

| SUN 编号 | 文件 | 补充证据 |
|---|---|---|
| SUN-2026-035 | `tools/build_grand_slam_short.py` | 唯一工具提及是 `tools/build_grand_slam_v2.py:4` docstring「对照 v1 的关键差异」（历史对照，非 import）；另 docs/grand-slam-vertical-video.md、docs/review-2026-07-25.md 均为历史文档 |
| SUN-2026-036 | `tools/build_nishikori_career_farewell.py` | 被 SUN-2026-038 import——链内两件同在登记批，须同批删 |
| SUN-2026-037 | `tools/build_nishikori_opening_candidate.py` | 除治理/底册外零提及 |
| SUN-2026-038 | `tools/build_nishikori_story.py` | import SUN-2026-036，与其同批 |
| SUN-2026-040 | `tools/build_zheng_wildcard_story.py` | 被 SUN-2026-044 import，同批删；docs/research/zheng-wildcard-2026-09-08.md 为历史研究记录 |
| SUN-2026-041 | `tools/check_shelton_release.py` | docs/reviews/shelton-ncaa-story/delivery.md 为历史交付记录 |
| SUN-2026-042 | `tools/make_chengdu_ng_cards.py` | specs/reels/chengdu-ng-kouame.json 的 `_visual_review` 为历史出处字符串，非执行引用 |
| SUN-2026-043 | `tools/package_nishikori_farewell.py` | 除治理/底册外零提及 |
| SUN-2026-044 | `tools/package_zheng_wildcard_story.py` | import SUN-2026-040，与其同批 |
| SUN-2026-045 | `tools/prepare_icons_story_source.py` | 除治理/底册外零提及 |
| SUN-2026-046 | `tools/prepare_vacherot_story.py` | 除治理/底册外零提及 |
| SUN-2026-048 | `tools/refresh_icons_approved_cover.py` | 除治理/底册外零提及 |
| SUN-2026-049 | `tools/review_noskova_audio.py` | 除治理/底册外零提及 |

注：删 B 批文件不影响 `test_repo_hygiene.py`——其候选集由磁盘扫描实时产生，底册 `_SUNSET_STOCK` 是历史快照（内含已不存在的 `tools/review_zheng_rebuild.py`，见 §E，可顺手清理、非必须）。

## C. 先登记观察一期再删（10 件，建议新登 sunset）

共同特征：代码三路（import/workflow/src/tests）全 ∅，但有操作性文档提及——属「可能仍在手工/按文档调用」类，按基线分册对本地工具的告诫不直接删。建议：补登 sunset-registry（退场日建议与存量批齐平或顺延一期），观察一期内无新引用再删；若确认仍在用，改登「常驻手工工具」豁免。

| # | 文件 | 文档提及证据 |
|---|---|---|
| C1 | `tools/analyze_copy_patterns.py` | docs/copy-patterns-notes.md、docs/copy-pipeline-spec.md（文案流水线规格文档） |
| C2 | `tools/check_card_logo.py` | CLAUDE.md |
| C3 | `tools/check_draft_matchup_order.py` | .claude/skills/tennis-pipeline-ops/SKILL.md |
| C4 | `tools/preview_transitions.py` | CLAUDE.md、.claude/skills/tennis-video-craft/SKILL.md、docs/transition-presets.md |
| C5 | `tools/rank_frame_sharpness.py` | CLAUDE.md、.claude/skills/tennis-cover-photos/SKILL.md、docs/pr-allowance-research.md、docs/rain-delay-research.md；另 tools/face_checks.py:887、tools/identify_player_frame.py:35 注释提及（历史口径引用，非 import），specs 两件数据提及 |
| C6 | `tools/read_grand_slam_rulebook.py` | docs/newshook-topics.md |
| C7 | `tools/reel_tts_bundle.py` | docs/reel-frozen-tts-bundle.md（冻结 TTS 包规格文档） |
| C8 | `tools/render_explainer_local.py` | CLAUDE.md（基线已注「文档有提及」） |
| C9 | `tools/render_story_annotation_set.py` | docs/story-annotations-reuse.md |
| C10 | `tools/render_transition_card.py` | docs/global-transition-cards.md（全站转场卡设计文档，名字带 global，复用可能未定） |

## D. 存疑（5 件，不进任何删除批）

| # | 文件 | 存疑理由（证据） |
|---|---|---|
| D1 | `tools/preview_venue_crop.py` | 活工具的操作文档把它写成**必经手工步骤**：tools/add_venue.py:11、tools/fetch_venues.py:75、tools/probe_venue_photos.py:18 与 :496 均写「必须过 `tools/preview_venue_crop.py`」；.claude/skills/tennis-cover-photos/SKILL.md 亦提及。无 import 但流程在用，删前须先改这三件的文档指向 |
| D2 | `tools/eala_voice_review.py` | 同名子包 `tools/eala_voice_review/README.md:8,11` 指名它是入口：`python tools/eala_voice_review.py --stage prepare/analyze`（Eala/Shi 现行听审工具链）。基线后新增件，按包内文档判在用 |
| D3 | `tools/lookup_player_meta.py` | 常驻手工 CLI：封面国旗+即时排名（所有者 2026-08-02 定规）的取数工具，specs/reels/ 11 件的 `_why` 出处文本逐字记其命令（如 specs/reels/eala-osaka.json 记 `PYTHONPATH=src python3 tools/lookup_player_meta.py "Alexandra Eala" "Naomi Osaka" --dates 20260801`）；tools/assemble_spec.py:705 注释引用其说明；.claude/skills/tennis-poster-layout/SKILL.md、docs/copy-pipeline-spec.md 提及。建议改登常驻手工工具、不退场 |
| D4 | `tools/tagger_photo_revision.py` | 本地语料 5,592 文件零命中（单集工具，2026-11-01 d4a937fd 随 Tagger 一集建）；但全仓代码搜索补验被 GitHub 搜索 API 限流（403 rate limit）打断，data/、research/ 未覆盖——按「证据齐全才进删除批」口径暂置存疑，补搜通过后可转 A 批 |
| D5 | `tools/vacherot_year_story_photos.py` | 同 D4：本地语料零命中（单集工具，2026-11-02 baf6e333 随 Vacherot 年终故事建），全仓代码搜索未完成，补搜后可转 A 批 |

## E. 对基线分册数字的纠正（以现行为准）

1. **2 件已删、不在现行 main**：`tools/review_zheng_rebuild.py` 与 `tools/probe_minimax_vision.py` 已于 2026-10-12 提交 `82e2c595`（"Remove all DeepSeek and MiniMax code repo-wide"）删除（同提交另删 `tools/probe_minimax_tts.py`——基线称其「靠测试吊命」，现行亦已不存在）。基线 34 件的口径自此失效 2 件。
2. **登记销账建议**：sunset-registry 中 **SUN-2026-050**（review_zheng_rebuild）与 **SUN-2026-034**（audit_zheng_presser_minimax，同为 82e2c595 所删、现行不存在）的登记对象均已不存在，建议在登记备注列直接销账，避免 2027-02-28 到期巡检误报。
3. **2 件已非孤儿（基线灰区澄清）**：
   - `tools/render_brand_logo.py`：被 `tools/render_collection_cover.py:49` 真 import（`from render_brand_logo import BALL, SEAM, icon`），后者有专属测试 tests/test_collection_cover.py——链尾有测试，非孤儿。
   - `tools/mp4_duration.py`：被 `tools/platform_stats.py:80` 真 import（`from mp4_duration import mvhd_seconds`），后者有专属测试 tests/test_platform_stats.py 且被 tools/analyze_stats.py import——非孤儿。基线 §3.2 注的「仅工具间引用灰区」现行已可判活。
4. **总量修正**：tools 顶层件数 248（基线）→ **271**（现行）；孤儿率 34/248=13.7%（基线）→ 38/271=14.0%（现行候选口径），其中证据齐全可直接删者 10 件、已登记待退场 13 件。

## 方法局限（留痕）

- 动态拼路径（如 `f"tools/import_approved_{slug}.py"`）静态扫描抓不到：import 家族已逐件以 workflow 实文件核对（现行家族各件均有专属 workflow 或已被统一工具覆盖，不在本包名单）；A 批另经全仓代码搜索复核，D4/D5 的补验待搜索 API 限流解除后补跑。
- 本包只判「引用存否」，不判「功能是否被替代」：如 build_grand_slam_short 与 build_grand_slam_v2 的替代关系按 B 批登记处置，不影响删除结论。
