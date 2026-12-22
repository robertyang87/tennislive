# docs/system/sunset-registry.md — 一次性产物退场登记表

> 效力：硬规的登记面（04 §6）。判据：`tests/test_repo_hygiene.py`
> （`test_一次性件都登记在sunset表里` / `test_新增一次性件必须带sunset文件头`）
> + 08 第 6 行的巡检机制。
>
> 规矩：一次性 workflow/脚本**建时登记**（本表一行 + 文件头 `sunset:` 一行，
> 缺一不许合并）；退场动作执行后在备注列销账，**登记行只增不删**（留趋势）；
> 到期前 14 天巡检开 issue，到期 30 天未处置升硬闸（03 §3.3 同机制）。
> **不许以「以后可能用」续命**；真要复用的按通用工具重写并改名（04 §6.3）。

## 存量首批登记（2026-11-30）

首批共 50 条：一次性 workflow 23 条（02 分册 §6.1 点名的 19 条——
import-approved 7 + land-approved 6 + noskova 4 + source-yuan-review +
wang-vekic-visual-diagnostic——另加同模式的 import-*-release /
import-hangzhou-masters / publish-medvedev24-approved 4 条）；
工具 27 件（import 家族 10 件 + 单集 build/package/prepare/评审类 17 件，
与 02 分册 §3.2 的单集化石清单同源）。退场日一律 2027-02-28
（一季内清完，04 §6.4），备注统一注明「存量首批登记」；
其中 import/land/publish 家族优先按 06 §3.4 参数化收敛，
能收敛的退场动作即收敛完成之日执行，不必等到期。

