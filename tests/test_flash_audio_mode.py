"""Flash 栏目模式的行为判据：模式成立条件、两道闸的 Flash 分支、
以及普通口径不被本模式撬开。全是行为断言，不读源码文本（06 §5）。"""
import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'src')]

import flash_audio_mode as mode
import foreground_audio_gate as foreground
import narrated_audio_mode
import render_inputs
import voice_quality_gate

SLUG = 'flash-probe-2026'


def valid_spec():
    return {
        'slug': SLUG,
        'original_audio_mode': mode.MODE,
        'owner_approval': mode.APPROVAL,
        'cover': {'eyebrow': 'Flash'},
        'sources': {'approved_master': mode.master_url(SLUG)},
        'segments': [
            {'source': 'approved_master', 'start': 0.0, 'end': 1.0},
            {'source': 'approved_master', 'start': 1.0, 'end': 2.5},
        ],
        'music': {'title': 'Heart of Courage', 'artist': 'Two Steps From Hell'},
    }


def test_enabled_accepts_column_level_declaration():
    assert mode.enabled(valid_spec())
    assert mode.declared(valid_spec())
    assert not mode.declared({'slug': SLUG})


@pytest.mark.parametrize('mutate', [
    lambda s: s['segments'][0].update(narration='中文旁白'),
    lambda s: s['segments'][0].update(quote=[{'text': 'Hi\n你好'}]),
    lambda s: s['cover'].update(narration='封面旁白'),
    lambda s: s['segments'][1].update(start=1.25),
    lambda s: s['segments'][1].update(start=0.75),
    lambda s: s['segments'][0].update(source='other'),
    lambda s: s.update(owner_approval='flash-yes'),
    lambda s: s['cover'].update(eyebrow='赛场之上'),
    lambda s: s.update(column='Flash', _column='赛场之上'),
    lambda s: s.update(sources={'approved_master': 'https://example.com/x.mp4'}),
    lambda s: s.update(sources={'approved_master': mode.master_url('other-2026')}),
    lambda s: s.pop('music'),
    lambda s: s['music'].pop('artist'),
    lambda s: s.pop('original_audio_mode'),
])
def test_enabled_rejects_broken_declarations(mutate):
    spec = valid_spec()
    mutate(spec)
    with pytest.raises(ValueError):
        mode.enabled(spec)


def test_narrated_mode_steps_aside_for_flash():
    spec = valid_spec()
    assert narrated_audio_mode.enabled(spec) is False
    assert narrated_audio_mode.declared_pause_seconds(spec, Path('x.mp4'), [], after=0) == []
    assert mode.declared_pause_seconds(spec) == []


def test_copy_title_registers_flash_column():
    from tennislive.render.copy_title import make_copy_title, title_prefix
    assert title_prefix('12.4', 'Flash') == '12.4Flash|'
    title = make_copy_title('12.4', 'Flash', '23岁集齐五大冠军')
    assert title == '12.4Flash|23岁集齐五大冠军'
    with pytest.raises(SystemExit):
        title_prefix('12.4', 'Flash2')


def _packet(index, start, end, sha, utterances, reason='本窗只有现场声与音乐，无前景人声'):
    packet = {
        'schema': mode.PACKET_SCHEMA,
        'reviewer': '测试审听人（双模型 ASR 交叉核对）',
        'method': 'asr_cross_checked',
        'source_url': mode.master_url(SLUG),
        'source_sha256': sha,
        'reviewed_at': '2026-12-04T23:59:00+08:00',
        'status': 'complete',
        'reviewed_from': start,
        'reviewed_to': end,
        'foreground_english': utterances,
    }
    if not utterances:
        packet['no_foreground_english_reason'] = reason
    return packet


def _repo_with_review(tmp_path, packets):
    root = tmp_path / 'repo'
    review_dir = root / 'data' / 'audio_reviews' / SLUG
    review_dir.mkdir(parents=True)
    spec = valid_spec()
    entries = []
    for i, packet in enumerate(packets):
        name = f'{i:02d}-seg.json'
        blob = json.dumps(packet, ensure_ascii=False, indent=1).encode()
        (review_dir / name).write_bytes(blob)
        entries.append({'index': i,
                        'transcript_path': f'data/audio_reviews/{SLUG}/{name}',
                        'transcript_sha256': hashlib.sha256(blob).hexdigest()})
    index = {'schema': mode.REVIEW_SCHEMA, 'slug': SLUG,
             'plan_sha256': foreground.plan_hash(spec), 'segments': entries}
    (root / 'data' / 'audio_reviews' / f'{SLUG}.json').write_text(
        json.dumps(index, ensure_ascii=False, indent=1))
    return root, spec


def _film(tmp_path, seconds=2.5):
    film = tmp_path / f'{SLUG}.mp4'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi',
                    '-i', f'sine=frequency=440:sample_rate=48000:duration={seconds}',
                    '-f', 'lavfi', '-i', f'color=c=black:s=64x64:d={seconds}',
                    '-shortest', '-c:v', 'mpeg4', '-c:a', 'aac', str(film)], check=True)
    return film


def test_foreground_gate_flash_registration_passes(tmp_path):
    film = _film(tmp_path)
    sha = hashlib.sha256(film.read_bytes()).hexdigest()
    packets = [
        _packet(0, 0.0, 1.0, sha, []),
        _packet(1, 1.0, 2.5, sha, [{'start': 1.2, 'end': 2.4,
                                    'en': "Yes, he's done it.",
                                    'zh': '是的，他做到了。'}]),
    ]
    root, spec = _repo_with_review(tmp_path, packets)
    assert foreground.require(spec, root=root, sources={'approved_master': film}) == []


