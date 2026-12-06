"""Adapter seam.

Adapters take an injected workspace so tests can point them at a temp directory,
and they return a result object rather than raising for a remote failure: the
message row records what actually happened.
"""

from dataclasses import dataclass, field


@dataclass
class SendResult:
    status: str
    provider_id: str = None
    error: str = None
    detail: dict = field(default_factory=dict)

    def as_dict(self):
        return {
            "status": self.status,
            "provider_id": self.provider_id,
            "error": self.error,
            "detail": self.detail,
        }


class AdapterError(Exception):
    pass


class EmailAdapter:
    name = "base"
    requires_network = False

    def __init__(self, workspace):
        self.workspace = workspace

    def send(self, payload):
        raise AdapterError(f"{self.name} adapter is not implemented")


_REGISTRY = {}


def register(adapter_cls):
    _REGISTRY[adapter_cls.name] = adapter_cls
    return adapter_cls


def registry():
    return dict(_REGISTRY)


def get(name, workspace):
    from ..errors import NotFound

    if name not in _REGISTRY:
        raise NotFound(
            f"no adapter named {name}",
            field="--adapter",
            hint="available: " + ", ".join(sorted(_REGISTRY)) or "none",
        )
    return _REGISTRY[name](workspace)
