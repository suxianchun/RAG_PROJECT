"""FixedChunker: split text into N-token windows with optional overlap.

Text is first broken into sentence-sized units; units are then greedily
packed into chunks of at most ``chunk_size_tokens`` tokens. ``split_by``
selects the boundary strategy: ``sentence`` respects punctuation,
``token`` falls back to token-budget hard splits when a single unit is
still larger than the budget.
"""

import re

from kb_service.chunking.base import Chunk
from kb_service.chunking.token_counter import TokenCounter
from kb_service.schemas.config import ChunkingConfig

_SENTENCE_END = re.compile(r"(?<=[。！？!?\.])\s+")
_PARA_SPLIT = re.compile(r"\n\s*\n+")


class FixedChunker:
    def __init__(self, config: ChunkingConfig) -> None:
        assert config.strategy == "fixed" and config.fixed is not None
        self._cfg = config.fixed
        self._tc = TokenCounter()

    def chunk(self, markdown: str, *, source_mime: str) -> list[Chunk]:
        if not markdown.strip():
            return []
        units = self._split_units(markdown)
        # Pack units into windows ≤ budget
        out: list[str] = []
        buf: list[str] = []
        buf_tokens = 0
        budget = self._cfg.chunk_size_tokens
        overlap = self._cfg.overlap_tokens

        for u in units:
            t = self._tc.count(u)
            # 单 unit 超 budget：用 token-budget 硬切（保留 overlap）
            if t > budget:
                if buf:
                    out.append("\n".join(buf))
                    buf, buf_tokens = self._keep_tail(buf, buf_tokens, overlap)
                for piece in self._tc.split_by_budget(u, budget_tokens=budget, overlap_tokens=overlap):
                    out.append(piece)
                continue
            if buf and buf_tokens + t > budget:
                out.append("\n".join(buf))
                buf, buf_tokens = self._keep_tail(buf, buf_tokens, overlap)
            buf.append(u)
            buf_tokens += t
        if buf:
            out.append("\n".join(buf))

        return [
            Chunk(content=c, ordinal=i, token_count=self._tc.count(c))
            for i, c in enumerate(out)
        ]

    def _split_units(self, text: str) -> list[str]:
        # 先按段落，再按句子，得到 pack 友好的小单元
        units: list[str] = []
        for para in _PARA_SPLIT.split(text):
            para = para.strip()
            if not para:
                continue
            if self._cfg.split_by == "sentence":
                units.extend(s for s in _SENTENCE_END.split(para) if s.strip())
            else:
                # token / char：再按句子细切，便于 pack；找不到句号就按整段
                pieces = [s for s in _SENTENCE_END.split(para) if s.strip()]
                units.extend(pieces if len(pieces) > 1 else [para])
        return units

    def _keep_tail(self, buf: list[str], buf_tokens: int, overlap: int) -> tuple[list[str], int]:
        if overlap <= 0 or not buf:
            return [], 0
        tail: list[str] = []
        acc = 0
        for piece in reversed(buf):
            t = self._tc.count(piece)
            if acc + t > overlap:
                break
            tail.insert(0, piece)
            acc += t
        return tail, acc
