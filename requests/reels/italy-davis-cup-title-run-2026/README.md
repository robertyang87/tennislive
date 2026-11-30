# 意大利2026戴维斯杯夺冠之路（制作草案）

按《赛场之上》既有风格，串联对韩国、捷克、西班牙的三轮比赛，保留三场决胜双打的完整赛点、决赛两场单打赛点、决赛保发争夺／关键破发／最后救破发点过程（另按官方赛报交代救盘点，不用其他回合冒充），以及本届真实捧杯。实际成片6分37.56秒，1080×1440、25fps。

- 分镜与文案：`../../../../specs/reels/italy-davis-cup-title-run-2026.json`、同名 `.xhs.txt`；`storyboard.json`为本次计划摘要。
- `cover-preview.jpg`是当前封面预览，原图来自赛事官方2026赛后团队摄影，非2025旧照；`visual-editorial-review.json`记录本届身份、冠军点与冷开闭环。
- 五份实际源片完整ffprobe、均匀16帧、原始视频及图片SHA256：`visual-source-evidence/*-contact.jpg`、对应JSON。新增4fps入点复核与固定居中裁切研究；图片几何研究不冒充最终视频QC。
- `point-entry-review.json`记录完整发球与原生集锦机位限制。穆塞蒂单打旧606.8秒入点已撤回，采用600秒起，保留前一句完整原声。
- `audio-window-*.json`与`source-transcripts/`绑定实际归档源字节；英中字幕逐句对应。没有声称真人听审或外部视觉模型审批。
- 最后双打统计统一采用TNNS77320480完整Match期数据；`stats-reconciliation.json`记录与Flashscore冲突及选择依据，没有混用一二发拆分、没有把缺项充零。
- 实际配音冻结包的初步检查在`preliminary-frozen-audio-check.json`。这是输入级自动预查；正式原生配音验收仍须绑定实际成片与库存。冻结包保留在工作区 `/workspace/scratch/italy-davis-20261130/native-tts-v2.zip`，后续必须复用实际字节，不以文本或词典证明听感。

## 本轮已获得的两项明确授权（2026-11-30）

1. 1/4决赛完整赛点官方源`Jua1-8bq_KU`原生1280×720；其他四份选用源原生1920×1080。已继续查找完整官方高清，现有1080p竖屏为原生球场／板凳分屏且开头缺发球准备，不符合现行单画面要求，未用来冒充替代。是否接受本期该精确720p源，已由用户明确批准，原话及精确适用范围见`owner-authorizations.json`。
2. 决赛双打Winners和UE：Flashscore、TNNS完整公开响应、MCP当前索引、官方赛报与集锦均未取得可核实数据。`hasExtendedStats:false`及查证结果保留；是否允许本期只省去这两项，已由用户明确批准，原话及精确适用范围见`owner-authorizations.json`。

已登记仅限本片的精确画质及W/UE省略授权；正式渲染、实际成片QC和自动配音验收均通过，详见`final-film-review.json`。尚未发布或推送微信，当前全仓CI存在既有失败。不可写“已完成视频”或“已推送”。

## 已执行的验证

- 新Davis Final8逐帧透明比分板及相关回归：`tests/test_davis_scoreboard.py`、`tests/test_scoreboard_profiles.py`、`tests/test_probe_board.py`、`tests/test_scoreboard_mask_cache.py`，87项通过。
- 原生`--check-narration`测长通过，原声完整性哈希门禁通过。最终声学预查以本目录实际报告为准。
- `taste_preflight.py`的之前未通过的Winners/UE项已在用户明确同意后登记本片例外；两项被其他旧spec遮挡的检查已直接用本期原生predicate核对：收尾一问及狠数据证据均满足。没有改动其他影片来“刷绿”。

接下来的正式流程：按本期精确源／比赛身份登记最小范围豁免，运行原生预览与正式render（分支push=false），检查实际字幕、比分板、完整发球、封面和捧杯，等待当前head所选CI通过，再合并、走原生自动推送，最终核对真实PushPlus响应及已提交`pushed.json`。

## 本轮单集发布授权

2026-11-30，已告知成片／配音质检通过及全仓既有检查失败后，用户明确回复“肯定要推送啊”。按本集、PR1510及已验成片SHA256绑定的记录见`publication-owner-authorization.json`。仅本集单独合并并走原生微信推送，不改变全局规则；实际送达仍以PushPlus回执及`pushed.json`为准。
