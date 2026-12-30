import re

from charset_normalizer import from_bytes
from markdown_it import MarkdownIt

from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument

# What Western European text uses beyond ASCII. First the accented letters, without the Icelandic
# ones because Turkish files have other letters in their place. Then quotes, dashes and signs.
WESTERN = {chr(code) for code in range(0xC0, 0x100)} - set("\u00d0\u00dd\u00de\u00f0\u00fd\u00fe")
WESTERN |= set("\u0152\u0153\u2018\u2019\u201c\u201d\u2013\u2014\u2026\u2022\u20ac\u2122")
WESTERN |= set("\u00a0\u00a1\u00a3\u00a7\u00a9\u00ab\u00ae\u00b0\u00b7\u00bb\u00bf")


def decode(content: bytes) -> str:
    encoding = "utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = content.decode(encoding)
    except UnicodeDecodeError:
        text = _guess(content)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _guess(content: bytes) -> str:
    # The detector mistakes short Western European text for Baltic or Central European.
    western = content.decode("cp1252", "replace")
    special = [character for character in western if ord(character) > 127]
    if len(special) < len(western) / 5 and WESTERN.issuperset(special):
        return western
    best = from_bytes(content).best()
    if best is None:
        raise DocumentError("unknown_encoding")
    return str(best)


def parse_text(content: bytes) -> ParsedDocument:
    paragraphs = re.split(r"\n[ \t]*\n", decode(content))
    return ParsedDocument([Block("paragraph", p.strip("\n")) for p in paragraphs if p.strip()])


def parse_markdown(content: bytes) -> ParsedDocument:
    text = decode(content)
    blocks: list[Block] = []
    # Settings between "---" lines at the top would otherwise be read as a heading.
    if front := re.match(r"---\n(.*?)\n---(?:\n|\Z)", text, re.DOTALL):
        blocks.append(Block("paragraph", front[1]))
        text = text[front.end() :]
    lines = text.split("\n")
    tokens = MarkdownIt("commonmark").enable("table").parse(text)
    for index, token in enumerate(tokens):
        if token.level != 0 or token.nesting < 0 or token.map is None:
            continue
        source = lines[token.map[0] : token.map[1]]
        if token.type == "heading_open":
            blocks.append(Block("heading", tokens[index + 1].content, level=int(token.tag[1:])))
        elif token.type in ("fence", "code_block"):
            blocks.append(Block("code", token.content.rstrip("\n")))
        elif token.type == "table_open":
            rows = [_table_row(line) for i, line in enumerate(source) if i != 1 and line.strip()]
            blocks.append(Block("table", "\n".join(rows)))
        elif token.type != "hr":
            # Lists, quotes and paragraphs keep their own text, markers included.
            blocks.append(Block("paragraph", "\n".join(source).strip("\n")))
    return ParsedDocument(blocks)


def _table_row(line: str) -> str:
    cells = re.split(r"(?<!\\)\|", line.strip().strip("|"))
    return " | ".join(cell.strip().replace("\\|", "|") for cell in cells)
