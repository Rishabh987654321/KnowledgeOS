"""Download the embedding model's tokenizer (MIT licence), pinned by commit and checksum."""

import hashlib
import sys
import urllib.request
from pathlib import Path

URL = (
    "https://huggingface.co/BAAI/bge-m3/resolve/"
    "5617a9f61b028005a4858fdac845db406aefb181/sentencepiece.bpe.model"
)
SHA256 = "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865"
root = Path(__file__).resolve().parent.parent
target = root / "packages/rag/knowledgeos_rag/data/bge-m3.model"


def is_right(content: bytes) -> bool:
    return hashlib.sha256(content).hexdigest() == SHA256


if not (target.exists() and is_right(target.read_bytes())):
    print("Downloading the tokenizer (5 MB)")
    with urllib.request.urlopen(URL, timeout=120) as response:
        downloaded = response.read()
    if not is_right(downloaded):
        sys.exit("The tokenizer download doesn't match its checksum")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(downloaded)