| id | 对象 | 用途 | 关联 slug/事件 | 登记日 | 退场日 | 退场动作 | 备注 |
|---|---|---|---|---|---|---|---|
| SUN-2026-001 | `.github/workflows/import-approved-china.yml` | 已批准素材导入通道（中国赛季批次） | china 批次 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-002 | `.github/workflows/import-approved-laver.yml` | 已批准素材导入通道 | laver-cup | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-003 | `.github/workflows/import-approved-rna10.yml` | 已批准素材导入通道 | rna10 批次 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-004 | `.github/workflows/import-approved-speech.yml` | 已批准演讲素材导入通道 | speech 批次 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-005 | `.github/workflows/import-approved-zheng-andreeva-beijing.yml` | 已批准素材导入通道 | zheng-andreeva-beijing-2026-final | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-006 | `.github/workflows/import-approved-zheng-mertens-beijing.yml` | 已批准素材导入通道 | zheng-mertens-beijing-2026-sf | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-007 | `.github/workflows/import-approved-zhou-musetti.yml` | 已批准素材导入通道 | zhou-musetti | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-008 | `.github/workflows/import-djokovic34-release.yml` | Release 素材导入通道 | djokovic34 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-009 | `.github/workflows/import-hangzhou-masters.yml` | 已批准素材导入通道 | hangzhou-masters | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-010 | `.github/workflows/import-nishikori-release.yml` | Release 素材导入通道 | nishikori-career-farewell | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-011 | `.github/workflows/land-bu-approved.yml` | 已批准成片落库通道 | bu-yunchaokete | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-012 | `.github/workflows/land-djokovic-approved.yml` | 已批准成片落库通道 | djokovic | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-013 | `.github/workflows/land-khachanov-approved.yml` | 已批准成片落库通道 | khachanov | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-014 | `.github/workflows/land-tabilo-approved.yml` | 已批准成片落库通道 | tabilo | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-015 | `.github/workflows/land-yuan-approved.yml` | 已批准成片落库通道 | yuan | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-016 | `.github/workflows/land-zhang-approved.yml` | 已批准成片落库通道 | zhang | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-017 | `.github/workflows/noskova-final-render.yml` | 单集终版渲染 | noskova-alexandrova-20261006 | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-018 | `.github/workflows/noskova-final-review-export.yml` | 单集评审导出 | noskova-alexandrova-20261006 | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-019 | `.github/workflows/noskova-final-source-review.yml` | 单集源片评审 | noskova-alexandrova-20261006 | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-020 | `.github/workflows/noskova-svitolina-source-probe.yml` | 单集源片探针 | noskova-svitolina | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-021 | `.github/workflows/publish-medvedev24-approved.yml` | 已批准单集推送通道 | medvedev24 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-022 | `.github/workflows/source-yuan-review.yml` | 单集源片评审 | yuan | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-023 | `.github/workflows/wang-vekic-visual-diagnostic.yml` | 单事视觉诊断 | wang-vekic | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-024 | `tools/import_approved_china.py` | 已批准素材导入工具（与同名 workflow 成套） | china 批次 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-025 | `tools/import_approved_laver.py` | 已批准素材导入工具（与同名 workflow 成套） | laver-cup | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-026 | `tools/import_approved_rna10.py` | 已批准素材导入工具（与同名 workflow 成套） | rna10 批次 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-027 | `tools/import_approved_speech.py` | 已批准演讲素材导入工具（与同名 workflow 成套） | speech 批次 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-028 | `tools/import_approved_zheng_andreeva_beijing.py` | 已批准素材导入工具（与同名 workflow 成套） | zheng-andreeva-beijing-2026-final | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-029 | `tools/import_approved_zheng_mertens_beijing.py` | 已批准素材导入工具（与同名 workflow 成套） | zheng-mertens-beijing-2026-sf | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-030 | `tools/import_approved_zhou_musetti.py` | 已批准素材导入工具（与同名 workflow 成套） | zhou-musetti | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-031 | `tools/import_djokovic34_release.py` | Release 素材导入工具 | djokovic34 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-032 | `tools/import_hangzhou_master.py` | 已批准素材导入工具 | hangzhou-masters | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-033 | `tools/import_nishikori_release.py` | Release 素材导入工具 | nishikori-career-farewell | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-034 | `tools/audit_zheng_presser_minimax.py` | 单集发布会评审（MiniMax 通道已定规拿掉） | zheng presser | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-035 | `tools/build_grand_slam_short.py` | 单集建集脚本（名字无单集 token，命名审查人工认定） | grand-slam-short | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-036 | `tools/build_nishikori_career_farewell.py` | 单集建集脚本 | nishikori-career-farewell | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-037 | `tools/build_nishikori_opening_candidate.py` | 单集片头候选脚本 | nishikori-career-farewell | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-038 | `tools/build_nishikori_story.py` | 单集建集脚本 | nishikori-story | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-039 | `tools/build_shelton_ncaa_story.py` | 单集建集脚本 | shelton-ncaa-story | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-040 | `tools/build_zheng_wildcard_story.py` | 单集建集脚本 | zheng-wildcard-story | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-041 | `tools/check_shelton_release.py` | 单集发布检查残留 | shelton-release | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-042 | `tools/make_chengdu_ng_cards.py` | 单站字卡脚本 | chengdu-ng | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-043 | `tools/package_nishikori_farewell.py` | 单集打包脚本 | nishikori-career-farewell | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-044 | `tools/package_zheng_wildcard_story.py` | 单集打包脚本 | zheng-wildcard-story | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-045 | `tools/prepare_icons_story_source.py` | 单集源片准备脚本 | icons-story | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-046 | `tools/prepare_vacherot_story.py` | 单集源片准备脚本 | vacherot-story | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-047 | `tools/publish_medvedev24_approved.py` | 单集已批准推送工具（与同名 workflow 成套） | medvedev24 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | 存量首批登记 |
| SUN-2026-048 | `tools/refresh_icons_approved_cover.py` | 单集封面刷新脚本 | icons-story | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-049 | `tools/review_noskova_audio.py` | 单集音频评审残留 | noskova-alexandrova-20261006 | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |
| SUN-2026-050 | `tools/review_zheng_rebuild.py` | 单集重建评审残留 | zheng-rebuild | 2026-11-30 | 2027-02-28 | 删除（git 历史可找回） | 存量首批登记 |

## 增补登记（2026-11-30，孤儿核查 C 批）

代码三路零引用但操作性文档仍有提及的 10 件，先登记观察一期；观察期内出现新引用即转常驻登记，确认仍在手工使用的改登 exceptions 常驻手工工具。

