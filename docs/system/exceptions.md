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

## 体积白名单（08 #1）

单文件 ≤1 MiB 的体积闸只认本节登记的路径（`tests/test_repo_hygiene.py`
按本节解析）。登记格式与总登记相同（对象/条款/理由/登记日/到期日/
批准人/处置），且**只许按具体文件登记，不许按目录放行**（05 §7）。

**首批不登记任何体积豁免（空表）。** 2026-11-30 基线实测的 13 个
超 1 MiB 文件全部在 `data/` 下（research/evidence/reel_materials），
性质是 P2 资源迁移的待迁出对象，不是「必须留仓」的豁免——
把它们写进白名单等于把违规追认成合规。清单见 P0 运行报告，
随迁移逐个消解；真出现必须留仓的大文件（如品牌字体按 D3 决议留仓），
再按具体文件逐条登记到下表。

| 对象 | 条款 | 理由 | 登记日 | 到期日 | 批准人 | 处置 |
|---|---|---|---|---|---|---|
