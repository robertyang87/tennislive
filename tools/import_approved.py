#!/usr/bin/env python3
"""Parameterized importer for approved masters (replaces the import_approved_* family).

One tool, one registry row per episode:

    data/approved_reel_imports/registry.json

    python tools/import_approved.py plan          --slug <slug>
    python tools/import_approved.py assemble      --slug <slug> [--dry-run]
    python tools/import_approved.py release       --slug <slug> [--dry-run]
    python tools/import_approved.py verify-release --slug <slug> --proof <path> [--dry-run]

Profiles (the family's real archetypes, see the P1-D design package):

  simple             one asset, identity pinned in the registry, native QC re-run
                     (china / laver / money / no1 / rybakina / sabalenka)
  evidence           simple + pinned spec/QC/render-inputs chain, original local
                     QC preserved instead of re-run (rna10)
  pinned             multi-asset, pinned evidence chain + owner authorization,
                     optional validators (zheng x2 / zhou / bergs / eala)
  interview-evidence interview column, evidence-manifest.json pins every input
                     file (speech)
  generic            request-driven, no code pins beyond the request itself;
                     native QC re-run (hangzhou reel/interview rows)
  release-only       no output/ landing at all: rebuild in a temp dir, probe,
                     verify a pre-existing Release asset byte-for-byte, write a
                     proof file, never send anything (djokovic34 / nishikori)

Invariants inherited from every family member, kept fail-closed:
  * movie bytes are transfer objects (Git blobs <= 3 MiB) and never enter the
    Git tree; the assembled master is verified against the pinned sha256.
  * an existing Release asset is never overwritten; it is verified instead.
  * an existing delivery record (pushed.json / publish ledger) aborts the run.
  * this tool never sends WeChat/PushPlus; publication stays behind the
    native gates and publisher workflows.

Revision imports (the one sanctioned exception to the delivery-record abort):
  A row may declare a revision of an already-delivered episode:

      "revision": "v4",
      "revision_note": "<what changed and why>",
      "validators": ["previous-publication", ...],
      "previous_publication": {"path": "data/evidence/<slug>/<revision>/previous-publication.json",
                               "sha256": "<sha256 of that baseline file>",
                               "film": "<previous film sha256>",
                               "receipt": "<previous PushPlus receipt>",
                               "user_request": "<the owner's words>"}

  The baseline file (schema tennislive.reel-revision-baseline.v1) pins the
  previous publication verbatim: its ledger, its pushed.json marker and its
  render.json. Assemble then replaces check_no_prior_delivery with
  check_revision_delivery_state, which passes only when the delivery state
  in the repository is *exactly* that pinned previous publication (ledger
  byte-equal via validate_previous_publication, marker byte-equal, no other
  delivery record for the slug) and the row's pinned identity is a different
  film. Anything else — no revision declared, baseline missing/tampered,
  ledger or marker drifted, an attempt beyond the pinned state present —
  keeps the original abort. The revision's Release tag gains a "-<revision>"
  suffix (tag_of), so the previous Release asset is never touched; the
  publisher appends a new ledger attempt under the new film's fingerprint,
  and the previous marker is archived into the new outdir as
  previous-pushed.json.

  Chained revisions (a revision of a revision) use the same shape: the
  baseline's pinned ledger then carries the full delivery history — one
  attempt per past publication, every one of them sent, the *last* one
  being the previous publication the row's previous_publication names.
  The ledger must still equal the pinned history byte-for-byte, so a
  chained baseline pins strictly more state, never less.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import requests

REPOSITORY = 'robertyang87/tennislive'
REGISTRY = Path('data/approved_reel_imports/registry.json')
CHUNK_MAX = 3 * 1024 * 1024
SHA256_RE = re.compile(r'[a-f0-9]{64}')
BLOB_RE = re.compile(r'[a-f0-9]{40}')
DATE_RE = re.compile(r'20\d{2}-\d{2}-\d{2}')


# ---------------------------------------------------------------- utilities
def run(*args):
    subprocess.run([str(a) for a in args], check=True)


def json_read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def json_write(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                           encoding='utf-8')


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def git_blob_sha(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


# ---------------------------------------------------------------- registry
def load_row(slug, registry_path=REGISTRY):
    registry = json_read(registry_path)
    for row in registry['episodes']:
        if row['slug'] == slug:
            return row
    raise SystemExit(f'No registry row for slug {slug!r} in {registry_path}')


def outdir_of(row, date):
    if row['column'] == 'interview':
        return Path('output/interviews') / row['slug']
    return Path('output') / date / 'reel' / row['slug']


def spec_of(row):
    folder = 'interviews' if row['column'] == 'interview' else 'reels'
    return Path('specs') / folder / f"{row['slug']}.json"


def ledger_of(row):
    return Path(f"data/{row['column']}_publish_ledger") / f"{row['slug']}.json"


def tag_of(row):
    tag = f"{row['column']}-{row['slug']}"
    if row.get('revision'):
        tag += f"-{row['revision']}"
    return row.get('release', {}).get('tag', tag)


def cache_of(row):
    return Path(os.environ.get('RUNNER_TEMP', '.')) / f"approved-{row['slug']}-chunks"


# ---------------------------------------------------------------- manifest
def _check_chunks(chunks, total):
    require(chunks, 'Empty chunk list')
    for c in chunks:
        require(set(c) == {'sha', 'bytes'} and BLOB_RE.fullmatch(str(c['sha']))
                and type(c['bytes']) is int and 0 < c['bytes'] <= CHUNK_MAX,
                f"Invalid chunk descriptor: {c}")
    require(sum(c['bytes'] for c in chunks) == total, 'Chunk byte totals differ')


def validate_manifest(row, request_path):
    """Offline, fail-closed validation of a request against its registry row.

    Returns the normalized manifest:
      {slug, date, assets: [{name, bytes, sha256, chunks}], request: {...}}
    This is the exact counterpart of the old tools' manifest() functions.
    """
    profile = row['profile']
    m = json_read(request_path)
    identity = row['identity']
    if profile == 'release-only':
        require(set(m) == {'slug', 'bytes', 'sha256', 'chunks'},
                'Unexpected manifest fields')
    require(m.get('slug') == row['slug'] and m.get('bytes') == identity['bytes']
            and m.get('sha256') == identity['sha256'],
            'Request does not identify the pinned approved master')
    if 'date' in row:
        require(m.get('date') == row['date'], 'Request date differs from pinned date')
    elif m.get('date') is not None:
        require(DATE_RE.fullmatch(str(m['date'])), 'Invalid output date')

    if profile == 'pinned':
        pins = row.get('pins', {})
        for key, pin_key in [('spec_sha256', 'spec'), ('qc_attestation_sha256', 'qc'),
                             ('render_inputs_sha256', 'manifest')]:
            if pin_key in pins:
                require(m.get(key) == pins[pin_key], f'Request evidence mismatch: {key}')
        assets = []
        for want in row['assets']:
            match = next((a for a in m.get('assets', []) if a.get('name') == want['name']), None)
            require(match is not None, f"Missing pinned asset {want['name']}")
            require((match.get('bytes'), match.get('sha256')) == (want['bytes'], want['sha256']),
                    f"Asset identity mismatch: {want['name']}")
            _check_chunks(match.get('chunks', []), want['bytes'])
            assets.append({'name': want['name'], 'bytes': want['bytes'],
                           'sha256': want['sha256'], 'chunks': match['chunks']})
        require(len(m.get('assets', [])) == len(assets), 'Request asset set differs')
        master = next(a for a in assets if a['name'] == f"{row['slug']}.mp4")
        require(m.get('chunks') == master['chunks'],
                'Top-level master chunks differ from asset descriptors')
        auth = row.get('authorization')
        if auth:
            require(m.get('authorization_path') == auth['path']
                    and SHA256_RE.fullmatch(str(m.get('authorization_sha256', ''))),
                    'Missing exact owner authorization binding')
            if Path(auth['path']).is_file():
                require(sha256_file(auth['path']) == m['authorization_sha256'],
                        'Owner authorization file changed')
                _check_authorization(row, json_read(auth['path']))
    else:
        _check_chunks(m.get('chunks', []), identity['bytes'])
        assets = [{'name': f"{row['slug']}.mp4", 'bytes': identity['bytes'],
                   'sha256': identity['sha256'], 'chunks': m['chunks']}]
    return {'slug': row['slug'], 'date': m.get('date', row.get('date')),
            'assets': assets, 'request': m}


def _check_authorization(row, auth):
    want = row['authorization']
    size, digest = row['identity']['bytes'], row['identity']['sha256']
    require((auth.get('film_bytes'), auth.get('film_sha256')) == (size, digest),
            'Owner instruction is not bound to this film')
    if 'unresolved' in want:
        require(auth.get('unresolved_occurrences') == want['unresolved'],
                'Owner authorization must preserve pronunciation uncertainty')
    if 'pronunciation_status' in want:
        require(auth.get('pronunciation_status') == want['pronunciation_status'],
                'Owner authorization pronunciation status differs')
    require(auth.get('human_listening_claimed') is False,
            'Owner authorization must not claim a human listening pass')
    require(bool(auth.get('user_instruction')), 'Owner instruction missing')


# ---------------------------------------------------------------- validators
def validate_previous_publication(row):
    """andreeva's revision guard, data-driven: the immutable historical
    delivery record must be present and identical, and the ledger must
    equal it. The pinned ledger carries one sent attempt per past
    publication (exactly one for a first revision); its last attempt is
    the previous publication this revision succeeds."""
    cfg = row['previous_publication']
    path = Path(cfg['path'])
    require(sha256_file(path) == cfg['sha256'], 'Previous-publication baseline changed')
    baseline = json_read(path)
    ledger = baseline.get('previous_ledger', {})
    pushed = baseline.get('previous_pushed', {})
    render = baseline.get('previous_render', {})
    slug = row['slug']
    attempts = ledger.get('attempts')
    require(baseline.get('schema') == 'tennislive.reel-revision-baseline.v1'
            and baseline.get('revision') == row['revision']
            and baseline.get('historical_evidence_only') is True
            and baseline.get('user_request') == cfg['user_request']
            and ledger.get('slug') == slug and ledger.get('channel') == 'pushplus'
            and isinstance(attempts, list) and len(attempts) >= 1
            and all(a.get('status') == 'sent' for a in attempts),
            'Invalid exact previous-publication baseline')
    attempt = attempts[-1]
    require(attempt.get('key') == f'pushplus:reel:{slug}:{cfg["film"]}'
            and attempt.get('fingerprint') == cfg['film']
            and attempt.get('status') == 'sent'
            and attempt.get('pushplus_receipt') == cfg['receipt']
            and pushed.get('pushplus_receipt') == cfg['receipt']
            and pushed.get('message_url') == f'https://www.pushplus.plus/shortMessage/{cfg["receipt"]}'
            and render.get('film_sha256') == cfg['film'],
            'Previous sent film/receipt identity differs')
    on_disk = ledger_of(row)
    require(on_disk.exists() and json_read(on_disk) == ledger,
            'Delivery ledger differs from the pinned previous publication')
    return baseline


def validate_full_frame_spec(row, spec_path):
    """andreeva's full-frame-v2 spec guard, data-driven from spec_checks."""
    checks = row['spec_checks']
    spec = json_read(spec_path)
    segments = spec.get('segments', [])
    videos = [(i, s) for i, s in enumerate(segments) if 'start' in s or 'end' in s]
    plan = [tuple([i, s.get('source'), s.get('start'), s.get('end')]) for i, s in videos]
    want_plan = [tuple(x) for x in checks['source_plan']]
    cards = [(i, s.get('seconds')) for i, s in enumerate(segments) if 'title_card' in s]
    require(plan == want_plan and cards == [tuple(x) for x in checks['cards']]
            and spec.get('sources') == checks['sources']
            and spec.get('track') is False and spec.get('outro') is False
            and 'source_scorebox' not in spec,
            'Full-frame-v2 source coverage/cards changed')
    for i, segment in videos:
        require(segment.get('fit') == 'crop' and segment.get('cx') == 0.5
                and segment.get('track') is False
                and not any(k in segment for k in
                            ('crop_track', 'contain_keep', 'image', 'stat_card', 'title_card')),
                f'Full-frame-v2 requires fixed center crop: segment {i}')
    try:
        from tennislive.video.crop_policy import require_fixed_center, require_reel_center
        require_fixed_center(spec, where='full-frame-v2')
        require_reel_center(spec)
    except ImportError:
        pass  # crop_policy is an optional native chain member off-runner


