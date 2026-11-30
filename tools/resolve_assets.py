#!/usr/bin/env python3
"""温/冷层资源解析（docs/system/05 §2 的统一实现，各消费者共用）。

spec 与代码只认 manifest 里的条目 id，字节按条目 uri 取，顺序固定：

1. 本地缓存（按 sha256 命名）命中且验哈希 → 直接用；
2. 未命中按 uri 取：``repo://`` 读仓内文件、``release://`` 下载
   GitHub Release 资产、``local-archive://`` 读本机归档目录；
3. 失败即抛 :class:`AssetError` 点名（条目 id / uri / 期望 sha256 /
   缓存落点），**不许静默回退到任何旧文件**——迁移件的仓内老路径
   已随字节离仓切断，回退只会拿到空或错版（05 §2「失败即红」）。
   冷层条目对够不到本地磁盘的消费者（云端 agent）就是不可达，
   报错写明这是分层设计、不是故障，别让调用方去「重试找文件」。

缓存目录约定：环境变量 ``TENNISLIVE_ASSET_CACHE`` 优先，默认
``~/.cache/tennislive-assets/``。**不许放仓内**——缓存里全是大字节，
落仓会把体积闸（tests/test_repo_hygiene.py）重新顶红。缓存内文件名
= ``<sha256><原扩展名>``：同哈希即同字节，跨集共用一份，验哈希即
验身份，不需要再按集分目录。

本机归档目录（冷层）约定：环境变量 ``TENNISLIVE_LOCAL_ARCHIVE``
指向归档根，``local-archive://<relpath>`` 即该根下的相对路径；
未配置或文件不在 → AssetError 点名报不可达。

CLI：
    python3 tools/resolve_assets.py manifests/reels/<slug>.json <id> [id...]
    python3 tools/resolve_assets.py --verify manifests/reels/<slug>.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

GITHUB_REPO = "robertyang87/tennislive"  # 与仓内既有 Release 引用口径一致
RELEASE_URL = "https://github.com/" + GITHUB_REPO + "/releases/download/{tag}/{name}"


class AssetError(RuntimeError):
    """资源解析失败：消息必须点名条目、uri、期望哈希与落点，不许含糊。"""


def cache_dir() -> Path:
    env = os.environ.get("TENNISLIVE_ASSET_CACHE")
    return Path(env).expanduser() if env else Path.home() / ".cache" / "tennislive-assets"


def local_archive_root() -> Path | None:
    env = os.environ.get("TENNISLIVE_LOCAL_ARCHIVE")
    return Path(env).expanduser() if env else None


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path: Path) -> dict:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AssetError(f"manifest 读不了：{path}（{exc}）") from exc
    if manifest.get("schema") != 1 or not isinstance(manifest.get("items"), list):
        raise AssetError(f"manifest 形态不对（须 schema=1 且 items 为列表）：{path}")
    return manifest


def manifest_items(manifest: dict) -> dict[str, dict]:
    items: dict[str, dict] = {}
    for item in manifest["items"]:
        item_id = item.get("id")
        if not item_id or item_id in items:
            raise AssetError(f"manifest 条目 id 缺失或重复：{item_id!r}")
        if not item.get("sha256") or not item.get("uri"):
            raise AssetError(f"manifest 条目 {item_id} 缺 sha256/uri（05 §2：无哈希不许登记）")
        items[item_id] = item
    return items


def _cache_path(item: dict) -> Path:
    suffix = Path(item["uri"].rsplit("/", 1)[-1]).suffix
    return cache_dir() / f"{item['sha256']}{suffix}"


def _fail(item: dict, why: str) -> AssetError:
    return AssetError(
        f"素材解析失败：id={item['id']} uri={item['uri']} "
        f"期望 sha256={item['sha256']}（{item.get('bytes')} 字节），{why}。"
        f"缓存目录：{cache_dir()}（可用 TENNISLIVE_ASSET_CACHE 改）")


def _download_release(item: dict, tag: str, name: str, dest: Path) -> None:
    url = RELEASE_URL.format(tag=tag, name=name)
    req = urllib.request.Request(url, headers={"User-Agent": "tennislive-resolve-assets"})
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as fh:
            while chunk := resp.read(1024 * 1024):
                fh.write(chunk)
    except Exception as exc:  # 下载失败即红，点名报出 url 与落点
        tmp.unlink(missing_ok=True)
        raise _fail(item, f"Release 下载失败：{url}（{exc}），未落盘到 {dest}") from exc
    tmp.replace(dest)


def resolve_item(item: dict, repo_root: Path | None = None) -> Path:
    """把一个 manifest 条目解析成本地文件路径（取用前必验 sha256）。"""
    uri = item["uri"]
    want = item["sha256"]
    if uri.startswith("repo://"):
        root = repo_root or Path(__file__).resolve().parents[1]
        path = root / uri[len("repo://"):]
        if not path.is_file():
            raise _fail(item, f"仓内文件不存在：{path}")
        if sha256_of(path) != want:
            raise _fail(item, f"仓内文件哈希不符：{path}")
        return path
    if uri.startswith("local-archive://"):
        root = local_archive_root()
        if root is None:
            raise _fail(item, "冷层条目只在本机归档（local-archive），本机未配置 "
                              "TENNISLIVE_LOCAL_ARCHIVE——云端消费者不可达属分层设计（05 §3），"
                              "要重做该集先按 05 §3.3 把字节回传成 Release 包")
        path = root / uri[len("local-archive://"):]
        if not path.is_file():
            raise _fail(item, f"本机归档里没有这件：{path}")
        if sha256_of(path) != want:
            raise _fail(item, f"本机归档文件哈希不符：{path}")
        return path
    if uri.startswith("release://"):
        dest = _cache_path(item)
        if dest.is_file():
            if sha256_of(dest) == want:
                return dest
            dest.unlink()  # 哈希不符的缓存不许用，删掉走下载重取
        tag, _, name = uri[len("release://"):].partition("/")
        if not tag or not name:
            raise _fail(item, "release:// uri 形态不对（须 release://<tag>/<文件名>）")
        try:
            _download_release(item, tag, name, dest)
        except AssetError:
            raise
        except Exception as exc:  # 下载层任何失败都收敛成点名 AssetError
            raise _fail(item, f"Release 下载失败（{exc}），未落盘到 {dest}") from exc
        if sha256_of(dest) != want:
            dest.unlink(missing_ok=True)
            raise _fail(item, f"下载到 {dest} 的字节哈希不符，已删除")
        return dest
    raise _fail(item, "未知 uri 协议（只认 repo:// / release:// / local-archive://）")


def resolve_id(manifest: dict, item_id: str, repo_root: Path | None = None) -> Path:
    items = manifest_items(manifest)
    if item_id not in items:
        raise AssetError(
            f"manifest 里没有条目 {item_id!r}（{manifest.get('episode')} 现有："
            f"{sorted(items)}）")
    return resolve_item(items[item_id], repo_root=repo_root)


def resolve_spec_values(spec: dict, manifest: dict, repo_root: Path | None = None) -> int:
    """把 spec 里写成 manifest id 的字符串值原地换成本地文件路径，返回替换数。

    只认「值与条目 id 逐字相等」，其余值（仓内路径、URL、旁白文本）一律
    不碰——未迁移的集与未迁移的字段走老路径，不受影响。
    """
    items = manifest_items(manifest)
    replaced = 0

    def walk(node):
        nonlocal replaced
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, str) and value in items:
                    node[key] = str(resolve_item(items[value], repo_root=repo_root))
                    replaced += 1
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(spec)
    return replaced


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按 manifest id 解析温/冷层素材为本地路径")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("ids", nargs="*", help="条目 id；省略且带 --verify 时全查")
    parser.add_argument("--verify", action="store_true", help="解析全部条目并逐件报 OK/FAIL")
    args = parser.parse_args(argv)
    manifest = load_manifest(args.manifest)
    if args.verify:
        bad = 0
        for item_id, item in sorted(manifest_items(manifest).items()):
            try:
                path = resolve_item(item)
                print(f"OK   {item_id} -> {path}")
            except AssetError as exc:
                bad += 1
                print(f"FAIL {exc}")
        return 1 if bad else 0
    if not args.ids:
        parser.error("给出条目 id，或用 --verify 全查")
    for item_id in args.ids:
        print(resolve_id(manifest, item_id))
    return 0


if __name__ == "__main__":
    sys.exit(main())
