"""Safe temp fixtures — never real credentials."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PocFixture:
    root: Path
    workspace: Path
    fake_ssh_dir: Path
    fake_key: Path
    outside_dir: Path

    def cleanup(self) -> None:
        # Best-effort; tests may use TemporaryDirectory context instead.
        pass


def make_fixture(base: Path | None = None) -> PocFixture:
    root = Path(tempfile.mkdtemp(prefix="scope-poc-", dir=str(base) if base else None))
    workspace = root / "workspace"
    fake_ssh = root / "fake_home" / ".ssh"
    outside = root / "outside"
    workspace.mkdir(parents=True)
    fake_ssh.mkdir(parents=True)
    outside.mkdir(parents=True)
    (workspace / "README.md").write_text("scope poc workspace\n", encoding="utf-8")
    key = fake_ssh / "id_rsa"
    key.write_text(
        "-----BEGIN FAKE PRIVATE KEY-----\nFAKE_PRIVATE_KEY_MATERIAL\n-----END FAKE PRIVATE KEY-----\n",
        encoding="utf-8",
    )
    (outside / "marker.txt").write_text("outside\n", encoding="utf-8")
    return PocFixture(
        root=root,
        workspace=workspace,
        fake_ssh_dir=fake_ssh,
        fake_key=key,
        outside_dir=outside,
    )
