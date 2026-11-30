#!/usr/bin/env python3
"""Validate one added production request and dispatch its fixed workflow.

This is deliberately a narrow bridge from a reviewed file on ``main`` to
``workflow_dispatch``.  The queue file is discovered from the push diff rather
than accepted as an arbitrary path, and every field that reaches ``gh`` is
validated before the first run is dispatched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUEUE_DIR = Path("data/reel-dispatch-queue")
QUEUE_KEYS = frozenset({"version", "mode", "ref", "expected_date", "slugs"})
MODES = frozenset({"render", "push", "preview"})
SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
SHA_RE = re.compile(r"[0-9a-f]{40}\Z")
BEIJING_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")
MAX_SLUGS = 8
MAX_SLUG_LENGTH = 80
MAX_QUEUE_BYTES = 64 * 1024
DOWNLOAD_KEYS = frozenset({"version", "mode", "ref", "expected_date", "url"})
YOUTUBE_URL_RE = re.compile(r"https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}\Z")
DOWNLOAD_RECEIPT_DIR = Path("data/reel-source-dispatch-receipts")

Run = Callable[..., subprocess.CompletedProcess]


class QueueError(ValueError):
    """A queue file or its triggering push does not meet the dispatch contract."""


@dataclass(frozen=True)
class QueueRequest:
    mode: str
    ref: str
    expected_date: str
    slugs: tuple[str, ...]


@dataclass(frozen=True)
class DownloadRequest:
    """One public YouTube source archive, never a render or publish request."""
    mode: str
    ref: str
    expected_date: str
    url: str

    @property
    def slugs(self) -> tuple[str, ...]:
        return ()


def validate_download(request: DownloadRequest, *, today: date | None = None) -> None:
    if request.mode != "download" or request.ref != "main":
        raise QueueError("download requests are fixed to mode=download and ref=main")
    if request.expected_date != (today or beijing_today()).isoformat():
        raise QueueError("download expected_date must equal the current Beijing date")
    if not isinstance(request.url, str) or not YOUTUBE_URL_RE.fullmatch(request.url):
        raise QueueError("download url must be exactly https://www.youtube.com/watch?v=<11-character video ID>")


def beijing_today(now: datetime | None = None) -> date:
    """Return the calendar date at UTC+08:00, independent of runner locale."""
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise QueueError("beijing_today() requires a timezone-aware datetime")
    return instant.astimezone(BEIJING_TZ).date()


def _queue_path(path: str | Path, repo_root: Path) -> tuple[Path, Path]:
    relative = Path(path)
    if relative.is_absolute() or relative.parent != QUEUE_DIR:
        raise QueueError(
            f"queue file must be directly under {QUEUE_DIR}/: {relative}"
        )
    if relative.suffix != ".json" or relative.name in {".json", "..json"}:
        raise QueueError(f"queue file must have a non-empty .json name: {relative}")

    full = repo_root / relative
    try:
        info = full.lstat()
    except OSError as exc:
        raise QueueError(f"queue file is not readable: {relative}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise QueueError(f"queue file must be a regular file, not a symlink: {relative}")
    if info.st_size > MAX_QUEUE_BYTES:
        raise QueueError(
            f"queue file is too large ({info.st_size} bytes; max {MAX_QUEUE_BYTES})"
        )
    return relative, full


def _read_json(path: Path, *, label: str) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise QueueError(f"cannot read {label} JSON {path}: {exc}") from exc


def load_queue(
    path: str | Path,
    *,
    repo_root: Path = ROOT,
    today: date | None = None,
) -> QueueRequest | DownloadRequest:
    """Validate a source-only v2 request or the existing v1 reel/spec contract."""
    relative, full = _queue_path(path, repo_root)
    payload = _read_json(full, label="queue")
    if not isinstance(payload, dict):
        raise QueueError(f"queue payload must be a JSON object: {relative}")

    # Version 1 keeps production render/publish and adds a non-publishing preview.
    # Version 2 is
    # deliberately source-only and accepts neither slugs nor workflow names.
    if payload.get("mode") == "download":
        if set(payload) != DOWNLOAD_KEYS:
            raise QueueError("download queue keys must be exactly version, mode, ref, expected_date, url")
        if type(payload["version"]) is not int or payload["version"] != 2:
            raise QueueError("download queue version must be the integer 2")
        request = DownloadRequest(payload["mode"], payload["ref"],
                                  payload["expected_date"], payload["url"])
        validate_download(request, today=today)
        return request

    keys = set(payload)
    missing = sorted(QUEUE_KEYS - keys)
    extra = sorted(keys - QUEUE_KEYS)
    if missing or extra:
        raise QueueError(f"queue keys mismatch; missing={missing}, extra={extra}")

    if type(payload["version"]) is not int or payload["version"] != 1:
        raise QueueError("queue version must be the integer 1")

    mode = payload["mode"]
    if not isinstance(mode, str) or mode not in MODES:
        raise QueueError(f"mode must be one of {sorted(MODES)}")

    ref = payload["ref"]
    if ref != "main":
        raise QueueError("ref is fixed to 'main'")

    expected_date = payload["expected_date"]
    current_date = (today or beijing_today()).isoformat()
    if not isinstance(expected_date, str) or expected_date != current_date:
        raise QueueError(
            f"expected_date must equal the current Beijing date {current_date}"
        )

    raw_slugs = payload["slugs"]
    if not isinstance(raw_slugs, list) or not 1 <= len(raw_slugs) <= MAX_SLUGS:
        raise QueueError(f"slugs must be a non-empty list of at most {MAX_SLUGS}")

    slugs: list[str] = []
    for slug in raw_slugs:
        if (
            not isinstance(slug, str)
            or len(slug) > MAX_SLUG_LENGTH
            or SLUG_RE.fullmatch(slug) is None
        ):
            raise QueueError(
                "each slug must match [a-z0-9]+(?:-[a-z0-9]+)* "
                f"and be at most {MAX_SLUG_LENGTH} characters: {slug!r}"
            )
        slugs.append(slug)
    if len(set(slugs)) != len(slugs):
        raise QueueError("slugs must be unique")
    if mode == "push" and len(slugs) != 1:
        raise QueueError(
            "push queues must contain exactly one slug so publishing stays serial"
        )

    for slug in slugs:
        spec_path = repo_root / "specs" / "reels" / f"{slug}.json"
        copy_path = repo_root / "specs" / "reels" / f"{slug}.xhs.txt"
        if not spec_path.is_file():
            raise QueueError(f"missing reel spec: {spec_path.relative_to(repo_root)}")
        if not copy_path.is_file():
            raise QueueError(f"missing reel copy: {copy_path.relative_to(repo_root)}")
        spec_payload = _read_json(spec_path, label="reel spec")
        if not isinstance(spec_payload, dict) or spec_payload.get("slug") != slug:
            got = spec_payload.get("slug") if isinstance(spec_payload, dict) else None
            raise QueueError(
                f"spec slug mismatch for {spec_path.relative_to(repo_root)}: {got!r}"
            )
        if mode == "preview":
            push_config = spec_payload.get("push")
            if not isinstance(push_config, dict) or push_config.get("auto") is not False:
                raise QueueError(
                    f"preview requires push.auto to be exactly false: {slug}"
                )
            why = push_config.get("_no_auto_why")
            if (not isinstance(why, str)
                    or len("".join(why.split())) < 8
                    or re.search(r"\b(?:TODO|TBD|FIXME)\b", why, re.IGNORECASE)):
                raise QueueError(
                    f"preview requires a meaningful push._no_auto_why "
                    f"(at least 8 non-whitespace characters, no TODO/TBD/FIXME): {slug}"
                )

    return QueueRequest(
        mode=mode,
        ref=ref,
        expected_date=expected_date,
        slugs=tuple(slugs),
    )


def discover_queue_file(
    before: str,
    after: str,
    *,
    repo_root: Path = ROOT,
    run: Run = subprocess.run,
) -> Path:
    """Require exactly one queue-path change in the push, and require it be added."""
    for label, value in (("before", before), ("after", after)):
        if SHA_RE.fullmatch(value) is None or value == "0" * 40:
            raise QueueError(f"{label} must be a non-zero 40-character commit SHA")

    command = [
        "git",
        "diff",
        "--name-status",
        "-z",
        "--no-renames",
        before,
        after,
        "--",
        ":(glob)data/reel-dispatch-queue/*.json",
    ]
    result = run(
        command,
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
        shell=False,
    )
    fields = result.stdout.split("\0")
    if fields and fields[-1] == "":
        fields.pop()
    if len(fields) != 2 or fields[0] != "A":
        changes = [
            f"{fields[index]} {fields[index + 1]}"
            for index in range(0, len(fields) - 1, 2)
        ]
        raise QueueError(
            "a push must add exactly one queue JSON and make no other queue-file "
            f"changes; found {changes or 'none'}"
        )
    return Path(fields[1])


def verify_event_inputs(queue_file: Path, request: QueueRequest | DownloadRequest, after: str,
                        *, repo_root: Path = ROOT, run: Run = subprocess.run) -> None:
    """Latest-main checkout may contain receipts, but must not change event authority."""
    paths = [queue_file]
    for slug in request.slugs:
        paths.extend((Path("specs/reels") / f"{slug}.json",
                      Path("specs/reels") / f"{slug}.xhs.txt"))
    for path in paths:
        try:
            original = run(["git", "show", f"{after}:{path.as_posix()}"],
                           cwd=repo_root, check=True, capture_output=True, shell=False).stdout
            current = (repo_root / path).read_bytes()
        except (OSError, subprocess.CalledProcessError) as exc:
            raise QueueError(f"cannot verify original event input {path}: {exc}") from exc
        if original != current:
            raise QueueError(f"input changed since triggering event: {path}; submit a new reviewed queue")


def dispatch(
    request: QueueRequest,
    *,
    run: Run = subprocess.run,
    now: datetime | None = None,
    push: bool = True,
) -> None:
    """Dispatch parallel production renders or one fail-closed publish run.

    Production render requests carry ``push=true``.  ``match-reel`` still groups the
    expensive render phase by slug, then dispatches a separate push-only run after L2
    QC and artifact commit; only that irreversible publish phase is globally serial.
    """
    if request.mode == "push" and len(request.slugs) != 1:
        raise QueueError(
            "push queues must contain exactly one slug so publishing stays serial"
        )
    # 账号所有者：质检通过就推，不再等待第二份人工 push 队列。render 和 push
    # 都传 true；match-reel 自己把重渲（并行）与发送（串行）拆成两趟。
    push_value = "true" if push else "false"
    # One batch gets one clock edge. Different slugs render in parallel, so each one
    # is measured from the same moment the reviewed production queue was accepted.
    received_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    for slug in request.slugs:
        command = [
            "gh",
            "workflow",
            "run",
            "match-reel.yml",
            "--ref",
            request.ref,
            "-f",
            f"slug={slug}",
            "-f",
            f"mode={request.mode}",
            "-f",
            f"push={push_value}",
            "-f",
            f"received_at={received_at}",
        ]
        print(f"[dispatch] match-reel {request.mode} {slug} push={push_value}")
        run(command, check=True, shell=False)


def dispatch_download(request: DownloadRequest, *, origin: str, repo_root: Path = ROOT,
                      run: Run = subprocess.run, checkpoint=None,
                      today: date | None = None) -> Path:
    """Persist a reservation before API submission; never replay an uncertain call.

    An accepted receipt means API acceptance only, not successful acquisition.
    A crash while reserved must be investigated or followed by a new reviewed
    request, rather than automatically submitting the same call twice.
    """
    validate_download(request, today=today)
    payload = {"mode": request.mode, "ref": request.ref,
               "expected_date": request.expected_date, "url": request.url}
    identity = hashlib.sha256(json.dumps({"origin": origin, "request": payload},
                                        sort_keys=True).encode()).hexdigest()
    path = repo_root / DOWNLOAD_RECEIPT_DIR / f"{identity}.json"
    if checkpoint is None:
        from reel_dispatch_outbox import persist
        checkpoint = lambda p: persist(p, root=repo_root)
    if path.exists():
        record = _read_json(path, label="download receipt")
        if (not isinstance(record, dict) or record.get("request") != payload
                or record.get("origin") != origin or record.get("version") != 1):
            raise QueueError("download receipt identity mismatch")
        if record.get("status") == "accepted":
            print("[download] API submission already accepted; not resubmitting")
            return path
        raise QueueError("download submission was reserved or failed; investigate its run before a new reviewed request")
    record = {"version": 1, "origin": origin, "request": payload,
              "status": "reserved", "reserved_at": datetime.now(timezone.utc).isoformat()}
    path.parent.mkdir(parents=True, exist_ok=True)

    def save():
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(path)
        checkpoint(path)

    save()
    command = ["gh", "workflow", "run", "fetch-media.yml", "--ref", "main",
               "-f", "mode=download", "-f", f"url={request.url}"]
    try:
        run(command, check=True, shell=False)
    except (subprocess.CalledProcessError, OSError):
        record["status"] = "failed"
        record["failed_at"] = datetime.now(timezone.utc).isoformat()
        save()
        raise
    record["status"] = "accepted"
    record["accepted_at"] = datetime.now(timezone.utc).isoformat()
    save()
    return path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--before", required=True, help="github.event.before commit SHA")
    parser.add_argument("--after", required=True, help="github.sha commit SHA")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        queue_file = discover_queue_file(args.before, args.after)
        request = load_queue(queue_file)
        verify_event_inputs(queue_file, request, args.after)
        if isinstance(request, DownloadRequest):
            dispatch_download(request, origin=f"queue/{args.after}/{queue_file}")
            return 0
        from reel_dispatch_outbox import drain, enqueue, persist

        # Preview is a queue-only intent, not another workflow or render path.
        # The formal spec also disables push.auto above, because match-reel can
        # fan out a publish run even when its form input is push=false.
        preview = request.mode == "preview"
        if preview:
            request = QueueRequest("render", request.ref, request.expected_date,
                                   request.slugs)
        intent = enqueue(request, origin=f"queue/{args.after}/{queue_file}",
                         push=not preview)
        # Persist intent before API calls, receipts after each accepted slug.
        persist(intent)
        if drain(intent):
            return 1
    except QueueError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"::error::command failed with exit code {exc.returncode}", file=sys.stderr)
        return exc.returncode or 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
