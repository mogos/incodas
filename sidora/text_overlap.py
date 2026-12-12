"""Exact overlap checks for normalized text prompts.

The index retains distinct normalized prompts for exact prompt lookup.
For 13-word overlap lookup it retains only 7-word anchors whose starts
are spaced by seven words in each indexed text, plus the posting of
each anchor occurrence.  Anchors are exact strings, not lossy hashes.

This sparse form is lossless: every 13-word window contains the spaced
anchor starting at the first multiple of seven at or after the window
start.  That anchor begins at an offset from 0 to 6 inside the window.
A query therefore checks every 7-word anchor in the query and, after an
anchor hit, confirms each neighboring full 13-word window exactly.

After construction the index is immutable, so forked readers can share
it.  Query methods keep per-call caches only and do not mutate it.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

__all__ = ["OverlapIndex", "normalize_prompt"]

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_WINDOW_WORDS = 13
_ANCHOR_WORDS = 7
_ANCHOR_STEP = 7
_POSTING_SHIFT = 32


def normalize_prompt(s: str) -> str:
    """Return ``s`` NFKC-normalized, casefolded, with collapsed whitespace."""
    if not isinstance(s, str):
        raise TypeError(f"expected str, got {type(s).__name__}")
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def _tokens_from_normalized(normalized: str) -> list[str]:
    return _TOKEN_RE.findall(normalized)


class OverlapIndex:
    """Index distinct normalized prompts and their 13-word windows.

    Words for overlap purposes are the ASCII ``[a-z0-9]+`` tokens in the
    normalized text, so punctuation and non-ASCII letters act as
    separators.  ``size`` is the number of distinct 13-word windows.
    Texts with fewer than 13 such words contribute prompts but no
    windows.
    """

    __slots__ = ("_anchors", "_docs", "_prompts", "_size")

    def __init__(self, texts: Iterable[str]) -> None:
        if isinstance(texts, (str, bytes)):
            raise TypeError("texts must be an iterable of strings, not one string")

        docs: list[str] = []
        seen: set[str] = set()
        anchors: dict[str, int | list[int]] = {}
        # Transient exact window strings, only to count distinct windows
        # for ``size``.  This set is dropped when __init__ returns; the
        # retained overlap state is the sparse spaced-anchor table below
        # (about one anchor per seven words), not every 13-word window.
        windows: set[str] = set()

        for raw_text in texts:
            if not isinstance(raw_text, str):
                raise TypeError(
                    f"texts items must be str, got {type(raw_text).__name__}"
                )
            normalized = normalize_prompt(raw_text)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            doc_id = len(docs)
            docs.append(normalized)

            tokens = _tokens_from_normalized(normalized)
            token_count = len(tokens)
            if token_count < _WINDOW_WORDS:
                continue

            for start in range(token_count - _WINDOW_WORDS + 1):
                windows.add(" ".join(tokens[start : start + _WINDOW_WORDS]))

            for start in range(
                0, token_count - _ANCHOR_WORDS + 1, _ANCHOR_STEP
            ):
                anchor = " ".join(tokens[start : start + _ANCHOR_WORDS])
                posting = (doc_id << _POSTING_SHIFT) | start
                prior = anchors.get(anchor)
                if prior is None:
                    anchors[anchor] = posting
                elif type(prior) is int:
                    anchors[anchor] = [prior, posting]
                else:
                    prior.append(posting)

        if not docs:
            raise ValueError("OverlapIndex requires at least one nonblank text")

        self._docs = tuple(docs)
        self._prompts = frozenset(docs)
        # An ordinary dict (not a proxy) keeps the index picklable and
        # deepcopy-able for fork-pool workers; it is never mutated after
        # construction by this class.
        self._anchors = anchors
        self._size = len(windows)

    @property
    def size(self) -> int:
        """Return the number of distinct indexed 13-word windows."""
        return self._size

    def has_prompt(self, text: str) -> bool:
        """Return True iff ``text`` exactly matches an indexed prompt."""
        return normalize_prompt(text) in self._prompts

    def overlaps(self, text: str) -> bool:
        """Return True iff ``text`` shares a contiguous 13-word window."""
        tokens = _tokens_from_normalized(normalize_prompt(text))
        token_count = len(tokens)
        if token_count < _WINDOW_WORDS:
            return False

        anchors = self._anchors
        corpus_cache: dict[int, list[str]] = {}

        # Anchor starts are spaced by seven in indexed texts.  Scanning
        # every query anchor start avoids stride misses for a window at
        # any alignment.  A hit is confirmed against neighboring full
        # 13-word windows before returning True.
        for query_anchor_start in range(token_count - _ANCHOR_WORDS + 1):
            anchor = " ".join(
                tokens[query_anchor_start : query_anchor_start + _ANCHOR_WORDS]
            )
            posting = anchors.get(anchor)
            if posting is None:
                continue
            postings = (posting,) if type(posting) is int else posting

            for code in postings:
                doc_id, anchor_start = divmod(code, 1 << _POSTING_SHIFT)
                corpus_tokens = corpus_cache.get(doc_id)
                if corpus_tokens is None:
                    corpus_tokens = _tokens_from_normalized(self._docs[doc_id])
                    corpus_cache[doc_id] = corpus_tokens
                corpus_count = len(corpus_tokens)

                for offset in range(_ANCHOR_WORDS):
                    corpus_start = anchor_start - offset
                    query_start = query_anchor_start - offset
                    if corpus_start < 0 or query_start < 0:
                        continue
                    if corpus_start + _WINDOW_WORDS > corpus_count:
                        continue
                    if query_start + _WINDOW_WORDS > token_count:
                        continue
                    if corpus_tokens[
                        corpus_start : corpus_start + _WINDOW_WORDS
                    ] == tokens[query_start : query_start + _WINDOW_WORDS]:
                        return True
        return False