| id | 对象 | 用途 | 关联 slug/事件 | 登记日 | 退场日 | 退场动作 | 备注 |
|---|---|---|---|---|---|---|---|
| SUN-2026-051 | `tools/analyze_copy_patterns.py` | 文案模式分析（文档提及：copy-pipeline 规格） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-052 | `tools/check_card_logo.py` | 卡面 logo 检查（CLAUDE.md 提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-053 | `tools/check_draft_matchup_order.py` | 草稿对阵顺序检查（skills 提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-054 | `tools/preview_transitions.py` | 转场预览（CLAUDE.md/skills 提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-055 | `tools/rank_frame_sharpness.py` | 帧清晰度排序（CLAUDE.md/skills 提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-056 | `tools/read_grand_slam_rulebook.py` | 大满贯规则书读取（文档提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-057 | `tools/reel_tts_bundle.py` | 冻结 TTS 包（规格文档提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-058 | `tools/render_explainer_local.py` | 本地 explainer 渲染（CLAUDE.md 提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-059 | `tools/render_story_annotation_set.py` | 故事标注集渲染（文档提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |
| SUN-2026-060 | `tools/render_transition_card.py` | 转场卡渲染（全站转场卡设计文档提及） | 孤儿核查 C 批 | 2026-11-30 | 2027-05-31 | 观察一期无新引用则删除 | 登记观察（代码三路零引用、操作性文档有提及） |

**销账注**：SUN-2026-034（audit_zheng_presser_minimax）与 SUN-2026-050（review_zheng_rebuild）的登记对象已于 2026-10-12 提交 82e2c595 删除、现行 main 不存在，两行就此销账，到期巡检勿再报。

## 增补登记（2026-11-30，import 家族收官批）

| id | 对象 | 用途 | 关联 slug/事件 | 登记日 | 退场日 | 退场动作 | 备注 |
|---|---|---|---|---|---|---|---|
| SUN-2026-061 | `tools/import_approved_money.py` | 已批准素材导入工具（与同名 workflow 成套） | tennis-money-story-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-062 | `.github/workflows/import-approved-money-story.yml` | 已批准素材导入通道 | tennis-money-story-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-063 | `tools/import_approved_no1.py` | 已批准素材导入工具（与同名 workflow 成套） | no1-vs-top10-story-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-064 | `.github/workflows/import-approved-no1-top10.yml` | 已批准素材导入通道 | no1-vs-top10-story-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-065 | `tools/import_approved_rybakina_almaty.py` | 已批准素材导入工具（与同名 workflow 成套） | rybakina-almaty-story-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-066 | `.github/workflows/import-approved-rybakina-almaty.yml` | 已批准素材导入通道 | rybakina-almaty-story-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-067 | `tools/import_approved_sabalenka.py` | 已批准素材导入工具（与同名 workflow 成套） | sabalenka-swiatek-era-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-068 | `.github/workflows/import-approved-sabalenka.yml` | 已批准素材导入通道 | sabalenka-swiatek-era-2026 | 2026-11-30 | 2026-11-30 | 参数化收敛后删除（06 §3.4） | main 新增补登，随本批删除销账 |
| SUN-2026-069 | `tools/import_approved_bergs_alcaraz_shanghai.py` | 已批准素材导入工具（与同名 workflow 成套） | bergs-alcaraz-shanghai-2026-r3 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | main 新增补登；待配套测试改写后同批删除（pending） |
| SUN-2026-070 | `.github/workflows/import-approved-bergs-alcaraz-shanghai.yml` | 已批准素材导入通道 | bergs-alcaraz-shanghai-2026-r3 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | main 新增补登；待配套测试改写后同批删除（pending） |
| SUN-2026-071 | `tools/import_approved_eala_shi.py` | 已批准素材导入工具（与同名 workflow 成套） | eala-shi | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | main 新增补登；待配套测试改写后同批删除（pending） |
| SUN-2026-072 | `.github/workflows/import-approved-eala-shi.yml` | 已批准素材导入通道 | eala-shi | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（06 §3.4） | main 新增补登；待配套测试改写后同批删除（pending） |

