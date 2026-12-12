"""讀取神椿術語庫，產生給 Whisper 的提示與給校正模型的術語表。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

GLOSSARY_FILE = Path("glossary") / "kamitsubaki.json"
WHISPER_PROMPT_CHARS = 150
PROMPT_CATEGORIES = ("member", "group", "character", "place", "term")
CORRECTION_CATEGORIES = ("member", "group", "character", "term")
ALIASES_PER_ENTRY = 3


def _resource_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / GLOSSARY_FILE


def load_entries() -> list[dict]:
    with _resource_path().open(encoding="utf-8") as f:
        return json.load(f)["entries"]


def whisper_prompt() -> str:
    """把術語的日文原文串成一段，給 Whisper 當 initial_prompt 參考寫法。"""
    names = [e["ja"] for e in load_entries() if e["category"] in PROMPT_CATEGORIES]
    prompt = ""
    for name in names:
        candidate = f"{prompt}、{name}" if prompt else name
        if len(candidate) > WHISPER_PROMPT_CHARS:
            break
        prompt = candidate
    return prompt


def correction_text() -> str:
    """產生給校正模型看的術語表：日文原文（別名）→ 建議繁中譯名。"""
    lines = []
    for entry in load_entries():
        if entry["category"] not in CORRECTION_CATEGORIES:
            continue
        aliases = entry.get("aliases", [])[:ALIASES_PER_ENTRY] if entry["category"] != "term" else []
        alias_text = f"（別名：{'、'.join(aliases)}）" if aliases else ""
        lines.append(f"- {entry['ja']}{alias_text} → {entry['zh_tw']}")
    return "\n".join(lines)
