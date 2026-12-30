"""Download the embedding model's tokenizer (MIT licence), pinned by commit and checksum."""

import hashlib
import sys
import urllib.request
from pathlib import Path

URL = (
    "https://huggingface.co/BAAI/bge-m3/resolve/"
    "5617a9f61b028005a4858fdac845db406aefb181/tokenizer.json"
)
SHA256 = "21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08"
root = Path(__file__).resolve().parent.parent
target = root / "packages/rag/knowledgeos_rag/data/bge-m3-tokenizer.json"


def is_right(content: bytes) -> bool:
    return hashlib.sha256(content).hexdigest() == SHA256


if not (target.exists() and is_right(target.read_bytes())):
    print("Downloading the tokenizer (17 MB)")
    with urllib.request.urlopen(URL, timeout=120) as response:
        downloaded = response.read()
    if not is_right(downloaded):
        sys.exit("The tokenizer download doesn't match its checksum")
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(downloaded)
