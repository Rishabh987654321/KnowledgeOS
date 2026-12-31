"""Counts tokens as the embedding model does.

SentencePiece reads the model's own file in about 65 MB. The `tokenizers` package gives the same
counts but needs about 300, which is more than the free server can spare.
"""

from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from sentencepiece import SentencePieceProcessor

TOKENIZER_PATH = Path(__file__).parent / "data" / "bge-m3.model"


@lru_cache(maxsize=1)
def _tokenizer() -> SentencePieceProcessor:
    if not TOKENIZER_PATH.exists():
        raise FileNotFoundError("The tokenizer is missing: run make setup")
    return SentencePieceProcessor(model_file=str(TOKENIZER_PATH))


def count_tokens(texts: Sequence[str]) -> list[int]:
    # The embedding model counts space at the end as one more token. SentencePiece drops it.
    return [
        len(ids) + (text != text.rstrip())
        for text, ids in zip(texts, _tokenizer().encode(list(texts)), strict=True)
    ]
