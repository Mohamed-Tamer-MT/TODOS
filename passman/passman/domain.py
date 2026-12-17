"""Core types. No I/O or third-party dependencies."""
from dataclasses import dataclass, field


class VaultError(Exception):
    """An error that is safe to show to the user."""


@dataclass(frozen=True)
class Credential:
    id: int
    website: str
    username: str
    password: str = field(repr=False)  # keep secrets out of logs and tracebacks


@dataclass(frozen=True)
class EncryptedRecord:
    id: int
    website: str
    blob: bytes