def check_no_prior_delivery(row, outdir):
    tracked = subprocess.check_output(['git', 'ls-files'], text=True).splitlines()
    require(not any(p.endswith(f"/{row['column']}/{row['slug']}/pushed.json") for p in tracked)
            and not (outdir / 'pushed.json').exists()
            and not ledger_of(row).exists(),
            'Existing delivery record: inspect it before importing; never overwrite it')


def _tracked_json(path):
    """JSON content of a tracked file: the working-tree copy when present,
    else the HEAD blob (sparse checkouts keep output/ off disk)."""
    path = Path(path)
    if path.is_file():
        return json.loads(path.read_text(encoding='utf-8'))
    raw = subprocess.check_output(['git', 'show', f'HEAD:{path.as_posix()}'],
                                  text=True)
    return json.loads(raw)


def check_revision_delivery_state(row, outdir, baseline):
    """Revision imports: the repository's delivery state must be *exactly*
    the pinned previous publication — nothing more, nothing drifted.

    validate_previous_publication (run as a validator before this check)
    already proved the on-disk ledger equals the baseline's previous_ledger.
    This check adds the marker half and the identity half: the tracked
    pushed.json must be the baseline's previous_pushed verbatim, it must be
    the slug's only delivery marker, and the row must pin a *different*
    film than the one already sent (same bytes = a re-import, not a
    revision, and stays blocked)."""
    require('previous_publication' in row
            and 'previous-publication' in row.get('validators', []),
            'Revision declared without a pinned previous-publication baseline')
    require(row['identity']['sha256'] != row['previous_publication']['film'],
            'Revision pins the same film as the previous publication')
    suffix = f"/{row['column']}/{row['slug']}/pushed.json"
    tracked = subprocess.check_output(['git', 'ls-files'], text=True).splitlines()
    markers = sorted(p for p in tracked if p.endswith(suffix))
    require(markers == [(outdir / 'pushed.json').as_posix()],
            'Revision expects exactly the previous publication marker tracked')
    require(_tracked_json(outdir / 'pushed.json') == baseline.get('previous_pushed'),
            'Tracked pushed.json differs from the pinned previous publication')
    return baseline


