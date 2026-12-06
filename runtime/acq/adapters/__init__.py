"""Adapter registry imports.

Importing this module registers every adapter the runtime ships with.
"""

from . import filesystem  # noqa: F401
from .base import AdapterError, EmailAdapter, SendResult, get, register, registry  # noqa: F401
