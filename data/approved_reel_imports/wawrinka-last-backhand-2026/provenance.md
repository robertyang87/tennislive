# 落地来源说明 · wawrinka-last-backhand-2026（网球有故事）

- 成片：`wawrinka-last-backhand-2026-nobgm-v3.mp4`，1080×1440，299.933s，159259489 字节，
  sha256 `24733d99fda89e8937a202137ebee38a21cdd00c6168441b31ed66ddb3c59261`。自有制作线定版，非原生渲染器产物，按 approved_master 导入先例落地。
  构成：封面段 1.2s＋正文 50 段至 296.356s（segments 合计 295.156s）＋片尾 outro_story 约 3.58s。
- 版本链：先有带 BGM 版（300.478s 容器时长，音频轨比视频轨长 0.545s，QC 八项全过，
  work/qa/review_qc.md 锁定该版）；所有者定无 BGM 版（旁白云健＋原声，BGM 由所有者自配，
  -16.01 LUFS／真峰值 -1.51 dBTP）；封面副标人名「蒙菲尔斯」改命名表「孟菲尔斯」
  （cover-four-v3.jpg），同步换成片第 1 帧出 nobgm-v3，即本母带，时长不变。
- 素材：现场声与解说取 Tennis Channel 官方短片（4 支 1080p）；致辞原声因 RTS/SRF 地域限制取不到，
  穆雷/费德勒/孟菲尔斯三句以引语卡压实拍呈现，旁白不冒充原声。原声合计 80.5s，约占全片 26.8%。
  比分记分牌帧核对：单打瓦林卡 6-4 孟菲尔斯，双打费德勒/瓦林卡 6-3、6-2，最后一球单反制胜。
- 旁白：44 句，云健 zh-CN-YunjianNeural +0%，本地 edge 通道逐句合成（work/tts/ 44 mp3）；
  词边界 B 路线重建（faster-whisper small＋拼音对齐，landing/marks/）。
  多音字 A 档预扫（check_polyphones.analyze 口径）：仅 S4_6「调侃」调 tiao2 一处 A 档，
  正/误读音均有单读常用参考字（条/迢/髫、吊/钓/铞），原理可测、非 unmeasurable；
  「至少」的少（S5_7）不在 A 档。B 档 3 处：S2_4 得 de2、S4_5 还 hai2、S5_2 发挥 fa1。
- 声音：无 BGM（所有者自配）；旁白＋现场原声。
- 封面：cover-four-v3.jpg（四人同框 AP/Keystone 新闻图，非抽帧；副标人名已改孟菲尔斯）；封面即首帧。
- 字幕：work/subs.ass 原样入包（中文 129 条＋英文原声 3 条，SUBS-AUDIT.md 在案）；
  原声双语字幕仅 OS1 解说一句与 OS3 两句，其余原声段片内无字幕。
