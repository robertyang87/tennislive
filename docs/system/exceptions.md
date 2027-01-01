# docs/system/exceptions.md — 豁免总登记

> 效力：硬规的登记面（03 §3）。判据：`tests/test_design_tokens.py`
> （就地 `token-exempt:` 与本表对照）、`tests/test_repo_hygiene.py`
> （体积白名单只读本文件专节）。
>
> 规矩（03 §3.1）：豁免必须**两处登记缺一无效**——文件内就地标记
> （`token-exempt: <理由>` / `system-exempt: <条款号> <理由>`）+ 本表一行。
> 只有就地标记没有本表行的，按未豁免处理。每条必填到期日，
> **无永久豁免**，最长一季；到期未续登/未修复，检查自动转红（03 §3.3）。
> id 只增不复用。

## 总登记（首批：2026-11-30 存量就地标记补登）

首批把基线里已存在的 `token-exempt:` 就地标记逐条补进总登记
（03 §3.3 的存量补登义务），外加 `build_match_reel.py` 的 LEGACY
豁免常量组一条。登记日一律 2026-11-30，到期日一律 2027-02-28，
批准人 Robert，处置到期前逐条复核。

| id | 对象 | 条款 | 理由 | 登记日 | 到期日 | 批准人 | 处置 |
|---|---|---|---|---|---|---|---|
| EX-2026-001 | `src/tennislive/video/explainer_card_palette.py` TOPIC 值 `#dcefe4` | 01 §1.1 | token 合并对象（muted-foreground）待验证，改值须出对比图经批准 | 2026-11-30 | 2027-02-28 | Robert | 修复 |
| EX-2026-002 | `src/tennislive/video/explainer_card_palette.py` TAIL 值 `#dff3e8` | 01 §1.1 | 同 EX-2026-001，合并前要量 | 2026-11-30 | 2027-02-28 | Robert | 修复 |
| EX-2026-003 | `src/tennislive/render/push_style.py` PUSH_RED `#ff2442` | 01 §1.1 | 推送红按钮/红边为账号所有者锁定字面值，不进 token | 2026-11-30 | 2027-02-28 | Robert | 续登 |
| EX-2026-004 | `src/tennislive/render/knowledge.py` 复制按钮 `#ff2442`（L136） | 01 §1.1 | 同 EX-2026-003，红按钮逐字节不动（2026-08-31 定规） | 2026-11-30 | 2027-02-28 | Robert | 续登 |
| EX-2026-005 | `tools/push_reel.py` 红按钮与白字（L793/L799） | 01 §1.1 | 同 EX-2026-003，红按钮逐字节不动（2026-08-31 定规） | 2026-11-30 | 2027-02-28 | Robert | 续登 |
| EX-2026-006 | `src/tennislive/video/watermark.py` TOPIC_HEX `#dcefe4`（L79） | 01 §1.1 | 封面副标题色，并进 muted-foreground 是值变化，须量过再合 | 2026-11-30 | 2027-02-28 | Robert | 修复 |
| EX-2026-007 | `src/tennislive/video/outro_page.py` 纯黑投影（L148） | 01 §1.1 | 纯黑投影只压暗、不带色相，不是品牌色 | 2026-11-30 | 2027-02-28 | Robert | 续登 |
| EX-2026-008 | `tools/build_interview_clip.py` 台头/顶栏色组（L110–114：_TOPIC_FG/_SOFT_FG/_TOPBAR_BODY/_ASS_BLACK） | 01 §1.1 | 与 versus_poster / build_match_reel 同值的锁定字面值，接 token 是改出处工程，随 WP3 一并处理 | 2026-11-30 | 2027-02-28 | Robert | 修复 |
| EX-2026-009 | `tools/build_interview_clip.py` 纯黑投影（L4050/L4057/L4114） | 01 §1.1 | 纯黑投影只压暗、不带色相，不是品牌色 | 2026-11-30 | 2027-02-28 | Robert | 续登 |
| EX-2026-010 | `tools/render_stat_card.py` _TOPIC_FG / _HEADSHOT_BG / 纯黑投影（L247/L249/L680） | 01 §1.1 | 台头副标题与 versus_poster 同值；头像垫底不是界面色；纯黑投影同 EX-2026-007 | 2026-11-30 | 2027-02-28 | Robert | 修复 |
| EX-2026-011 | `tools/versus_poster.py` DIM `#9fb4aa`（L101） | 01 §1.1 | VS 老版式的灰，并进 subtle-foreground 是值变化 | 2026-11-30 | 2027-02-28 | Robert | 修复 |
| EX-2026-012 | `tools/versus_poster.py` 蒙版 `#000` 与纯黑投影（L145/L1251 起多处） | 01 §1.1 | 蒙版只认 alpha、`#000` 表示不透明度不是颜色；纯黑投影同 EX-2026-007 | 2026-11-30 | 2027-02-28 | Robert | 续登 |
| EX-2026-013 | `tools/build_match_reel.py` LEGACY_* 豁免常量组（41 处引用） | 03 §3.3 / 06 §1.5 | 存量豁免以常量形式散在主文件，本条为集中补登；逐条标退场条件随巨型文件拆分（P1）完成 | 2026-11-30 | 2027-02-28 | Robert | 修复 |
| EX-2026-014 | `tools/flash_audio_mode.py`＋`tools/foreground_audio_gate.py`、`tools/voice_quality_gate.py` 的 Flash 分支 | 03 §4（落库闸原声审听的双语烧录项＋推送语音质量闸的 TTS 清单项） | Flash 栏目（所有者 2026-12-04 亲定立项）形态为无旁白原声＋BGM 短集锦：无 TTS 清单可审、无底部字幕轨可烧双语；两项改走 Flash 登记口径——逐窗审听证据与母带音频封印同级校验，条件不全即 fail-closed，不是全局放行 | 2026-12-04 | 2027-03-04 | Robert | 续登 |
| EX-2026-015 | `dashboard/index.html` L9–10 `<meta name="theme-color">` 字面色 `#f6f7f4` / `#080e1d` | 01 §1.1 | HTML `<meta theme-color>` 浏览器不支持 CSS 变量，已加同行 `token-exempt` 标记，在此补齐总登记（03 §3.1） | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-016 | `src/tennislive/video/story_photo_motion.py`、`src/tennislive/video/story_timeline_motion.py`、`src/tennislive/video/transition_cards.py`、`src/tennislive/video/transition_motion.py` 内嵌视觉样式色值 | 01 §1.1 / 08 #2 | 新增动效/转场卡模块含既有锁定视觉色值，迁入 `design_tokens` 需按 01 §1 / 07 §3 出对比图后合并，暂登一季整改期 | 2026-12-22 | 2027-02-28 | Robert | 修复 |

