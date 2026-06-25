"""Token counter built on tiktoken (cl100k_base BPE).

Used for chunk sizing. Not the same tokenizer as embedding models (bge-m3
has its own) but a good enough approximation — chunks sized to N tokens via
tiktoken land within ±20% of the embedding model's count.
"""

import tiktoken


class TokenCounter:
    def __init__(self, encoding: str = "cl100k_base") -> None:
        self._enc = tiktoken.get_encoding(encoding)

    def count(self, text: str) -> int:
        if not text:
            return 0
        return len(self._enc.encode(text))

    def split_by_budget(
        self,
        text: str,
        budget_tokens: int,
        overlap_tokens: int = 0,
    ) -> list[str]:
        """Split text into windows of at most ``budget_tokens`` tokens.

        Overlap is in tokens. Returns the original text as a single piece if
        it fits within budget.
        """
        if not text:
            return []
        tokens = self._enc.encode(text)
        if len(tokens) <= budget_tokens:
            return [text]

        pieces: list[str] = []
        step = max(1, budget_tokens - overlap_tokens)
        i = 0
        while i < len(tokens):
            window = tokens[i : i + budget_tokens]
            pieces.append(self._enc.decode(window))
            if i + budget_tokens >= len(tokens):
                break
            i += step
        return pieces
