from poc.redact import redact_obj, redact_text


def test_redacts_token_assignment() -> None:
    assert "[REDACTED]" in redact_text("token=supersecretvalue")


def test_redacts_fake_key_material() -> None:
    assert redact_text("FAKE_PRIVATE_KEY_MATERIAL") == "[REDACTED]"


def test_redacts_nested_objects() -> None:
    payload = {"note": "Authorization: Bearer abc.def", "ok": 1}
    out = redact_obj(payload)
    assert out["ok"] == 1
    assert "REDACTED" in out["note"]
