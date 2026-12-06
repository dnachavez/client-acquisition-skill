"""Prefixed, time-sortable identifiers (ULID layout, stdlib only)."""

import os
import time

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _encode(value, length):
    out = []
    for _ in range(length):
        out.append(CROCKFORD[value % 32])
        value //= 32
    return "".join(reversed(out))


def new_id(prefix):
    timestamp = _encode(int(time.time() * 1000), 10)
    randomness = _encode(int.from_bytes(os.urandom(10), "big"), 16)
    return f"{prefix}_{timestamp}{randomness}".lower()
