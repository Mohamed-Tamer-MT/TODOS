"""Use cases: the only layer that joins encryption and storage."""
import json

from .crypto import Cipher, new_salt
from .domain import Credential, VaultError

MIN_MASTER_LENGTH = 12
VERIFIER_TEXT = b"passman-vault-v1"
VERIFIER_CONTEXT = b"verifier"


def _context(website: str) -> bytes:
    # Binds ciphertext to its website, so editing or swapping it is detected.
    return b"credential:" + website.encode("utf-8")


class Vault:
    def __init__(self, repository, cipher: Cipher):
        self._repo = repository
        self._cipher = cipher

    @staticmethod
    def exists(repository) -> bool:
        return repository.load_meta() is not None

    @classmethod
    def create(cls, repository, master_password: str) -> "Vault":
        if cls.exists(repository):
            raise VaultError("Vault already exists.")
        if len(master_password) < MIN_MASTER_LENGTH:
            raise VaultError(f"Master password needs {MIN_MASTER_LENGTH}+ characters.")
        salt = new_salt()
        cipher = Cipher(master_password, salt)
        repository.save_meta(salt, cipher.encrypt(VERIFIER_TEXT, VERIFIER_CONTEXT))
        return cls(repository, cipher)

    @classmethod
    def unlock(cls, repository, master_password: str) -> "Vault":
        meta = repository.load_meta()
        if meta is None:
            raise VaultError("No vault found.")
        salt, verifier = meta
        cipher = Cipher(master_password, salt)
        cipher.decrypt(verifier, VERIFIER_CONTEXT)  # raises on a wrong password
        return cls(repository, cipher)

    def add(self, website: str, username: str, password: str) -> int:
        website, username = website.strip(), username.strip()
        if not (website and username and password):
            raise VaultError("Website, username and password are all required.")
        if not (website.isprintable() and username.isprintable()):
            raise VaultError("Website and username cannot contain control characters.")
        payload = json.dumps({"u": username, "p": password}).encode("utf-8")
        return self._repo.add(website, self._cipher.encrypt(payload, _context(website)))

    def search(self, term: str) -> list[Credential]:
        results = []
        for record in self._repo.search(term.strip()):
            data = json.loads(self._cipher.decrypt(record.blob, _context(record.website)))
            results.append(Credential(record.id, record.website, data["u"], data["p"]))
        return results

    def delete(self, record_id: int) -> None:
        if not self._repo.delete(record_id):
            raise VaultError("No entry with that ID.")
