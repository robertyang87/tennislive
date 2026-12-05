# Provenance — alcaraz-big-five-story-2026（网球有故事完整版 v5）

- 成片：`alcaraz-big-five-story-v5.mp4`，247738149 字节，sha256 `4c9208c84330a5d440fc690ed376bcb0332726159d6a84ce31d142c7859fcae2`，291.90 秒，1080×1440，30fps。
- 来历：《网球有故事》阿尔卡拉斯「集齐五大冠军」完整版。版本史：v1（7分50秒 89 句）→ v2（8分02秒）→ v3（4分06秒 39 句紧凑版）→ v4（4分52秒：音画同步审计、删重复配音、现场声全程制、经典解说原声窗保留、双语字幕收紧、字卡四行等距）→ v5（4分52秒：温网阳台捧杯段逐子镜头重取景、奖杯完整居中，其余与 v4 逐项一致）＝本推送版。制作记录在 alcaraz-five-set/full（PRODUCTION.md、FACTS.md、NARRATION_FINAL.md、work/timeline_v5.json）。
- 同题双版本：Flash 版 alcaraz-big-five-2026（21.9 秒无旁白集锦）已于 2026-12-05 00:34 推送（台账 attempt sent，指纹 f6b094fa…）；本集为旁白故事完整版，所有者 2026-12-05 17:06 明确批准「推」。
- spec 段表：contiguous 口径（段首＝上段段尾，旁白段按 timeline_v5 句首定界），45 段合计 286.795 秒；封面 1.2 秒＋仓库固定片尾 3.9 秒不入段表，片长恒等式 286.795＋1.2＋3.9＝291.895≈成片 291.899674（差 0.005 秒，在 check_reel_landed 0.5 秒容差内）。
- 引语窗：五段经典解说原声（美网 BW／温网 CW／法网 DW／澳网 EW／都灵 FW），窗口与文本与成片双语字幕（work/subs_v4.ass）逐字一致；审听包 foreground_english 按同一窗口登记（绝对时间）。一处例外：法网 DW 段在成片里于冠军句之前还有一句可闻的解说「He has done it.」（成片 medium 词级 ASR 实测 144.72–147.00，源片 asr 库存 v4/words.log rg_line 同句在案），字幕未收录该句（制作侧取舍），spec 与审听包按成片实际前景英文如实登记两句。
- 旁白 bundle：38 句云健冻结输入（逐句请求）。读稿＝NARRATION_FINAL.md 实际合成行（S10_H 为 NARRATION_V3.md 结尾锤句「19岁，拿下第一座；23岁，集齐第五座。」）；音频取 work/narr 实物 mp3；marks 照 eala hd2 方法新建（faster-whisper small 词级时间戳＋拼音全局对齐锁定文本，脚本 push/build_marks.py、report 在 push/marks/report.json，38 句对齐全覆盖）。
- 字幕侧车（subtitles.ass）＝成片实际烧录的 work/subs_v4.ass 原件（TL 68px 主道＋EN 36px 道，双语紧贴，无标点口径与系列定版一致）。
- 审听包：45 段逐段对母带本体审听；方法为 faster-whisper small 对成片做中英双遍词级 ASR 复核（词戳留档 push/film_asr_zh.json、push/film_asr_en.json）：旁白段与锁定读稿逐句核对，原声段引语逐句命中，M0 开场蒙太奇与 D3b 法网现场段无成句前景英文（理由写在各包内）。
- 封面：cover_final_story（五次举杯拼图＋「五大冠军，他23岁全集齐了？」），即成片首帧；poster.jpg 为其 JPG 转制。
- 发布文案（copy.txt）：五冠年表极简版＋结尾问句「这五座里，你觉得哪一座最难？」＋话题行五枚（#网球 #阿尔卡拉斯 #大满贯 #生涯全满贯 #ATP年终总决赛，所有者 2026-12-05 定版）＋BGM 署名行 Music: "Floating Cities" — Kevin MacLeod (CC BY 4.0)（正片配乐）。
- 推送标题：所有者定版「12.5网球有故事|23岁集齐五大冠军」（render.json title）；push.summary 用短钩「23岁集齐五大冠军」。首趟 import（run 47505405230，2026-12-05 17:45 CST）step 8 原生 QC（push_reel --stage check）以「可复制标题 23 个字符，超过 20：12.5网球有故事|五大冠军他23岁全集齐了？／日期、栏目、分隔符、每个数字和标点都算字符；请精简主题，不能删前缀或硬截断」拦下——summary 初版挂封面钩子问句，派生标题超整句 20 字位硬闸（与 eala formula2 首趟同闸同因）。按闸口径修正：summary 改短钩、派生标题恰为所有者定版（19 字位），钩子问句全文保留在 push.lead 首行与 editorial.question；成片、封面、spec 展示标题、审听与语音证据均未动（push 不入 plan_hash 与渲染投影，render_inputs 仅 spec 字节哈希随之重记）。
