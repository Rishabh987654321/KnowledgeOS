from pathlib import PurePosixPath


def title_from_filename(filename: str) -> str:
    """A document is called what its active version's file is called, so a citation never shows
    last year's name for this year's text."""
    return PurePosixPath(filename).stem