def check_delivery_state(row, outdir, baseline=None):
    """The delivery-record gate, dispatched on the row's declaration:
    a declared revision goes through the pinned-baseline check; every
    other row keeps the original no-prior-delivery abort."""
    if row.get('revision'):
        require(baseline is not None,
                'Revision row did not run the previous-publication validator')
        return check_revision_delivery_state(row, outdir, baseline)
    check_no_prior_delivery(row, outdir)
    return None


# ---------------------------------------------------------------- transfer
def download_chunk(c, cache):
    target = cache / c['sha']

    def valid(data):
        return len(data) == c['bytes'] and git_blob_sha(data) == c['sha']

    if target.exists() and valid(target.read_bytes()):
        return target
    token = os.environ['GH_TOKEN']
    error = None
    for attempt in range(3):
        try:
            response = requests.get(
                f'https://api.github.com/repos/{REPOSITORY}/git/blobs/{c["sha"]}',
                headers={'Authorization': f'Bearer {token}',
                         'Accept': 'application/vnd.github+json'},
                timeout=(15, 90))
            response.raise_for_status()
            data = base64.b64decode(response.json()['content'])
            if not valid(data):
                raise ValueError(f'Chunk integrity failure: {c["sha"]}')
            temporary = target.with_suffix('.part')
            temporary.write_bytes(data)
            temporary.replace(target)
            return target
        except (requests.RequestException, ValueError, KeyError) as exc:
            error = exc
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f'Could not restore chunk {c["sha"]}') from error


