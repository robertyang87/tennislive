# 落地来源说明 · eala-philippine-arena-story-2026（网球有故事）

- 成片：`eala-arena-story-2026-v3.mp4`，1080×1440，149.52s，19,945,975 字节，
  sha256 `5714d757ccdbf98d72cc7546fbedfb90a8bacb123f54cda14fb786aca896d76b`。
  自有制作线（PIL/HyperFrames 风格动画段＋实拍窗）定版，非原生渲染器产物，
  按 approved_master 导入先例（money / no1 / sabalenka）落地。
- v2 是所有者看 v1 后五项纠正的修订版：①封面彩条改仓库定版平滑渐变、片内去彩条；
  ②对手中文名按仓库定版译名库改「曾丽美」（S8 旁白重合成）；③底部字幕 64px→52px；
  ④票价芯片 ₱ 缺字改汉字「比索」；⑤顶部 scrim＋文字阴影描边，对比度全 ≥4.5:1。
- v3 只修 v2 的三处落地卡点，其余与 v2 逐段一致：
  A1 音频流尾端 apad 补静音至与视频流等长（149.52/149.52，差 0.00s）；
  A2 S4 原声窗（46.06–56.56s）三句前景英文补烧双语字幕（英上中下、52px 同字幕
  样式、去标点；双语窗外原单行中文字幕照旧），仅 S4 段重渲；
  B S9 多音字「便」pian2 逐句 marks 重建后仍量不出（unreliable 0.012 → uncertain
  0.183，A 档只认 correct），按备选改稿避开：旁白「最便宜的票」改「入门票」
  （tts_texts/字幕/票价芯片三处一致），S9 旁白以本地 edge 通道（云健 +0%）重合成、
  该段重渲。详见 files/qc-v3.md。
- 旁白：8 段，云健 zh-CN-YunjianNeural +0%，本地 edge 通道合成；音频原件在制作工程
  `audio/S*.mp3`，冻结包 tts_bundle.zip 与之一致；词边界为实际音频 faster-whisper
  词时间戳＋拼音对齐重建（B 路线，同 sabalenka；S9 为逐句切块重建）。
- 实拍窗：S0/S4/S6 出自东京 R16 采访 Facebook 副本（制作素材库在案源），窗口分别为
  源 0.3–4.8s（赛点庆祝）、65.53–76.03s（赛后致谢）、37.13–46.15s（采访回答，日语同传）。
  其余段为照片＋数据动画（华盛顿/温网/圣保罗三场无可验帧 1080p 实拍，未借其他比赛冒充）。
- 前景音频审听：对实际母带以 faster-whisper small.en／medium.en／medium 多语种分窗
  ASR 交叉核对。S0 为日语解说＋欢呼（英模检出经日语模型复核为幻听）；S4 为伊埃拉
  英／他加禄语致谢，英文三句已逐句登记（见 data/audio_reviews 包 04）；S6 为日语同传
  画外音，无前景英文；其余段为中文 TTS 旁白＋现场底噪，无前景英文。
- 本地验收（2026-12-01）：check_reel_landed 全链 0 项不合格（发布凭证已在本地
  复刻环境生成）；voice_auto_review 五项 8/8 全过；voice_quality_gate --check 通过。
  证据在制作工程 landing/check-v3/ 与 files/qc-v3.md。
