"""StructuralChunker: split markdown by heading hierarchy.

Each chunk corresponds to one section (heading + body up to next heading).
Sections exceeding ``max_tokens_per_chunk`` are further split using the
configured fallback (currently only 'fixed').
"""

from kb_service.chunking.base import Chunk
from kb_service.chunking.fixed import FixedChunker
from kb_service.chunking.markdown_utils import Heading, build_section_path, parse_sections
from kb_service.chunking.token_counter import TokenCounter
from kb_service.schemas.config import ChunkingConfig


class StructuralChunker:
    def __init__(self, config: ChunkingConfig) -> None:
        assert config.strategy == "structural" and config.structural is not None
        self._cfg = config.structural
        self._tc = TokenCounter()
        # 复用 FixedChunker 处理超大 section 的二次切
        fb = self._cfg.fallback
        fallback_cfg = ChunkingConfig(strategy="fixed", fixed=fb)
        self._fallback = FixedChunker(fallback_cfg)

    def chunk(self, markdown: str, *, source_mime: str) -> list[Chunk]:
        if not markdown.strip():
            return []
        sections = parse_sections(markdown)
        if not sections:
            return []

        # 文档完全无标题：直接退化为 fixed 切（不套 section_path）
        if all(s.heading is None for s in sections):
            return self._fallback.chunk(markdown, source_mime=source_mime)

        out: list[Chunk] = []
        active_stack: list[Heading] = []

        for sec in sections:
            if sec.heading:
                # 维护 active 栈
                while active_stack and active_stack[-1].level >= sec.heading.level:
                    active_stack.pop()
                active_stack.append(sec.heading)
                section_path = build_section_path(active_stack)
            else:
                # 无标题 section（首个文档无标题块）
                section_path = None

            body = sec.body
            if not body:
                continue

            if self._tc.count(body) <= self._cfg.max_tokens_per_chunk:
                out.append(
                    Chunk(
                        content=body,
                        ordinal=0,  # 后面统一重排
                        section_path=section_path,
                        token_count=self._tc.count(body),
                    )
                )
            else:
                # section 过大 → fallback 切
                sub = self._fallback.chunk(body, source_mime=source_mime)
                for s in sub:
                    s.section_path = section_path
                    out.append(s)

        # 重排 ordinal
        for i, c in enumerate(out):
            c.ordinal = i
        return out
