"""Create .env from .env.example with random local passwords. Never touches an existing .env."""

import re
import secrets
from pathlib import Path

root = Path(__file__).resolve().parent.parent
target = root / ".env"

if target.exists():
    print(".env already exists, leaving it alone")
    names = {
        name: set(re.findall(r"^([A-Z0-9_]+)=", (root / name).read_text(), re.MULTILINE))
        for name in (".env", ".env.example")
    }
    if missing := sorted(names[".env.example"] - names[".env"]):
        print("Add these from .env.example:", ", ".join(missing))
else:
    generated: dict[str, str] = {}

    def password(match: re.Match[str]) -> str:
        return generated.setdefault(match[0], secrets.token_hex(24))

    # The comment on line 1 mentions the placeholder form without matching this pattern.
    example = (root / ".env.example").read_text()
    target.touch(mode=0o600)
    target.write_text(re.sub(r"__GENERATE_[A-Z]+__", password, example))
    print("Created .env with random local passwords")
