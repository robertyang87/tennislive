"""The merged importer must preserve the Eala/Shi episode's exact film and findings.

Rewrite of the per-episode adapter test: the old tool
tools/import_approved_eala_shi.py is replaced by the single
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
import zipfile

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = ROOT / 'tools/import_approved.py'
REGISTRY_PATH = ROOT / 'data/approved_reel_imports/registry.json'
WORKFLOW = ROOT / '.github/workflows/import-approved.yml'
sys.path.insert(0, str(ROOT / 'tools'))

import render_inputs as ri  # noqa: E402

SLUG = 'eala-shi'
DATE = '2026-10-12'
MASTER = f'{SLUG}.mp4'
REVIEW = f'{SLUG}-review.mp4'
VOICE_ARCHIVE = f'{SLUG}-voice-evidence.zip'
EXPECTED_ASSETS = [
    (MASTER, 122233077, 'dd60eef0078ca720037d4a9ce9543d157598d8d335503363d9f19e69c48b5b35'),
    (REVIEW, 26777335, '551e3ced09f79c5aa1754d2bf6f2568d123417464adb8cfbb271fe6e6663e797'),
    (VOICE_ARCHIVE, 56866657, 'b0e16409c3e7bf2cf1d8b27e64dd6136ae472be81b26e420f9df4343513b4c66'),
]
EXPECTED_PINS = {
    'spec': 'a23fd7cfa977415db1b227d06dbf2814e72dfbf05e326a06762e41e3baab4b09',
    'qc': 'ab6f90eeba9c2f7fe34c78599b7c775e6b584adc2b7a13a2f5765418e0595adf',
    'manifest': '81f4c89b64aa38d51e99b2f678023809919695b54304410d35875d97c1bfff2d',
    'render': '8ed4189887735e54dd97e8786ae8cbf49f4ac39ff3cb25850e7c2d7a846b3fc4',
    'audio': '794425083ec4e3f5f7f7c295553d4a7122aa9e57840dc595f6d99da1bc76b18c',
}
AUTH_PATH = f'data/evidence/{SLUG}/owner-publication-instruction.json'
USER_INSTRUCTION = '做这个伊埃拉出局的赛场之上视频并推送微信'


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
    assert row['old_tool'] == 'tools/import_approved_eala_shi.py'
    assert row['date'] == DATE and 'revision' not in row
    assert [(a['name'], a['bytes'], a['sha256']) for a in row['assets']] == EXPECTED_ASSETS
    assert row['identity'] == {'bytes': EXPECTED_ASSETS[0][1],
                               'sha256': EXPECTED_ASSETS[0][2]}
    assert row['pins'] == EXPECTED_PINS
    assert row['authorization']['path'] == AUTH_PATH
    assert row['authorization']['unresolved'] == 142
    assert row['authorization']['pronunciation_status'] == \
        'no_confident_misread_detected_with_calibration_limits'
    assert not row.get('validators')
    assert row['publish'] == {'gate': {'tool': 'auto_push_gate', 'mode': 'forced'},
                              'dispatch': 'none-manual'}
    assert row['release']['create'] is True
    assert row['release']['verify'] == 'streaming-get'
    assert row['request'] == f'data/approved_reel_imports/{SLUG}/request.json'
    assert merged.tag_of(row) == f'reel-{SLUG}'
    assert merged.spec_of(row) == Path(f'specs/reels/{SLUG}.json')
    assert merged.outdir_of(row, DATE) == Path(f'output/{DATE}/reel/{SLUG}')
    assert merged.ledger_of(row) == Path(f'data/reel_publish_ledger/{SLUG}.json')


def test_workflow_gate_is_the_registry_row_gate(real_row):
    """The old workflow ran auto_push_gate --forced on this episode's render;
    the unified workflow builds that command from the registry row instead."""
    workflow = yaml.safe_load(WORKFLOW.read_text())
    job = workflow['jobs']['import']
    gate = next(s for s in job['steps'] if s.get('id') == 'publish_gate')
    assert "gate['mode'] == 'forced'" in gate['run']
    assert "'--forced', '--changed'" in gate['run']
    assert real_row['publish']['gate'] == {'tool': 'auto_push_gate', 'mode': 'forced'}
    dispatch = next(s for s in job['steps'] if 'Dispatch' in s.get('name', ''))
    assert "steps.publish_gate.outputs.found == 'true'" in dispatch['if']
    assert real_row['publish']['dispatch'] == 'none-manual'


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
    write_json(spec, {'slug': SLUG, 'cover': {'image': 'cover.jpg'},
                      'sources': {'main': 'https://www.youtube.com/watch?v=T9TfTnVgHNY'},
                      'track': False, 'outro': False, 'subtitle_bottom': 306,
                      'segments': [{'source': 'main', 'start': 270.0, 'end': 290.0,
                                    'fit': 'crop', 'cx': 0.5, 'track': False,
                                    'subtitle_bottom': 306,
                                    'narration': '本场复盘的合成测试字幕'}]})
    (outdir / 'subtitles.ass').write_bytes(b'original subtitle fixture')
    for name in (MASTER, REVIEW):
        (outdir / name).write_bytes(f'synthetic film bytes: {name}'.encode())
    with zipfile.ZipFile(outdir / VOICE_ARCHIVE, 'w') as archive:
        archive.writestr('synthetic-evidence.json', '{"synthetic_test_fixture":true}')
    assets = {name: ((outdir / name).stat().st_size, merged.sha256_file(outdir / name))
              for name in (MASTER, REVIEW, VOICE_ARCHIVE)}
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
        'film_sha256': digest, 'film_bytes': size})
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


@pytest.mark.parametrize('asset', ['master', 'review', 'voice_archive'])
def test_same_size_film_substitution_is_rejected(native_chain, asset):
    merged = native_chain['tool']
    name = {'master': MASTER, 'review': REVIEW, 'voice_archive': VOICE_ARCHIVE}[asset]
    size, digest = native_chain['assets'][name]
    target = native_chain['outdir'] / name
    target.write_bytes(b'x' * size)
    with pytest.raises(RuntimeError, match='Existing file differs from pinned identity'):
        merged.assemble_file([target], target, size, digest)


def test_original_native_render_without_transport_fields_is_valid(native_chain):
    render = json.loads((native_chain['outdir'] / 'render.json').read_text())
    assert 'video_url' not in render and 'video_bytes' not in render
    assert render['film_bytes'] == native_chain['assets'][MASTER][0]
    native_chain['tool'].check_native_evidence(
        native_chain['row'], native_chain['outdir'], native_chain['spec'])


def test_release_rebind_only_moves_transport_fields(native_chain):
    merged, row = native_chain['tool'], native_chain['row']
    outdir = native_chain['outdir']
    before = outdir / 'render.before-release.json'
    before.write_bytes((outdir / 'render.json').read_bytes())
    render = json.loads((outdir / 'render.json').read_text())
    render['video_url'] = ('https://github.com/robertyang87/tennislive/releases/'
                           f"download/{merged.tag_of(row)}/{MASTER}")
    render['video_bytes'] = native_chain['assets'][MASTER][0]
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
def exact_request(native_chain, monkeypatch):
    merged, row = native_chain['tool'], native_chain['row']
    size, digest = native_chain['assets'][MASTER]
    write_json(row['authorization']['path'], {
        'film_sha256': digest, 'film_bytes': size,
        'user_instruction': USER_INSTRUCTION,
        'pronunciation_status': row['authorization']['pronunciation_status'],
        'unresolved_occurrences': row['authorization']['unresolved'],
        'human_listening_claimed': False,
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
    monkeypatch.setattr(merged.subprocess, 'check_output', lambda *a, **kw: '')
    result = merged.validate_manifest(row, Path('request.json'))
    assert result['slug'] == SLUG and result['date'] == DATE
    assert result['request'] == request
    merged.check_no_prior_delivery(row, merged.outdir_of(row, DATE))
    return {'tool': merged, 'row': row, 'request': request,
            'outdir': native_chain['outdir'], 'assets': native_chain['assets']}


@pytest.mark.parametrize('field', ['sha256', 'spec_sha256', 'qc_attestation_sha256',
                                   'render_inputs_sha256', 'authorization_sha256'])
def test_different_evidence_cannot_arm_request(exact_request, field):
    merged, row, request = exact_request['tool'], exact_request['row'], \
        copy.deepcopy(exact_request['request'])
    request[field] = 'f' * 64
    write_json('request.json', request)
    with pytest.raises(RuntimeError):
        merged.validate_manifest(row, Path('request.json'))


@pytest.mark.parametrize('mutation', ['extra_asset', 'boolean_size', 'path_asset',
                                      'wrong_chunk_sum', 'top_level_chunks'])
def test_corrupt_transfer_descriptors_rejected(exact_request, mutation):
    merged, row, request = exact_request['tool'], exact_request['row'], \
        copy.deepcopy(exact_request['request'])
    if mutation == 'extra_asset':
        request['assets'].append(dict(request['assets'][0]))
    elif mutation == 'boolean_size':
        request['assets'][0]['chunks'][0]['bytes'] = True
    elif mutation == 'path_asset':
        request['assets'][0]['name'] = '../unapproved.mp4'
    elif mutation == 'wrong_chunk_sum':
        request['assets'][0]['chunks'][0]['bytes'] -= 1
    else:
        request['chunks'] = []
    write_json('request.json', request)
    with pytest.raises(RuntimeError):
        merged.validate_manifest(row, Path('request.json'))


def test_request_requires_exact_pinned_voice_archive_hash(exact_request):
    merged, row, request = exact_request['tool'], exact_request['row'], \
        copy.deepcopy(exact_request['request'])
    archive = next(a for a in request['assets'] if a['name'] == VOICE_ARCHIVE)
    archive['sha256'] = 'a' * 64
    write_json('request.json', request)
    with pytest.raises(RuntimeError, match='Asset identity mismatch'):
        merged.validate_manifest(row, Path('request.json'))


def test_request_cannot_omit_voice_evidence_archive(exact_request):
    merged, row, request = exact_request['tool'], exact_request['row'], \
        copy.deepcopy(exact_request['request'])
    request['assets'] = [a for a in request['assets'] if a['name'] != VOICE_ARCHIVE]
    write_json('request.json', request)
    with pytest.raises(RuntimeError, match='Missing pinned asset|asset set differs'):
        merged.validate_manifest(row, Path('request.json'))


def test_request_cannot_replace_voice_archive_with_another_zip(exact_request):
    merged, row, request = exact_request['tool'], exact_request['row'], \
        copy.deepcopy(exact_request['request'])
    archive = next(a for a in request['assets'] if a['name'] == VOICE_ARCHIVE)
    archive['name'] = 'unreviewed-evidence.zip'
    write_json('request.json', request)
    with pytest.raises(RuntimeError, match='Missing pinned asset|asset set differs'):
        merged.validate_manifest(row, Path('request.json'))


def test_unpinned_row_cannot_validate_any_request(merged, real_row, tmp_path):
    row = copy.deepcopy(real_row)
    row['identity'] = {'bytes': 0, 'sha256': '0' * 64}
    write_json(tmp_path / 'request.json', {'slug': SLUG, 'bytes': 1,
                                           'sha256': '1' * 64, 'chunks': []})
    with pytest.raises(RuntimeError, match='does not identify the pinned approved master'):
        merged.validate_manifest(row, tmp_path / 'request.json')


# ------------------------------------------------------------ prior delivery
@pytest.mark.parametrize('status', ['sent', 'sending', 'uncertain', 'failed', None])
def test_no_first_delivery_history_exception(exact_request, status):
    merged, row = exact_request['tool'], exact_request['row']
    write_json(merged.ledger_of(row), {'attempts': [{'status': status}]})
    with pytest.raises(RuntimeError, match='Existing delivery record'):
        merged.check_no_prior_delivery(row, exact_request['outdir'])


@pytest.mark.parametrize('tracked', [True, False])
def test_any_existing_pushed_receipt_rejects_import(exact_request, monkeypatch, tracked):
    merged, row = exact_request['tool'], exact_request['row']
    if tracked:
        monkeypatch.setattr(merged.subprocess, 'check_output',
                            lambda *a, **kw: f'output/2026-10-12/reel/{SLUG}/pushed.json\n')
    else:
        write_json(exact_request['outdir'] / 'pushed.json',
                   {'pushplus_receipt': 'already-accepted'})
    with pytest.raises(RuntimeError, match='Existing delivery record'):
        merged.check_no_prior_delivery(row, exact_request['outdir'])


# ---------------------------------------------------------------- assemble
def test_opaque_zip_reconstructs_exactly_and_only_master_is_probed(
        exact_request, monkeypatch, tmp_path):
    merged, row = exact_request['tool'], exact_request['row']
    outdir = exact_request['outdir']
    request = exact_request['request']
    payloads = {a['chunks'][0]['sha']: (outdir / a['name']).read_bytes()
                for a in request['assets']}
    archive_sha = merged.sha256_file(outdir / VOICE_ARCHIVE)
    for asset in request['assets']:
        (outdir / asset['name']).unlink()
    restored = []

    def restore(chunk, cache):
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / chunk['sha']
        path.write_bytes(payloads[chunk['sha']])
        restored.append(chunk['sha'])
        return path

    monkeypatch.setattr(merged, 'download_chunk', restore)
    monkeypatch.setenv('RUNNER_TEMP', str(tmp_path / 'runner-temp'))
    probes = []

    def fake_check_output(args, **kwargs):
        if args[0] == 'git':
            return ''
        probes.append(args[-1])
        return json.dumps({'streams': [{'width': 1080, 'height': 1440}]})

    monkeypatch.setattr(merged.subprocess, 'check_output', fake_check_output)
    merged.do_assemble(row, Path('request.json'))
    assert set(restored) == set(payloads)
    assert probes == [str(outdir / MASTER)]
    assert merged.sha256_file(outdir / VOICE_ARCHIVE) == archive_sha
    for name, (size, digest) in exact_request['assets'].items():
        assert merged.sha256_file(outdir / name) == digest
    provenance = json.loads((outdir / 'import-provenance.json').read_text())
    assert provenance['film_sha256'] == row['identity']['sha256']
    assert provenance['film_bytes'] == row['identity']['bytes']
    assert provenance['profile'] == 'pinned'
    assert provenance['new_audio_review'] is False
    assert provenance['message_sent_by_importer'] is False


# ---------------------------------------------------------------- geometry
def test_import_accepts_native_full_portrait_canvas(native_chain, monkeypatch):
    merged = native_chain['tool']
    seen = []

    def probe(args, **kwargs):
        seen.append(args)
        return json.dumps({'streams': [{'width': 1080, 'height': 1440}]})

    monkeypatch.setattr(merged.subprocess, 'check_output', probe)
    merged.probe_canvas(native_chain['outdir'] / MASTER)
    assert seen[0][0] == 'ffprobe'
    assert seen[0][-1] == str(native_chain['outdir'] / MASTER)
    assert 'stream=width,height' in seen[0]


def test_import_rejects_a_landscape_master(native_chain, monkeypatch):
    merged = native_chain['tool']
    monkeypatch.setattr(merged.subprocess, 'check_output', lambda *a, **kw:
                        json.dumps({'streams': [{'width': 1920, 'height': 1080}]}))
    with pytest.raises(RuntimeError, match='Imported film canvas changed'):
        merged.probe_canvas(native_chain['outdir'] / MASTER)


# ----------------------------------------------------------------- release
@pytest.mark.parametrize('different_size', [False, True])
def test_remote_get_must_match_full_approved_bytes(native_chain, monkeypatch,
                                                    different_size):
    merged, row = native_chain['tool'], native_chain['row']
    size, digest = native_chain['assets'][MASTER]

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def raise_for_status(self):
            return None

        def iter_content(self, block_size):
            yield b'x' * (size + int(different_size))

    monkeypatch.setattr(merged.requests, 'get', lambda *a, **kw: Response())
    asset = {'name': MASTER, 'size': size,
             'url': f'https://github.com/robertyang87/tennislive/releases/download/{merged.tag_of(row)}/{MASTER}'}
    with pytest.raises(RuntimeError, match='Remote asset differs; refusing overwrite'):
        merged.remote_verify(asset, MASTER, size, digest, merged.tag_of(row))


def test_remote_verification_rejects_unrelated_url_before_request(
        native_chain, monkeypatch):
    merged, row = native_chain['tool'], native_chain['row']

    def forbidden_network(*args, **kwargs):
        pytest.fail('An unexpected Release URL must never be requested')

    monkeypatch.setattr(merged.requests, 'get', forbidden_network)
    size, digest = native_chain['assets'][MASTER]
    with pytest.raises(RuntimeError, match='Unexpected Release download URL'):
        merged.remote_verify({'size': size, 'url': 'https://example.org/same-size.mp4'},
                             MASTER, size, digest, merged.tag_of(row))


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
    assert '--stage push' not in commands


# ------------------------------------------------------- eala workflow shape
def test_unified_workflow_checkout_covers_native_assets_and_evidence():
    """The old per-episode workflow sparse-checked out this episode's landed
    output and native asset dirs; the unified import job's cone must cover
    the shared equivalents."""
    steps = yaml.safe_load(WORKFLOW.read_text())['jobs']['import']['steps']
    checkout = next(s for s in steps if s.get('uses', '').startswith('actions/checkout@'))
    paths = set(checkout['with']['sparse-checkout'].splitlines())
    assert {'data/approved_reel_imports', 'data/approved_interview_imports',
            'data/evidence', 'specs', 'tools', 'src', 'assets'} <= paths
    assert checkout['with']['ref'] == 'main'


def test_unified_workflow_only_automatic_trigger_is_requests_on_main():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    # PyYAML's YAML 1.1 resolver represents the GitHub key `on` as True.
    triggers = workflow.get('on', workflow.get(True))
    assert set(triggers) == {'push', 'workflow_dispatch'}
    assert triggers['push']['branches'] == ['main']
    assert 'data/approved_reel_imports/*/request.json' in triggers['push']['paths']
    assert 'data/approved_interview_imports/*/request.json' in triggers['push']['paths']
