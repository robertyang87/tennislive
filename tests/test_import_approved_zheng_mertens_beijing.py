"""The merged importer must preserve the Zheng/Mertens episode's exact film and findings.

Rewrite of the per-episode adapter test: the old tool
tools/import_approved_zheng_mertens_beijing.py is replaced by the single
parameterized tools/import_approved.py plus this episode's registry row in
data/approved_reel_imports/registry.json. Every assertion below targets the
merged tool and the row; the row itself is pinned against the sealed
constants the old tool carried.
"""
from __future__ import annotations

import ast
import copy
import importlib.util
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = ROOT / 'tools/import_approved.py'
REGISTRY_PATH = ROOT / 'data/approved_reel_imports/registry.json'
WORKFLOW = ROOT / '.github/workflows/import-approved.yml'
sys.path.insert(0, str(ROOT / 'tools'))

import render_inputs as ri  # noqa: E402

SLUG = 'zheng-mertens-beijing-2026-sf'
DATE = '2026-10-11'
MASTER = f'{SLUG}.mp4'
REVIEW = f'{SLUG}-review.mp4'
EXPECTED_ASSETS = [
    (MASTER, 94109333, '8616ad0c3f8bf968067934924b4f3b2f28c973b76e71e401b749368c99a2bf29'),
    (REVIEW, 26936487, 'c51385ef2e98615d8f22d0d043b22c066aabfaa80a3a90a50b2f616987a88d9c'),
]
EXPECTED_PINS = {
    'spec': '8a1b964a3b8a05420d33c53d37646fa5e4b0efa7eafe83ac15307e358a355786',
    'qc': '9902e9338f0d4d1966d1f963a25b40479a62b7652449357afadea2f22f5aee36',
    'manifest': 'b9511d3d96ebdabacb43ab240c62f60b932b4f3e8ba289d6579653d99b21b113',
    'render': '6d86c083db7e0affddd56db5461a5e3c756df83de98c466751f883efb3e464d7',
    'audio': '648c68aced2ee826e625a45104e0fb80590480b95e7f2b7b927bc6ef2e6d5cf6',
}
AUTH_PATH = f'data/evidence/{SLUG}/owner-publication-instruction.json'


def load_tool():
    spec = importlib.util.spec_from_file_location('import_approved_merged', TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def merged():
    return load_tool()


@pytest.fixture
def real_row(merged):
    return merged.load_row(SLUG, REGISTRY_PATH)


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                          encoding='utf-8')


# ---------------------------------------------------------------- row pins
def test_registry_row_pins_the_sealed_episode_constants(merged, real_row):
    row = real_row
    assert row['slug'] == SLUG
    assert row['profile'] == 'pinned' and row['column'] == 'reel'
    assert row['qc'] == 'preserve-original'
    assert row['old_tool'] == 'tools/import_approved_zheng_mertens_beijing.py'
    assert row['date'] == DATE and 'revision' not in row
    assert [(a['name'], a['bytes'], a['sha256']) for a in row['assets']] == EXPECTED_ASSETS
    assert row['identity'] == {'bytes': EXPECTED_ASSETS[0][1],
                               'sha256': EXPECTED_ASSETS[0][2]}
    assert row['pins'] == EXPECTED_PINS
    assert row['authorization']['path'] == AUTH_PATH
    assert row['authorization']['unresolved'] == 31
    assert row['authorization']['pronunciation_status'] == \
        'incomplete_uncertainty_preserved'
    assert not row.get('validators')
    assert row['publish'] == {'gate': {'tool': 'auto_push_gate', 'mode': 'forced'},
                              'dispatch': 'none-manual'}
    assert row['release']['create'] is True
    assert row['release']['verify'] == 'streaming-get'
    assert row['request'] == f'data/approved_reel_imports/{SLUG}/request.json'
    # No revision on this episode: the Release tag carries no suffix.
    assert merged.tag_of(row) == f'reel-{SLUG}'
    assert merged.spec_of(row) == Path(f'specs/reels/{SLUG}.json')
    assert merged.outdir_of(row, DATE) == Path(f'output/{DATE}/reel/{SLUG}')
    assert merged.ledger_of(row) == Path(f'data/reel_publish_ledger/{SLUG}.json')


