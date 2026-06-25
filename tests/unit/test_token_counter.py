from kb_service.chunking.token_counter import TokenCounter


def test_count_english():
    tc = TokenCounter()
    n = tc.count("The quick brown fox jumps over the lazy dog.")
    assert 5 <= n <= 15


def test_count_chinese():
    tc = TokenCounter()
    # 中文每字通常 1-3 个 BPE token
    n = tc.count("函数极限的定义")
    assert 4 <= n <= 20


def test_count_empty():
    tc = TokenCounter()
    assert tc.count("") == 0


def test_count_consistent():
    tc = TokenCounter()
    assert tc.count("hello") == tc.count("hello")


def test_split_by_token_budget():
    tc = TokenCounter()
    # 50 tokens of text, split into ~20-token windows
    text = " ".join(["word"] * 100)
    pieces = tc.split_by_budget(text, budget_tokens=20, overlap_tokens=5)
    assert len(pieces) >= 3
    # 每段（除最后）应该 ≤ 20 tokens + 一些容差
    for p in pieces[:-1]:
        assert tc.count(p) <= 25
