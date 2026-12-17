"""Private server-only temporary artifact storage and guaranteed cleanup helpers."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from app.ai.contracts import AllowedImageMime
from app.ai.errors import AIConfigurationInvalidError, AIInvalidResponseError

_MIME_TO_EXT: dict[AllowedImageMime, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _default_private_temp_root() -> Path:
    return Path(tempfile.gettempdir()) / "ruumivo_ai_generation"


def _assert_safe_private_root(root: Path) -> Path:
    """Rejects temp roots inside repository, static web assets, or unsafe symlinks."""
    resolved = root.resolve()
    if root.exists() and root.is_symlink():
        raise AIConfigurationInvalidError(
            message="Temporary AI artifact directory must not be a symbolic link."
        )
    if resolved.is_relative_to(_REPO_ROOT):
        raise AIConfigurationInvalidError(
            message="Temporary AI artifact root must reside outside the application repository and web directories."
        )
    normalized_parts = {part.lower() for part in resolved.parts}
    if "public" in normalized_parts or "web" in normalized_parts:
        raise AIConfigurationInvalidError(
            message="Temporary AI artifact root cannot target public or static web directories."
        )
    return resolved


@dataclass(frozen=True)
class TempArtifactWrite:
    """Metadata referencing a temporary artifact written strictly inside a private run directory."""

    relative_ref: str
    path: Path
    size_bytes: int


class ManagedTempArtifactStore:
    """Writes ephemeral generated artifacts with restricted permissions and deterministic cleanup."""

    def __init__(
        self,
        *,
        temp_root: Path | None = None,
        max_artifact_bytes: int = 20 * 1024 * 1024,
    ) -> None:
        self._base_root = _assert_safe_private_root(temp_root or _default_private_temp_root())
        self._max_artifact_bytes = max_artifact_bytes

    @contextmanager
    def open_run(self, *, run_token: str | None = None) -> Iterator[TempArtifactRunHandle]:
        """Creates an isolated 0o700 run directory and deletes all contents upon context exit."""
        del run_token  # Never embed user/external tokens directly into filesystem paths.
        self._base_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self._base_root, 0o700)

        run_dir = self._base_root / f"run_{uuid.uuid4().hex}"
        run_dir.mkdir(parents=False, exist_ok=False, mode=0o700)
        os.chmod(run_dir, 0o700)
        handle = TempArtifactRunHandle(
            run_dir=run_dir,
            max_artifact_bytes=self._max_artifact_bytes,
        )
        try:
            yield handle
        finally:
            handle.cleanup()


class TempArtifactRunHandle:
    """Scoped temporary artifact writer bound to one generation execution."""

    def __init__(self, *, run_dir: Path, max_artifact_bytes: int) -> None:
        self._run_dir = run_dir.resolve()
        self._max_artifact_bytes = max_artifact_bytes
        self._closed = False

    @property
    def run_dir(self) -> Path:
        return self._run_dir

    def write_artifact(
        self,
        *,
        output_index: int,
        content_type: AllowedImageMime,
        data: bytes,
    ) -> TempArtifactWrite:
        """Persists validated artifact bytes into a restrictive 0o600 server file cleanly."""
        if self._closed:
            raise RuntimeError("Cannot write to a closed temporary artifact run handle.")
        if len(data) > self._max_artifact_bytes:
            raise AIInvalidResponseError(
                message="Generated artifact exceeds temporary file byte limit."
            )

        ext = _MIME_TO_EXT[content_type]
        filename = f"output_{output_index}_{uuid.uuid4().hex}{ext}"
        target = (self._run_dir / filename).resolve()
        if not target.is_relative_to(self._run_dir):
            raise AIConfigurationInvalidError(
                message="Refused unsafe temporary artifact target outside scoped directory."
            )

        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
        except Exception:
            if target.exists():
                target.unlink(missing_ok=True)
            raise

        return TempArtifactWrite(
            relative_ref=f"{self._run_dir.name}/{filename}",
            path=target,
            size_bytes=len(data),
        )

    def cleanup(self) -> None:
        """Deletes the entire scoped run directory and all generated files safely."""
        if self._closed:
            return
        self._closed = True
        if self._run_dir.exists():
            shutil.rmtree(self._run_dir, ignore_errors=True)
