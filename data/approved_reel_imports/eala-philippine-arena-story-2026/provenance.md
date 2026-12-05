# Provenance — eala-philippine-arena-story-2026 formula2（公式试点修订）

- 成片：`eala-arena-story-2026-formula2.mp4`，146629633 字节，sha256 `1c9244080b0b2b6dc53d68e93f05de81c9468d1ec7b20f0ec11b173a59aea429`，261.72 秒，1080×1440。
- 来历：伊埃拉集公式试点——旁白按四标注位（活人开场／戳心提问／认知打脸／价值真话）重构（制作与 QA 记录：项目 rebuild/files/script-formula.md、qa-formula.md、materials.md）；公式版审定后所有者 2026-12-04 定规全局去台头背景遮罩，formula2 即去遮罩版（rebuild/files/formula2-noshade-record.md），所有者 2026-12-05 以「继续」批准推送。
- 修订关系：现行线上版为 hd2（台账三条 attempts 全 sent，末条 fingerprint=hd2、receipt 7fd5183eb18844ffbeeb3e379e48fde1）；baseline 钉 hd2 现状（data/evidence/eala-philippine-arena-story-2026/formula2/previous-publication.json）。hd3 落地包从未推送，只作本包写法参考，不作基线。
- 音频同一性：formula2 音频与公式版逐字一致（framemd5 同），仅画面去台头遮罩层＋首帧换新封面 cover-formula2（钩子＝定版提问句三行，副标不变）。
- spec 段表：contiguous 口径（spec start＝脚本 start，spec end＝下一段脚本 start，末段止于 257.60），17 段合计 257.60 秒＋片尾 4.12 秒＝261.72 秒恒等。
- 引语窗：R3b/R4b/R5b 沿用 hd2/hd3 已审定窗（同一段音频，按段界差平移 +14.90/+17.62/+17.62）；其中 R3b 第三句（相对尾 13.40>段长 13.10）与 R4b 第四句（相对尾 23.12>段长 22.80）的窗尾按本版 spec 段界裁剪至段终前 0.01s（绝对 78.19／120.31），spec 引语窗、审听包 foreground_english、字幕侧车事件三处一致裁剪——依据为 xfade 吸收窗界（同 hd3 钉版「引语窗止于段界前 0.01s」口径），音频本体未动、文本未改。R9b 为新增节点，窗口按成片 faster-whisper small 英文词级 ASR 实测定窗（So 句 244.92–248.60、December 8th 句 248.92–250.92；首词与上段 xfade 交叠，窗按段界起算）。
- 旁白 bundle：11 段云健冻结输入。R2/R5/R6/R7/R8/R9/RP 读稿、音频、marks 与 hd3 落地包逐字同；R1F/R3F/R4F/R9c 为公式版新稿（读稿 rebuild/audio/tts_texts_formula.json），音频取 rebuild/audio 实物，marks 照 landing-hd2 方法新建（faster-whisper small 词级时间戳＋拼音全局对齐锁定文本，脚本 landing-formula2/build_marks_formula2.py、report 在 marks/report.json，四段对齐全覆盖）。
- 字幕侧车（subtitles.ass）为**重建件**，不是原烧录文件：原 work/formula/subtitles_formula.ass 已随中间料清理不在盘上。重建方法：以 landing-hd3/import/subtitles.ass 为基（已表示规范化：EN 道单行、与 EN 同窗的 TL 去 \N），未变段（R2/R3b/R4b/R5/R5b/R6/R7/RP/R8/R9）事件整体按 spec 新旧 start 差平移（R3b/R4b 尾窗事件同步按上条裁剪）；新段（R1F/R3F/R4F/R9c）事件按 script-formula.md 的 display 分行逐字构建（无标点、数字阿拉伯写法），定时取脚本给定显示窗（R1F 前三行 3.57–6.97／6.97–10.23／10.23–12.77、R3F 首行 43.87–46.67、R4F 首行 78.45–81.07、R9c 两行 251.57–253.83／253.83–257.19）与成片中文词级 ASR 句界链式相接（ASR 词戳留档 landing-formula2/asr_film_words2.json）；R9b 按 ASR 实测窗构建 EN/ZH 双行紧贴事件；ROP 无字幕事件。
- 审听包：17 段逐段对母带本体审听；ROP 为纯现场声（英文词级 ASR 命中 0 词，理由写在包内，词戳留档 landing-formula2/asr_film_words_en.json）。
- copy.txt 自 origin/main 现行导入目录原文取用，未改字。
- 推送标题：历次修订不变的「12.1网球有故事|她要抢费纳的纪录？」沿用（render.json title 与 push.summary 同步沿用短钩）——首趟 import（run 47487108097）step 8 原生 QC 的 push_reel check 以「可复制标题 36 字位超 20」拦下：定版问句全文入 push.summary 会派生超长发布标题，触仓库标题硬闸（整句 20 字位）。按闸口自带口径（讲不完的入 lead），问句全文保留在 push.lead 正文第一行与 editorial.question，封面钩子与旁白立靶不受影响；修正后本地 push_reel --stage check 与 check_reel_landed 复跑全过，再提交修正件重派 import。
- 修订路径：registry 声明 revision=formula2，走 import-approved →（语音闸）→ match-reel 正规链。