**销账注（import 家族删除批）**：SUN-2026-001、002、003、007、008、009、010、011、012、013、014、015、016、024、025、030、031、032、033 共 19 行的登记对象已随本批删除提交退场，状态改为「已退场」；pending 的 SUN-004、005、006、026、027、028、029 与暂缓的 SUN-021 不动。
**销账注（import 家族收尾批）**：SUN-2026-004、005、006、026、027、028、029 与 069、070、071、072 共 11 行的登记对象已随收尾删除提交退场（配套四件测试已改写为对合并工具+registry 的等价测试、168 passed；speech 行 validate 与旧工具完全等价、7 项负向探针双拒），状态改为「已退场」。import 家族旧件至此全数退场（新统一工具 tools/import_approved.py + import-approved.yml 为唯一入口）。

## 增补登记（2026-11-30，P3 批 0 补登）

B 族同族一次性 workflow 32 条（单集源导入 21 + 配音评审 6 + 动画构建 5）一次性补登：均为基线后新建、未按 04 §6 建时登记的一次性件（P3 INVENTORY §5 登记缺口）。退场日一律 2027-02-28（一季内清完，04 §6.4），退场动作按 CONSOLIDATION-PLAN 分批对齐，各批提前执行与登记不冲突（删后在备注销账）。同批 `tests/test_repo_hygiene.py` 一次性模式已扩入 `import-*-source(s)` / `import-*-anims` / `build-*-anims` / `voice-review-*` 四族，新覆盖的存量件同步进 `_SUNSET_STOCK` 快照。