def restore_assets(manifest, cache, workers=6):
    """Download every chunk once (deduplicated by Git blob SHA, as in the
    pinned tools) and return {asset_name: [chunk paths]}."""
    unique = {}
    for asset in manifest['assets']:
        for c in asset['chunks']:
            if c['sha'] in unique and unique[c['sha']] != c:
                raise ValueError('Conflicting descriptors for one Git blob')
            unique[c['sha']] = c
    cache.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lambda c: download_chunk(c, cache), unique.values()))
    return {a['name']: [cache / c['sha'] for c in a['chunks']] for a in manifest['assets']}


def assemble_file(paths, target, want_bytes, want_sha):
    if Path(target).exists():
        require(Path(target).stat().st_size == want_bytes
                and sha256_file(target) == want_sha,
                f'Existing file differs from pinned identity: {target}')
        return
    temporary = Path(str(target) + '.part')
    digest = hashlib.sha256()
    with temporary.open('wb') as stream:
        for p in paths:
            data = Path(p).read_bytes()
            digest.update(data)
            stream.write(data)
    require(temporary.stat().st_size == want_bytes and digest.hexdigest() == want_sha,
            f'Assembled bytes differ from pinned identity: {target}')
    temporary.replace(target)


def probe_canvas(film, want=(1080, 1440)):
    probe = json.loads(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
         'stream=width,height', '-of', 'json', str(film)], text=True))
    got = (probe['streams'][0]['width'], probe['streams'][0]['height'])
    require(got == want, f'Imported film canvas changed: {got} != {want}')


# ---------------------------------------------------------------- evidence
def pinned(path, expected):
    require(sha256_file(path) == expected, f'Pinned native evidence changed: {path}')


