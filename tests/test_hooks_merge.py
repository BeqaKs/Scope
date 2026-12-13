from scope.adapters.cursor.hooks_merge import (
    SCOPE_HOOK_EVENTS,
    is_scope_hook_entry,
    merge_hooks,
    strip_scope_hooks,
)


def test_merge_preserves_existing_hooks() -> None:
    existing = {
        "version": 1,
        "hooks": {
            "beforeShellExecution": [{"command": "./mine.sh"}],
            "sessionStart": [{"command": "./start.sh"}],
        },
    }
    merged = merge_hooks(existing, guard_command="SCOPE_PROFILE_MARKERS='[]' python3 /tmp/.scope/hooks/cursor_guard.py")
    shell = merged["hooks"]["beforeShellExecution"]
    assert any(e.get("command") == "./mine.sh" for e in shell)
    assert any(is_scope_hook_entry(e) for e in shell)
    assert merged["hooks"]["sessionStart"][0]["command"] == "./start.sh"
    for event in SCOPE_HOOK_EVENTS:
        assert event in merged["hooks"]
    assert merged["hooks"]["preToolUse"][-1].get("matcher") == "Write|Delete"


def test_merge_idempotent() -> None:
    cmd = "python3 /home/x/.scope/hooks/cursor_guard.py"
    once = merge_hooks(None, guard_command=cmd)
    twice = merge_hooks(once, guard_command=cmd)
    entries = twice["hooks"]["beforeShellExecution"]
    assert sum(1 for e in entries if is_scope_hook_entry(e)) == 1


def test_strip_scope_hooks() -> None:
    doc = merge_hooks(
        {"version": 1, "hooks": {"beforeShellExecution": [{"command": "./keep.sh"}]}},
        guard_command="python3 /x/.scope/hooks/cursor_guard.py",
    )
    stripped = strip_scope_hooks(doc)
    assert stripped is not None
    assert all(not is_scope_hook_entry(e) for e in stripped["hooks"]["beforeShellExecution"])
