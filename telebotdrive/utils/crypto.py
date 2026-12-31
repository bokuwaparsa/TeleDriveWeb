"""Optional client-side AES-256-GCM encryption.

Off by default. When enabled (``TELEBOTDRIVE_ENCRYPT=1`` plus a passphrase),
each stored chunk is independently encrypted:

    blob = b"TBDENC1" + 12-byte random nonce + AES-256-GCM ciphertext

The part index is bound as AAD so parts can never be reordered undetected.
The 256-bit key is derived from the passphrase with scrypt.

The ``TBDENC1`` magic also lets downloads auto-detect encrypted content even
if the index flag is lost, and lets us skip double-decryption.
"""

import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

__all__ = ["CryptoBox", "ENCRYPTION_MAGIC"]

ENCRYPTION_MAGIC = b"TBDENC1"
_NONCE_LEN = 12
_SALT = b"TeleBotDrive-v1-key-derivation"  # fixed app salt; nonce is per-blob
_SCRYPT_PARAMS = {"length": 32, "n": 2 ** 14, "r": 8, "p": 1}


class CryptoBox:
    def __init__(self, passphrase: str = ""):
        self.enabled = bool(passphrase)
        self._key = None
        if self.enabled:
            kdf = Scrypt(salt=_SALT, **_SCRYPT_PARAMS)
            self._key = kdf.derive(passphrase.encode("utf-8"))

    @staticmethod
    def is_encrypted(blob: bytes) -> bool:
        return blob[:len(ENCRYPTION_MAGIC)] == ENCRYPTION_MAGIC

    def encrypt(self, plaintext: bytes, part_index: int = 0) -> bytes:
        if not self.enabled:
            return plaintext
        nonce = os.urandom(_NONCE_LEN)
        aad = part_index.to_bytes(8, "big")
        ct = AESGCM(self._key).encrypt(nonce, plaintext, aad)
        return ENCRYPTION_MAGIC + nonce + ct

    def decrypt(self, blob: bytes, part_index: int = 0) -> bytes:
        if not self.enabled:
            if CryptoBox.is_encrypted(blob):
                raise ValueError(
                    "data is encrypted but no encryption key is configured "
                    "(set TELEBOTDRIVE_ENCRYPTION_KEY)")
            return blob
        if not CryptoBox.is_encrypted(blob):
            # stored before encryption was enabled
            return blob
        nonce = blob[len(ENCRYPTION_MAGIC):len(ENCRYPTION_MAGIC) + _NONCE_LEN]
        ct = blob[len(ENCRYPTION_MAGIC) + _NONCE_LEN:]
        aad = part_index.to_bytes(8, "big")
        return AESGCM(self._key).decrypt(nonce, ct, aad)
