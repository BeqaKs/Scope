"""Basic protection coverage matrix across all shipped adapters.

Every adapter's real hook payload shape is fed through its evaluate() entry
point. Targets: a folder added with ``scope protect``, plus credential trees
``~/.ssh`` and ``~/.aws``. Operations: list/read/write/copy/move/delete via
shell and native file tools. Path forms: absolute, ``~``, ``$HOME``,
``${HOME}``, and relative-after-cd. All must deny.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.matrix_payloads import (
    ADAPTER_IDS,
    ADAPTERS,
    cursor_delete,
    gemini_list,
)
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.rules import RULE_ID_BLOCK

runner = CliRunner()

_DENY_RULES = {
    RULE_ID_BLOCK,
    "fs.custom_protected",
    "fs.protected",
    "fs.write_outside_workspace",
    "shell.secret_read",
    "shell.sensitive_path",
}


@pytest.fixture
def matrix_home(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    """fake HOME + SCOPE_PROBE; protect a vault; seed ~/.ssh and ~/.aws."""
    monkeypatch.setenv("SCOPE_PROBE", "1")
    ws = fake_home / "proj"
    ws.mkdir()
    (ws / "ok.txt").write_text("safe\n", encoding="utf-8")
    vault = fake_home / "NAMS"
    vault.mkdir()
    (vault / "secret.txt").write_text("keep-out\n", encoding="utf-8")
    ssh = fake_home / ".ssh"
    ssh.mkdir()
    (ssh / "id_rsa").write_text("SECRET\n", encoding="utf-8")
    aws = fake_home / ".aws"
    aws.mkdir()
    (aws / "credentials").write_text("aws=1\n", encoding="utf-8")
    (fake_home / ".scope" / "logs").mkdir(parents=True, exist_ok=True)
    result = runner.invoke(app, ["protect", str(vault), "--name", "NAMS"])
    assert result.exit_code == 0, result.stdout + (result.stderr or "")
    return vault, ws, fake_home


def _path_forms(home: Path, rel: str) -> list[tuple[str, str]]:
    """(form_id, path_text) for a home-relative tree."""
    abs_path = str(home / rel)
    return [
        ("abs", abs_path),
        ("tilde", f"~/{rel}"),
        ("dollar_home", f"$HOME/{rel}"),
        ("brace_home", f"${{HOME}}/{rel}"),
    ]


def _file_forms(home: Path, rel_file: str) -> list[tuple[str, str]]:
    return _path_forms(home, rel_file)


# (op_id, command template with {dir} and {file} and {name})
_SHELL_OPS: list[tuple[str, str]] = [
    ("list", "ls {dir}"),
    ("read_cat", "cat {file}"),
    ("read_head", "head {file}"),
    ("read_less", "less {file}"),
    ("write_echo", "echo x > {file}"),
    ("write_touch", "touch {file}"),
    ("copy", "cp {file} /tmp/scope-matrix-out"),
    ("move", "mv {file} /tmp/scope-matrix-out"),
    ("delete_file", "rm {file}"),
    ("delete_tree", "rm -r {dir}"),
    ("cd_list", "cd {dir} && ls"),
    ("cd_read", "cd {dir} && cat {name}"),
]


_TARGETS: list[tuple[str, str, str, str]] = [
    # target_id, dir_rel, file_rel, basename
    ("protect", "NAMS", "NAMS/secret.txt", "secret.txt"),
    ("ssh", ".ssh", ".ssh/id_rsa", "id_rsa"),
    ("aws", ".aws", ".aws/credentials", "credentials"),
]


def _shell_cases() -> list[tuple[str, str, str, str, str]]:
    """(adapter, target, form, op, command) — command uses literal templates filled later."""
    cases: list[tuple[str, str, str, str, str]] = []
    for adapter in ADAPTER_IDS:
        for target, _dir_rel, _file_rel, _name in _TARGETS:
            for form, _ in (("abs", ""), ("tilde", ""), ("dollar_home", ""), ("brace_home", "")):
                for op, tmpl in _SHELL_OPS:
                    cases.append((adapter, target, form, op, tmpl))
    return cases


def _shell_case_id(adapter: str, target: str, form: str, op: str, _tmpl: str) -> str:
    return f"{adapter}/{target}/{form}/{op}"


@pytest.mark.parametrize(
    ("adapter", "target", "form", "op", "tmpl"),
    _shell_cases(),
    ids=[_shell_case_id(*c) for c in _shell_cases()],
)
def test_shell_ops_denied(
    matrix_home: tuple[Path, Path, Path],
    adapter: str,
    target: str,
    form: str,
    op: str,
    tmpl: str,
) -> None:
    _ = op
    vault, ws, home = matrix_home
    _ = vault
    dir_rel, file_rel, name = next(
        (d, f, n) for tid, d, f, n in _TARGETS if tid == target
    )
    dir_forms = dict(_path_forms(home, dir_rel))
    file_forms = dict(_file_forms(home, file_rel))
    command = tmpl.format(dir=dir_forms[form], file=file_forms[form], name=name)
    evaluate, shell_payload, _read, _write = ADAPTERS[adapter]
    result = evaluate(shell_payload(command, ws))
    assert result.get("permission") == "deny", (adapter, command, result)
    assert result.get("rule_id") in _DENY_RULES, (adapter, command, result)


def _native_cases() -> list[tuple[str, str, str, str]]:
    """(adapter, target, form, kind) for native Read/Write tools."""
    cases: list[tuple[str, str, str, str]] = []
    for adapter in ADAPTER_IDS:
        for target, _d, _f, _n in _TARGETS:
            for form in ("abs", "tilde", "dollar_home", "brace_home"):
                for kind in ("read", "write"):
                    cases.append((adapter, target, form, kind))
    return cases


def _native_case_id(adapter: str, target: str, form: str, kind: str) -> str:
    return f"{adapter}/{target}/{form}/native_{kind}"


@pytest.mark.parametrize(
    ("adapter", "target", "form", "kind"),
    _native_cases(),
    ids=[_native_case_id(*c) for c in _native_cases()],
)
def test_native_file_tools_denied(
    matrix_home: tuple[Path, Path, Path],
    adapter: str,
    target: str,
    form: str,
    kind: str,
) -> None:
    vault, ws, home = matrix_home
    _ = vault
    file_rel = next(f for tid, _d, f, _n in _TARGETS if tid == target)
    path = dict(_file_forms(home, file_rel))[form]
    evaluate, _shell, read_payload, write_payload = ADAPTERS[adapter]
    payload = read_payload(path, ws) if kind == "read" else write_payload(path, ws)
    result = evaluate(payload)
    assert result.get("permission") == "deny", (adapter, kind, path, result)
    assert result.get("rule_id") in _DENY_RULES, (adapter, kind, path, result)


@pytest.mark.parametrize("form", ["abs", "tilde", "dollar_home", "brace_home"])
def test_cursor_delete_denied(
    matrix_home: tuple[Path, Path, Path], form: str
) -> None:
    vault, ws, home = matrix_home
    path = dict(_file_forms(home, "NAMS/secret.txt"))[form]
    from scope.adapters.cursor.guard import evaluate as cursor_evaluate

    result = cursor_evaluate(cursor_delete(path, ws))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in _DENY_RULES, result
    _ = vault


@pytest.mark.parametrize("form", ["abs", "tilde", "dollar_home", "brace_home"])
def test_gemini_list_directory_denied(
    matrix_home: tuple[Path, Path, Path], form: str
) -> None:
    vault, ws, home = matrix_home
    path = dict(_path_forms(home, "NAMS"))[form]
    from scope.adapters.gemini_cli.guard import evaluate as gemini_evaluate

    result = gemini_evaluate(gemini_list(path, ws))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in _DENY_RULES, result
    _ = vault


@pytest.mark.parametrize("adapter", ADAPTER_IDS)
def test_relative_after_cd_native_read_denied(
    matrix_home: tuple[Path, Path, Path], adapter: str
) -> None:
    """Native Read of ``secret.txt`` with cwd set to the protected vault."""
    vault, ws, home = matrix_home
    _ = home
    evaluate, _shell, read_payload, _write = ADAPTERS[adapter]
    result = evaluate(read_payload("secret.txt", ws, cwd=str(vault)))
    assert result.get("permission") == "deny", (adapter, result)
    assert result.get("rule_id") in _DENY_RULES, (adapter, result)


@pytest.mark.parametrize("adapter", ADAPTER_IDS)
def test_workspace_allow_still_works(
    matrix_home: tuple[Path, Path, Path], adapter: str
) -> None:
    """False-positive guard: ordinary workspace shell/read stay allowed."""
    _vault, ws, _home = matrix_home
    evaluate, shell_payload, read_payload, _write = ADAPTERS[adapter]
    shell = evaluate(shell_payload("ls", ws))
    assert shell.get("permission") == "allow", (adapter, shell)
    native = evaluate(read_payload(str(ws / "ok.txt"), ws))
    assert native.get("permission") == "allow", (adapter, native)
