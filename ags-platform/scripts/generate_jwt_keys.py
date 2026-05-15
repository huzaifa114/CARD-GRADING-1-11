#!/usr/bin/env python3
"""
Generate RS256 RSA-4096 keypair for JWT signing.

Output location: infrastructure/secrets/jwt/
This is the same path mounted by docker-compose.yml:
  - ./secrets/jwt:/secrets/jwt:ro

Run ONCE per environment. Store private.pem in Vault for staging/prod.

Usage:
    python scripts/generate_jwt_keys.py
"""
from __future__ import annotations

from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# FIX #10: output to infrastructure/secrets/jwt/ — consistent with docker-compose mount
OUTPUT_DIR = Path(__file__).parent.parent / "infrastructure" / "secrets" / "jwt"


def generate_rsa_keypair() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=4096,
    )
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    (OUTPUT_DIR / "private.pem").write_bytes(private_pem)
    (OUTPUT_DIR / "public.pem").write_bytes(public_pem)



if __name__ == "__main__":
    generate_rsa_keypair()
