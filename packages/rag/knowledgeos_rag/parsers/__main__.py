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


def _peak_memory() -> int:
    """The most memory this process has used, in bytes."""
    if sys.platform == "darwin":
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # On Linux, ru_maxrss starts at the peak of the program that started this one, which can be
    # over the limit before any work is done. VmHWM counts only this process.
    with open("/proc/self/status") as status:
        for line in status:
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) * 1024
    raise RuntimeError("no memory figure")


def _watch_memory(limit_bytes: int) -> None:
    """macOS ignores the usual memory limit, so watch it from inside instead."""
    while True:
        try:
            too_much = _peak_memory() > limit_bytes
        except Exception:
            too_much = True  # never parse without a working limit
        if too_much:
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