# ---------------------------------------------------------------- workflow
def test_unified_workflow_runs_the_merged_tool_for_this_row(real_row):
    workflow = yaml.safe_load(WORKFLOW.read_text())
    assert workflow['permissions'] == {'contents': 'write', 'actions': 'write'}
    assert workflow['jobs']['discover']['if'] == "github.ref == 'refs/heads/main'"
    job = workflow['jobs']['import']
    assert job['env']['REQUEST'] == '${{ matrix.request }}'
    assert job['env']['SLUG'] == '${{ matrix.slug }}'
    runs = [step.get('run', '') for step in job['steps']]
    assemble = [r for r in runs if 'import_approved.py assemble' in r]
    release = [r for r in runs if 'import_approved.py release' in r]
    assert assemble == ['python tools/import_approved.py assemble --slug "$SLUG" --request "$REQUEST"']
    assert release == ['python tools/import_approved.py release --slug "$SLUG" --request "$REQUEST"']
    checkout = next(s for s in job['steps']
                    if s.get('uses', '').startswith('actions/checkout@'))
    sparse = set(checkout['with']['sparse-checkout'].splitlines())
    assert {'data/evidence', 'data/reel_publish_ledger', 'tools', 'src', 'specs'} <= sparse
    gate = next(s for s in job['steps'] if s.get('id') == 'publish_gate')
    assert "row['publish']" in gate['run'] and "gate['tool']" in gate['run']
    commands = '\n'.join(runs)
    assert '--stage push' not in commands
    triggers = workflow.get('on', workflow.get(True))
    assert 'data/approved_reel_imports/*/request.json' in triggers['push']['paths']
    assert real_row['request'].startswith('data/approved_reel_imports/')


# ---------------------------------------------------------------- fixtures
@pytest.fixture
def native_chain(tmp_path, monkeypatch, merged, real_row):
    """Synthetic native chain, built with the real render-input recorder."""
    monkeypatch.chdir(tmp_path)
    row = copy.deepcopy(real_row)
    outdir, spec = merged.outdir_of(row, DATE), merged.spec_of(row)
    outdir.mkdir(parents=True)
    spec.parent.mkdir(parents=True)
    audio_path = Path('data/evidence') / SLUG / 'final-audio-review-manifest.json'
    audio_path.parent.mkdir(parents=True)
    Path('cover.jpg').write_bytes(b'original official cover fixture')
    write_json(spec, {'slug': SLUG, 'cover': {'image': 'cover.jpg'}})
    (outdir / 'subtitles.ass').write_bytes(b'original subtitle fixture')
    assets = {}
    for name in (MASTER, REVIEW):
        (outdir / name).write_bytes(f'synthetic film bytes: {name}'.encode())
        assets[name] = ((outdir / name).stat().st_size,
                        merged.sha256_file(outdir / name))
    row['assets'] = [{'name': n, 'bytes': b, 'sha256': s}
                     for n, (b, s) in assets.items()]
    row['identity'] = {'bytes': assets[MASTER][0], 'sha256': assets[MASTER][1]}
    write_json(outdir / 'render_inputs.json',
               ri.build(spec, outdir, outdir / MASTER, Path.cwd()))
    manifest_sha = merged.sha256_file(outdir / 'render_inputs.json')
    size, digest = assets[MASTER]
    write_json(outdir / 'qc_attestation.json', {
        'status': 'pass', 'spec_sha256': merged.sha256_file(spec),
        'render_inputs_sha256': manifest_sha,
        'film_sha256': digest, 'film_bytes': size})
    write_json(outdir / 'render.json', {
        'qc_attestation_sha256': merged.sha256_file(outdir / 'qc_attestation.json'),
        'render_inputs_sha256': manifest_sha,
        'film_sha256': digest, 'film_bytes': size,
        'video_url': '', 'video_bytes': size})
    write_json(audio_path, {
        'render_json_sha256': merged.sha256_file(outdir / 'render.json'),
        'pronunciation_status': row['authorization']['pronunciation_status'],
        'unresolved_occurrences': row['authorization']['unresolved'],
        'human_listening_claimed': False,
        'findings': [{'status': 'uncertain', 'method': 'asr_cross_checked'}]})
    row['pins'] = {
        'spec': merged.sha256_file(spec),
        'qc': merged.sha256_file(outdir / 'qc_attestation.json'),
        'manifest': manifest_sha,
        'render': merged.sha256_file(outdir / 'render.json'),
        'audio': merged.sha256_file(audio_path),
    }
    merged.check_native_evidence(row, outdir, spec)
    return {'tool': merged, 'row': row, 'outdir': outdir, 'spec': spec,
            'audio': audio_path, 'assets': assets}


