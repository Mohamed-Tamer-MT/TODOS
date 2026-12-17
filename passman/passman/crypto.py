"""Key derivation (scrypt) and authenticated encryption (AES-256-GCM)."""
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .domain import VaultError

SALT_SIZE = 16
NONCE_SIZE = 12


def new_salt() -> bytes:
    return os.urandom(SALT_SIZE)


class Cipher:
    def __init__(self, master_password: str, salt: bytes):
        kdf = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1)
        self._aead = AESGCM(kdf.derive(master_password.encode("utf-8")))

    def encrypt(self, plaintext: bytes, context: bytes) -> bytes:
        nonce = os.urandom(NONCE_SIZE)
        return nonce + self._aead.encrypt(nonce, plaintext, context)

    def decrypt(self, blob: bytes, context: bytes) -> bytes:
        try:
            return self._aead.decrypt(blob[:NONCE_SIZE], blob[NONCE_SIZE:], context)
        except InvalidTag:
            raise VaultError("Decryption failed: wrong password or altered data.") from None