def check_native_evidence(row, outdir, spec):
    """preserve-original QC: the pinned spec/QC/render-inputs chain must be
    internally consistent and unchanged (rna10 / pinned profiles)."""
    pins = row.get('pins', {})
    import render_inputs as ri
    if 'spec' in pins:
        pinned(spec, pins['spec'])
    if 'qc' in pins:
        pinned(outdir / 'qc_attestation.json', pins['qc'])
    if 'manifest' in pins:
        pinned(outdir / 'render_inputs.json', pins['manifest'])
    qc = json_read(outdir / 'qc_attestation.json')
    inputs = json_read(outdir / 'render_inputs.json')
    render_path = outdir / 'render.json'
    before = outdir / 'render.before-release.json'
    original = before if before.exists() else render_path
    if 'render' in pins:
        pinned(original, pins['render'])
        render, baseline = json_read(render_path), json_read(original)
        strip = ('video_url', 'video_bytes')
        require({k: v for k, v in render.items() if k not in strip}
                == {k: v for k, v in baseline.items() if k not in strip},
                'Native render metadata changed')
    identity = row['identity']
    require(qc.get('status') == 'pass' and qc.get('film_sha256') == identity['sha256']
            and qc.get('film_bytes') == identity['bytes'],
            'Native QC chain is inconsistent')
    if 'spec' in pins:
        require(qc.get('spec_sha256') == pins['spec'], 'QC/spec pin mismatch')
    if 'manifest' in pins:
        require(qc.get('render_inputs_sha256') == pins['manifest']
                and inputs.get('spec_sha256') == pins['spec'], 'Render-inputs chain mismatch')
    # This episode uses a third-party reference photograph. Keep only the
    # designed poster in the repository. Verify the original in the runner
    # against both the independent digest and the native render manifest.
    reference = None
    if row['slug'] == 'djokovic-musetti-six-kings-slam-2026-final':
        import urllib.request
        reference_path = Path('assets/reel') / row['slug'] / 'match.jpg'
        if not reference_path.exists():
            url = 'https://origin-imgresizer.eurosport.com/2026/12/30/image-1e1ff681-4da7-4bc4-90ce-7503a2b3716f-85-2560-1440.jpeg'
            require(json_read(spec)['cover']['portrait']['source_url'] == url,
                    'Unexpected cover reference URL')
            with urllib.request.urlopen(url, timeout=30) as response:
                photo = response.read(434317)
            import hashlib
            require(hashlib.sha256(photo).hexdigest() ==
                    '51dfb4af5393d4b0e8ab3473fc3149ae881bf04f88f0e257215410bd6927cea3',
                    'Cover reference changed')
            reference_path.parent.mkdir(parents=True, exist_ok=True)
            with reference_path.open('xb') as dest:
                reference = reference_path
                dest.write(photo)
    try:
        problems = (ri.spec_problems(spec.read_bytes(), inputs)
                    + ri.asset_problems(spec.read_bytes(), inputs, Path.cwd()))
    finally:
        if reference is not None:
            reference.unlink()
    require(not problems, f'Native spec/assets changed: {problems}')
    for name, expected in inputs['artifacts'].items():
        require(Path(name).name == name, 'Invalid native artifact name')
        pinned(outdir / name, expected)
    if 'audio' in pins:
        audio_path = Path('data/evidence') / row['slug'] / 'final-audio-review-manifest.json'
        if row.get('revision'):
            audio_path = Path('data/evidence') / row['slug'] / row['revision'] \
                / 'final-audio-review-manifest.json'
        audio = json_read(audio_path)
        want = row.get('authorization', {})
        if 'unresolved' in want:
            require(audio.get('unresolved_occurrences') == want['unresolved'],
                    'Audio evidence uncertainty count changed')
        if 'pronunciation_status' in want:
            require(audio.get('pronunciation_status') == want['pronunciation_status'],
                    'Audio evidence pronunciation status changed')
        require(audio.get('human_listening_claimed') is False,
                'Audio evidence must not claim a human listening pass')
    return qc


def check_evidence_manifest(row, source):
    """interview-evidence: evidence-manifest.json pins every adjacent file."""
    proof = source / 'evidence-manifest.json'
    require(sha256_file(proof) == row['pins']['evidence_manifest'],
            'Pinned original evidence manifest changed')
    evidence = json_read(proof)
    for name, expected in evidence['files'].items():
        require(Path(name).name == name
                and sha256_file(source / name) == expected,
                f'Original evidence changed: {name}')
    return evidence


# ---------------------------------------------------------------- plan
def plan(row, stage, request_path):
    """The full resolved execution plan as data. --dry-run prints this and
    the offline validation result instead of touching the network."""
    manifest = validate_manifest(row, request_path)
    date = manifest['date']
    tag = tag_of(row)
    steps = []
    if row['profile'] == 'release-only':
        steps = [
            ['restore-chunks', f"temp:{row['slug']}-release-import"],
            ['assemble', f"{row['slug']}.mp4"],
            ['ffprobe', f"canvas/fps/duration vs registry probe {row.get('probe')}"],
            ['release-verify', f'tag {tag} must already exist (create=false)'],
            ['remote-get-verify', tag],
            ['write-proof', '<--proof path>'],
        ]
        return {'slug': row['slug'], 'profile': row['profile'], 'stage': stage,
                'request': str(request_path), 'tag': tag, 'steps': steps,
                'identity': row['identity']}
    outdir, spec = outdir_of(row, date), spec_of(row)
    if stage == 'assemble':
        steps.append(['validate-manifest', str(request_path)])
        for v in row.get('validators', []):
            steps.append([f'validator:{v}', row['slug']])
        steps.append(['check-revision-delivery-state' if row.get('revision')
                      else 'check-no-prior-delivery', str(ledger_of(row))])
        steps.append(['restore-chunks', str(cache_of(row))])
        for a in manifest['assets']:
            steps.append(['assemble-asset', f"{outdir}/{a['name']}"])
        if row['profile'] in ('simple', 'generic'):
            steps.append(['copy-adjacent', f"{request_path.parent} -> {outdir} + {spec}"])
        if row['qc'] == 'native-rerun':
            steps.append(['run', f"tools/push_reel.py --stage check --outdir {outdir} "
                                  f"--copy {spec.with_suffix('.xhs.txt')}"])
            landed = 'check_reel_landed.py' if row['column'] == 'reel' else 'check_interview_landed.py'
            steps.append(['run', f'tools/{landed} --slug {row["slug"]} ...'])
        elif row['qc'] == 'preserve-original':
            steps.append(['verify-pinned-evidence-chain', str(outdir)])
            steps.append(['ffprobe-canvas', f"{outdir}/{row['slug']}.mp4"])
            steps.append(['write', f'{outdir}/import-provenance.json'])
    elif stage == 'release':
        steps = [
            ['verify-local-assets', str(outdir)],
            ['release-create-if-absent', f"{tag} title={row['release'].get('title')!r}"],
            ['release-upload-missing', tag],
            ['remote-verify', f"{tag} mode={row['release'].get('verify')}"],
            ['update-render', f'{outdir}/render.json video_url/video_bytes'],
            ['run', f"tools/push_reel.py --stage page --outdir {outdir} "
                    f"--copy {spec.with_suffix('.xhs.txt')}"],
            ['build-push-html', f'{outdir}/push.html'],
        ]
        if row['release'].get('write_verification'):
            steps.insert(4, ['write', f'{outdir}/release-verification.json'])
    return {'slug': row['slug'], 'profile': row['profile'], 'column': row['column'],
            'stage': stage, 'request': str(request_path), 'date': date,
            'outdir': str(outdir), 'spec': str(spec), 'tag': tag,
            'assets': [{k: a[k] for k in ('name', 'bytes', 'sha256')} for a in manifest['assets']],
            'qc': row['qc'], 'steps': steps,
            'publish': row.get('publish')}