| id | 对象 | 用途 | 关联 slug/事件 | 登记日 | 退场日 | 退场动作 | 备注 |
|---|---|---|---|---|---|---|---|
| SUN-2026-073 | `.github/workflows/import-ao20-clips-std.yml` | AO20 片段导入（标准化批） | ao20 | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-074 | `.github/workflows/import-ao20-thiem-nadal-clips.yml` | AO20 Thiem–Nadal 片段导入 | ao20-thiem-nadal | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-075 | `.github/workflows/import-ao20-thiem-nadal-clips2.yml` | AO20 Thiem–Nadal 片段导入（第二批） | ao20-thiem-nadal | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-076 | `.github/workflows/import-rg89-chang-lendl-source.yml` | RG89 Chang–Lendl 源导入 | rg89-chang-lendl | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-077 | `.github/workflows/import-sun-cvetkovic-source.yml` | Sun–Cvetkovic 源导入 | sun-cvetkovic | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-078 | `.github/workflows/import-sun-cvetkovic-source-rename.yml` | Sun–Cvetkovic 源改名导入（probe_claims） | sun-cvetkovic | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-079 | `.github/workflows/import-title-run-source.yml` | title-run 源导入 | title-run | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-080 | `.github/workflows/import-title-run-source-v2.yml` | title-run 源导入 v2 | title-run | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-081 | `.github/workflows/import-walkover-aligned-sources.yml` | 《Walkover》对齐源导入 | walkover | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-082 | `.github/workflows/import-walkover-anim-ext.yml` | 《Walkover》动画扩展源导入 | walkover | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-083 | `.github/workflows/import-walkover-anim-sources.yml` | 《Walkover》动画源导入 | walkover | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-084 | `.github/workflows/import-walkover-tlm-c03.yml` | 《Walkover》时间轴 c 段源存档 | walkover | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-085 | `.github/workflows/import-walkover-tlm-sources.yml` | 《Walkover》时间轴源导入 | walkover | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-086 | `.github/workflows/import-walkover-v2-sources.yml` | 《Walkover》v2 源导入 | walkover | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-087 | `.github/workflows/import-wawrinka-basel-sources.yml` | Wawrinka Basel 源导入 | wawrinka-basel | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-088 | `.github/workflows/import-zv-anims.yml` | ZV 动画源导入 | zv | 2026-11-30 | 2027-02-28 | 删除（P3 批 2 使命完成直删；产物 Release 为唯一正本） | P3 批 0 补登 |
| SUN-2026-089 | `.github/workflows/import-bucsa-source.yml` | Bucsa 单集源导入 | bucsa | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 5 import-source） | P3 批 0 补登 |
| SUN-2026-090 | `.github/workflows/import-china-anims.yml` | 中国赛季动画源导入 | china-season | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 5 import-source） | P3 批 0 补登 |
| SUN-2026-091 | `.github/workflows/import-pdn-anims.yml` | PDN 动画源导入 | pdn | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 5 import-source） | P3 批 0 补登 |
| SUN-2026-092 | `.github/workflows/import-slot8-sources.yml` | slot8 单集源导入 | slot8 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 5 import-source） | P3 批 0 补登 |
| SUN-2026-093 | `.github/workflows/import-zv-sources.yml` | ZV 源导入 | zv | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 5 import-source） | P3 批 0 补登 |
| SUN-2026-094 | `.github/workflows/voice-review-money-story.yml` | money-story 集配音自动评审 | tennis-money-story-2026 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 3 voice-review） | P3 批 0 补登 |
| SUN-2026-095 | `.github/workflows/voice-review-no1-vs-top10.yml` | no1-vs-top10 集配音自动评审 | no1-vs-top10-story-2026 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 3 voice-review） | P3 批 0 补登 |
| SUN-2026-096 | `.github/workflows/voice-review-rybakina-almaty.yml` | rybakina-almaty 集配音自动评审 | rybakina-almaty-story-2026 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 3 voice-review） | P3 批 0 补登 |
| SUN-2026-097 | `.github/workflows/voice-review-sabalenka.yml` | sabalenka 集配音自动评审 | sabalenka-swiatek-era-2026 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 3 voice-review） | P3 批 0 补登 |
| SUN-2026-098 | `.github/workflows/voice-sample.yml` | TTS 试听/对比样片 | 配音域 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 3 voice-review） | P3 批 0 补登 |
| SUN-2026-099 | `.github/workflows/alcaraz-voice-review.yml` | Alcaraz 单集配音评审 | alcaraz | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 3 voice-review） | P3 批 0 补登 |
| SUN-2026-100 | `.github/workflows/build-alternate-anims.yml` | alternate 集动画构建 | alternate | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 6 build-anims） | P3 批 0 补登 |
| SUN-2026-101 | `.github/workflows/build-hotmic-anims.yml` | hotmic 集动画构建 | hotmic | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 6 build-anims） | P3 批 0 补登 |
| SUN-2026-102 | `.github/workflows/build-hotmic-rekey.yml` | hotmic 集动画重键 | hotmic | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 6 build-anims） | P3 批 0 补登 |
| SUN-2026-103 | `.github/workflows/build-slot8-anims.yml` | slot8 集动画构建 | slot8 | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 6 build-anims） | P3 批 0 补登 |
| SUN-2026-104 | `.github/workflows/rename-alt-anims.yml` | alternate 动画改名 | alternate | 2026-11-30 | 2027-02-28 | 参数化收敛后删除（P3 批 6 build-anims） | P3 批 0 补登 |
| SUN-2026-105 | `.github/workflows/preview-reel.yml` | reel 预览（orchestrate.py preview 列 dispatch 映射在册） | preview 线 | 2026-11-30 | 2027-02-28 | 先解耦 orchestrate 映射再删除（待主线裁决） | P3 批 0 补登。批 1 复核实测：`tools/orchestrate.py` 的 `_workflow_for("preview")` 仍指向本文件、`tests/test_orchestrate.py` 与 `tests/test_production_pronunciation_dependencies.py` 有判据，不合「无引用」僵尸判据，故不随批 1 删除 |

## 增补登记（2026-11-30，P3 批 1 补登即销账）

僵尸 workflow 8 条（近 30 天零运行、无在册引用，P3 INVENTORY §4 实测）：照 SUN-2026-061 先例补登同批销账，退场日即登记日。

