"""Span arithmetic for coding and uncoding text ranges."""

Span = tuple[int, int]


def merge_spans(spans: list[Span]) -> list[Span]:
    """Union overlapping or touching spans into a sorted, disjoint list."""
    merged: list[Span] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def subtract_span(span: Span, cut: Span) -> list[Span]:
    """Remove ``cut`` from ``span``, returning the zero, one or two pieces left."""
    start, end = span
    cut_start, cut_end = cut
    if cut_end <= start or cut_start >= end:
        return [span]
    pieces = []
    if start < cut_start:
        pieces.append((start, cut_start))
    if cut_end < end:
        pieces.append((cut_end, end))
    return pieces