# ---------------------------------------------------------------- stages
def do_assemble(row, request_path):
    manifest = validate_manifest(row, request_path)
    date = manifest['date']
    outdir, spec = outdir_of(row, date), spec_of(row)
    source = request_path.parent
    baseline = None
    for v in row.get('validators', []):
        if v == 'previous-publication':
            baseline = validate_previous_publication(row)
        elif v == 'full-frame-spec':
            validate_full_frame_spec(row, spec)
    check_delivery_state(row, outdir, baseline)
    outdir.mkdir(parents=True, exist_ok=True)
    if baseline is not None:
        # Archive the previous publication's marker next to the new landing:
        # the publisher's --record will overwrite pushed.json at send time,
        # and the previous receipt must stay traceable in the outdir itself,
        # not only in the ledger and the baseline evidence file.
        json_write(outdir / 'previous-pushed.json', baseline['previous_pushed'])
    spec.parent.mkdir(parents=True, exist_ok=True)

    profile = row['profile']
    evidence = None
    if profile == 'interview-evidence':
        evidence = check_evidence_manifest(row, source)
    if profile in ('simple', 'evidence', 'generic'):
        for name in row.get('required_files', []):
            require((source / name).is_file(), f'Missing adjacent input: {source / name}')

    chunk_paths = restore_assets(manifest, cache_of(row))
    for asset in manifest['assets']:
        assemble_file(chunk_paths[asset['name']], outdir / asset['name'],
                      asset['bytes'], asset['sha256'])
    film = outdir / f"{row['slug']}.mp4"

    if profile in ('simple', 'evidence'):
        shutil.copyfile(source / 'spec.json', spec)
        shutil.copyfile(source / 'copy.txt', spec.with_suffix('.xhs.txt'))
        for name in row.get('copy_files', []):
            shutil.copyfile(source / name, outdir / name)
        if (source / 'subtitle_sources').is_dir():
            shutil.copytree(source / 'subtitle_sources',
                            outdir / 'subtitle_sources', dirs_exist_ok=True)
        for name in row.get('optional_files', []):
            if (source / name).is_file():
                shutil.copyfile(source / name, outdir / name)
    if profile == 'interview-evidence':
        shutil.copyfile(source / 'spec.json', spec)
        shutil.copyfile(source / 'copy.txt', spec.with_suffix('.xhs.txt'))
        for name in evidence['files']:
            if name not in ('spec.json', 'copy.txt'):
                shutil.copyfile(source / name, outdir / name)

    if row['qc'] == 'native-rerun':
        run(sys.executable, 'tools/push_reel.py', '--stage', 'check',
            '--outdir', str(outdir), '--copy', str(spec.with_suffix('.xhs.txt')),
            '--date', date)
        if row['column'] == 'reel':
            run(sys.executable, 'tools/check_reel_landed.py', '--slug', row['slug'],
                '--date', date, '--film', str(film), '--spec', str(spec))
        else:
            run(sys.executable, 'tools/audit_interview_cover.py', '--spec', str(spec),
                '--poster', str(outdir / 'poster.jpg'), '--out',
                str(outdir / 'cover_visual_attestation.json'),
                '--render-json', str(outdir / 'render.json'))
            run(sys.executable, 'tools/check_interview_landed.py', '--slug', row['slug'],
                '--film', str(film), '--write-attestation')
    elif row['qc'] == 'preserve-original':
        if profile == 'interview-evidence':
            qc = json_read(outdir / 'qc_attestation.json')
            require(qc.get('status') == 'pass'
                    and qc.get('film_sha256') == row['identity']['sha256'],
                    'Original native QC does not identify this master')
        else:
            check_native_evidence(row, outdir, spec)
        probe_canvas(film)
        json_write(outdir / 'import-provenance.json', {
            'film_sha256': row['identity']['sha256'],
            'film_bytes': row['identity']['bytes'],
            'qc_status': 'original-local-pass-preserved', 'new_audio_review': False,
            'profile': profile, 'message_sent_by_importer': False})
    print(f"Assembled and verified: {film}", flush=True)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
            stream.write(f"outdir={outdir}\nslug={row['slug']}\nspec={spec}\n"
                         f"column={row['column']}\n")


