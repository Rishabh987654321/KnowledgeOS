"""What every parser returns: ordered blocks of text, whatever the file type was."""

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

BlockKind = Literal["heading", "paragraph", "table", "code"]


class DocumentError(Exception):
    """The document itself can't be used, so trying again won't help. Carries a stable code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    text: str
    level: int = 0  # headings only: 1 is the highest
    page: int | None = None
    # Spreadsheets only: the row number of each line in `text`.
    rows: tuple[int, ...] = ()


@dataclass(frozen=True)
class ParsedDocument:
    blocks: list[Block] = field(default_factory=list)
    page_count: int | None = None

    def to_json(self) -> dict[str, Any]:
        return {"page_count": self.page_count, "blocks": [asdict(block) for block in self.blocks]}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> ParsedDocument:
        blocks = [Block(**{**block, "rows": tuple(block["rows"])}) for block in data["blocks"]]
        return cls(blocks=blocks, page_count=data["page_count"])
