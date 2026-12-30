"""The parsing process. The file arrives on stdin and JSON leaves on stdout."""

import json
import os
import resource
import sys
import threading
import time

from knowledgeos_rag.blocks import DocumentError
from knowledgeos_rag.parsers import parse

OUT_OF_MEMORY = 77


def _watch_memory(limit_bytes: int) -> None:
    """macOS ignores the usual memory limit, so watch it from inside instead."""
    unit = 1 if sys.platform == "darwin" else 1024
    while True:
        if resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit > limit_bytes:
            os._exit(OUT_OF_MEMORY)
        time.sleep(0.05)


def main() -> None:
    mime_type, memory_limit = sys.argv[1], int(sys.argv[2])
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))  # a crash must not leave the file on disk
    threading.Thread(target=_watch_memory, args=(memory_limit,), daemon=True).start()
    try:
        result = parse(mime_type, sys.stdin.buffer.read()).to_json()
    except DocumentError as exc:
        result = {"error": exc.code}
    except MemoryError:
        os._exit(OUT_OF_MEMORY)
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
