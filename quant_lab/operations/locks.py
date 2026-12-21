"""POSIX process ownership for the supported single-host Linux/macOS deployment."""

import os
from pathlib import Path


class StateLease:
    def __init__(self, directory: Path, name="platform"):
        if name not in {"platform", "research-worker"} or directory.is_symlink():
            raise ValueError("Invalid state ownership request")
        self.directory, self.name, self.fd = directory, name, None

    def __enter__(self):
        import fcntl

        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.chmod(0o700)
        path = self.directory / ("." + self.name + ".lock")
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(descriptor)
            raise RuntimeError("This application state is owned by another process") from None
        self.fd = descriptor
        return self

    def __exit__(self, *args):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
