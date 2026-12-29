from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Parent of every model. Tables start in phase 2."""
