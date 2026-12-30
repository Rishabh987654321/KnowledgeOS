"""Settings loaded from the environment, failing with the names of what is wrong."""

import sys
from enum import StrEnum
from typing import Literal, NoReturn

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(StrEnum):
    development = "development"
    test = "test"
    demo = "demo"
    production = "production"


class ConfigError(Exception):
    """Names the bad variables. Never contains their values, which may be secrets."""


class CommonSettings(BaseSettings):
    # hide_input_in_errors keeps passwords in URLs out of error text.
    model_config = SettingsConfigDict(
        env_file=".env", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    app_env: AppEnv = AppEnv.development
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    traces_url: str | None = None  # where to send timings, such as http://localhost:4318


def load_settings[T: CommonSettings](cls: type[T]) -> T:
    try:
        return cls()
    except ValidationError as exc:
        problems = []
        for error in exc.errors(include_input=False, include_url=False, include_context=False):
            name = ".".join(str(part) for part in error["loc"]).upper()
            if error["type"] == "missing":
                problems.append(f"{name} is missing")
            else:
                problems.append(f"{name}: {error['msg']}" if name else error["msg"])
        raise ConfigError("Invalid configuration: " + "; ".join(problems)) from None


def exit_config_error(exc: ConfigError) -> NoReturn:
    print(exc, file=sys.stderr)
    raise SystemExit(1)
