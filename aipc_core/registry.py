"""Ordered, explicitly trusted pilots shared by the console and test runner."""

import json
from pathlib import Path
import re

from .validation import ROOT, load_manifest


PILOTS = ROOT / "pilots"
PLATFORM_ID = re.compile(r"[a-z][a-z0-9-]{0,47}")


def registered_manifests(directory: Path = PILOTS) -> tuple[Path, ...]:
    registry = directory / "registry.json"
    names = json.loads(registry.read_text(encoding="utf-8"))
    if not isinstance(names, list) or not names:
        raise ValueError(f"{registry}: expected a non-empty list of platform IDs")
    paths = {}
    for name in names:
        if not isinstance(name, str) or not PLATFORM_ID.fullmatch(name):
            raise ValueError(f"{registry}: invalid platform ID {name!r}")
        if name in paths:
            raise ValueError(f"{registry}: duplicate platform ID {name}")
        path = directory / name / "connector" / "connector.json"
        if load_manifest(path)["platform_id"] != name:
            raise ValueError(f"{path}: platform_id must match {name}")
        paths[name] = path
    return tuple(paths.values())
