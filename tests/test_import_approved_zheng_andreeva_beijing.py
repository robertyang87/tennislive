"""The merged importer must preserve the Zheng/Andreeva episode's exact film and findings.

Rewrite of the per-episode adapter test: the old tool
tools/import_approved_zheng_andreeva_beijing.py is replaced by the single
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

SLUG = 'zheng-andreeva-beijing-2026-final'
DATE = '2026-10-11'
REVISION = 'full-frame-v2'
MASTER = f'{SLUG}.mp4'
REVIEW = f'{SLUG}-review.mp4'
EXPECTED_ASSETS = [
    (MASTER, 89428917, 'a077bf723fb8cde97c48ecea3a7e600ec46bcd05dc1321e4511445ad264bc4ad'),
    (REVIEW, 27764184, 'ce4428af7a3e2d8cbcdcc83fcf7568507e30da9517cb0b99f668df5de6b05b3b'),
]
EXPECTED_PINS = {
    'spec': '7e5cefa57c88aaee949a6958690a9d4fd227b07e6e3e1d406d206c4bcebe70b1',
    'qc': '01174e2911434c6ea01743d945d39ab80d88802646c54a40978be2a9933e1121',
    'manifest': '760d2012708e9c21742cc639f29e0b1ce0d0f70e83f0866bc5f912c6e0b5ea78',
    'render': 'b806ea43b5d8fffdbbc8c50a1defa29eec8f0cdd35bd788af2cb603e0e4839c0',
    'audio': '76607c7f7ca7a20941f5935776be924e008d5b2c84ed5c2d83d7ee5def99188e',
}
AUTH_PATH = f'data/evidence/{SLUG}/full-frame-v2/owner-publication-instruction.json'
PREVIOUS_FILM = '2431d8edc4b527e6bde115f9308e7ee193f189b775d9ee30260340842368dc13'
PREVIOUS_RECEIPT = '3a9d637d82d7429bb0f911fdb8617672'
USER_REQUEST = '要都用铺满画布的竖屏画面，重新做'
POLICY_AVAILABLE = importlib.util.find_spec('tennislive.video.crop_policy') is not None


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
    assert row['old_tool'] == 'tools/import_approved_zheng_andreeva_beijing.py'
    assert row['date'] == DATE and row['revision'] == REVISION
    assert [(a['name'], a['bytes'], a['sha256']) for a in row['assets']] == EXPECTED_ASSETS
    assert row['identity'] == {'bytes': EXPECTED_ASSETS[0][1],
                               'sha256': EXPECTED_ASSETS[0][2]}
    assert row['pins'] == EXPECTED_PINS
    assert row['authorization']['path'] == AUTH_PATH
    assert row['authorization']['unresolved'] == 43
    assert row['authorization']['pronunciation_status'] == \
        'no_confident_misreads_detected_with_calibration_limits'
    assert row['validators'] == ['previous-publication', 'full-frame-spec']
    previous = row['previous_publication']
    assert previous['path'] == f'data/evidence/{SLUG}/full-frame-v2/previous-publication.json'
    assert previous['sha256'] == 'e573f7ef7c23c5433578cf40e96e2edcce1c35a5ff4b48fe507014f2ef73b087'
    assert previous['film'] == PREVIOUS_FILM
    assert previous['receipt'] == PREVIOUS_RECEIPT
    assert previous['user_request'] == USER_REQUEST
    checks = row['spec_checks']
    assert checks['sources'] == {'main': 'https://www.youtube.com/watch?v=Vq_UC0n5DKQ'}
    assert checks['cards'] == [[1, 5.5], [17, 12.0]]
    assert len(checks['source_plan']) == 19
    assert row['publish'] == {'gate': {'tool': 'auto_push_gate', 'mode': 'forced'},
                              'dispatch': 'none-manual'}
    assert row['release']['create'] is True
    assert row['release']['verify'] == 'streaming-get'
    assert row['request'] == f'data/approved_reel_imports/{SLUG}/request.json'
    # Tag suffix: the revision is part of the Release tag, exactly as the old
    # tool's RELEASE_TAG.
    assert merged.tag_of(row) == f'reel-{SLUG}-{REVISION}'
    assert merged.spec_of(row) == Path(f'specs/reels/{SLUG}.json')
    assert merged.outdir_of(row, DATE) == Path(f'output/{DATE}/reel/{SLUG}')
    assert merged.ledger_of(row) == Path(f'data/reel_publish_ledger/{SLUG}.json')


def test_unknown_slug_is_refused(merged):
    with pytest.raises(SystemExit):
        merged.load_row('no-such-episode', REGISTRY_PATH)


# ---------------------------------------------------------------- workflow
def test_unified_workflow_runs_the_merged_tool_for_this_row(real_row):
    workflow = yaml.safe_load(WORKFLOW.read_text())
    assert workflow['permissions'] == {'contents': 'write', 'actions': 'write'}
    discover = workflow['jobs']['discover']
    assert discover['if'] == "github.ref == 'refs/heads/main'"
    job = workflow['jobs']['import']
    assert job['env']['REQUEST'] == '${{ matrix.request }}'
    assert job['env']['SLUG'] == '${{ matrix.slug }}'
    runs = [step.get('run', '') for step in job['steps']]
    assemble = [r for r in runs if 'import_approved.py assemble' in r]
    release = [r for r in runs if 'import_approved.py release' in r]
    verify = [r for r in runs if 'import_approved.py verify-release' in r]
    assert assemble == ['python tools/import_approved.py assemble --slug "$SLUG" --request "$REQUEST"']
    assert release == ['python tools/import_approved.py release --slug "$SLUG" --request "$REQUEST"']
    assert len(verify) == 1 and '--proof' in verify[0]
    by_name = {step.get('name'): step for step in job['steps']}
    assert by_name['Reconstruct exact master and run native QC']['if'] == \
        "matrix.profile != 'release-only'"
    assert by_name['Verify pre-existing Release asset byte-for-byte (release-only profiles)']['if'] == \
        "matrix.profile == 'release-only'"
    checkout = next(s for s in job['steps']
                    if s.get('uses', '').startswith('actions/checkout@'))
    sparse = set(checkout['with']['sparse-checkout'].splitlines())
    assert {'data/evidence', 'data/reel_publish_ledger', 'tools', 'src', 'specs'} <= sparse
    gate = next(s for s in job['steps'] if s.get('id') == 'publish_gate')
    assert "row['publish']" in gate['run'] and "gate['tool']" in gate['run']
    dispatch = next(s for s in job['steps'] if 'Dispatch' in s.get('name', ''))
    assert dispatch['if'] == \
        "matrix.profile != 'release-only' && steps.publish_gate.outputs.found == 'true'"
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
    audio_path = Path('data/evidence') / SLUG / REVISION / 'final-audio-review-manifest.json'
    audio_path.parent.mkdir(parents=True)
    Path('cover.jpg').write_bytes(b'original official cover fixture')
    checks = row['spec_checks']
    segments = [None] * 21
    for i, source, start, end in checks['source_plan']:
        segments[i] = {'source': source, 'start': start, 'end': end,
                       'fit': 'crop', 'cx': 0.5, 'track': False}
    for i, seconds in checks['cards']:
        segments[i] = {'title_card': 'approved card', 'seconds': seconds}
    write_json(spec, {'slug': SLUG, 'cover': {'image': 'cover.jpg'},
                      'sources': checks['sources'], 'track': False,
                      'outro': False, 'segments': segments})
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
    merged, row = native_chain['tool'], native_chain['row']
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


# ------------------------------------------------------- previous publication
@pytest.fixture
def revision_state(native_chain):
    merged, row = native_chain['tool'], native_chain['row']
    previous = row['previous_publication']
    pushed = {
        'at': '2026-10-11T15:51:05Z',
        'run': 'https://github.com/robertyang87/tennislive/actions/runs/38152935043',
        'pushplus_receipt': PREVIOUS_RECEIPT,
        'message_url': f'https://www.pushplus.plus/shortMessage/{PREVIOUS_RECEIPT}',
    }
    ledger = {'slug': SLUG, 'channel': 'pushplus', 'attempts': [{
        'key': f'pushplus:reel:{SLUG}:{PREVIOUS_FILM}',
        'fingerprint': PREVIOUS_FILM, 'status': 'sent', **pushed}]}
    baseline = {
        'schema': 'tennislive.reel-revision-baseline.v1', 'revision': REVISION,
        'user_request': USER_REQUEST, 'historical_evidence_only': True,
        'previous_pushed': pushed, 'previous_ledger': ledger,
        'previous_render': {
            'film_sha256': PREVIOUS_FILM, 'film_bytes': 67425605,
            'video_url': f'https://github.com/robertyang87/tennislive/releases/download/reel-{SLUG}/{MASTER}',
        },
    }
    write_json(previous['path'], baseline)
    row['previous_publication'] = {**previous,
                                   'sha256': merged.sha256_file(previous['path'])}
    ledger_path = merged.ledger_of(row)
    write_json(ledger_path, ledger)
    return {'tool': merged, 'row': row, 'baseline': baseline,
            'ledger_path': ledger_path, 'baseline_path': Path(previous['path'])}


def test_exact_old_sent_history_is_allowed_and_never_rewritten(revision_state):
    merged, row = revision_state['tool'], revision_state['row']
    before = revision_state['ledger_path'].read_bytes()
    baseline = merged.validate_previous_publication(row)
    assert baseline == revision_state['baseline']
    assert revision_state['ledger_path'].read_bytes() == before
    assert merged.tag_of(row) == 'reel-zheng-andreeva-beijing-2026-final-full-frame-v2'


@pytest.mark.parametrize('status', ['sent', 'sending', 'uncertain', 'unknown', 'failed', None])
def test_any_new_attempt_rejected_even_with_exact_old_sent(revision_state, status):
    merged, row = revision_state['tool'], revision_state['row']
    ledger = json.loads(revision_state['ledger_path'].read_text())
    ledger['attempts'].append({
        'key': f"pushplus:reel:{SLUG}:{row['identity']['sha256']}",
        'fingerprint': row['identity']['sha256'], 'status': status})
    write_json(revision_state['ledger_path'], ledger)
    with pytest.raises(RuntimeError, match='Delivery ledger differs'):
        merged.validate_previous_publication(row)


@pytest.mark.parametrize('mutation', ['receipt', 'fingerprint', 'status', 'missing', 'extra'])
def test_old_history_exception_is_exact(revision_state, mutation):
    merged, row = revision_state['tool'], revision_state['row']
    if mutation == 'missing':
        revision_state['ledger_path'].unlink()
    else:
        ledger = json.loads(revision_state['ledger_path'].read_text())
        if mutation == 'extra':
            ledger['unknown_attempt'] = True
        else:
            key = {'receipt': 'pushplus_receipt', 'fingerprint': 'fingerprint',
                   'status': 'status'}[mutation]
            ledger['attempts'][0][key] = 'incorrect'
        write_json(revision_state['ledger_path'], ledger)
    with pytest.raises(RuntimeError, match='Delivery ledger differs'):
        merged.validate_previous_publication(row)


def test_baseline_bytes_cannot_be_replaced(revision_state):
    merged, row = revision_state['tool'], revision_state['row']
    baseline = json.loads(revision_state['baseline_path'].read_text())
    baseline['previous_ledger']['attempts'][0]['pushplus_receipt'] = 'wrong'
    write_json(revision_state['baseline_path'], baseline)
    with pytest.raises(RuntimeError, match='Previous-publication baseline changed'):
        merged.validate_previous_publication(row)


@pytest.mark.parametrize('tracked', [False, True])
def test_any_current_pushed_receipt_rejected(native_chain, monkeypatch, tracked):
    merged, row = native_chain['tool'], native_chain['row']
    if tracked:
        monkeypatch.setattr(merged.subprocess, 'check_output',
                            lambda *a, **kw: f'output/another-day/reel/{SLUG}/pushed.json\n')
    else:
        monkeypatch.setattr(merged.subprocess, 'check_output', lambda *a, **kw: '')
        write_json(native_chain['outdir'] / 'pushed.json',
                   {'pushplus_receipt': PREVIOUS_RECEIPT})
    with pytest.raises(RuntimeError, match='Existing delivery record'):
        merged.check_no_prior_delivery(row, native_chain['outdir'])


def test_assemble_stops_at_the_pinned_ledger_under_merged_semantics(
        revision_state, monkeypatch):
    """Merged check_no_prior_delivery has no revision exception: while the
    pinned previous ledger is on disk, assemble aborts after the validators.
    (The old adapter's no_prior_delivery allowed exactly this state.)"""
    merged, row = revision_state['tool'], revision_state['row']
    monkeypatch.setattr(merged.subprocess, 'check_output', lambda *a, **kw: '')
    merged.validate_previous_publication(row)
    with pytest.raises(RuntimeError, match='Existing delivery record'):
        merged.check_no_prior_delivery(row, Path('output') / DATE / 'reel' / SLUG)


# ---------------------------------------------------------------- manifest
@pytest.fixture
def exact_request(native_chain, monkeypatch):
    merged, row = native_chain['tool'], native_chain['row']
    size, digest = native_chain['assets'][MASTER]
    write_json(row['authorization']['path'], {
        'film_sha256': digest, 'film_bytes': size,
        'user_instruction': USER_REQUEST,
        'unresolved_occurrences': row['authorization']['unresolved'],
        'human_listening_claimed': False,
        'pronunciation_status': row['authorization']['pronunciation_status'],
        'revision': REVISION,
        'previous_publication_path': row['previous_publication']['path'],
        'previous_publication_sha256': row['previous_publication']['sha256'],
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
    assert [(a['name'], a['bytes'], a['sha256']) for a in result['assets']] == \
        [(a['name'], a['bytes'], a['sha256']) for a in row['assets']]
    assert result['assets'][0]['chunks'] == request['chunks']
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


@pytest.mark.parametrize('field,value', [
    ('user_instruction', ''), ('film_sha256', '0' * 64),
    ('film_bytes', 1), ('human_listening_claimed', True),
    ('unresolved_occurrences', 0), ('pronunciation_status', 'all-pass'),
])
def test_owner_instruction_cannot_authorize_different_film_or_review(
        exact_request, field, value):
    merged, row = exact_request['tool'], exact_request['row']
    request = copy.deepcopy(exact_request['request'])
    auth = json.loads(Path(row['authorization']['path']).read_text())
    auth[field] = value
    write_json(row['authorization']['path'], auth)
    request['authorization_sha256'] = merged.sha256_file(row['authorization']['path'])
    write_json('request.json', request)
    with pytest.raises(RuntimeError):
        merged.validate_manifest(row, Path('request.json'))


# ------------------------------------------------------------ full-frame spec
@pytest.mark.parametrize('mutation', [
    {'fit': 'contain'}, {'fit': 'full_source'}, {'cx': .55}, {'track': True},
    {'crop_track': []}, {'contain_keep': .65}, {'end': 155.5}, {'image': 'cover.jpg'},
])
def test_all_crop_and_complete_source_plan_required(native_chain, mutation):
    merged, row = native_chain['tool'], native_chain['row']
    spec = json.loads(native_chain['spec'].read_text())
    merged.validate_full_frame_spec(row, native_chain['spec'])
    spec['segments'][7].update(mutation)
    write_json(native_chain['spec'], spec)
    with pytest.raises(RuntimeError, match='Full-frame-v2'):
        merged.validate_full_frame_spec(row, native_chain['spec'])


@pytest.mark.parametrize('mutation', [{'intro_cx': .45}, {'crop_shift_x': .1},
                                      {'square_pan': True}])
@pytest.mark.skipif(not POLICY_AVAILABLE, reason='crop_policy not importable')
def test_center_policy_keys_are_rejected_by_crop_policy(native_chain, mutation):
    merged, row = native_chain['tool'], native_chain['row']
    spec = json.loads(native_chain['spec'].read_text())
    spec['segments'][7].update(mutation)
    write_json(native_chain['spec'], spec)
    with pytest.raises((RuntimeError, ValueError)):
        merged.validate_full_frame_spec(row, native_chain['spec'])


# ---------------------------------------------------------------- transport
def test_old_release_cannot_be_used_for_new_upload(native_chain, monkeypatch):
    merged, row = native_chain['tool'], native_chain['row']
    size, digest = native_chain['assets'][MASTER]
    monkeypatch.setattr(merged.requests, 'get',
                        lambda *a, **kw: pytest.fail('unexpected URL requested'))
    old_tag_url = (f'https://github.com/robertyang87/tennislive/releases/'
                   f'download/reel-{SLUG}/{MASTER}')
    with pytest.raises(RuntimeError, match='Unexpected Release download URL'):
        merged.remote_verify({'size': size, 'browser_download_url': old_tag_url},
                             MASTER, size, digest, merged.tag_of(row))


def test_remote_get_must_match_full_approved_bytes(native_chain, monkeypatch):
    merged, row = native_chain['tool'], native_chain['row']
    size, digest = native_chain['assets'][MASTER]
    payload = (native_chain['outdir'] / MASTER).read_bytes()

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def raise_for_status(self):
            return None

        def iter_content(self, block_size):
            yield payload

    monkeypatch.setattr(merged.requests, 'get', lambda *a, **kw: Response())
    url = (f'https://github.com/robertyang87/tennislive/releases/'
           f"download/{merged.tag_of(row)}/{MASTER}")
    verified = merged.remote_verify({'size': size, 'browser_download_url': url},
                                    MASTER, size, digest, merged.tag_of(row))
    assert verified == {'name': MASTER, 'url': url, 'bytes': size,
                        'sha256': digest, 'method': 'remote-streaming-GET'}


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