def test_foreground_gate_flash_rejects_tampering(tmp_path):
    film = _film(tmp_path)
    sha = hashlib.sha256(film.read_bytes()).hexdigest()
    good = [_packet(0, 0.0, 1.0, sha, []), _packet(1, 1.0, 2.5, sha, [])]
    root, spec = _repo_with_review(tmp_path, good)
    # 少登记一个窗口
    index_path = root / 'data' / 'audio_reviews' / f'{SLUG}.json'
    index = json.loads(index_path.read_text())
    index['segments'] = index['segments'][:1]
    index_path.write_text(json.dumps(index))
    with pytest.raises(ValueError):
        foreground.require(spec, root=root, sources={'approved_master': film})
    # 句子越出本窗
    bad = [_packet(0, 0.0, 1.0, sha, [{'start': 0.5, 'end': 1.5, 'en': 'Cut off.'}]),
           _packet(1, 1.0, 2.5, sha, [])]
    root2, spec2 = _repo_with_review(tmp_path / 'b', bad)
    with pytest.raises(ValueError):
        foreground.require(spec2, root=root2, sources={'approved_master': film})
    # 母带字节与审听版本不符
    root3, spec3 = _repo_with_review(tmp_path / 'd', good)
    with pytest.raises(ValueError):
        foreground.require(spec3, root=root3, sources={'approved_master': _film(tmp_path, 3.5)})


def test_voice_gate_flash_passes_and_normal_spec_still_blocked(tmp_path):
    root = tmp_path / 'repo'
    (root / 'specs' / 'reels').mkdir(parents=True)
    outdir = root / 'output' / '2026-12-04' / 'reel' / SLUG
    outdir.mkdir(parents=True)
    spec = valid_spec()
    spec_path = root / 'specs' / 'reels' / f'{SLUG}.json'
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=1))
    film = _film(tmp_path)
    sha = hashlib.sha256(film.read_bytes()).hexdigest()
    packets = [_packet(0, 0.0, 1.0, sha, []), _packet(1, 1.0, 2.5, sha, [])]
    review_dir = root / 'data' / 'audio_reviews' / SLUG
    review_dir.mkdir(parents=True)
    entries = []
    for i, packet in enumerate(packets):
        name = f'{i:02d}-seg.json'
        blob = json.dumps(packet, ensure_ascii=False, indent=1).encode()
        (review_dir / name).write_bytes(blob)
        entries.append({'index': i,
                        'transcript_path': f'data/audio_reviews/{SLUG}/{name}',
                        'transcript_sha256': hashlib.sha256(blob).hexdigest()})
    (root / 'data' / 'audio_reviews' / f'{SLUG}.json').write_text(json.dumps(
        {'schema': mode.REVIEW_SCHEMA, 'slug': SLUG,
         'plan_sha256': foreground.plan_hash(spec), 'segments': entries},
        ensure_ascii=False, indent=1))
    (outdir / f'{SLUG}.mp4').write_bytes(film.read_bytes())
    (outdir / 'subtitles.ass').write_text('[Script Info]\nScriptType: v4.00+\n')
    (outdir / 'poster.jpg').write_bytes(b'\xff\xd8\xff\xd9')
    foreground.bind_sources(spec, {'approved_master': film}, outdir, root=root)
    foreground.record_timeline(spec, outdir, 0.0, [0.0, 1.0], [1.0, 1.5])
    mode.seal_mix(spec, outdir, outdir / f'{SLUG}.mp4')
    render = {'slug': SLUG, 'date': '2026-12-04', 'cover_seconds': 0.0,
              'outro_seconds': 0.0, 'segments_seconds': 2.5,
              'film_sha256': hashlib.sha256(film.read_bytes()).hexdigest(),
              'film_bytes': film.stat().st_size, 'film_seconds': 2.5}
    (outdir / 'render.json').write_text(json.dumps(render))
    render_inputs.record(spec_path, outdir, outdir / f'{SLUG}.mp4', root)
    result = voice_quality_gate.require_publish(outdir, root=root)
    assert result['status'] == 'pass' and result['mode'] == mode.MODE
    # 同一封印形状换成普通 spec：语音闸照常要求 TTS 清单，不被 Flash 撬开
    plain = valid_spec()
    plain.pop('original_audio_mode')
    plain.pop('owner_approval')
    plain['cover'] = {'eyebrow': '赛场之上'}
    spec_path.write_text(json.dumps(plain, ensure_ascii=False, indent=1))
    render_inputs.record(spec_path, outdir, outdir / f'{SLUG}.mp4', root)
    with pytest.raises(voice_quality_gate.VoiceQualityError):
        voice_quality_gate.require_publish(outdir, root=root)


def test_flash_mix_seal_detects_changed_audio(tmp_path):
    film = _film(tmp_path)
    sha = hashlib.sha256(film.read_bytes()).hexdigest()
    packets = [_packet(0, 0.0, 1.0, sha, []), _packet(1, 1.0, 2.5, sha, [])]
    root, spec = _repo_with_review(tmp_path, packets)
    outdir = tmp_path / 'out'
    outdir.mkdir()
    foreground.bind_sources(spec, {'approved_master': film}, outdir, root=root)
    mode.seal_mix(spec, outdir, film)
    binding = json.loads((outdir / 'audio_review_binding.json').read_text())
    mode.verify_mix(spec, film, binding)
    changed = _film(tmp_path, 3.5)
    with pytest.raises(ValueError):
        mode.verify_mix(spec, changed, binding)
