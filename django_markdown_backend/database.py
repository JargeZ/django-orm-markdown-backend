"""DB-API-like exception namespace expected by Django's ``DatabaseErrorWrapper``.

The backend raises Django's own exception classes, so they are exposed unchanged.
"""

from django.db.utils import (
    DatabaseError,
    DataError,
    Error,
    IntegrityError,
    InterfaceError,
    InternalError,
    NotSupportedError,
    OperationalError,
    ProgrammingError,
)

__all__ = [
    "DataError",
    "DatabaseError",
    "Error",
    "IntegrityError",
    "InterfaceError",
    "InternalError",
    "NotSupportedError",
    "OperationalError",
    "ProgrammingError",
]


def Binary(value: bytes | bytearray | memoryview) -> bytes:
    """DB-API constructor used by ``BinaryField.get_db_prep_value``."""
    return bytes(value)
