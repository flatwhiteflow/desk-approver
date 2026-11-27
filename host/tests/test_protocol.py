from deskapprover.protocol import encode, decode, truncate


def test_encode_single_line():
    msg = {"t": "req", "detail": "echo a\necho b é ✓"}
    raw = encode(msg)
    assert raw.endswith(b"\n")
    assert raw.count(b"\n") == 1
    assert decode(raw) == msg


def test_decode_garbage_returns_none():
    assert decode(b"not json\n") is None
    assert decode(b"\xff\xfe\n") is None
    assert decode(b"[1,2]\n") is None  # must be an object


def test_truncate_1500():
    s = "x" * 2000
    out = truncate(s)
    assert len(out) == 1500
    assert out.endswith("…")
    assert truncate("short") == "short"