def _release_view(tag):
    result = subprocess.run(['gh', 'release', 'view', tag, '--json', 'assets,isDraft'],
                            text=True, capture_output=True)
    if result.returncode:
        return None
    data = json.loads(result.stdout)
    require(not data.get('isDraft'), 'Draft Release is not publicly downloadable')
    return data['assets']


def remote_verify(asset, name, want_bytes, want_sha, tag):
    require(asset.get('size') == want_bytes, f'Release metadata byte count differs: {name}')
    url = asset.get('browser_download_url') or asset.get('url')
    canonical = f'https://github.com/{REPOSITORY}/releases/download/{tag}/{name}'
    require(url == canonical, f'Unexpected Release download URL: {url}')
    for attempt in range(3):
        try:
            with requests.get(url, timeout=(15, 120), stream=True) as response:
                response.raise_for_status()
                digest, size = hashlib.sha256(), 0
                for block in response.iter_content(1024 * 1024):
                    digest.update(block)
                    size += len(block)
            break
        except requests.RequestException as exc:
            status = exc.response.status_code if exc.response is not None else None
            transient = isinstance(exc, (requests.ConnectionError, requests.Timeout)) \
                or status in (404, 429) or (status is not None and 500 <= status < 600)
            if not transient or attempt == 2:
                raise RuntimeError(f'Release GET failed for {name}; HTTP status {status}') from None
            time.sleep(3)
    require((size, digest.hexdigest()) == (want_bytes, want_sha),
            f'Remote asset differs; refusing overwrite: {name}')
    return {'name': name, 'url': url, 'bytes': size, 'sha256': digest.hexdigest(),
            'method': 'remote-streaming-GET'}


def do_release(row, request_path):
    manifest = validate_manifest(row, request_path)
    date = manifest['date']
    outdir, spec = outdir_of(row, date), spec_of(row)
    tag = tag_of(row)
    for asset in manifest['assets']:
        target = outdir / asset['name']
        require(target.exists() and target.stat().st_size == asset['bytes']
                and sha256_file(target) == asset['sha256'],
                f'Local asset differs from pinned identity: {target}')
    if row['qc'] == 'preserve-original' and row['profile'] != 'interview-evidence':
        check_native_evidence(row, outdir, spec)
    assets = _release_view(tag)
    if assets is None:
        require(row['release'].get('create', True),
                f'Release {tag} does not exist and this profile never creates one')
        run('gh', 'release', 'create', tag, '--title', row['release']['title'],
            '--notes', row['release']['notes'])
        assets = _release_view(tag)
    verified = []
    for asset in manifest['assets']:
        matches = [x for x in assets if x['name'] == asset['name']]
        require(len(matches) <= 1, f"Duplicate Release asset names: {asset['name']}")
        if not matches:
            run('gh', 'release', 'upload', tag, str(outdir / asset['name']))
            assets = _release_view(tag)
            matches = [x for x in assets if x['name'] == asset['name']]
        verified.append(remote_verify(matches[0], asset['name'],
                                      asset['bytes'], asset['sha256'], tag))
    master = next(v for v in verified if v['name'] == f"{row['slug']}.mp4")
    if row['release'].get('write_verification'):
        json_write(outdir / 'release-verification.json', {
            'video_url': master['url'], 'bytes': master['bytes'],
            'sha256': master['sha256'], 'method': 'remote-streaming-GET',
            'assets': verified, 'message_sent_by_importer': False})
    render_path = outdir / 'render.json'
    before = outdir / 'render.before-release.json'
    if 'render' in row.get('pins', {}) and not before.exists():
        pinned(render_path, row['pins']['render'])
        before.write_bytes(render_path.read_bytes())
    render = json_read(render_path)
    render.update(video_url=master['url'], video_bytes=master['bytes'])
    if row['column'] == 'interview':
        # Interview delivery binds the verified download to the exact QC record.
        qc_path = outdir / 'qc_attestation.json'
        require(json_read(qc_path)['film_sha256'] == master['sha256'],
                'Verified interview asset does not match native QC')
        render.update(release_asset_digest='sha256:' + master['sha256'],
                      qc_attestation_sha256=sha256_file(qc_path))
    json_write(render_path, render)
    run(sys.executable, 'tools/push_reel.py', '--stage', 'page',
        '--outdir', str(outdir), '--copy', str(spec.with_suffix('.xhs.txt')),
        '--date', date)
    module_spec = importlib.util.spec_from_file_location('native_push_reel', 'tools/push_reel.py')
    native = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(native)
    copy_path = spec.with_suffix('.xhs.txt')
    if hasattr(native, 'prepare_copy'):
        column, title, body = native.prepare_copy(copy_path, outdir, date=date)
    else:
        meta0 = native.push_meta(copy_path)
        column = native.column_of(copy_path)
        title = native.headline(outdir, column, meta0.get('matchup', ''),
                                meta0.get('score', ''), meta0.get('event', ''), meta0['summary'])
        body = native.copy_body_only(native.cut_at_tags(copy_path.read_text(encoding='utf-8')), title)
    meta = native.push_meta(copy_path)
    page = native.build_html(master['url'], native.copy_page_url(outdir),
                             meta.get('lead', ''), f'{title}\n\n{body}',
                             'poster.jpg', column, stat_card='stat_card.jpg' if row['column'] != 'interview' else '')
    (outdir / 'push.html').write_text(page, encoding='utf-8')
    print(f"Release verified and native pages ready: {master['url']}; no message sent.",
          flush=True)