| id | 对象 | 用途 | 关联 slug/事件 | 登记日 | 退场日 | 退场动作 | 备注 |
|---|---|---|---|---|---|---|---|
| SUN-2026-106 | `.github/workflows/archive-media.yml` | 媒体归档 / 历史重写（purge） | 2026-08-13 purge 一次性 | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |
| SUN-2026-107 | `.github/workflows/cut-source-section.yml` | 源片切片 | 单事工具 | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |
| SUN-2026-108 | `.github/workflows/cv2-kick-render.yml` | 特定 cursor 分支 render 踢动器 | cursor/corner-label-medvedev-style 分支实验 | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |
| SUN-2026-109 | `.github/workflows/finalize-reel.yml` | reel 定稿（已被 reel-auto-ready 链替代） | reel 线 | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |
| SUN-2026-110 | `.github/workflows/reel-dispatch-queue.yml` | reel 队列 push 派发（队列校验已由 reel-queue-ci 接管） | reel 线 | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |
| SUN-2026-111 | `.github/workflows/medvedev-tts.yml` | Medvedev 单集 TTS | medvedev | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |
| SUN-2026-112 | `.github/workflows/medvedev-profanity-check.yml` | Medvedev 单集粗口检查 | medvedev | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |
| SUN-2026-113 | `.github/workflows/year-end-no1-source-archive.yml` | 年终 No.1 源存档 | year-end-no1 | 2026-11-30 | 2026-11-30 | 删除（git 历史可找回） | P3 批 1 补登，随本批删除销账 |

**销账注（P3 批 1）**：SUN-2026-017、018、019、020、022 共 5 行的登记对象已随 P3 批 1 删除提交退场，状态改为「已退场」（noskova 带 push 触发的两件删前已查：触发分支 `codex/noskova-svitolina-bjk-final-20260927` 自 2026-09-27 后无新提交、其自身路径在 main 上的最后提交同为 2026-09-27）。SUN-2026-106~113 共 8 行同批补登、同批销账。SUN-2026-021（publish-medvedev24-approved）暂缓不动。

**销账注（P3 批 2）**：SUN-2026-073~088 共 16 行的登记对象已随 P3 批 2 删除提交退场，状态改为「已退场」。逐条使命完成证据链（Release tag/资产数经 GitHub API 实测、集已推送以 `data/reel_publish_ledger/<slug>.json` 的 sent 记录为准）见本批 PUSH-MANIFEST 对账表：ao20 三件与 rg89 一件的产物汇入 netcord-apology-2026（台账 2026-10-23 sent；specs/reels/netcord-apology-2026.json 在册引用 source-AO20ThiemNa 与 source-ZTPAUi0nFIs）；sun-cvetkovic 两件 → sun-cvetkovic-chengdu-2026-rr1（台账 2026-10-22 sent；rename 件唯一 run 在最后一步「删旧附件」失败，但现行 Release source-staylive663661 实测只剩改名后资产 663661-9f57421c.mp4 一件，任务终态已达成）；title-run 两件 → sun-chengdu-title-run-2026（台账 2026-10-25 sent；v2 的成功 run 经日志实证为决赛 staylive667406，其资产后被 v1 重切版 --clobber 覆盖，Release 现行资产在册）；walkover 六件 → walkover-story-2026（台账 2026-10-30 sent，24 个 source-wo26* Release 逐一实测在册）；wawrinka-basel 一件 → wawrinka-basel-farewell（台账 2026-10-27 sent）；zv-anims 一件 → zverev-no1-story-2026（台账 2026-10-30 sent）。本批 hygiene 一次性候选 38→27，`test_repo_hygiene` 下限同步重钉 35→24（当批后实测候选数 − 3）。

**销账注（P3 批 3）**：SUN-2026-094~099 共 6 行的登记对象已随 P3 批 3 收编退场，状态改为「已退场」。承接件 `.github/workflows/voice-review.yml`（参数化新件，非一次性件）：voice-review 四条（094~097）以 `mode=review` + `tool=voice_auto_review` 承接，逐集常量（slug / request_path / cache_tag / apt_cache_tag）照新件文件头映射表传参；voice-sample（098）以 `mode=sample` + `sample_mode` 子模式（旧 mode 输入全集）承接；alcaraz-voice-review（099）以 `mode=review` + `tool=alcaraz_voice_review` 承接，自带工具 `tools/alcaraz_voice_review.py` 按收编计划保留为工具层差异、job 级权限收窄回 `contents: read` 不随 workflow 级 write 放宽。验证：三 job 的 steps 回代旧常量后与旧件逐步逐字相同、dry-run 静态展开三组典型 inputs 分流正确（见本批 PUSH-MANIFEST）。本批 hygiene 一次性候选 27→23，`test_repo_hygiene` 下限同步重钉 24→20（当批后实测候选数 − 3）。

