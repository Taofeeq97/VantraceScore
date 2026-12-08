"""UUID version 7.

The timestamp sits in the high bits, so Postgres B-tree inserts append
instead of landing on random pages. Layout follows RFC 9562.
"""

import os
import time
import uuid

_TIMESTAMP_BITS = 48
_VERSION_BITS = 4
_RAND_A_BITS = 12
_VARIANT_BITS = 2
_RAND_B_BITS = 62


def uuid7() -> uuid.UUID:
    timestamp_ms = time.time_ns() // 1_000_000
    timestamp = timestamp_ms & ((1 << _TIMESTAMP_BITS) - 1)
    rand_a = int.from_bytes(os.urandom(2), "big") & ((1 << _RAND_A_BITS) - 1)
    rand_b = int.from_bytes(os.urandom(8), "big") & ((1 << _RAND_B_BITS) - 1)
    value = (
        (timestamp << (_VERSION_BITS + _RAND_A_BITS + _VARIANT_BITS + _RAND_B_BITS))
        | (0x7 << (_RAND_A_BITS + _VARIANT_BITS + _RAND_B_BITS))
        | (rand_a << (_VARIANT_BITS + _RAND_B_BITS))
        | (0b10 << _RAND_B_BITS)
        | rand_b
    )
    return uuid.UUID(int=value)
