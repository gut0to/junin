"""Locations of versioned contracts and prompts (repo root or container copy)."""

from __future__ import annotations

import os
from pathlib import Path


def _find(name: str) -> Path:
    env = os.environ.get(f"JUNIN_{name.upper()}_DIR")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / name
        if candidate.is_dir() and any(candidate.iterdir()):
            return candidate
    return Path("/app") / name


CONTRACTS_DIR = _find("contracts")
PROMPTS_DIR = _find("prompts")
