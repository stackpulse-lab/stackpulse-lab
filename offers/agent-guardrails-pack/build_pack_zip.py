#!/usr/bin/env python3
"""Build a clean, deterministic zip of the Agent Guardrails Pack.

The archive is suitable for uploading to Afdian as a digital delivery file:
it contains only pack files under a single top-level directory, excludes
caches / secrets / prior artifacts, and runs selftest.py before packaging.

Usage::

    python3 build_pack_zip.py
    python3 build_pack_zip.py --output /tmp/agent-guardrails-pack.zip
    python3 build_pack_zip.py --skip-selftest

Writes ``<zip>.sha256`` next to the archive and prints a JSON summary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import List, Optional, Sequence

ROOT = Path(__file__).resolve().parent
TOP_DIR = "agent-guardrails-pack"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
EXECUTABLE_SUFFIXES = {".sh"}
EXECUTABLE_NAMES = {"build_pack_zip.py", "selftest.py", "pulse_gate.py", "notify_circuit.py", "run-watchdog.py", "budget_watchdog.py", "socket_broker_template.py", "pulsewatch_deadman.py"}
SKIP_DIRS = {"dist", "__pycache__", ".git", ".pytest_cache", ".mypy_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".zip", ".sha256"}
SKIP_NAMES = {".DS_Store", ".env", ".env.local"}


def load_manifest() -> dict:
    return json.loads((ROOT / "PACK_MANIFEST.json").read_text(encoding="utf-8"))


def collect_files() -> List[Path]:
    files: List[Path] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.suffix in SKIP_SUFFIXES or path.name in SKIP_NAMES:
            continue
        if path.name.startswith(".env"):
            continue
        files.append(rel)
    return files


def is_executable(rel: Path) -> bool:
    return rel.suffix in EXECUTABLE_SUFFIXES or rel.name in EXECUTABLE_NAMES


def build_zip(output: Path, skip_selftest: bool = False) -> dict:
    manifest = load_manifest()
    version = str(manifest["version"])
    required = list(manifest.get("required_files", []))
    rels = collect_files()
    rel_names = {rel.as_posix() for rel in rels}
    missing = [item for item in required if item not in rel_names]
    if missing:
        raise RuntimeError("required files missing before packaging: %s" % ", ".join(missing))

    if not skip_selftest:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "selftest.py")],
            capture_output=True, text=True, timeout=120, check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError("selftest.py failed; refusing to build zip:\n%s%s" % (proc.stdout, proc.stderr))

    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for rel in rels:
            arcname = TOP_DIR + "/" + rel.as_posix()
            info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            mode = 0o100755 if is_executable(rel) else 0o100644
            info.external_attr = (mode << 16)
            archive.writestr(info, (ROOT / rel).read_bytes())
        archive.comment = ("agent-guardrails-pack %s" % version).encode("utf-8")
    tmp.replace(output)

    # Verify the freshly written archive before reporting success.
    with zipfile.ZipFile(output, "r") as archive:
        bad = archive.testzip()
        if bad is not None:
            raise RuntimeError("zip integrity check failed at %s" % bad)
        names = archive.namelist()
    for name in names:
        parts = name.strip("/").split("/")
        if parts[0] != TOP_DIR:
            raise RuntimeError("unexpected top-level entry in zip: %s" % name)
        if any(part in SKIP_DIRS for part in parts) or name.endswith((".pyc", ".zip", ".sha256")):
            raise RuntimeError("excluded artifact leaked into zip: %s" % name)
    for item in required:
        if TOP_DIR + "/" + item not in names:
            raise RuntimeError("required file missing from zip: %s" % item)

    data = output.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    sha_path = output.with_name(output.name + ".sha256")
    sha_path.write_text("%s  %s\n" % (digest, output.name), encoding="utf-8")
    return {
        "ok": True,
        "name": manifest["name"],
        "version": version,
        "zip": str(output),
        "sha256": digest,
        "sha256_file": str(sha_path),
        "size_bytes": len(data),
        "files": len(names),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build a clean, deterministic Agent Guardrails Pack zip.")
    parser.add_argument("--output", help="output zip path (default: dist/agent-guardrails-pack-v<version>.zip)")
    parser.add_argument("--skip-selftest", action="store_true", help="skip pre-build selftest (not recommended)")
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest()
        output = Path(args.output) if args.output else ROOT / "dist" / ("%s-v%s.zip" % (manifest["name"], manifest["version"]))
        summary = build_zip(output, skip_selftest=args.skip_selftest)
    except (OSError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
