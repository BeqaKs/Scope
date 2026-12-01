import json
from pathlib import Path

from scope.adapters.backup import create_backup, restore_backup
from scope.config.paths import scope_paths


def test_backup_round_trip(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    cursor = home / ".cursor"
    cursor.mkdir(parents=True)
    hooks = cursor / "hooks.json"
    hooks.write_text('{"version":1,"hooks":{"sessionStart":[{"command":"./a.sh"}]}}\n', encoding="utf-8")

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    paths = scope_paths()
    paths.ensure()

    backup = create_backup(paths, [hooks], meta={"t": 1})
    assert (backup.backup_dir / "manifest.json").is_file()

    hooks.write_text('{"version":1,"hooks":{}}\n', encoding="utf-8")
    restored = restore_backup(backup.backup_dir)
    assert str(hooks) in restored
    data = json.loads(hooks.read_text(encoding="utf-8"))
    assert data["hooks"]["sessionStart"][0]["command"] == "./a.sh"
