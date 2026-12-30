"""Runs a parser in a separate process, so a hostile or broken file can only harm that process."""

import asyncio
import json
import sys

from knowledgeos_rag.blocks import DocumentError, ParsedDocument
from knowledgeos_rag.parsers.__main__ import OUT_OF_MEMORY

TIMEOUT_SECONDS = 60.0
MEMORY_BYTES = 768 * 1024 * 1024
MAX_OUTPUT_BYTES = 50 * 1024 * 1024


async def parse_safely(
    mime_type: str,
    content: bytes,
    *,
    timeout: float = TIMEOUT_SECONDS,  # noqa: ASYNC109 -- it also has to kill the process
    memory_bytes: int = MEMORY_BYTES,
) -> ParsedDocument:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "knowledgeos_rag.parsers",
        mime_type,
        str(memory_bytes),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        # Error text can quote the document, so it goes nowhere.
        stderr=asyncio.subprocess.DEVNULL,
        env={},  # no database password or API key within its reach
    )
    try:
        async with asyncio.timeout(timeout):
            output, _ = await process.communicate(content)
    except TimeoutError:
        raise DocumentError("parse_timeout") from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode == OUT_OF_MEMORY or len(output) > MAX_OUTPUT_BYTES:
        raise DocumentError("file_too_complex")
    if process.returncode != 0:
        raise DocumentError("damaged_file")
    result = json.loads(output)
    if "error" in result:
        raise DocumentError(result["error"])
    return ParsedDocument.from_json(result)