**销账注（P3 批 4）**：SUN-2026-105 登记对象 `.github/workflows/preview-reel.yml` 已随 P3 批 4 解耦删除，状态改为「已退场」。解耦内容：`tools/orchestrate.py` 的 `_workflow_for("preview")` 落点改指 `match-reel.yml`——preview 候选在编排主流程里只报不 dispatch（spec 未自动生成），该映射从未真派发过 preview，且派发循环的 inputs（mode=probe/slug/url）本就是 match-reel 形状、preview-reel 并不认领；将来真开 preview 自动 dispatch 时先走 match-reel 的 probe 备料。同批其余 20 条被收编 workflow（reel-queue-ci / production-research-check / verify-names / source-asr / probe / probe-blocked / tnns-stats / pushplus-selftest / player-name-sync / openai-editorial-check / push-existing / publish-transcripts / vibetennis-tts / vibetennis-release-upload / auto-push-vibetennis / auto-push-explainer / auto-push-interview / auto-push-reel / official-social-images / pages-selftest）均为常设件、非 sunset 登记对象，承接落点见本批 PUSH-MANIFEST 映射表，不在本表销账。本批 hygiene 一次性候选 23→23 不变，下限 20 不动。

**销账注（P3 批 5）**：SUN-2026-089（import-bucsa-source）、090（import-china-anims）、091（import-pdn-anims）、092（import-slot8-sources）、093（import-zv-sources）共 5 行的登记对象已随 P3 批 5 删除提交退场，状态改为「已退场」。承接件 `.github/workflows/import-source.yml`（参数化新件）：单 job、13 inputs、5 mode（youtube/direct/staged/staged-dir/rehost）+ pre_step 四值，逐条常量照新件文件头映射表传参；与 `import-approved.yml` 的分工判据见新件文件头（source-* 原始源 vs registry 驱动已批准母带）。验证：结构深比 26 项（25 逐字同、1 项 TAG 泛化经 bash 展开实测等价）；云端对照 run 见批 5 B 笔提交说明。本批 hygiene 一次性候选 23→18，`test_repo_hygiene` 下限同步重钉 20→15（当批后实测候选数 − 3）。

**销账注（P3 批 6）**：SUN-2026-100（build-alternate-anims）、101（build-hotmic-anims）、102（build-hotmic-rekey）、103（build-slot8-anims）、104（rename-alt-anims）共 5 行的登记对象已随 P3 批 6 删除提交退场，状态改为「已退场」。承接件 `.github/workflows/build-anims.yml`（参数化新件）：episode（alternate/hotmic/slot8）× action（build/rekey/rename）分流 5 job（build-alternate / build-slot8 / build-hotmic / rekey-hotmic / rename-alternate），逐集常量（构建脚本路径、时长表、Release 上传映射）留在各自 job 内；concurrency 组名原样降为 job 级。同批收编去向（六条常设件、非 sunset 登记对象，不新编 SUN 号）：download-video / frame-grab / assets → `.github/workflows/fetch-media.yml`（mode=download/grab/assets）；compose-native-reel → `.github/workflows/match-reel.yml` mode=compose；flash / news-brief → `.github/workflows/content-brief.yml`（mode=radar/brief）。验证：结构深比 14/14 逐字同、静态展开 16 组典型 inputs 全命中（见本批 PUSH-MANIFEST）；云端对照：fetch-media download run 46432779693 success（2026-11-30 21:52 CST，YouTube 短片 jNQXAC9IVRw），测试 Release source-jNQXAC9IVRw 已清理。本批 hygiene 一次性候选 18→15，`test_repo_hygiene` 下限同步重钉 15→12（当批后实测候选数 − 3）。

## 增补登记（2026-12-01，P4 webcards 停用线登记）

晨报卡线已停（所有者 2026-11-30 纠正栏目现状：现行只有网球有故事 / 赛场之上 / vibeTennis 三主题；晨报卡定时已于 2026-08-02 归零、daily workflow 已不在现行 21 条内，仅剩 content-brief 的 dispatch-only 入口）。本节登记该线 4 件留仓对象，退场日统一 2027-05-31。其中 webcards.py 与 cards.py 是共用底座（06 §84 点名），登记范围只限其日报 deck 层，共享基建不在退场范围；退场须先拆分并回归全部引用线——本节登记不授权直接删除，拆分方案待主线裁决（拆分图见 P4 批 C 包 MANIFEST）。

