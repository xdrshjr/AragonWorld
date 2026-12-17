"""为全部 GLB 生成内容指纹副本，并把指纹字段写入 assets/manifest.json。

用法：
  python scripts/fingerprint.py            # 生成/更新指纹副本与 manifest v2
  python scripts/fingerprint.py --check    # 只校验：缺失或指纹不匹配返回 1

设计约定（见 docs/plans/homepage-load-resilience/spec.md 4.4）：
- 源文件 `file` 字段保持不变；新增 `hash`（sha256 前 8 位）与 `url`（指纹副本相对路径）。
- 副本生成在原文件同目录，命名为 `<stem>.<hash>.glb`；重复执行结果不变。
- 指纹副本为生成物（.gitignore 忽略），manifest 的 hash/url 字段进入版本控制。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "assets" / "manifest.json"
HARBOR = "assets/interior/harbor.glb"
FINGERPRINT_TAG = "sha256-8"
HASHED = re.compile(r"\.[0-9a-f]{8}\.glb$")


def digest(path: Path) -> str:
    """返回文件内容的 sha256 十六进制摘要（完整 64 位）。"""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def fingerprint(path: Path) -> str:
    """返回 8 位内容指纹（sha256 前 8 位十六进制）。"""
    return digest(path)[:8]


def derive(file: str, short: str) -> str:
    """由源文件相对路径与指纹推导副本相对路径，例如 assets/x/cafe.<hash>.glb。"""
    source = Path(file)
    return str(source.with_name(f"{source.stem}.{short}{source.suffix}")).replace("\\", "/")


def collect(manifest: dict) -> list[tuple[str, str]]:
    """收集 49 个 GLB 的 (字段键, 源文件相对路径)。

    字段键：`assets:<id>`、`wardrobe`、`harbor`。
    """
    entries: list[tuple[str, str]] = []
    for key, asset in manifest["assets"].items():
        entries.append((f"assets:{key}", asset["file"]))
    entries.append(("wardrobe", manifest["wardrobe"]))
    entries.append(("harbor", HARBOR))
    return entries


def ensure_copy(source: Path, target: Path) -> bool:
    """若副本缺失或内容与源文件指纹不一致则写入；返回是否写入。"""
    if target.exists():
        if fingerprint(target) == fingerprint(source):
            return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return True


def prune(directory: Path, keep: set[Path]) -> list[Path]:
    """删除同目录下不再被引用的旧指纹副本，返回被删除路径列表。"""
    removed: list[Path] = []
    for old in directory.glob("*.glb"):
        if old in keep:
            continue
        if HASHED.search(old.name):
            old.unlink()
            removed.append(old)
    return removed


def apply(manifest: dict, entries: list[tuple[str, str]]) -> tuple[dict, int]:
    """写入 hash/url 等字段并生成指纹副本；返回 (新清单, 已是最新数量)。"""
    fresh = json.loads(json.dumps(manifest))
    keep: set[Path] = set()
    up_to_date = 0
    for key, file in entries:
        source = ROOT / file
        if not source.exists():
            raise SystemExit(f"fingerprint: 缺少源文件 {file}")
        short = fingerprint(source)
        url = derive(file, short)
        target = ROOT / url
        keep.add(target)
        if not ensure_copy(source, target):
            up_to_date += 1
        if key.startswith("assets:"):
            fresh["assets"][key.split(":", 1)[1]].update(hash=short, url=url)
        elif key == "wardrobe":
            fresh["wardrobe_url"] = url
        else:
            fresh.setdefault("interior", {})["harbor"] = {
                "file": file,
                "hash": short,
                "url": url,
            }
    for directory in {path.parent for path in keep}:
        prune(directory, keep)
    fresh["fingerprint"] = FINGERPRINT_TAG
    return fresh, up_to_date


def write_manifest(contents: dict) -> bool:
    """仅当内容变化时写回清单（保持 ensure_ascii=False, indent=2）。"""
    text = json.dumps(contents, ensure_ascii=False, indent=2) + "\n"
    if MANIFEST.exists() and MANIFEST.read_text(encoding="utf-8") == text:
        return False
    MANIFEST.write_text(text, encoding="utf-8")
    return True


def check(entries: list[tuple[str, str]], manifest: dict) -> int:
    """只校验清单字段、副本存在与内容指纹；返回进程退出码。"""
    problems: list[str] = []
    if manifest.get("fingerprint") != FINGERPRINT_TAG:
        problems.append('清单缺少或错误: fingerprint 应为 "sha256-8"')
    if not manifest.get("wardrobe_url"):
        problems.append("清单缺少 wardrobe_url")
    harbor = (manifest.get("interior") or {}).get("harbor") or {}
    if not harbor.get("url") or not harbor.get("hash"):
        problems.append("清单缺少 interior.harbor.url/hash")
    ok = 0
    for key, file in entries:
        source = ROOT / file
        if not source.exists():
            problems.append(f"缺少源文件 {file}")
            continue
        short = fingerprint(source)
        expected_url = derive(file, short)
        target = ROOT / expected_url
        if key.startswith("assets:"):
            record = manifest["assets"][key.split(":", 1)[1]]
            url, recorded = record.get("url"), record.get("hash")
        elif key == "wardrobe":
            url, recorded = manifest.get("wardrobe_url"), short
        else:
            url, recorded = harbor.get("url"), harbor.get("hash")
        if recorded != short:
            problems.append(f"指纹不一致 {file}: 清单 {recorded} != 实际 {short}")
        elif url != expected_url:
            problems.append(f"url 不一致 {file}: {url} != {expected_url}")
        elif not target.exists() or fingerprint(target) != short:
            problems.append(f"指纹副本缺失或损坏: {expected_url}")
        else:
            ok += 1
    if problems:
        for problem in problems:
            print("fingerprint --check:", problem, file=sys.stderr)
        return 1
    print(f"fingerprint: {len(entries)} models, {ok} verified")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="生成/校验 GLB 内容指纹")
    parser.add_argument("--check", action="store_true", help="只校验，不修改任何文件")
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entries = collect(manifest)
    if args.check:
        return check(entries, manifest)
    fresh, up_to_date = apply(manifest, entries)
    changed = write_manifest(fresh)
    state = "manifest updated" if changed else "manifest unchanged"
    print(f"fingerprint: {len(entries)} models, {up_to_date} up-to-date, {state}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
