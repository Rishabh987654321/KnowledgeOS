import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.schemas.identity import Email

# Control characters could change how a message looks in the terminal it is read in.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def printable(value: str) -> str:
    return _CONTROL.sub("", value.replace("\r\n", "\n"))


Line = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\r\n]+$"),
    AfterValidator(printable),
]
Text = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=10, max_length=4000),
    AfterValidator(printable),
]


class ContactCreate(BaseModel):
    name: Line
    email: Annotated[Email, AfterValidator(printable)]
    topic: Literal["question", "problem", "privacy", "other"] = "question"
    message: Text
    website: str = Field(
        default="",
        max_length=200,
        description="Hidden in the form. Only programs fill it in, and their message is dropped.",
    )
