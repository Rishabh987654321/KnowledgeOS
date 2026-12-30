"""Malware scanning. None is built yet, so production, which needs one, refuses to start."""

from typing import Literal, Protocol, Self

from pydantic import model_validator

from knowledgeos_common.settings import AppEnv, CommonSettings


class ScannerSettings(CommonSettings):
    scanner_provider: Literal["none", "clamav"] = "none"

    @model_validator(mode="after")
    def scanner_is_usable(self) -> Self:
        if self.scanner_provider == "clamav":
            # Accepting the name without scanning anything would be worse than having no scanner.
            raise ValueError("SCANNER_PROVIDER=clamav isn't built yet: use none")
        if self.app_env is AppEnv.production:
            raise ValueError("SCANNER_PROVIDER must be set when APP_ENV=production")
        return self


class Scanner(Protocol):
    async def is_clean(self, content: bytes) -> bool: ...


class NoScanner:
    """For development and the invite-only demo."""

    async def is_clean(self, content: bytes) -> bool:
        return True


def create_scanner(settings: ScannerSettings) -> Scanner:
    return NoScanner()
