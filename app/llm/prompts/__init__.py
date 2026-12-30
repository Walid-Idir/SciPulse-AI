"""Chargeur de templates de prompts stockés dans `app/llm/prompts/`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent


@lru_cache(maxsize=32)
def load_prompt(filename: str) -> str:
    """Lit un fichier de prompt (ex. `summarize_article_system.txt`)."""
    path = _PROMPTS_DIR / filename
    if not path.is_file():
        raise FileNotFoundError(f"Fichier de prompt introuvable : {path}")
    return path.read_text(encoding="utf-8").strip()
