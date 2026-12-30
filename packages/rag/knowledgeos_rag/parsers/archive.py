import io
import zipfile

from knowledgeos_rag.blocks import DocumentError

MAX_UNPACKED_BYTES = 200 * 1024 * 1024
MAX_FILES = 10_000


def check_archive(content: bytes) -> None:
    """Office files are zip archives. Refuse one that would unpack to something enormous.

    zipfile never reads more than the size declared here, so a false size can't get past this.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            files = archive.infolist()
    except (zipfile.BadZipFile, ValueError) as exc:
        raise DocumentError("damaged_file") from exc
    if len(files) > MAX_FILES or sum(file.file_size for file in files) > MAX_UNPACKED_BYTES:
        raise DocumentError("file_too_complex")
    if any(file.flag_bits & 1 for file in files):
        raise DocumentError("encrypted_file")
