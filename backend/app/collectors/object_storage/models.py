from dataclasses import dataclass


@dataclass(frozen=True)
class ObjectCandidate:
    storage_key: str
    sha256_hash: str
    file_size_bytes: int
    mime_type: str

class ObjectIntegrityError(Exception):
    """An object's contents failed integrity verification"""