# ---------------------------------------------------------------- evidence
@pytest.mark.parametrize('target', ['spec', 'qc', 'asset', 'subtitles'])
def test_native_byte_substitution_is_rejected(native_chain, target):
    merged, row = native_chain['tool'], native_chain['row']
    path = {
        'spec': native_chain['spec'],
        'qc': native_chain['outdir'] / 'qc_attestation.json',
        'asset': Path('cover.jpg'),
        'subtitles': native_chain['outdir'] / 'subtitles.ass',
    }[target]
    path.write_bytes(path.read_bytes() + b' substituted bytes')
    with pytest.raises(RuntimeError):
        merged.check_native_evidence(row, native_chain['outdir'], native_chain['spec'])


@pytest.mark.parametrize('asset', ['master', 'review'])
def test_same_size_film_substitution_is_rejected(native_chain, asset):
    merged = native_chain['tool']
    name = MASTER if asset == 'master' else REVIEW
    size, digest = native_chain['assets'][name]
    target = native_chain['outdir'] / name
    target.write_bytes(b'x' * size)
    with pytest.raises(RuntimeError, match='Existing file differs from pinned identity'):
        merged.assemble_file([target], target, size, digest)


def test_release_rebind_only_moves_transport_fields(native_chain):
    merged, row = native_chain['tool'], native_chain['row']
    outdir = native_chain['outdir']
    before = outdir / 'render.before-release.json'
    before.write_bytes((outdir / 'render.json').read_bytes())
    render = json.loads((outdir / 'render.json').read_text())
    render['video_url'] = ('https://github.com/robertyang87/tennislive/releases/'
                           f"download/{merged.tag_of(row)}/{MASTER}")
    write_json(outdir / 'render.json', render)
    merged.check_native_evidence(row, outdir, native_chain['spec'])
    render['film_bytes'] = 1
    write_json(outdir / 'render.json', render)
    with pytest.raises(RuntimeError, match='Native render metadata changed'):
        merged.check_native_evidence(row, outdir, native_chain['spec'])


@pytest.mark.parametrize('mutation', [
    {'unresolved_occurrences': 0}, {'human_listening_claimed': True},
    {'pronunciation_status': 'all-pass'},
])
def test_actual_uncertainty_cannot_be_upgraded(native_chain, mutation):
    merged, row = native_chain['tool'], native_chain['row']
    audio = json.loads(native_chain['audio'].read_text())
    audio.update(mutation)
    write_json(native_chain['audio'], audio)
    with pytest.raises(RuntimeError, match='Audio evidence'):
        merged.check_native_evidence(row, native_chain['outdir'], native_chain['spec'])


# ---------------------------------------------------------------- manifest
@pytest.fixture
def exact_request(native_chain):
    merged, row = native_chain['tool'], native_chain['row']
    size, digest = native_chain['assets'][MASTER]
    write_json(row['authorization']['path'], {
        'film_sha256': digest, 'film_bytes': size,
        'user_instruction': '做这个郑钦文对梅尔滕斯的赛场之上视频并推送微信',
        'unresolved_occurrences': row['authorization']['unresolved'],
        'human_listening_claimed': False,
        'pronunciation_status': row['authorization']['pronunciation_status'],
    })
    assets = [{'name': name, 'bytes': n, 'sha256': sha,
               'chunks': [{'sha': str(i + 1) * 40, 'bytes': n}]}
              for i, (name, (n, sha)) in enumerate(native_chain['assets'].items())]
    request = {
        'slug': SLUG, 'date': DATE, 'bytes': size, 'sha256': digest,
        'spec_sha256': row['pins']['spec'],
        'qc_attestation_sha256': row['pins']['qc'],
        'render_inputs_sha256': row['pins']['manifest'],
        'assets': assets, 'chunks': assets[0]['chunks'],
        'authorization_path': row['authorization']['path'],
        'authorization_sha256': merged.sha256_file(row['authorization']['path']),
    }
    write_json('request.json', request)
    result = merged.validate_manifest(row, Path('request.json'))
    assert result['slug'] == SLUG and result['date'] == DATE
    assert result['request'] == request
    return {'tool': merged, 'row': row, 'request': request}