## 体积白名单（08 #1）

单文件 ≤1 MiB 的体积闸只认本节登记的路径（`tests/test_repo_hygiene.py`
按本节解析）。登记格式与总登记相同（id/对象/条款/理由/登记日/到期日/
批准人/处置），且**只许按具体文件登记，不许按目录放行**（05 §7）。

热层共用资产（字体、固定品牌片尾、全站共用 BGM）按 05 §1 热层体积例外
逐个登记；单集遗留资产 `assets/vibetennis/vibetennis-live-faster-2026/cover-3d.jpg`
作一季过渡登记，限期迁往温层 Release 后删除。

| id | 对象 | 条款 | 理由 | 登记日 | 到期日 | 批准人 | 处置 |
|---|---|---|---|---|---|---|---|
| EX-2026-V01 | `data/oncourt_interviews.json` | 05 §1 台账行 / 08 #1 | 台账类天然整表：场上采访总台账（items 整表），定时 workflow 增量回写并提交、8 个工具全表读、测试有「消费者仍在读它」的守卫；复审触发：文件 ≥4 MiB 或到期先到者，届时评估按年分片 | 2026-11-30 | 2027-02-28 | Robert | 复审 |
| EX-2026-V02 | `assets/fonts/NotoSansSC-Regular-sub.ttf` | 05 §1 热层例外 / 08 #1 | 全站共用子集字体（2.14 MiB），多线渲染必需热层资产 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-V03 | `assets/fonts/NotoSansSC-Bold-sub.ttf` | 05 §1 热层例外 / 08 #1 | 全站共用子集字体（2.14 MiB），多线渲染必需热层资产 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-V04 | `assets/fonts/NotoSansSC-Black-sub.ttf` | 05 §1 热层例外 / 08 #1 | 全站共用子集字体（2.13 MiB），多线渲染必需热层资产 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-V05 | `assets/fonts/NotoSerifSC-Black-sub.ttf` | 05 §1 热层例外 / 08 #1 | 全站共用子集字体（2.95 MiB），多线渲染必需热层资产 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-V06 | `assets/fonts/SmileySans-Oblique.ttf` | 05 §1 热层例外 / 08 #1 | 全站共用标题字体（2.51 MiB），多线封面/字幕热层资产 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-V07 | `assets/fonts/SmileySans-Oblique.woff2` | 05 §1 热层例外 / 08 #1 | 全站共用网页标题字体（1.10 MiB），多线网页渲染热层资产 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-V08 | `assets/brand/outro_master.mp4` | 05 §1 热层例外 / 08 #1 | 三栏共用固定品牌片尾母版（1.46 MiB），05 §1 明列热层 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-V09 | `assets/bgm/RISE启动曲-高燃硬-DJ版.mp3` | 05 §1 热层例外 / 08 #1 | 全站共用 BGM（2.42 MiB），多集渲染热层资产 | 2026-12-22 | 2027-02-28 | Robert | 续登 |
| EX-2026-018 | `assets/bgm/Sacred-Play-Secret-Place-Qishui-7528385415788383548.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Sacred Play Secret Place》，保留分享版 AAC 原音轨（1227419 字节），避免二次转码 | 2026-12-22 | 2027-03-22 | Robert | 续登 |
| EX-2026-019 | `assets/bgm/III-Qishui-7583554187939581230.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《III》，保留分享版 AAC 原音轨（1159425 字节），避免二次转码 | 2026-12-22 | 2027-03-22 | Robert | 续登 |
| EX-2026-020 | `assets/bgm/BINGBIAN-0.9x-Qishui-7706543787053746810.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《BINGBIAN病变（纯音乐 0.9×）》，保留汽水音乐 AAC 原音轨（2063480 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-021 | `assets/bgm/Your-Hand-In-Mine-Goodbye-Explosions-In-The-Sky-Qishui-6732426189555632129.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Your Hand In Mine（Goodbye）》，保留汽水音乐 AAC 原音轨（1978163 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-022 | `assets/bgm/One-More-Light-kidokido-Qishui-7576849115079247918.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《One More Light（一个普通的午后）》，保留汽水音乐 AAC 原音轨（1515121 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-023 | `assets/bgm/My-Heart-Will-Go-On-Instrumental-Qishui-7623257753980689545.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《My Heart Will Go On》纯音乐版，保留分享版 AAC 原音轨（1987718 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-024 | `assets/bgm/Time-To-Pretend-Memory-Reboot-0.9x-Qishui-7514948600070802745.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Time To Pretend + Memory Reboot（降调 0.9× 完整版）》，保留分享版 AAC 原音轨（4879018 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-025 | `assets/bgm/Zhongyi-LYRES-Huashu-Qishui-7556646626440153123.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《忠义（LYRES）》，保留分享版 AAC 原音轨（2013427 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-026 | `assets/bgm/Human-Legacy-Qishui-7570290503409732898.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Human Legacy》，保留分享版 AAC 原音轨（2020065 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-027 | `assets/bgm/Zouzei-Funk-DJTienan-Qishui-7673456102266062858.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Zouzei Funk（旋律高燃版）》，保留分享版 AAC 原音轨（2038947 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-028 | `assets/bgm/Red-Carpet-PraskMusic-Qishui-7008960144688072706.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Red Carpet》，保留分享版 AAC 原音轨（1100879 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-029 | `assets/bgm/Elation-PraskMusic-Qishui-7080962743968204801.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Elation》，保留分享版 AAC 原音轨（1608203 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-030 | `assets/bgm/Inspiration-WavebeatsMusic-Qishui-7484544204702633250.m4a` | 05 §1 热层例外 / 08 #1 | 跨栏目共用 BGM《Inspiration》，保留分享版 AAC 原音轨（1418208 字节），避免二次转码 | 2026-12-23 | 2027-03-22 | Robert | 续登 |
| EX-2026-V10 | `assets/vibetennis/vibetennis-live-faster-2026/cover-3d.jpg` | 05 §1 / 08 #1 | EP01 单集封面遗留图（1.41 MiB），过渡期登记，P2 迁往温层 Release 后删除 | 2026-12-22 | 2027-02-28 | Robert | 迁移删除 |
