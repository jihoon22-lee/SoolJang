"""DB 에 저장하는 시크릿(AI·검색 API 키 등)의 대칭 암호화와 키 회전.

`cryptography` 의 `Fernet`/`MultiFernet`(AES-128-CBC + HMAC)을 쓴다.
`previous_keys` 를 함께 넘기면 이전 마스터 키로 암호화한 값도 무중단 복호화하고,
`rotate_secret` 으로 현재 마스터 키에 맞춰 재암호화할 수 있다.
"""

from collections.abc import Sequence

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

__all__ = ["InvalidToken", "decrypt_secret", "encrypt_secret", "rotate_secret"]


def _build_cipher(*, master_key: str, previous_keys: Sequence[str] = ()) -> MultiFernet:
    keys = [master_key, *(key for key in previous_keys if key and key != master_key)]
    return MultiFernet([Fernet(key.encode()) for key in keys])


def encrypt_secret(plaintext: str, *, master_key: str) -> bytes:
    """현재 마스터 키로 평문을 암호화한다."""
    return Fernet(master_key.encode()).encrypt(plaintext.encode())


def decrypt_secret(ciphertext: bytes, *, master_key: str, previous_keys: Sequence[str] = ()) -> str:
    """현재 또는 이전 마스터 키로 암호문을 복원한다."""
    return (
        _build_cipher(master_key=master_key, previous_keys=previous_keys)
        .decrypt(ciphertext)
        .decode()
    )


def rotate_secret(
    ciphertext: bytes, *, master_key: str, previous_keys: Sequence[str] = ()
) -> bytes:
    """이전 키로 암호화된 암호문을 현재 마스터 키로 재암호화한다."""
    return _build_cipher(master_key=master_key, previous_keys=previous_keys).rotate(ciphertext)
