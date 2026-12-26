"""Deterministic token counting and token-budget capping utilities.

Uses tiktoken's cl100k_base encoding when installed, and otherwise falls back
to a deterministic regex/subword estimator calibrated on English prose, JSON,
and operational log lines (labeled ``cl100k_approx_v1``).
"""

from __future__ import annotations

import math
import re
from typing import Iterable, Sequence, TypeVar

T = TypeVar("T")

try:
    import tiktoken as _tiktoken  # type: ignore[import-not-found]

    _ENCODER = _tiktoken.get_encoding("cl100k_base")
    TOKENIZER_NAME = "cl100k_base"
except Exception:  # pragma: no cover - depends on optional dependency
    _ENCODER = None
    TOKENIZER_NAME = "cl100k_approx_v1"

# Approximates cl100k_base pre-tokenization pieces without external packages.
_PIECE_RE = re.compile(
    r"""'s|'t|'re|'ve|'m|'ll|'d|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+"""
) if False else re.compile(
    r"""'s|'t|'re|'ve|'m|'ll|'d|[A-Za-z]+|[0-9]{1,3}|[^\sA-Za-z0-9]+|\s*\n+"""
)


def tokenizer_name() -> str:
    """Return the active tokenizer identifier."""
    return TOKENIZER_NAME


def count_tokens(text: str) -> int:
    """Count tokens deterministically for ``text``."""
    if not text:
        return 0
    if _ENCODER is not None:
        return len(_ENCODER.encode(text))
    total = 0
    for match in _PIECE_RE.finditer(text):
        piece = match.group(0)
        if piece.isspace():
            total += 1
        elif piece.isascii() and piece.isalpha():
            # Long identifiers/words split across subwords in cl100k_base.
            length = len(piece)
            if length <= 5:
                total += 1
            else:
                total += math.ceil(length / 4.3)
        elif piece.isdigit():
            total += 1
        else:
            # Punctuation, paths, JSON delimiters, unicode symbols.
            total += max(1, math.ceil(len(piece.encode("utf-8")) / 2.2))
    return total


def truncate_to_token_budget(text: str, max_tokens: int) -> str:
    """Truncate ``text`` cleanly so ``count_tokens(result) <= max_tokens``."""
    if max_tokens <= 0 or not text:
        return ""
    if count_tokens(text) <= max_tokens:
        return text
    if _ENCODER is not None:
        encoded = _ENCODER.encode(text)
        return _ENCODER.decode(encoded[:max_tokens])

    # Binary search on word/character boundary so output strictly fits budget.
    low, high = 0, len(text)
    best = ""
    while low <= high:
        mid = (low + high) // 2
        candidate = text[:mid].rstrip()
        if count_tokens(candidate) <= max_tokens:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    if len(best) < len(text):
        marker = " ..."
        while best and count_tokens(best + marker) > max_tokens:
            best = best[:-1].rstrip()
        if count_tokens(best + marker) <= max_tokens:
            return best + marker
    return best


def pack_items_under_budget(
    items: Sequence[T],
    render_fn,
    max_tokens: int,
    per_item_overhead: int = 2,
) -> tuple[list[T], int, int]:
    """Select items in priority order while staying within ``max_tokens``.

    Returns ``(selected_items, tokens_used, dropped_count)``.
    """
    selected: list[T] = []
    used = 0
    dropped = 0
    for item in items:
        cost = count_tokens(render_fn(item)) + per_item_overhead
        if used + cost <= max_tokens:
            selected.append(item)
            used += cost
        else:
            dropped += 1
    return selected, used, dropped


def estimate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    input_rate_per_m: float = 3.0,
    output_rate_per_m: float = 15.0,
) -> float:
    """Compute illustrative API cost in USD (default $3/M input, $15/M output)."""
    return (input_tokens * input_rate_per_m + output_tokens * output_rate_per_m) / 1_000_000.0


def sum_tokens(texts: Iterable[str]) -> int:
    """Sum token counts across multiple strings."""
    return sum(count_tokens(t) for t in texts)