| id | 对象 | 用途 | 关联 slug/事件 | 登记日 | 退场日 | 退场动作 | 备注 |
|---|---|---|---|---|---|---|---|
| SUN-2026-114 | `src/tennislive/render/webcards.py`（晨报 deck 层，已删） | 晨报卡整组渲染器（HTML/CSS + Chromium 截图） | 晨报卡线（已停） | 2026-12-01 | 2026-12-01（已删除） | 已执行（P4-H）：共用底座（_font_css / _b64 / _asset_image_uri / _flag_uri / _icon_uri / _icon_html / _chromium_executable / _SHED_STAT_ROWS_JS / _screenshot_pages）先迁 `render/web_assets.py` 并回归全部引用线（06 §84），deck 层随所有者「纯文字卡不要了」裁决整层删除 | deck 定性：实渲 6 页全为文字＋CSS 数据条/线稿底纹，无照片/数据图主体（样本存 p4h 备料包）；_screenshot_pages 的 deck 外壳（_shell/_CSS/daily_card_theme）随 deck 删，web_assets 只留最小壳，存活调用方均传完整文档 |
| SUN-2026-115 | `src/tennislive/render/cards.py`（晨报卡层，已删） | 晨报 5 卡（Pillow 版）+ content_package 的 HTML 渲染失败兜底 | 晨报卡线（已停） | 2026-12-01 | 2026-12-01（已删除） | 已执行（P4-H）：_find_font 组（_FONT_CANDIDATES / _BOLD_CANDIDATES / FontNotFoundError / _find_font）迁 `render/web_assets.py`，tools/make_chengdu_ng_cards.py 与 tools/preview_segments_local.py 已改指；卡层随 SUN-2026-114 同批删除 | _Fonts 等 Pillow 排印类是卡层本体、随删；test_cli 的 _find_font 判据改指 web_assets 保留 |
| SUN-2026-116 | `src/tennislive/render/content_package.py`（已删） | 热点内容包生成（内容雷达选题包的卡组与文案） | content-brief radar（已删） | 2026-12-01 | 2026-12-01（已删除） | 已执行（P4-H）：随 cli `content` 命令、`publish content` 通道与 content-brief.yml 的 radar mode / content job 一并删除；brief mode 不动 | 内容结构（pick 二分/封面文案/置顶评论问法/证据束/QA 闸）不保留代码，要点记入 P4-H MANIFEST「可转贴图层的内容结构」，复活走 01 §3A 贴图层；content_ops 选择引擎保留（test_match_reel 日限判据以它为实现出处） |
| SUN-2026-117 | `src/tennislive/render/flashcard.py`（已删） | 网球快讯单图卡（flash-card / flash-radar 草稿卡） | flash 线（已删卡面） | 2026-12-01 | 2026-12-01（已删除） | 已执行（P4-H）：flashcard.py 与 cli `flash-card` 命令删除；`flash-radar` 只摘草稿卡渲染（--draft-cards/--no-cards/--theme 参数同摘），候选队列本体保留 | 与 2026-07-31 治理判据（test_match_reel「flash-card 不是赛果卡，别删错」）冲突，按所有者 2026-12-01 新裁决执行、判据已同步改写；敏感闸 render/sensitivity 保留（news_flash 在用），其判据测试改名 test_sensitivity.py |

## 增补登记（2026-12-22，一次性源片归档补登）

| id | 对象 | 用途 | 关联 slug/事件 | 登记日 | 退场日 | 退场动作 | 备注 |
|---|---|---|---|---|---|---|---|
| SUN-2026-118 | `.github/workflows/import-ep3-sources.yml` | breakthrough-2026 一次性 YouTube 源片归档至 Release | breakthrough-2026 | 2026-12-22 | 2027-02-28 | 成片发完后删除（git 历史可找回） | 补登并补齐文件头 `sunset: 2027-02-28`（04 §6.1） |
