# P1-D 设计包：import_approved 家族参数化收敛（1 工具 + 1 workflow + 每集一行配置）

按 docs/system/06 §3.4 与分册 02 §2.3/§6 的既定方向，为 P1 第四件预备。
**本包只含设计与草案，未推 GitHub、未改仓内任何文件**（基线与 main 均为只读核对）。

## 内容

| 文件 | 说明 |
|---|---|
| `01-家族盘点表.md` | 10 py + 16 yml 逐件盘点（先纠三处账面出入）、6 个原型归纳、14 条复制漂移（D1–D14，逐条带证据）、真参数清单 |
| `02-触发语义映射表.md` | 旧 16 条 yml 触发逐条 → 新形态；表达不了的 5 项如实列（含 djokovic34 特性分支触发、publish-medvedev24 的 reserve/record 协议） |
| `03-等价验证方案与结果.md` | 三层验证方案与实跑结果（11/11 过）及未验项清单 |
| `04-退场清单.md` | 旧 26 件逐件处置（删/改写/留）与 SUN 编号对齐、删序、退场三前置；含 main 新增 12 件与 tests 两件的连带处置 |
| `tools/import_approved.py` | 合并工具草案（770 行，可运行）：plan/assemble/release/verify-release 四子命令，`--dry-run` 离线校验+计划；6 个 profile 由 registry 行驱动 |
| `data/approved_reel_imports/registry.json` | 每集一行配置，共 18 行；全部钉死常量由 `validate/gen_registry.py` 从旧工具实物程序化抽取，零手抄 |
| `.github/workflows/import-approved.yml` | 合并 workflow 草案：discover（泛化 hangzhou 先例）+ import（matrix，按 profile 分流 release-only）+ land 三 job |
| `validate/gen_registry.py` | registry 生成器（同时是常量层校验的抽取器） |
| `validate/validate_equivalence.py` | 等价验证脚本（自建沙箱、离线可复跑） |
| `validate/RUN-OUTPUT.txt` | 验证原始输出（11/11 PASS） |

## 核对基线

- 基线仓 `tennislive-baseline` e8e02587（2026-10-12）：10 py + 10 成套 yml +
  6 land + 1 publish 相邻件，逐件实读。
- 现行 main `0dbbd409`（2026-11-30，API 逐级 tree 实读）：家族已增至
  16 py + 13 import-approved yml；新增 6 件工具经 API 取回实物抽常量入册。
- sunset-registry：工具 SUN-2026-024..033、workflow SUN-2026-001..016、
  publish SUN-2026-021，退场清单逐条对齐。
