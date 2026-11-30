#!/usr/bin/env python3
"""竖版短片落库之后，直接查产物本身。

直接核对成片画布、实际音视频流与尾端时序、字幕和渲染输入身份。
正常赛场之上按账号所有者要求移除响度处理和响度检查，不解 PCM 扫音量，
不把未测的静音/声强写成通过。已明确授权的特殊音效模式保留独立旧检查。

用法：

    python tools/check_reel_landed.py --slug nishikori-shang
    python tools/check_reel_landed.py --film 路径/成片.mp4 --spec specs/reels/x.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_inputs import MANIFEST_NAME as RENDER_INPUTS_NAME  # noqa: E402
from reel_source_audio_policy import normal_source_audio  # noqa: E402

# 成片画布。**赛场之上从 9:16 改成 3:4 之后这儿漏改了**，于是每跑一次都报
# 「分辨率 1080×1440，要 1080×1920」——一条常年红的检查等于没有检查。
# 判据钉在 test_检查工具认的画布要和成片的画布是同一个，免得再分叉一次。
VIDEO_W, VIDEO_H = 1080, 1440
# 封面**没有配音时**的定长，和 build_match_reel.COVER_SECONDS 对齐。
# 有配音的封面跟着配音走，长度算不出来——render 会把它记进 render.json，
# 见 cover_seconds()。
COVER_SECONDS = 1.2
# 以下阈值和响度 helper 仅供明确授权特殊模式与历史消费者；正常赛场之上不调用。
# 纯数字静音在 volumedetect 里是 -91 dB。真现场声（球声、观众）远高于此，
# 门槛放在 -60：宽到不会误报，又能拦住「静音盖住真音轨」
SILENCE_FLOOR_DB = -60.0


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_attestation(film: Path, spec_path: Path, spec: dict) -> Path:
    """L2 全绿后把检查结果绑定到当前 spec 和当前成片。

    ``render.json`` 只是“渲染曾经走到末尾”的信号，不能证明随后运行的 L2
    检查通过，更不能证明 Release 上的字节就是被检查的那一份。采访线已经用
    这份不可变凭证封住了该缺口，赛场之上也必须同口径：自动发布只认
    ``qc_attestation.json``，并复核 spec/字幕/成片的 hash 和大小。
    """
    outdir = film.parent
    ass = outdir / "subtitles.ass"
    if not ass.is_file():
        raise SystemExit(f"[不合格] 找不到烧片时使用的字幕文件 {ass}")
    payload = {
        "status": "pass",
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "slug": str(spec.get("slug") or film.stem),
        "spec_sha256": _sha256(spec_path),
        "ass_sha256": _sha256(ass),
        "film_sha256": _sha256(film),
        "film_bytes": film.stat().st_size,
        "checks": {
            "canvas": [VIDEO_W, VIDEO_H],
            "loudness_checks": ("removed_by_owner" if normal_source_audio(spec)
                                else "legacy_authorized_mode"),
            "audio_stream_structure": "pass",
            "ending_payoff": "pass",
            "audio_start_max_s": 1.0,
            "audio_tail_max_s": 1.0,
        },
    }
    # 渲染输入清单（`render_inputs.py`，账号所有者 2026-09-27「重核对，不重渲」）：
    # 凭证把它一起钉住，之后 spec 只改注解/推送字段时 `mode=reattest` 才认得出
    # 「这份清单就是这一次渲染写的」。老片子没有清单就不写这一项——重核对对它们
    # 判「不了」，照旧重渲。
    # ⚠️ **只钉描述这份成片的那一份**（复审 2026-09-28）：盘上躺着一份上一趟留下的清单
    # （记的是别的成片）、`render.json` 又没钉它（导入流程拷进来的那种），照钉的话
    # 发布门禁会报「render.json 钉的清单和凭证钉的不是同一份」、自动链只印一行 `[跳过]`，
    # 片子不吭声地不推。对不上就警告、不钉——门禁退回 spec 字节那一道照发，这一版之后
    # 只能 mode=render（`reattest_check` 报判不了）。
    meta_path = outdir / "render.json"
    data = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    inputs = outdir / RENDER_INPUTS_NAME
    if inputs.is_file():
        digest = _sha256(inputs)
        try:
            described = json.loads(inputs.read_text(encoding="utf-8")).get("film_sha256")
        except (ValueError, UnicodeDecodeError, AttributeError):
            described = None
        if described == payload["film_sha256"] and data.get("render_inputs_sha256") == digest:
            payload["render_inputs_sha256"] = digest
        else:
            print(f"[QC] ⚠️ {inputs} 不是这一份成片的渲染输入清单（它记的成片 "
                  f"{str(described)[:12]}…，render.json 钉的 "
                  f"{str(data.get('render_inputs_sha256'))[:12]}…）——凭证不钉它；"
                  "这一版之后改 spec 只能 mode=render")
    path = outdir / "qc_attestation.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")

    data.update({
        "film_sha256": payload["film_sha256"],
        "film_bytes": payload["film_bytes"],
        "qc_attestation_sha256": _sha256(path),
    })
    meta_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    print(f"[QC] 发布凭证 -> {path}（film {payload['film_sha256'][:12]}…）")
    return path


def seg_film_seconds(s: dict) -> float:
    """一段在**成片时间轴**上占多长：整屏证据段写的是 `seconds`，
    窗口段是 `end - start`（慢放按速度换算）。

    和 `build_match_reel.seg_seconds` 是同一笔账——这儿抄一份而不 import，
    是为了让这个检查工具保持纯标准库（它要在只装了 ffprobe 的环境里也能跑）。
    两边对不上会被 `tests/test_slow_motion.py` 的一致性判据抓住。
    """
    if s.get("image") or s.get("stat_card") or s.get("title_card"):
        # stat_card / title_card 段是 render 现渲的整屏段，形状同 image（seconds 定长）
        return round(float(s["seconds"]), 3)
    return round((float(s["end"]) - float(s["start"]))
                 / float(s.get("speed") or 1.0), 3)


def spec_segments_seconds(spec: dict) -> float:
    """段落总长按**成片口径**，账在 `seg_film_seconds`。"""
    return sum(seg_film_seconds(s) for s in spec["segments"])


def sh(*args: str) -> str:
    proc = subprocess.run(list(args), capture_output=True, text=True)
    if proc.returncode:
        raise SystemExit(f"命令失败：{' '.join(args)[:200]}\n{proc.stderr[-800:]}")
    return proc.stdout


def _ffprobe_float(out: str) -> float:
    """`-of csv=p=0` 拿单个字段，理论上应该是干净的一个数——**但不同 ffprobe
    版本的 csv writer 行为不一样**：2026-08-19 撞过一次某个构建吐出
    `117.480000,` 带一个尾随空字段，`float()` 直接崩（那次真因是装的是
    master 每日快照而不是钉死的稳定版，见 ci_apt_install.sh 的 `ensure_ffmpeg`
    注释）。**换回稳定版之后这个坑不会再复现，但解析本身不该赌下一个 ffprobe
    版本永远不这么干**——只取第一个逗号前的字段，多出来的空尾巴丢掉。"""
    return float(out.strip().split(",")[0])


def shanghai_today() -> str:
    """产物目录按上海时间算——工作流里是 `TZ=Asia/Shanghai date +%F`，
    而沙箱跑在 UTC，16:00 UTC 之后两者差一天。"""
    import datetime as _dt
    return (_dt.datetime.now(_dt.timezone.utc)
            + _dt.timedelta(hours=8)).strftime("%Y-%m-%d")


def per_second_db(film: Path) -> list[float]:
    """整条解成 8kHz 单声道，逐秒算 RMS。逐秒扫是为了不漏成片中段的大片静音。"""
    import numpy as np

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(film), "-vn", "-ac", "1",
         "-ar", "8000", "-f", "s16le", "-"],
        capture_output=True)
    if raw.returncode:
        raise SystemExit(f"解音频失败：{raw.stderr[-500:].decode('utf-8', 'replace')}")
    samples = np.frombuffer(raw.stdout, dtype=np.int16).astype(float) / 32768.0
    out: list[float] = []
    for i in range(len(samples) // 8000):
        chunk = samples[i * 8000:(i + 1) * 8000]
        rms = float((chunk ** 2).mean() ** 0.5)
        out.append(20.0 * (rms and __import__("math").log10(rms)) if rms else -99.0)
    return out


def cover_seconds(film: Path) -> float | None:
    """封面停了多久。

    **优先读产物旁边的 `render.json`**：封面配了音之后长度跟着配音走，光看 spec
    算不出来。读不到才退回定长——而且**要出声说退了**，不然「拿常量猜错了」和
    「片长真的不对」在输出里长得一模一样，正是这个脚本本身要拦的那种错。
    """
    meta = film.parent / "render.json"
    if meta.is_file():
        data = json.loads(meta.read_text(encoding="utf-8"))
        secs = float(data["cover_seconds"])
        how = "跟着配音" if data.get("cover_narrated") else "定长"
        print(f"封面 {secs:.2f}s（render.json，{how}）")
        return secs
    # **拿不到就跳过片长这一项，不要拿常量硬判。**
    # 退回常量会在**每一条老片子上**报一个假红：`COVER_SECONDS` 一路从 2.6
    # 改到 1.8 再到 1.2，而那些片子是按 2.6 渲的，于是差出一个几乎恒定的
    # 1.40~1.44s——八条老片子全中，而两条带 `render.json` 的一条都不中。
    # **一条常年红的检查等于没有检查**，它还会把真问题淹掉：这批假红里
    # 混着的「音轨比画面短」正是今天查出来的那个真缺陷。
    print(f"[跳过] 没有 render.json，封面停了多久无从得知（定长那会儿是 "
          f"{COVER_SECONDS}s，但历史上改过几次），**片长这一项不判**。"
          "其余各项照常——它们不依赖封面时长。")
    return None


def outro_seconds(film: Path) -> float:
    """片尾品牌页停了多久。**没有这一项就是 0**，而 0 正是老片子的真实情况。

    片尾页是 2026-08-05 才加的（账号所有者：「每个视频最后都加一页并配上关注的
    口播」）。在那之前渲的片子 `render.json` 里没有这个键，它们的成片里也确实
    没有片尾——所以**退回 0 是对的，不是兜底**，两种情况的产物长得就不一样。

    ⚠️ 反过来说，**不能像封面那样「读不到就跳过片长判定」**：那会让每一条老
    片子的片长这一项白白不判，而它们的片长本来是判得了的。
    """
    meta = film.parent / "render.json"
    if not meta.is_file():
        return 0.0
    data = json.loads(meta.read_text(encoding="utf-8"))
    secs = float(data.get("outro_seconds") or 0.0)
    if secs:
        print(f"片尾 {secs:.2f}s（render.json，跟着口播）")
    else:
        print("片尾 0s（这条片子渲于加片尾页之前）")
    return secs


def voiced_by(film: Path, spec: dict) -> int:
    """这条片子是**哪条路**配的音——读产物，不从工作流参数推。

    `tts_one` 是「Azure 可用就整条片子都走 Azure」，所以同一份 spec、同一个
    `narration_voice`，配了 key 之前和之后合出来的**不是同一条音轨**——而那个
    字段两边一模一样，光看它分不出来。解说片那条线早有
    `tools/check_explainer_voice.py` 读产物里的 `narration.json`，这条线漏着。

    走哪条路本身**不判合格不合格**，只报：两条都是正当的（没配 key 就该退回
    edge-tts），要拦的是「不知道这条是谁配的」。但 spec 里写了 `voice.style`
    却配成了 edge-tts 是**真错**——那种情况 `tts_one` 本该在合成时就报错，
    走到这儿说明那道闸破了。

    ⚠️ **那一条要计进末尾的总数。** 只 print 一句「[不合格]」而末行仍然说
    「共 0 项不合格」，正是这个脚本自己要拦的那种不一致。

    Returns:
        不合格的项数（0 或 1）。
    """
    meta = film.parent / "render.json"
    if not meta.is_file():
        print("[跳过] 没有 render.json，配音走的哪条路无从得知")
        return 0
    data = json.loads(meta.read_text(encoding="utf-8"))
    backend = data.get("narration_backend")
    if not backend:
        print("[跳过] render.json 里没记 narration_backend"
              "（这条片子渲在补上这个字段之前）")
        return 0
    styles = sorted({str((s.get("voice") or {}).get("style", "")).strip()
                     for s in spec.get("segments") or []
                     if (s.get("voice") or {}).get("style")})
    print(f"配音 {backend}"
          + (f"，情绪风格 {' / '.join(styles)}" if styles else "，无情绪风格"))
    if styles and backend != "azure":
        print("[不合格] spec 里写了 `voice.style`，成片却是 "
              f"{backend} 配的——**风格一个都没生效**，而它和「这个风格本来就平」"
              "在成片上一模一样")
        return 1
    return 0


def quiet_windows(spec: dict, cover: float) -> list[tuple[float, float, float]]:
    """没有解说的段落在成片时间轴上的 [(起, 长, 源片起点)]。

    整屏证据段不进这张表：它必有旁白（parse_segments 要求），而且它没有
    `start` 可报——长度一律走 `seg_film_seconds`，别再读 `end - start`
    （run 31626149097 就是在这儿 KeyError: 'end' 死掉的）。
    """
    out: list[tuple[float, float, float]] = []
    t = cover
    for seg in spec["segments"]:
        length = seg_film_seconds(seg)
        if not (seg.get("image") or seg.get("stat_card") or seg.get("title_card")) \
                and not str(seg.get("narration", "")).strip():
            out.append((t, length, float(seg["start"])))
        t += length
    return out


def evidence_windows(spec: dict, cover: float) -> list[tuple[float, float]]:
    """整屏证据段在成片时间轴上的 [(起, 止)]。

    这些段的底轨是 anullsrc——**静音是设计的一部分**（同封面），旁白说完
    之后的余量秒必然是数字静音，不许拿去报「数字静音」的不合格。
    但反过来那道闸不能松：每个窗口里**口播必须响过**——卡上没有声音
    正是解读卡当年 −91 dB 那个形状（main 里逐窗口验）。
    """
    out: list[tuple[float, float]] = []
    t = cover
    for seg in spec["segments"]:
        length = seg_film_seconds(seg)
        if seg.get("image") or seg.get("stat_card") or seg.get("title_card"):
            out.append((t, t + length))
        t += length
    return out


def stat_card_headshot_problem(
        spec: dict, reels_dir: Path,
        self_path: Path | None = None) -> tuple[bool, str] | None:
    """`stats.a/b.headshot` 是不是挂错了名字——**推送前的最后一道关卡**。

    `sonmez-anisimova` / `tsitsipas-royer` 两次真事故都是同一个形状：
    `stats.a` 该跟 `cover.matchup[0]`，结果按 flashscore/TNNS 的原始顺序填，
    于是数据图把赢球的那个人印成了对手的数字。渲染、`--dry-run`、全量测试、
    `check_reel_landed`（改之前）**一律不出声**——图上每个数单看都对，只有
    把名字和数字对起来才看得出来。

    仓库里已经有一条 CI 测试干这件事（`test_数据图的头像和matchup里的名字
    必须是同一个人`），但它只在全量测试里跑，**这道推送前的最后关卡从来没有
    这一项**——`tsitsipas-royer` 那次错误的成片已经发出去了，账号所有者
    是从"同一张头像在另一条 spec 里挂了不同的中文名"这个巧合发现的，不是
    任何一道闸拦下来的。这里把同一份判据也接到这道关卡上，多一道防线。

    ⚠️ **判据自己从 `specs/reels/` 推，不维护名单**（和那条 CI 测试同一个
    做法）：同一张头像文件在别的 spec 里挂过哪个中文名，这里就必须还是
    那个名。**新球员第一次出现时这道闸是哑的**（没有第二处可比）——这是它
    天然的边界，不是漏做；这种情况只报一句提醒，让人推送前自己核对一眼，
    别把"没有矛盾"读成"验证过了"。

    ⚠️ **双打头像（`headshot` 是列表）跳过**——同一张 Venus Williams 的
    单人照，单打 spec 挂"大威廉姆斯"、双打 spec 挂团队标签"威廉姆斯姐妹"，
    两个名字都对，不是填反了。

    ⚠️ **`self_path` 不能省。** 这个函数在 `check_reel_landed.py` 里跑的时候，
    正在查的这条 spec **早就已经提交进仓库了**（render 必须先有 spec）——
    扫 `reels_dir` 会扫到它自己，"第一次出现"永远变成"我在扫我自己"，
    `first_seen` 从此恒为哑（真出过一次这个 bug：写完当场量了一遍
    164 条已发 spec，`first_seen` 全是 0——不是巧合，是自己把自己算成了
    "已经见过"）。传了 `self_path` 就在扫描时跳过它，让"没有第二处可比"
    这句话真的成立。
    """
    from tennislive.zh.players import normalize_player_zh  # noqa: PLC0415

    stats = spec.get("stats") or {}
    matchup = spec.get("cover", {}).get("matchup") or []
    names = [m.get("name") for m in matchup if isinstance(m, dict)]
    if len(names) != 2:
        return None
    this_shots: dict[str, str] = {}
    for key, idx in (("a", 0), ("b", 1)):
        shot = (stats.get(key) or {}).get("headshot")
        if isinstance(shot, str) and shot and names[idx]:
            this_shots[Path(shot).name] = normalize_player_zh(names[idx])
    if not this_shots:
        return None

    self_resolved = self_path.resolve() if self_path else None
    seen: dict[str, set[str]] = {}
    for path in sorted(reels_dir.glob("*.json")):
        if self_resolved is not None and path.resolve() == self_resolved:
            continue
        other = json.loads(path.read_text(encoding="utf-8"))
        o_stats = other.get("stats") or {}
        o_names = [m.get("name") for m in
                   (other.get("cover", {}).get("matchup") or [])
                   if isinstance(m, dict)]
        if len(o_names) != 2:
            continue
        for key, idx in (("a", 0), ("b", 1)):
            shot = (o_stats.get(key) or {}).get("headshot")
            if isinstance(shot, str) and shot and o_names[idx]:
                seen.setdefault(Path(shot).name, set()).add(normalize_player_zh(o_names[idx]))

    clashes, first_seen = [], []
    for filename, name in this_shots.items():
        prior = seen.get(filename, set())
        others = prior - {name}
        if others:
            clashes.append(f"{filename} 在别的 spec 里挂过「{'/'.join(sorted(others))}」"
                           f"，这条挂的是「{name}」")
        elif not prior:
            first_seen.append(f"{filename}（配的是「{name}」）")

    msg = []
    if clashes:
        msg.append("[不合格] 数据图头像挂错了名字（十有八九是 stats.a/b 填反，"
                   "a 必须对应 cover.matchup[0]）：\n  "
                   + "\n  ".join(clashes))
    if first_seen:
        msg.append("[注意] 这几张头像是第一次出现，没有第二处可比对——"
                   "推送前打开 stat_card.jpg 自己核一眼，左边那张脸是不是"
                   "左边那个名字：\n  " + "\n  ".join(first_seen))
    if not msg:
        return None
    return bool(clashes), "\n".join(msg)


def dead_seconds(levels: list[float], after: int,
                 evidence: list[tuple[float, float]],
                 ) -> tuple[list[int], list[int]]:
    """封面之后的数字静音秒，按「在不在证据段窗口里」分两摞。

    整秒窗 [i, i+1) 完全落在某个证据段窗口里（两端各留 0.3s 给接缝的
    溶解）才算豁免——只报不豁免的那摞，豁免的那摞调用方要**出声**打印，
    否则「豁免了」和「没查」在日志上一模一样。
    """
    def in_ev(i: int) -> bool:
        return any(lo - 0.3 <= i and i + 1 <= hi + 0.3 for lo, hi in evidence)

    dead = [i for i, db in enumerate(levels)
            if db <= SILENCE_FLOOR_DB and i >= after and not in_ev(i)]
    exempt = [i for i, db in enumerate(levels)
              if db <= SILENCE_FLOOR_DB and i >= after and in_ev(i)]
    return dead, exempt


def _us_open_band(spec: dict) -> bool:
    line = str((spec.get("topbar") or {}).get("line1", "")).lower()
    return spec.get("layout") == "band" and ("美网" in line or "us open" in line)


def scoreboard_evidence_expected(spec: dict) -> bool:
    """这条成片该不该带逐帧贴板证据（`scoreboard_qc.json` ＋ `score_masks/`）。

    美网带式一律要（原来就这么查）；**全出血开了 `score_inset` 的也要**——2026-09-24 起
    全出血只认标定过的转播（ATP / WTA / 比利·简·金杯 / 拉沃尔杯），render 的逐帧蒙版
    每一家都写这份证据，认不出的转播在 dry-run 就红，不再退回老的整段矩形。
    ⚠️ 美网以外的带式（`band-legacy`，全库 0 条）走的是老路 `resolve_board_insets`，
    它不写逐帧证据，这里不查它——别让「不查」读成「查过了」，main 会打印跳过。
    """
    if _us_open_band(spec):
        return True
    if spec.get("layout") == "band":
        from reel_facts import broadcast_profile, spec_tour
        profile = broadcast_profile(
            str((spec.get("topbar") or {}).get("line1", "")),
            str((spec.get("_production") or {}).get("event") or ""), spec_tour(spec))
        if profile == "itf-davis-finals":
            return any(seg.get("score_inset") for seg in spec.get("segments") or [])
    return spec.get("layout") != "band" and any(
        seg.get("score_inset") for seg in spec.get("segments") or [])


def scoreboard_geometry_problem(film: Path, spec_path: Path, spec: dict) -> str | None:
    """回贴过比分板的成片必须带**和这一版成片对得上**的逐帧蒙版证据，不只是一个 QC 标记。

    原来只查美网带式。2026-09-27 全库返工盘点：全出血的「赛场之上」（ATP / WTA /
    金杯 / 拉沃尔杯）从 9-24 起每一条都走逐帧蒙版，**这一层却一行都没查**。拿仓库里
    29 条全出血回贴成片量过：26 条证据齐、hash 对得上；另外 3 条（`bu-zheng-hangzhou`
    `zhang-cocciaretto` `zheng-paolini`）渲在各自那家逐帧蒙版落地（7122b28f / 40a68f3b）
    之前，本来就没有这份证据——已发的不重渲，QC 也只在新渲的那一趟跑。
    老路那种「60/60 帧没检出、静静退回最宽兜底」（德约那条，0f82e4cf）要是换个样子
    再回来，唯一的产物痕迹就是**这份证据不在、或者某一段一帧板都没有**。

    ⚠️ **「右缘不到全片中位数七成就红」那条没加**——拿仓库里全部 79 份历史证据量过：
    它一次都没抓到真出过事的那两版（`zhang-wong` 首盘 226 对中位数 276，是 0.82），
    反而在 `mensik-nakashima` 两版合格成片上红了三段（紧凑版板 382 对宽版全名板撑高的
    中位数 578）。一条抓不到真错、专红好片子的闸，不如没有。
    """
    if not scoreboard_evidence_expected(spec):
        return None
    us_open = _us_open_band(spec)
    meta_path = film.parent / "render.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    audit = film.parent / "scoreboard_qc.json"
    if not audit.is_file() or meta.get("scoreboard_qc_sha256") != _sha256(audit):
        return "比分板逐帧贴图证据缺失或在渲染后变化"
    proof = json.loads(audit.read_text(encoding="utf-8"))
    if proof.get("status") != "pass" or (
            us_open and proof.get("spec_sha256") != _sha256(spec_path)):
        return "比分板证据不对应当前 spec"
    expected = {i for i, seg in enumerate(spec["segments"]) if seg.get("score_inset")}
    records = proof.get("segments") or []
    if {r.get("segment") for r in records} != expected:
        return "比分板扫描没有覆盖所有回贴片段"
    for record in records:
        path = film.parent / "score_masks" / Path(record["mask"]).name
        if not path.is_file() or _sha256(path) != record.get("mask_sha256"):
            return "比分板透明蒙版缺失或 hash 不一致"
        if us_open and (record.get("max_extra_source_px", 999) > 4
                        or record.get("gap_bridge_frames") != 0):
            return "比分板仍允许宽裁或跨过已消失的帧"
        if not record.get("frames") or not record.get("present_frames"):
            return (f"比分板证据没有实际检测帧（第 {int(record.get('segment', -1)) + 1} 段 "
                    f"{record.get('present_frames')}/{record.get('frames')}）")
    return None


def probe_media_streams(film: Path) -> tuple[dict, dict]:
    """Read stream structure once, without decoding PCM or inspecting amplitude."""
    data = json.loads(sh("ffprobe", "-v", "error", "-show_entries",
                         "stream=codec_type,codec_name,width,height,channels,sample_rate,duration,start_time",
                         "-of", "json", str(film)))
    streams = data.get("streams")
    if not isinstance(streams, list):
        raise ValueError("ffprobe 未返回有效 streams")
    result = []
    for kind in ("video", "audio"):
        stream = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == kind), None)
        if stream is None or not isinstance(stream.get("codec_name"), str) or stream["codec_name"] in {"", "unknown", "none"}:
            raise ValueError(f"缺少合法 {kind} 流")
        row = dict(stream)
        for field in ("duration", "start_time"):
            raw = row.get(field, 0 if field == "start_time" else None)
            if isinstance(raw, bool):
                raise ValueError(f"{kind} {field} 非法")
            value = float(raw)
            if not math.isfinite(value) or (field == "duration" and value <= 0):
                raise ValueError(f"{kind} {field} 必须为有限{'正数' if field == 'duration' else '数值'}")
            row[field] = value
        for field in (("width", "height") if kind == "video" else ("channels", "sample_rate")):
            raw = row.get(field)
            if isinstance(raw, bool) or int(raw) <= 0 or float(raw) != int(raw):
                raise ValueError(f"{kind} {field} 非法")
            row[field] = int(raw)
        if not math.isfinite(row["start_time"] + row["duration"]):
            raise ValueError(f"{kind} 流尾端时间必须有限")
        result.append(row)
    return result[0], result[1]


def legacy_loudness_checks(film: Path, spec: dict, cover: float) -> int:
    """Only explicitly authorized special modes retain the historical amplitude checks."""
    bad = 0
    levels = per_second_db(film)
    print(f"\n逐秒响度（{len(levels)}s，# 越长越响，空行＝数字静音）：")
    for i, db in enumerate(levels):
        bar = "#" * max(0, int((db + 60) / 2)) if db > -90 else ""
        print(f"  {i:3d}s {db:6.1f} {bar}")

    # 「封面之后」从这一秒起算。整秒里只要压着一点封面就跳过——封面本来就是
    # 静音，算进来是必然误报。**这个起点只能有一个**：原来上面按常量算、下面
    # 写死 `levels[3:]`，封面一改长度两处就分叉。
    after = math.ceil(cover) + 1
    evidence = evidence_windows(spec, cover)
    dead, exempt = dead_seconds(levels, after, evidence)
    import natural_quiet_audio
    natural_quiet = natural_quiet_audio.verified_seconds(spec, film, dead)
    dead = [i for i in dead if i not in natural_quiet]
    reviewed_quiet = natural_quiet_audio.verified_reviewed_mix_seconds(spec, film, dead)
    dead = [i for i in dead if i not in reviewed_quiet]
    native_ambience = natural_quiet_audio.verified_native_ambience_seconds(spec, film, dead)
    dead = [i for i in dead if i not in native_ambience]
    source_verified_seconds = set(natural_quiet + reviewed_quiet + native_ambience)
    if native_ambience:
        print(f"[ok] 完整旁白与原声的完整秒实际波形证明 {native_ambience}；"
              "原源哈希、原生增益、非零PCM与实际成片匹配")
    if reviewed_quiet:
        print(f"[ok] 完整源声核验与实际原生混音波形一致 {reviewed_quiet}；"
              "原声明/绑定未变，接缝含完整线性淡入，非数字静音")
    if natural_quiet:
        print(f"[ok] 已声明的自然弱现场声 {natural_quiet}；源SHA、对应波形与实际增益均匹配（非数字静音）")
    import narrated_audio_mode
    pauses = narrated_audio_mode.declared_pause_seconds(spec, film, levels, after)
    dead = [i for i in dead if i not in pauses]
    if pauses:
        print(f"[ok] 本次三片授权的零原声留白 {pauses}；已核验每句本人TTS和最终音轨哈希")
    if dead:
        bad += 1
        print(f"\n[不合格] 封面之后还有 {len(dead)} 秒是数字静音：{dead}")
    else:
        tail = levels[after:]
        # 短片 + 长封面口播时 `after` 可能越过末尾；空序列上 min() 会把一次
        # 合格的 QC 炸成崩溃，而崩溃和「不合格」在 run 上长得一样。
        floor = f"最低 {min(tail):.1f} dB" if tail else "封面之后没有可量的秒"
        print(f"\n[ok] 封面之后没有数字静音（{floor}）")
    if exempt:
        print(f"[ok] 另有 {len(exempt)} 秒静音落在整屏证据段的口播间隙里"
              f"（底轨是 anullsrc，静音是设计的一部分，同封面）：{exempt}")

    # 证据段窗口里**口播必须响过**——豁免了地板静音，这一头就必须钉住，
    # 否则一张没有声音的卡（解读卡当年 −91 dB 那个形状）会静静滑过去。
    for lo_s, hi_s in evidence:
        lo, hi = int(lo_s + 0.5), int(hi_s)
        window = levels[lo:min(hi, len(levels))]
        if not window:
            print(f"[跳过] 证据段 {lo_s:.1f}s 太短，落不到整秒上")
            continue
        worst = max(window)
        ok = worst > SILENCE_FLOOR_DB
        bad += 0 if ok else 1
        print(f"[{'ok' if ok else '不合格'}] 整屏证据段 {lo_s:.1f}s"
              f" 口播最响 {worst:.1f} dB"
              + ("" if ok else "——卡上没有声音"))

    windows = ([] if narrated_audio_mode.enabled(spec) else quiet_windows(spec, cover))
    if not windows:
        print("[注意] 这条 spec 每段都有旁白，没有纯现场声的窗口可单独验")
    for start, length, src in windows:
        lo, hi = int(start + 0.5), int(start + length)
        if hi <= lo or lo >= len(levels):
            print(f"[跳过] 无解说段 {start:.1f}s 太短，落不到整秒上")
            continue
        window = levels[lo:min(hi, len(levels))]
        worst = max(window)
        proved_quiet = natural_quiet_audio.quiet_window_has_source_proof(
            lo, min(hi, len(levels)), source_verified_seconds)
        ok = worst > SILENCE_FLOOR_DB or proved_quiet
        bad += 0 if ok else 1
        print(f"[{'ok' if ok else '不合格'}] 无解说段 {start:.1f}s（源 {src:.1f}s）"
              f"现场声最响 {worst:.1f} dB"
              + ("；窗口全部整秒均有实际原声波形证明" if proved_quiet else ""))

    return bad


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--slug", default="nishikori-shang")
    ap.add_argument("--date", default=shanghai_today(),
                    help="产物日期目录，默认取上海日期")
    ap.add_argument("--film", help="直接给成片路径（给了就不按 slug 猜）")
    ap.add_argument("--spec", help="spec 路径，默认 specs/reels/<slug>.json")
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[1]
    film = Path(args.film) if args.film else (
        root / "output" / args.date / "reel" / args.slug / f"{args.slug}.mp4")
    spec_path = Path(args.spec) if args.spec else (
        root / "specs" / "reels" / f"{args.slug}.json")
    if not film.is_file():
        print(f"[不合格] 找不到成片 {film}")
        print("        注意目录按**上海日期**算，沙箱是 UTC——查错日期看起来"
              "就像「还没落库」")
        return 1
    # 先撤销旧绿灯，再开始本轮检查。这样中途 ffprobe/解码异常退出也不会让上一版
    # 的 pass 凭证留在目录里；只有走到末尾 0 项不合格才重新创建。
    stale = film.parent / "qc_attestation.json"
    if stale.exists():
        stale.unlink()
        print(f"[QC] 本轮重验开始，先撤销旧凭证 {stale}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    print(f"成片 {film}（{film.stat().st_size / 1e6:.1f} MB）")
    from winners_ue_gate import problem as winners_ue_problem  # noqa: PLC0415
    stats_problem = winners_ue_problem(spec)
    if stats_problem:
        print(f"[不合格] {stats_problem}")
        return 1

    cover = cover_seconds(film)
    from production_style import match_footage_problem  # noqa: PLC0415
    from foreground_audio_gate import verify_final  # noqa: PLC0415
    if issue := match_footage_problem(spec):
        print(f"[不合格] {issue}")
        return 1
    try:
        if cover is None:
            raise ValueError("新片原声音轨质检需要本次 render.json 的真实封面时长")
        verify_final(spec, film.parent / "subtitles.ass", cover, film=film)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"[不合格] waiting_audio_review：{exc}")
        return 1
    bad = voiced_by(film, spec)

    headshot = stat_card_headshot_problem(
        spec, root / "specs" / "reels", self_path=spec_path)
    if headshot:
        is_clash, headshot_msg = headshot
        print(f"\n{headshot_msg}")
        # 只有真的挂错（和别的 spec 矛盾）才算不合格；「第一次出现，没得比」
        # 只是提醒人核一眼，不拦——不然会把每一个新球员的首秀都判成不合格
        if is_clash:
            bad += 1

    try:
        video, audio = probe_media_streams(film)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, SystemExit) as exc:
        print(f"[不合格] 音视频流结构无效：{exc}")
        return 1
    w, h = video["width"], video["height"]
    ok = (w, h) == (VIDEO_W, VIDEO_H)
    bad += 0 if ok else 1
    print(f"[{'ok' if ok else '不合格'}] 分辨率 {w}×{h}（要 {VIDEO_W}×{VIDEO_H}）")
    v_dur = video["duration"]
    segs = spec_segments_seconds(spec)
    outro = outro_seconds(film)
    if cover is None:
        # 下面几项（数字静音、纯现场声窗口）要按封面长度往后偏移，而这条片子
        # 没记。**从产物自己量**：画面总长减去段落总长、再减去片尾就是封面停的
        # 那一截——比拿一个改过三次的常量猜准得多，也正是「查产物，不查信号」。
        # 片长那一项当然不能再判了（拿它去验它自己，恒真）。
        cover = max(0.0, v_dur - segs - outro)
        print(f"[跳过] 画面 {v_dur:.2f}s，段落共 {segs:.2f}s、片尾 {outro:.2f}s——"
              f"封面按三者之差 {cover:.2f}s 算，片长这一项不判")
    else:
        # ⚠️ **片尾这一项漏掉的话，这条恒等式会在每一条新片子上恒假**——
        # 差出来的正好是片尾那三四秒，看起来像「片长不对」，而一条常年红的
        # 检查和没有检查是同一个毛病。
        want = segs + cover + outro
        ok = abs(v_dur - want) < 0.5
        bad += 0 if ok else 1
        print(f"[{'ok' if ok else '不合格'}] 画面 {v_dur:.2f}s"
              f"（spec 算出来 {want:.2f}s ＝ 段落 {segs:.2f} ＋ 封面 {cover:.2f}"
              f" ＋ 片尾 {outro:.2f}）")

    # 音轨比画面短 = 结尾那几秒无声。分段拼接（concat + copy）会把每段 AAC 的
    # 编码器延迟一路累出来，累到几秒就听得出来了。
    a_dur = audio["duration"]
    start_gap = audio["start_time"] - video["start_time"]
    ok = math.isfinite(start_gap) and abs(start_gap) < 1.0
    bad += 0 if ok else 1
    print(f"[{'ok' if ok else '不合格'}] 音视频首端差 "
          f"{start_gap:.2f}s（绝对差须小于 1s；不测响度）")
    tail_gap = video["start_time"] + v_dur - audio["start_time"] - a_dur
    ok = math.isfinite(tail_gap) and abs(tail_gap) < 1.0
    bad += 0 if ok else 1
    print(f"[{'ok' if ok else '不合格'}] 音轨 {a_dur:.2f}s，音视频尾端差 "
          f"{tail_gap:.2f}s（绝对差须小于 1s；不测响度）")

    if normal_source_audio(spec):
        print("[按账号所有者要求移除] 响度、静音阈值与原声增益校验；仅检查音轨结构和尾端时序")
    else:
        bad += legacy_loudness_checks(film, spec, cover)

    score_problem = scoreboard_geometry_problem(film, spec_path, spec)
    if score_problem:
        bad += 1
        print(f"[不合格] {score_problem}")
    elif scoreboard_evidence_expected(spec):
        print("[ok] 比分板逐帧贴图证据与当前成片输入一致")
    else:
        print("[跳过] 没开回贴（或是美网以外的带式老路），没有逐帧贴板证据要查")

    if bad == 0:
        write_attestation(film, spec_path, spec)
    else:
        # 重渲/重验失败时，不能让上一版的 pass 凭证继续躺着被提交。成片已经
        # 变了但信号文件没变，是最危险的“旧绿灯照新产物”。
        # 旧凭证已在本轮开始时撤销；这里保留明确的失败结论。
        print("[QC] 本轮不生成发布凭证")
    print(f"\n共 {bad} 项不合格")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
