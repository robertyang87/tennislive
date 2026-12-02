"""已交付集「修订重推」正规路径的行为判据。

所有者 2026-12-01 拍板 b 路线：合并版 import 工具补回旧 adapter 有、P1 合并
删掉的 revision 例外，但只许以「声明 + 钉版基线」形态存在。三态都要钉死：

  * 没声明 revision 的行：台账/marker 在案照旧拦（防双推语义不许削弱）；
  * 声明了 revision 且台账、marker 与钉版基线逐字一致：assemble 的交付闸
    放行，发布闸也不再把上一版 marker 当「已经推过了」；
  * 声明了但基线对不上（台账多一条、marker 被改、基线文件被换、新片其实
    是同一部）：照旧拦死。

被测面：tools/import_approved.py 的 check_delivery_state 分发、
tools/auto_push_gate.py 的修订认领（含 --check-marker）、以及
import-approved.yml discover 的内嵌脚本（提取出来真跑，不做文本断言）。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import auto_push_gate as gate  # noqa: E402

SLUG = 'demo-revision-2026'
DATE = '2026-12-01'
REVISION = 'v2'
PREV_FILM = 'a' * 64
NEW_FILM = 'b' * 64
RECEIPT = 'c' * 32
USER_REQUEST = '台头错了，重新做并重推'
OUTDIR_REL = Path('output') / DATE / 'reel' / SLUG


def load_tool():
    spec = importlib.util.spec_from_file_location(
        'import_approved_merged', ROOT / 'tools/import_approved.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def merged():
    return load_tool()


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                          encoding='utf-8')


def previous_pushed():
    return {'at': '2026-11-30T01:53:01Z',
            'run': 'https://github.com/robertyang87/tennislive/actions/runs/111',
            'pushplus_receipt': RECEIPT,
            'message_url': f'https://www.pushplus.plus/shortMessage/{RECEIPT}'}


def previous_ledger():
    return {'slug': SLUG, 'channel': 'pushplus', 'attempts': [{
        'key': f'pushplus:reel:{SLUG}:{PREV_FILM}',
        'fingerprint': PREV_FILM, 'status': 'sent', **previous_pushed()}]}


def revision_row(merged, tmp_path, *, identity=NEW_FILM, declare=True):
    """在 tmp_path 里铺好 baseline + 台账 + marker，返回 (row, baseline_path)。"""
    baseline = {
        'schema': 'tennislive.reel-revision-baseline.v1', 'revision': REVISION,
        'user_request': USER_REQUEST, 'historical_evidence_only': True,
        'previous_pushed': previous_pushed(),
        'previous_ledger': previous_ledger(),
        'previous_render': {'film_sha256': PREV_FILM, 'film_bytes': 123,
                            'video_url': 'https://example.test/old.mp4'},
    }
    baseline_path = Path('data/evidence') / SLUG / REVISION / 'previous-publication.json'
    write_json(baseline_path, baseline)
    write_json(merged.ledger_of({'column': 'reel', 'slug': SLUG}), previous_ledger())
    write_json(OUTDIR_REL / 'pushed.json', previous_pushed())
    row = {'slug': SLUG, 'column': 'reel', 'profile': 'simple',
           'qc': 'native-rerun',
           'identity': {'bytes': 999, 'sha256': identity},
           'request': 'request.json'}
    if declare:
        row['revision'] = REVISION
        row['validators'] = ['previous-publication']
        row['previous_publication'] = {
            'path': baseline_path.as_posix(),
            'sha256': merged.sha256_file(baseline_path),
            'film': PREV_FILM, 'receipt': RECEIPT,
            'user_request': USER_REQUEST}
    return row, baseline_path


@pytest.fixture
def tool_state(merged, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    row, baseline_path = revision_row(merged, tmp_path)
    marker_rel = (OUTDIR_REL / 'pushed.json').as_posix()
    real_check_output = subprocess.check_output

    def fake_check_output(*args, **kwargs):
        if args and list(args[0])[:2] == ['git', 'ls-files']:
            return f'{marker_rel}\n'
        return real_check_output(*args, **kwargs)

    monkeypatch.setattr(merged.subprocess, 'check_output', fake_check_output)
    return {'tool': merged, 'row': row, 'baseline_path': baseline_path}


# ------------------------------------------------------------ tool: three states
def test_no_revision_declaration_still_blocked(tool_state):
    """没声明 revision：台账在案就是拦，语义与合并版原闸逐字一致。"""
    merged, row = tool_state['tool'], tool_state['row']
    plain = {k: v for k, v in row.items()
             if k not in ('revision', 'validators', 'previous_publication')}
    with pytest.raises(RuntimeError, match='Existing delivery record'):
        merged.check_delivery_state(plain, OUTDIR_REL)


def test_revision_with_exact_baseline_passes(tool_state):
    merged, row = tool_state['tool'], tool_state['row']
    baseline = merged.validate_previous_publication(row)
    result = merged.check_delivery_state(row, OUTDIR_REL, baseline)
    assert result['previous_pushed'] == previous_pushed()
    assert result['previous_ledger'] == previous_ledger()


def test_revision_ledger_drift_blocked(tool_state):
    merged, row = tool_state['tool'], tool_state['row']
    ledger_path = merged.ledger_of(row)
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'].append({'key': f'pushplus:reel:{SLUG}:{NEW_FILM}',
                                'fingerprint': NEW_FILM, 'status': 'sent'})
    write_json(ledger_path, ledger)
    with pytest.raises(RuntimeError, match='Delivery ledger differs'):
        merged.validate_previous_publication(row)


def test_revision_marker_drift_blocked(tool_state):
    merged, row = tool_state['tool'], tool_state['row']
    baseline = merged.validate_previous_publication(row)
    marker = json.loads((OUTDIR_REL / 'pushed.json').read_text())
    marker['pushplus_receipt'] = 'd' * 32
    write_json(OUTDIR_REL / 'pushed.json', marker)
    with pytest.raises(RuntimeError, match='differs from the pinned previous'):
        merged.check_delivery_state(row, OUTDIR_REL, baseline)


def test_revision_same_film_blocked(tool_state):
    merged, row = tool_state['tool'], tool_state['row']
    row['identity'] = {'bytes': 123, 'sha256': PREV_FILM}
    baseline = merged.validate_previous_publication(row)
    with pytest.raises(RuntimeError, match='same film'):
        merged.check_delivery_state(row, OUTDIR_REL, baseline)


def test_revision_without_pinned_baseline_blocked(tool_state):
    merged, row = tool_state['tool'], tool_state['row']
    with pytest.raises(RuntimeError, match='did not run the previous-publication'):
        merged.check_delivery_state(row, OUTDIR_REL, None)
    row['validators'] = []
    with pytest.raises(RuntimeError, match='without a pinned previous-publication'):
        merged.check_revision_delivery_state(row, OUTDIR_REL, {})


def test_revision_baseline_file_tampered_blocked(tool_state):
    merged, row = tool_state['tool'], tool_state['row']
    baseline = json.loads(tool_state['baseline_path'].read_text())
    baseline['previous_ledger']['attempts'][0]['pushplus_receipt'] = 'e' * 32
    write_json(tool_state['baseline_path'], baseline)
    with pytest.raises(RuntimeError, match='Previous-publication baseline changed'):
        merged.validate_previous_publication(row)


def test_revision_plan_names_the_revision_check_and_tag(tool_state, tmp_path):
    merged, row = tool_state['tool'], tool_state['row']
    chunks = [{'sha': 'f' * 40, 'bytes': 999}]
    write_json('request.json', {'slug': SLUG, 'date': DATE, 'bytes': 999,
                                'sha256': NEW_FILM, 'chunks': chunks})
    plan = merged.plan(row, 'assemble', Path('request.json'))
    step_names = [s[0] for s in plan['steps']]
    assert 'check-revision-delivery-state' in step_names
    assert 'check-no-prior-delivery' not in step_names
    assert plan['tag'] == f'reel-{SLUG}-{REVISION}'


# ------------------------------------------------------------ gate: marker claim
def _git(repo: Path, *args: str) -> None:
    subprocess.run(['git', '-C', str(repo), *args],
                   check=True, capture_output=True)


def _commit_all(repo: Path) -> None:
    _git(repo, 'add', '-A')
    _git(repo, '-c', 'user.email=a@b', '-c', 'user.name=c', 'commit', '-qm', 'x')


@pytest.fixture
def gate_repo(tmp_path):
    """真 git 仓库：新片已落地（QC/render 钉 NEW_FILM），仓库里躺着上一版
    的台账 + marker，registry 行声明了修订并钉住 baseline。"""
    repo = tmp_path
    outdir = repo / OUTDIR_REL
    outdir.mkdir(parents=True)
    spec = repo / 'specs/reels' / f'{SLUG}.json'
    spec.parent.mkdir(parents=True)
    spec.write_text(json.dumps({'slug': SLUG, 'push': {'auto': True}},
                               ensure_ascii=False), encoding='utf-8')
    (repo / 'specs/reels' / f'{SLUG}.xhs.txt').write_text('文案', encoding='utf-8')
    ass = outdir / 'subtitles.ass'
    ass.write_text('Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,字幕\n',
                   encoding='utf-8')
    film = b'new-film-bytes'
    film_sha = hashlib.sha256(film).hexdigest()
    qc = {'status': 'pass', 'slug': SLUG,
          'spec_sha256': hashlib.sha256(spec.read_bytes()).hexdigest(),
          'ass_sha256': hashlib.sha256(ass.read_bytes()).hexdigest(),
          'film_sha256': film_sha, 'film_bytes': len(film)}
    write_json(outdir / 'qc_attestation.json', qc)
    write_json(outdir / 'render.json', {
        'video_url': f'https://example.test/{SLUG}.mp4',
        'video_bytes': len(film), 'film_sha256': film_sha,
        'qc_attestation_sha256': hashlib.sha256(
            (outdir / 'qc_attestation.json').read_bytes()).hexdigest()})
    (outdir / 'poster.jpg').write_bytes(b'\xff\xd8\xff not-a-real-jpeg')
    write_json(outdir / 'pushed.json', previous_pushed())
    write_json(repo / 'data/reel_publish_ledger' / f'{SLUG}.json', previous_ledger())
    baseline = {
        'schema': 'tennislive.reel-revision-baseline.v1', 'revision': REVISION,
        'user_request': USER_REQUEST, 'historical_evidence_only': True,
        'previous_pushed': previous_pushed(),
        'previous_ledger': previous_ledger(),
        'previous_render': {'film_sha256': PREV_FILM, 'film_bytes': 123,
                            'video_url': 'https://example.test/old.mp4'},
    }
    baseline_rel = Path('data/evidence') / SLUG / REVISION / 'previous-publication.json'
    write_json(repo / baseline_rel, baseline)
    row = {'slug': SLUG, 'column': 'reel', 'profile': 'simple',
           'identity': {'bytes': len(film), 'sha256': film_sha},
           'revision': REVISION, 'validators': ['previous-publication'],
           'previous_publication': {
               'path': baseline_rel.as_posix(),
               'sha256': hashlib.sha256((repo / baseline_rel).read_bytes()).hexdigest(),
               'film': PREV_FILM, 'receipt': RECEIPT,
               'user_request': USER_REQUEST}}
    write_json(repo / 'data/approved_reel_imports/registry.json',
               {'episodes': [row]})
    _git(repo, 'init', '-q')
    _commit_all(repo)
    return repo


def test_gate_passes_declared_revision_marker(gate_repo, capsys):
    outdir = gate_repo / OUTDIR_REL
    gate.wants_auto_push(gate_repo, SLUG, outdir)  # 不抛 Skip 就是放行
    assert '修订' in capsys.readouterr().out


def test_gate_blocks_when_ledger_drifted_from_baseline(gate_repo):
    ledger_path = gate_repo / 'data/reel_publish_ledger' / f'{SLUG}.json'
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'].append({'key': 'pushplus:reel:x:y', 'status': 'sent'})
    write_json(ledger_path, ledger)
    _commit_all(gate_repo)
    with pytest.raises(gate.Skip, match='已经推过了'):
        gate.wants_auto_push(gate_repo, SLUG, gate_repo / OUTDIR_REL)


def test_gate_blocks_when_revision_not_declared(gate_repo):
    registry_path = gate_repo / 'data/approved_reel_imports/registry.json'
    registry = json.loads(registry_path.read_text())
    row = registry['episodes'][0]
    for key in ('revision', 'previous_publication', 'validators'):
        row.pop(key, None)
    write_json(registry_path, registry)
    _commit_all(gate_repo)
    with pytest.raises(gate.Skip, match='已经推过了'):
        gate.wants_auto_push(gate_repo, SLUG, gate_repo / OUTDIR_REL)


def _append_attempt(repo: Path, fingerprint: str, status: str) -> None:
    ledger_path = repo / 'data/reel_publish_ledger' / f'{SLUG}.json'
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'].append({
        'key': f'pushplus:reel:{SLUG}:{fingerprint}', 'fingerprint': fingerprint,
        'status': status, 'at': '2026-12-01T12:46:33Z',
        'run': 'https://example.test/runs/1'})
    write_json(ledger_path, ledger)
    _commit_all(repo)


def _new_film_sha(repo: Path) -> str:
    qc = json.loads((repo / OUTDIR_REL / 'qc_attestation.json').read_text())
    return qc['film_sha256']


def test_gate_tolerates_own_unsent_attempt_from_first_push(gate_repo):
    """首趟推送预占留下的本版 attempt（改判 not_sent）不许堵死重派：
    台账首条逐字等基线、其后只有本版指纹的未 sent attempt → 照样认领。"""
    _append_attempt(gate_repo, _new_film_sha(gate_repo), 'not_sent')
    outdir = gate_repo / OUTDIR_REL
    gate.wants_auto_push(gate_repo, SLUG, outdir)
    assert gate.main(['--check-marker', str(outdir),
                      '--repo', str(gate_repo)]) == 0


def test_gate_blocks_when_new_film_already_sent(gate_repo):
    """本版真有一条 sent attempt：那就是已经发过了——发布闸在同指纹
    blocking 检查处就拦下（文案是待核对/已发送口径），认领也必须拒绝。"""
    _append_attempt(gate_repo, _new_film_sha(gate_repo), 'sent')
    with pytest.raises(gate.Skip):
        gate.wants_auto_push(gate_repo, SLUG, gate_repo / OUTDIR_REL)
    assert gate.main(['--check-marker', str(gate_repo / OUTDIR_REL),
                      '--repo', str(gate_repo)]) == 1


def test_gate_blocks_foreign_attempt_in_ledger(gate_repo):
    """台账里混进别版指纹的 attempt：不再是基线＋本版痕迹的形态，拦。"""
    _append_attempt(gate_repo, 'f' * 64, 'not_sent')
    with pytest.raises(gate.Skip, match='已经推过了'):
        gate.wants_auto_push(gate_repo, SLUG, gate_repo / OUTDIR_REL)


def test_check_marker_cli_accepts_only_the_pinned_previous_marker(gate_repo):
    outdir = gate_repo / OUTDIR_REL
    assert gate.main(['--check-marker', str(outdir),
                      '--repo', str(gate_repo)]) == 0
    marker = json.loads((outdir / 'pushed.json').read_text())
    marker['pushplus_receipt'] = 'd' * 32
    write_json(outdir / 'pushed.json', marker)
    _commit_all(gate_repo)
    assert gate.main(['--check-marker', str(outdir),
                      '--repo', str(gate_repo)]) == 1


# ------------------------------------------------- chained revisions (v3+)
OLD_FILM = 'd' * 64
OLD_RECEIPT = 'e' * 32


def _older_attempt():
    return {'key': f'pushplus:reel:{SLUG}:{OLD_FILM}',
            'fingerprint': OLD_FILM, 'status': 'sent',
            'at': '2026-11-29T01:53:01Z',
            'run': 'https://github.com/robertyang87/tennislive/actions/runs/110',
            'pushplus_receipt': OLD_RECEIPT,
            'message_url': f'https://www.pushplus.plus/shortMessage/{OLD_RECEIPT}'}


def _chain_tool_history(tool_state):
    """把基线与在盘台账同改为两条 sent 的链式历史（更早一版＋上一版），
    基线 sha 随之在 registry 行里重钉。"""
    merged, row = tool_state['tool'], tool_state['row']
    baseline = json.loads(tool_state['baseline_path'].read_text())
    baseline['previous_ledger']['attempts'].insert(0, _older_attempt())
    write_json(tool_state['baseline_path'], baseline)
    row['previous_publication']['sha256'] = merged.sha256_file(
        tool_state['baseline_path'])
    ledger_path = merged.ledger_of(row)
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'].insert(0, _older_attempt())
    write_json(ledger_path, ledger)


def test_chained_revision_with_exact_baseline_passes(tool_state):
    """第二次修订：基线钉住两条 sent 的完整历史、末条是上一版 → 放行。"""
    merged, row = tool_state['tool'], tool_state['row']
    _chain_tool_history(tool_state)
    baseline = merged.validate_previous_publication(row)
    result = merged.check_delivery_state(row, OUTDIR_REL, baseline)
    assert len(result['previous_ledger']['attempts']) == 2
    assert result['previous_ledger']['attempts'][-1]['fingerprint'] == PREV_FILM


def test_chained_revision_unsent_history_blocked(tool_state):
    """钉住的历史里有一条不是 sent（上一轮状态未收口）→ 基线本身不成立。"""
    merged, row = tool_state['tool'], tool_state['row']
    _chain_tool_history(tool_state)
    baseline = json.loads(tool_state['baseline_path'].read_text())
    baseline['previous_ledger']['attempts'][0]['status'] = 'not_sent'
    write_json(tool_state['baseline_path'], baseline)
    row['previous_publication']['sha256'] = merged.sha256_file(
        tool_state['baseline_path'])
    ledger_path = merged.ledger_of(row)
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'][0]['status'] = 'not_sent'
    write_json(ledger_path, ledger)
    with pytest.raises(RuntimeError, match='Invalid exact previous-publication'):
        merged.validate_previous_publication(row)


def test_chained_revision_last_attempt_must_be_previous(tool_state):
    """链式历史的末条必须正是上一版：把两条 attempt 换序 → 身份对不上。"""
    merged, row = tool_state['tool'], tool_state['row']
    _chain_tool_history(tool_state)
    baseline = json.loads(tool_state['baseline_path'].read_text())
    baseline['previous_ledger']['attempts'].reverse()
    write_json(tool_state['baseline_path'], baseline)
    row['previous_publication']['sha256'] = merged.sha256_file(
        tool_state['baseline_path'])
    ledger_path = merged.ledger_of(row)
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'].reverse()
    write_json(ledger_path, ledger)
    with pytest.raises(RuntimeError, match='Previous sent film/receipt identity'):
        merged.validate_previous_publication(row)


def _chain_gate_history(repo: Path) -> None:
    """gate_repo 的基线与在盘台账前面同插一条更早的 sent，registry 重钉 sha。"""
    baseline_rel = Path('data/evidence') / SLUG / REVISION / 'previous-publication.json'
    baseline = json.loads((repo / baseline_rel).read_text())
    baseline['previous_ledger']['attempts'].insert(0, _older_attempt())
    write_json(repo / baseline_rel, baseline)
    ledger_path = repo / 'data/reel_publish_ledger' / f'{SLUG}.json'
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'].insert(0, _older_attempt())
    write_json(ledger_path, ledger)
    registry_path = repo / 'data/approved_reel_imports/registry.json'
    registry = json.loads(registry_path.read_text())
    registry['episodes'][0]['previous_publication']['sha256'] = hashlib.sha256(
        (repo / baseline_rel).read_bytes()).hexdigest()
    write_json(registry_path, registry)
    _commit_all(repo)


def test_gate_passes_chained_revision_marker(gate_repo, capsys):
    _chain_gate_history(gate_repo)
    outdir = gate_repo / OUTDIR_REL
    gate.wants_auto_push(gate_repo, SLUG, outdir)
    assert '修订' in capsys.readouterr().out
    assert gate.main(['--check-marker', str(outdir),
                      '--repo', str(gate_repo)]) == 0


def test_gate_chained_tolerates_own_unsent_attempt(gate_repo):
    _chain_gate_history(gate_repo)
    _append_attempt(gate_repo, _new_film_sha(gate_repo), 'not_sent')
    gate.wants_auto_push(gate_repo, SLUG, gate_repo / OUTDIR_REL)


def test_gate_chained_blocks_when_history_tampered(gate_repo):
    """钉住的历史里早年那条被动过（在盘台账与基线前缀不再逐字相等）→ 拦。"""
    _chain_gate_history(gate_repo)
    ledger_path = gate_repo / 'data/reel_publish_ledger' / f'{SLUG}.json'
    ledger = json.loads(ledger_path.read_text())
    ledger['attempts'][0]['at'] = '2026-11-29T02:00:00Z'
    write_json(ledger_path, ledger)
    _commit_all(gate_repo)
    with pytest.raises(gate.Skip, match='已经推过了'):
        gate.wants_auto_push(gate_repo, SLUG, gate_repo / OUTDIR_REL)


# ------------------------------------------------------------ discover behaviour
def _discover_script() -> str:
    import textwrap
    text = (ROOT / '.github/workflows/import-approved.yml').read_text()
    start = text.index("python - <<'PYDISCOVER'") + len("python - <<'PYDISCOVER'")
    end = text.index('PYDISCOVER', start)
    # YAML block scalar strips the common indent before the shell sees it;
    # dedent reproduces exactly the bytes the runner executes.
    return textwrap.dedent(text[start:end])


def _run_discover(repo: Path, slug: str, output: Path) -> dict:
    env = {'EVENT': 'workflow_dispatch', 'DISPATCH_MODE': 'import',
           'DISPATCH_SLUG': slug, 'GITHUB_OUTPUT': str(output),
           'PATH': '/usr/bin:/bin:/usr/local/bin'}
    subprocess.run([sys.executable, '-c', _discover_script()],
                   cwd=repo, env=env, check=True, capture_output=True, text=True)
    fields = dict(line.split('=', 1)
                  for line in output.read_text().splitlines() if '=' in line)
    return {'count': int(fields['count']),
            'matrix': json.loads(fields['matrix'])}


@pytest.fixture
def discover_repo(tmp_path):
    repo = tmp_path
    rows = []
    for slug, revision in ((SLUG, True), ('plain-delivered-2026', False)):
        row = {'slug': slug, 'column': 'reel', 'profile': 'simple',
               'request': f'data/approved_reel_imports/{slug}/request.json'}
        if revision:
            row['revision'] = REVISION
            row['previous_publication'] = {'path': 'data/evidence/x.json'}
        rows.append(row)
        write_json(repo / 'data/reel_publish_ledger' / f'{slug}.json',
                   {'slug': slug, 'channel': 'pushplus', 'attempts': []})
    write_json(repo / 'data/approved_reel_imports/registry.json',
               {'episodes': rows})
    _git(repo, 'init', '-q')
    _commit_all(repo)
    return repo


def test_discover_includes_declared_revision_despite_ledger(discover_repo, tmp_path):
    result = _run_discover(discover_repo, SLUG, tmp_path / 'out1')
    assert result['count'] == 1
    assert result['matrix']['include'][0]['slug'] == SLUG


def test_discover_still_skips_undeclared_delivered_row(discover_repo, tmp_path):
    result = _run_discover(discover_repo, 'plain-delivered-2026', tmp_path / 'out2')
    assert result['count'] == 0
