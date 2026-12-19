"""첨부파일 디스크 저장·안전 읽기·삭제."""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import stat
import tempfile
import uuid
from pathlib import Path
from typing import Protocol

ALLOWED_IMAGE_EXTENSIONS: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/heic": ".heic",
}

_READ_CHUNK_BYTES = 1024 * 1024

_HEIC_BRANDS = frozenset(
    {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevm", b"hevs", b"mif1", b"msf1"}
)


class UploadTooLargeError(Exception):
    """업로드가 상한을 넘었다."""


class StoredImageUnavailableError(Exception):
    """저장 경로·파일 바이트를 확인할 수 없다."""


class _SupportsChunkedRead(Protocol):
    async def read(self, size: int = ...) -> bytes: ...


async def read_upload_within_limit(file: _SupportsChunkedRead, *, max_bytes: int) -> bytes:
    """업로드를 상한까지만 스트리밍으로 읽는다."""
    with io.BytesIO() as buffer:
        while (remaining := max_bytes - buffer.tell()) >= 0:
            chunk = await file.read(min(_READ_CHUNK_BYTES, remaining + 1))
            if not chunk:
                return buffer.getvalue()
            if len(chunk) > remaining:
                break
            buffer.write(chunk)
    raise UploadTooLargeError(f"업로드가 상한({max_bytes:,} bytes)을 넘었습니다")


def sniff_image_extension(data: bytes) -> str | None:
    """매직 바이트로 실제 이미지 형식을 판별한다."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[4:8] == b"ftyp" and data[8:12] in _HEIC_BRANDS:
        return ".heic"
    return None


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_upload(
    base_dir: str,
    *,
    user_id: uuid.UUID,
    sha256: str,
    extension: str,
    data: bytes,
    suffix: str = "",
) -> str:
    """파일을 임시 파일 + 원자적 rename 으로 저장한다. 같은 내용이면 덮어쓰지 않는다."""
    relative = f"{user_id}/{sha256}{suffix}{extension}"
    path = Path(base_dir) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".upload-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, path)
        except Exception:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise
    return relative


def _validate_relative_path(relative_path: str) -> Path:
    path = Path(relative_path)
    if (
        not relative_path
        or path.is_absolute()
        or "\\" in relative_path
        or any(part in {"", ".", ".."} for part in relative_path.split("/"))
    ):
        raise StoredImageUnavailableError
    return path


def read_stored_bytes(base_dir: str, relative_path: str, *, max_bytes: int) -> bytes:
    """`O_NOFOLLOW` dir_fd 순회로 symlink 탈출 없이 안전하게 파일 바이트를 읽는다."""
    path = _validate_relative_path(relative_path)
    descriptors: list[int] = []
    try:
        root = Path(base_dir).resolve(strict=True)
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptors.append(descriptor)
        for part in path.parts[:-1]:
            descriptor = os.open(
                part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor
            )
            descriptors.append(descriptor)
        file_fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
        descriptors.append(file_fd)
        info = os.fstat(file_fd)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= max_bytes:
            raise StoredImageUnavailableError
        with os.fdopen(os.dup(file_fd), "rb") as file:
            data = file.read(max_bytes + 1)
        if len(data) > max_bytes or sniff_image_extension(data) is None:
            raise StoredImageUnavailableError
        return data
    except (OSError, ValueError) as error:
        raise StoredImageUnavailableError from error
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def read_stored_image(
    base_dir: str,
    relative_path: str,
    *,
    content_type: str,
    byte_size: int,
    sha256: str,
    max_bytes: int,
) -> bytes:
    """기존 호환 검증 읽기(원본 바이트·길이·해시 대조)."""
    extension = ALLOWED_IMAGE_EXTENSIONS.get(content_type)
    path = _validate_relative_path(relative_path)
    if extension is None or path.suffix != extension or not 0 < byte_size <= max_bytes:
        raise StoredImageUnavailableError
    data = read_stored_bytes(base_dir, relative_path, max_bytes=max_bytes)
    if (
        len(data) != byte_size
        or sniff_image_extension(data) != extension
        or compute_sha256(data) != sha256
    ):
        raise StoredImageUnavailableError
    return data


def delete_stored_file(base_dir: str, relative_path: str | None) -> None:
    """저장된 파일을 안전하게 삭제한다(없는 파일은 조용히 무시)."""
    if not relative_path:
        return
    try:
        path = _validate_relative_path(relative_path)
    except StoredImageUnavailableError:
        return
    descriptors: list[int] = []
    try:
        root = Path(base_dir).resolve(strict=True)
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptors.append(descriptor)
        for part in path.parts[:-1]:
            descriptor = os.open(
                part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor
            )
            descriptors.append(descriptor)
        os.unlink(path.name, dir_fd=descriptor)
    except OSError:
        return
    finally:
        for fd in reversed(descriptors):
            os.close(fd)
