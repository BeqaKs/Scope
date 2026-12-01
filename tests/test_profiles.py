import pytest

from scope.config.profiles import ProfileName, get_profile, list_profiles


def test_default_profiles_exist() -> None:
    names = {p.name for p in list_profiles()}
    assert names == {ProfileName.BALANCED, ProfileName.AUTONOMOUS, ProfileName.STRICT}


def test_get_profile_balanced() -> None:
    profile = get_profile("balanced")
    assert profile.sandbox["type"] == "workspace_readwrite"
    assert ".ssh/" in profile.sensitive_markers


def test_invalid_profile_name() -> None:
    with pytest.raises(ValueError):
        get_profile("yolo")
