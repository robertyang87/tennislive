---
name: tennis-draw-preview
description: 用于「网球有故事」签表前瞻、八强对阵预测、逐个四分之一区解签、冠军预测和“按布里斯班那期做”。从当期单打签表核对晋级路径，组织焦点人物、八人奖杯总览、实拍剪辑与发布校验。常规赛果、已确定的八强战报和个人生涯专题沿用各自入口。
---

# 网球有故事 · 签表前瞻

1. 从 tennislive 仓库根目录读[总纲](../../docs/system/00-总纲.md)和[签表前瞻实作](../../docs/system/references/story-draw-preview.md)。先确认当期赛事、年份、项目、签表版本和预测截点。查官方签位、轮空、资格赛和退赛更新。
2. 复制[样例](references/brisbane-2027.json)到本期工作目录。更换所有事实和预测。按实作说明输入签位，运行下方检查。阅读输出中的 board 与 predictions，逐项对照原始签表。
3. 按实作说明完成总览、四区、半决赛和决赛，按[栏目入口](../tennis-reel-production/SKILL.md)复用成片质检和交付。把当期的口播、证据、镜头、时间线写入当期规格。只要求制作时交审片，收到发布指示后再执行交付。

从仓库根目录运行，替换输入路径。命令只输出排阵计划，不发送消息。

```sh
python3 skills/tennis-draw-preview/scripts/plan_draw.py episode/draw.json > episode/board.json
```
