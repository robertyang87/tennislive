#!/usr/bin/env python3
"""Flash 栏目原声登记模式（所有者 2026-12-04 亲定新栏目「Flash」并下令首集推送）。

Flash 的形态（栏目级定义，不是单片豁免、不是全局放行）：

* **无旁白**：全片没有任何 TTS / 配音旁白，spec 不许出现 narration / quote；
* **原声＋BGM 短集锦**：画面是已定版母带自身时间轴的窗口登记，声音是母带
  自带的现场声＋解说原声＋BGM，不经仓库渲染线重混、没有 TTS 清单可审；
* **审听走登记口径**：逐窗对母带本体做审听（ASR 交叉核对），前景人声逐字
  登记在 ``data/audio_reviews/<slug>.json``（schema
  ``tennislive.flash-audio-review.v1``，证据包格式与原声审听闸同为
  ``tennislive.foreground-audio-packet.v1``）。Flash 版式没有底部字幕轨、
  角标是画面内嵌图形，所以前景英文**不要求**烧成双语字幕——登记必须真实
  完整，少登一句就是登记造假，与缺字幕同罪。

适用条件（``enabled()`` 逐项验，缺一即不成立；声明了本模式而条件不全
直接 raise，不许悄悄退回普通口径蒙混）：

1. ``spec.original_audio_mode == 'flash_registered_master'``；
2. ``spec.owner_approval`` == 本模块 APPROVAL（所有者栏目批准号）；
3. 栏目身份 == ``Flash``（cover.eyebrow / column / _column 写明，且不许
   与其它栏目名冲突）；
4. ``sources`` 恰为 ``{'approved_master': 本集 Release 母带 URL}``——
   Flash 只登记已定版母带自身，不描述外部源片窗口；
5. ``segments`` 全部是 approved_master 的窗口、自 0 起无缝平铺（不留空、
   不重叠），即整片逐窗登记在案；
6. 任一段不许带 narration / quote，封面不许带 narration；
7. ``spec.music`` 必须登记 BGM 身份（曲名＋艺人）——无 BGM 的纯原声片
   不走本模式。

与两道闸的关系（豁免登记 EX-2026-014，03 §3.2 两处登记）：

* 原声审听闸：本模式的登记校验由 ``foreground_audio_gate`` 的 Flash
  分支执行（证据包／计划哈希／窗口覆盖的严格程度与普通口径同级），
  只是不产出「必须烧进字幕的双语条」；
* 语音质量闸：Flash 无 TTS 语音，``voice_quality_gate.require_publish``
  在身份校验之后按本模式返回 no-narration 身份，不读 TTS 清单；
* 响度：Flash 要求连续声床，``declared_pause_seconds`` 恒为 []——
  片中真出现数字静音秒，legacy 响度检查照常判死，不给本模式留洞。

审计记录：每集的审听索引＋逐窗证据包＋binding 里的 ``flash_mix`` 封印
随成片一起进仓库；模式条款变更走 docs/system 变更流程（07）。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

MODE = 'flash_registered_master'
APPROVAL = 'flash-20261204-owner-column'
COLUMN = 'Flash'
REVIEW_SCHEMA = 'tennislive.flash-audio-review.v1'
PACKET_SCHEMA = 'tennislive.foreground-audio-packet.v1'
MASTER_KEY = 'approved_master'
_EPS = 1e-6


def declared(spec: dict) -> bool:
    """只看声明（不验条件）：给其它模式让路用，认领与否由 enabled() 定。"""
    return isinstance(spec, dict) and spec.get('original_audio_mode') == MODE


def master_url(slug: str) -> str:
    return (f'https://github.com/robertyang87/tennislive/releases/download/'
            f'reel-{slug}/{slug}.mp4')


def _column_of(spec: dict) -> str | None:
    cover = spec.get('cover') if isinstance(spec.get('cover'), dict) else {}
    values = {cover.get('eyebrow'), spec.get('column'), spec.get('_column')}
    values.discard(None)
    values.discard('')
    if len(values) > 1:
        raise ValueError(f'Flash 栏目身份自相矛盾：{sorted(values)}')
    return values.pop() if values else None


def enabled(spec: dict, *, sources: dict | None = None) -> bool:
    """Flash 模式是否成立。没声明返回 False；声明了但条件不全 raise。"""
    if not isinstance(spec, dict):
        return False
    mode = spec.get('original_audio_mode')
    if mode != MODE:
        if spec.get('owner_approval') == APPROVAL:
            raise ValueError('登记了 Flash 批准号却没有声明 Flash 模式')
        return False
    if spec.get('owner_approval') != APPROVAL:
        raise ValueError('Flash 模式缺所有者栏目批准号或批准号不对')
    if _column_of(spec) != COLUMN:
        raise ValueError('Flash 模式只适用于 Flash 栏目')
    slug = str(spec.get('slug') or '')
    if not slug:
        raise ValueError('Flash spec 缺 slug')
    declared_sources = spec.get('sources')
    if declared_sources != {MASTER_KEY: master_url(slug)}:
        raise ValueError(
            'Flash 只登记已定版母带自身：sources 必须是 '
            f'{{"approved_master": "{master_url(slug)}"}}')
    if sources is not None and set(sources) != {MASTER_KEY}:
        raise ValueError('Flash 绑定的源文件必须是且只能是母带本体')
    cover = spec.get('cover') if isinstance(spec.get('cover'), dict) else {}
    if str(cover.get('narration') or '').strip():
        raise ValueError('Flash 无旁白：封面不许带 narration')
    segments = spec.get('segments')
    if not isinstance(segments, list) or not segments:
        raise ValueError('Flash spec 缺 segments')
    cursor = 0.0
    for i, seg in enumerate(segments):
        if not isinstance(seg, dict) or seg.get('source') != MASTER_KEY:
            raise ValueError(f'Flash 第 {i} 段不是母带窗口')
        if str(seg.get('narration') or '').strip():
            raise ValueError(f'Flash 无旁白：第 {i} 段带了 narration')
        if seg.get('quote'):
            raise ValueError(f'Flash 不烧引语字幕：第 {i} 段带了 quote')
        start, end = seg.get('start'), seg.get('end')
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            raise ValueError(f'Flash 第 {i} 段缺 start/end')
        if abs(float(start) - cursor) > _EPS:
            raise ValueError(
                f'Flash 窗口必须自 0 起无缝平铺：第 {i} 段 start={start}，'
                f'上一段止于 {cursor}')
        if float(end) <= float(start):
            raise ValueError(f'Flash 第 {i} 段 end 必须大于 start')
        cursor = float(end)
    music = spec.get('music')
    if not isinstance(music, dict) or not str(music.get('title') or '').strip() \
            or not str(music.get('artist') or '').strip():
        raise ValueError('Flash 必须登记 BGM 身份（music.title + music.artist）')
    return True


def declared_pause_seconds(spec: dict, film=None, levels=None, after: int = 0) -> list:
    """Flash 要求连续声床：不给任何静音秒豁免，静音照常被响度检查判死。

    签名与 narrated_audio_mode.declared_pause_seconds 对齐；本模式下
    check_reel_landed 走 narrated 的同名函数也会得到 []（其 enabled
    对 Flash 声明返回 False），两条路结论一致。
    """
    if enabled(spec):
        return []
    return []


def _audio_packet_sha256(film: Path) -> str:
    # 与 narrated/reviewed 两模式共用同一音频指纹算法（解码 PCM 后哈希），
    # 出处在 narrated_audio_mode，避免再写第四份（06 §3.3）。
    import narrated_audio_mode
    return narrated_audio_mode.audio_packet_hash(film)


def seal_mix(spec: dict, outdir: Path, film: Path) -> dict:
    """把母带音频指纹封进 binding（生产线在 bind_sources 之后调用）。"""
    if not enabled(spec):
        raise ValueError('不是 Flash 模式，拒绝封印')
    binding_path = Path(outdir) / 'audio_review_binding.json'
    payload = json.loads(binding_path.read_text(encoding='utf-8'))
    payload['flash_mix'] = {
        'mode': MODE,
        'approval': APPROVAL,
        'method': 'registered_master_audio',
        'audio_packet_sha256': _audio_packet_sha256(film),
        'film_sha256': hashlib.sha256(Path(film).read_bytes()).hexdigest(),
    }
    binding_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
        encoding='utf-8')
    return payload


def verify_mix(spec: dict, film: Path, binding: dict) -> None:
    """发布侧复核：binding 里的 Flash 封印必须与当前成片音频逐字节对上。"""
    if not enabled(spec):
        return
    seal = binding.get('flash_mix') if isinstance(binding, dict) else None
    if not isinstance(seal, dict):
        raise ValueError('Flash 成片缺 binding 的 flash_mix 封印')
    if seal.get('mode') != MODE or seal.get('approval') != APPROVAL:
        raise ValueError('Flash 封印的模式/批准号不对')
    if seal.get('audio_packet_sha256') != _audio_packet_sha256(film):
        raise ValueError('Flash 封印的音频指纹与当前成片对不上')
