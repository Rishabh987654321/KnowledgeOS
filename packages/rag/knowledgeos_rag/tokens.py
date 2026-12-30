"""Counts tokens exactly as the embedding model does."""

from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from tokenizers import CompiledTokenizer, Tokenizer

TOKENIZER_PATH = Path(__file__).parent / "data" / "bge-m3-tokenizer.json"


@lru_cache(maxsize=1)
def _tokenizer() -> CompiledTokenizer:
    if not TOKENIZER_PATH.exists():
        raise FileNotFoundError("The tokenizer is missing: run make setup")
    return Tokenizer.from_file(TOKENIZER_PATH).compile()


def count_tokens(texts: Sequence[str]) -> list[int]:
    # Two of the IDs only mark the start and end.
    return [len(encoding.ids) - 2 for encoding in _tokenizer().encode_batch(list(texts))]
