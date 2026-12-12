from app.coding import merge_spans, subtract_span


def test_merge_spans():
    assert merge_spans([]) == []
    assert merge_spans([(5, 8), (0, 2), (2, 4), (7, 10)]) == [(0, 4), (5, 10)]
    assert merge_spans([(0, 10), (2, 3)]) == [(0, 10)]


def test_subtract_span():
    assert subtract_span((0, 10), (20, 30)) == [(0, 10)]
    assert subtract_span((0, 10), (10, 12)) == [(0, 10)]
    assert subtract_span((0, 10), (3, 5)) == [(0, 3), (5, 10)]
    assert subtract_span((0, 10), (0, 5)) == [(5, 10)]
    assert subtract_span((0, 10), (5, 15)) == [(0, 5)]
    assert subtract_span((0, 10), (0, 10)) == []