@pytest.mark.parametrize('field', ['sha256', 'spec_sha256', 'qc_attestation_sha256',
                                   'render_inputs_sha256', 'authorization_sha256'])
def test_different_evidence_cannot_arm_request(exact_request, field):
    merged, row, request = exact_request['tool'], exact_request['row'], \
        copy.deepcopy(exact_request['request'])
    request[field] = 'f' * 64
    write_json('request.json', request)
    with pytest.raises(RuntimeError):
        merged.validate_manifest(row, Path('request.json'))


# ------------------------------------------------------------ prior delivery
def test_no_prior_delivery_passes_on_a_clean_tree(native_chain, monkeypatch):
    merged, row = native_chain['tool'], native_chain['row']
    monkeypatch.setattr(merged.subprocess, 'check_output', lambda *a, **kw: '')
    merged.check_no_prior_delivery(row, native_chain['outdir'])


@pytest.mark.parametrize('status', ['sent', 'sending', 'uncertain', 'failed', None])
def test_any_delivery_ledger_rejects_import(native_chain, monkeypatch, status):
    merged, row = native_chain['tool'], native_chain['row']
    monkeypatch.setattr(merged.subprocess, 'check_output', lambda *a, **kw: '')
    write_json(merged.ledger_of(row), {'attempts': [{'status': status}]})
    with pytest.raises(RuntimeError, match='Existing delivery record'):
        merged.check_no_prior_delivery(row, native_chain['outdir'])


@pytest.mark.parametrize('tracked', [True, False])
def test_any_existing_pushed_receipt_rejects_import(native_chain, monkeypatch, tracked):
    merged, row = native_chain['tool'], native_chain['row']
    if tracked:
        monkeypatch.setattr(merged.subprocess, 'check_output',
                            lambda *a, **kw: f'output/2026-10-11/reel/{SLUG}/pushed.json\n')
    else:
        monkeypatch.setattr(merged.subprocess, 'check_output', lambda *a, **kw: '')
        write_json(native_chain['outdir'] / 'pushed.json',
                   {'pushplus_receipt': 'already-accepted'})
    with pytest.raises(RuntimeError, match='Existing delivery record'):
        merged.check_no_prior_delivery(row, native_chain['outdir'])


# ---------------------------------------------------------------- transport
def test_transport_has_no_clobber_and_no_message_sending():
    tree = ast.parse(TOOL_PATH.read_text())
    assert not any(isinstance(node, ast.Constant) and node.value == '--clobber'
                   for node in ast.walk(tree))
    prohibited = {'send', 'send_pushplus', 'pushplus', 'dispatch', 'workflow_dispatch'}
    assert not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and node.name in prohibited for node in ast.walk(tree))
    local_stages = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        assert not (isinstance(node.func, ast.Attribute)
                    and node.func.attr in prohibited)
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            if node.func.value.id == 'native':
                assert node.func.attr in {'prepare_copy', 'push_meta',
                                          'build_html', 'copy_page_url',
                                          'column_of', 'headline',
                                          'copy_body_only', 'cut_at_tags'}
            if node.func.value.id == 'requests':
                assert node.func.attr == 'get'
        strings = [argument.value for argument in node.args
                   if isinstance(argument, ast.Constant)
                   and isinstance(argument.value, str)]
        if isinstance(node.func, ast.Name) and node.func.id == 'run' \
                and 'tools/push_reel.py' in strings:
            assert '--stage' in strings
            local_stages.append(strings[strings.index('--stage') + 1])
    assert local_stages and set(local_stages) <= {'check', 'page'}
    workflow = yaml.safe_load(WORKFLOW.read_text())
    commands = '\n'.join(step.get('run', '')
                         for step in workflow['jobs']['import']['steps'])
    for forbidden in ('--stage push',):
        assert forbidden not in commands
