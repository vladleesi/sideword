"""Validate the bundled web client's raw P-256 public keys using OpenSSL."""

from functools import lru_cache

from cryptography.hazmat.primitives.asymmetric import ec


def valid_public_key(value: bytes) -> bool:
    """Accept only a valid uncompressed SEC1 point on P-256."""
    if len(value) != 65 or value[0] != 4:
        return False
    return _point_on_curve(bytes(value))


@lru_cache(maxsize=4096)
def _point_on_curve(value: bytes) -> bool:
    # The result depends only on these 65 public bytes, so repeated checks are free.
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), value)
    except ValueError:
        return False
    return True
