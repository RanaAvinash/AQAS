"""Pure logic for word frequency and coding queries."""

import re
from collections import Counter
from collections.abc import Iterable

from app.coding import Span, merge_spans

# Words that rarely carry meaning in English text. Users can add their own.
STOP_WORDS = frozenset(
    """
    a about above after again against all am an and any are aren't as at be because been
    before being below between both but by can can't cannot could couldn't did didn't do does
    doesn't doing don't down during each few for from further had hadn't has hasn't have
    haven't having he he'd he'll he's her here here's hers herself him himself his how how's
    i i'd i'll i'm i've if in into is isn't it it's its itself just let's like me more most
    mustn't my myself no nor not now of off on once only or other ought our ours ourselves
    out over own really same shan't she she'd she'll she's should shouldn't so some such than
    that that's the their theirs them themselves then there there's these they they'd they'll
    they're they've this those through to too um uh under until up us very was wasn't we we'd
    we'll we're we've were weren't what what's when when's where where's which while who
    who's whom why why's will with won't would wouldn't yeah yes you you'd you'll you're
    you've your yours yourself yourselves
    """.split()
)

# Letters (any script) with inner apostrophes or hyphens, e.g. "don't", "well-being".
_WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")


def words(text: str) -> list[str]:
    """Lower-cased words in ``text``; numbers and punctuation are skipped."""
    return [m.group().replace("’", "'").casefold() for m in _WORD.finditer(text)]


def word_frequency(
    texts: Iterable[str],
    *,
    min_length: int = 3,
    stop_words: Iterable[str] = (),
    limit: int = 100,
) -> tuple[int, list[tuple[str, int, int]]]:
    """Count words across texts.

    Returns the number of words counted, and (word, count, text_count) for the most
    frequent ``limit`` words, most frequent first, ties broken alphabetically.
    """
    stop = {w.casefold() for w in stop_words}
    counts: Counter[str] = Counter()
    spread: Counter[str] = Counter()
    total = 0
    for text in texts:
        found = [w for w in words(text) if len(w) >= min_length and w not in stop]
        total += len(found)
        counts.update(found)
        spread.update(set(found))
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return total, [(w, n, spread[w]) for w, n in top]


def union(*span_lists: Iterable[Span]) -> list[Span]:
    return merge_spans([s for spans in span_lists for s in spans])


def intersect(a: Iterable[Span], b: Iterable[Span]) -> list[Span]:
    """Spans covered by both ``a`` and ``b``."""
    left, right = merge_spans(list(a)), merge_spans(list(b))
    out: list[Span] = []
    i = j = 0
    while i < len(left) and j < len(right):
        start = max(left[i][0], right[j][0])
        end = min(left[i][1], right[j][1])
        if start < end:
            out.append((start, end))
        if left[i][1] < right[j][1]:
            i += 1
        else:
            j += 1
    return out


def difference(a: Iterable[Span], b: Iterable[Span]) -> list[Span]:
    """Spans of ``a`` not covered by ``b``."""
    cuts = merge_spans(list(b))
    out: list[Span] = []
    for start, end in merge_spans(list(a)):
        pos = start
        for cut_start, cut_end in cuts:
            if cut_end <= pos or cut_start >= end:
                continue
            if cut_start > pos:
                out.append((pos, cut_start))
            pos = max(pos, cut_end)
        if pos < end:
            out.append((pos, end))
    return out


def covered(spans: Iterable[Span]) -> int:
    """Number of characters covered by ``spans``."""
    return sum(end - start for start, end in merge_spans(list(spans)))


def agreement(a: Iterable[Span], b: Iterable[Span], length: int) -> dict[str, float | int]:
    """Character-level agreement between two coders' coding of one code in one text."""
    a, b = merge_spans(list(a)), merge_spans(list(b))
    both = covered(intersect(a, b))
    a_only, b_only = covered(a) - both, covered(b) - both
    return agreement_from_counts(both, a_only, b_only, length - both - a_only - b_only)


def agreement_from_counts(both: int, a_only: int, b_only: int, neither: int) -> dict:
    """Percent agreement and Cohen's kappa from character counts.

    Kappa is 1 when the coders cannot disagree by chance (both coded all or none).
    """
    length = both + a_only + b_only + neither
    counts = dict(both=both, a_only=a_only, b_only=b_only, neither=neither)
    if length <= 0:
        return {**counts, "agreement": 100.0, "kappa": 1.0}
    a_len, b_len = both + a_only, both + b_only
    observed = (both + neither) / length
    expected = (a_len * b_len + (length - a_len) * (length - b_len)) / (length * length)
    kappa = 1.0 if expected >= 1 else (observed - expected) / (1 - expected)
    return {**counts, "agreement": round(100 * observed, 2), "kappa": round(kappa, 4)}
