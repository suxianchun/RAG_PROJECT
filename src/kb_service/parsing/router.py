"""Parser router: pick a parser name from MIME type using glob rules.

Rules are matched in insertion order; first match wins. Unknown MIMEs fall
back to ``default``. ``get_parser`` instantiates the actual Parser — raises
``RouterConfigError`` if the chosen parser's deps are not installed (e.g.
docling).
"""

import fnmatch

from kb_service.parsing.base import Parser


class RouterConfigError(Exception):
    """Raised when the chosen parser cannot be instantiated (missing deps)."""


class ParserRouter:
    def __init__(self, *, default: str, rules: dict[str, str]) -> None:
        self._default = default
        # 保留顺序的规则列表
        self._rules: list[tuple[str, str]] = list(rules.items())

    def pick(self, mime_type: str) -> str:
        for pattern, parser in self._rules:
            if fnmatch.fnmatchcase(mime_type.lower(), pattern.lower()):
                return parser
        return self._default

    def get_parser(self, mime_type: str) -> Parser:
        name = self.pick(mime_type)
        if name == "markitdown":
            from kb_service.parsing.markitdown_parser import MarkItDownParser
            return MarkItDownParser()
        if name == "docling":
            try:
                from kb_service.parsing.docling_parser import DoclingParser
                return DoclingParser()
            except ImportError as e:
                raise RouterConfigError(
                    "docling extras not installed. Run: uv pip install -e '.[docling]'"
                ) from e
        raise RouterConfigError(f"unknown parser: {name}")


def load_router_from_yaml(path: str) -> ParserRouter:
    """Build a router from config/system.yaml's ``parser_routing`` section."""
    import yaml

    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    section = cfg.get("parser_routing", {})
    default = section.get("default", "markitdown")
    raw_rules = section.get("rules", []) or []
    # raw_rules 可能是 [{"mime": [...], "parser": "..."}] 或 dict
    rules: dict[str, str] = {}
    if isinstance(raw_rules, dict):
        rules = dict(raw_rules)
    else:
        for entry in raw_rules:
            mimes = entry.get("mime") or entry.get("mimes") or []
            if isinstance(mimes, str):
                mimes = [mimes]
            for m in mimes:
                rules[m] = entry["parser"]
    return ParserRouter(default=default, rules=rules)