def do_verify_release(row, request_path, proof_path):
    """release-only profiles: rebuild in temp, probe, verify the existing
    Release asset byte-for-byte, write proof. Never creates a Release,
    never lands output/, never sends."""
    manifest = validate_manifest(row, request_path)
    asset = manifest['assets'][0]
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY,
            'Unexpected destination repository')
    directory = Path(os.environ.get('RUNNER_TEMP', '.')) / f"{row['slug']}-release-import"
    chunk_paths = restore_assets(manifest, directory)
    film = directory / asset['name']
    assemble_file(chunk_paths[asset['name']], film, asset['bytes'], asset['sha256'])
    probe = json.loads(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json',
         str(film)], text=True))
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    want = row['probe']
    require((video['width'], video['height']) == (want['width'], want['height'])
            and video['avg_frame_rate'] == want['fps'], 'Canvas/frame rate differs')
    if want.get('duration') is not None:
        require(abs(float(probe['format']['duration']) - want['duration']) <= .08,
                'Movie duration differs')
    tag = tag_of(row)
    token = os.environ['GH_TOKEN']
    headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
               'X-GitHub-Api-Version': '2022-11-28'}
    endpoint = f'https://api.github.com/repos/{REPOSITORY}/releases/tags/{tag}'
    response = requests.get(endpoint, headers=headers, timeout=30)
    response.raise_for_status()
    release = response.json()
    require(not release.get('draft') and release.get('tag_name') == tag,
            'Expected existing public Release')
    found = next((a for a in release['assets'] if a['name'] == asset['name']), None)
    if found is None:
        run('gh', 'release', 'upload', tag, str(film), '--repo', REPOSITORY)
        response = requests.get(endpoint, headers=headers, timeout=30)
        response.raise_for_status()
        found = next(a for a in response.json()['assets'] if a['name'] == asset['name'])
    require(found['size'] == asset['bytes']
            and found.get('digest') == f"sha256:{asset['sha256']}",
            'Release asset metadata differs; no clobber attempted')
    verified = remote_verify(found, asset['name'], asset['bytes'], asset['sha256'], tag)
    proof = {'slug': row['slug'], 'status': 'release_verified_not_wechat_published',
             'video_url': verified['url'], 'bytes': verified['bytes'],
             'sha256': verified['sha256'], 'asset_digest': found['digest'],
             'asset_id': found['id'],
             'method': 'reconstructed-transfer-objects-and-remote-streaming-GET',
             'verified_at': datetime.now(timezone.utc).isoformat(),
             'request_sha256': sha256_file(request_path),
             'movie_in_git_tree': False, 'wechat_sent': False,
             'run_url': f"https://github.com/{REPOSITORY}/actions/runs/"
                        f"{os.environ.get('GITHUB_RUN_ID', '')}"}
    proof_path.parent.mkdir(parents=True, exist_ok=True)
    json_write(proof_path, proof)
    print('Original master Release asset and remote bytes verified; no WeChat send.')


# ---------------------------------------------------------------- main
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['plan', 'assemble', 'release', 'verify-release'])
    parser.add_argument('--slug', required=True)
    parser.add_argument('--request', type=Path)
    parser.add_argument('--proof', type=Path)
    parser.add_argument('--registry', type=Path, default=REGISTRY)
    parser.add_argument('--dry-run', action='store_true',
                        help='offline validation + resolved plan only; no network, '
                             'no subprocess side effects')
    args = parser.parse_args()
    if os.environ.get('GITHUB_REPOSITORY', REPOSITORY) != REPOSITORY:
        raise SystemExit('This importer is scoped to robertyang87/tennislive')
    row = load_row(args.slug, args.registry)
    request_path = args.request or Path(row['request'])
    if args.stage == 'plan' or args.dry_run:
        stage = 'assemble' if args.stage == 'plan' else args.stage
        print(json.dumps(plan(row, stage, request_path), ensure_ascii=False, indent=2))
        if args.stage == 'verify-release':
            print(json.dumps(plan(row, 'verify-release', request_path),
                             ensure_ascii=False, indent=2))
        return
    if args.stage == 'assemble':
        do_assemble(row, request_path)
    elif args.stage == 'release':
        do_release(row, request_path)
    elif args.stage == 'verify-release':
        require(args.proof is not None, '--proof is required for verify-release')
        do_verify_release(row, request_path, args.proof)


if __name__ == '__main__':
    main()
