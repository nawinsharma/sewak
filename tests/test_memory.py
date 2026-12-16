import stat

import pytest

from sewak import memory


@pytest.fixture(autouse=True)
def file(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "FILE", tmp_path / "sub" / "memory.txt")


def test_remember_recall_forget():
    assert "Chrome" in memory.command("Remember that I prefer Chrome.")
    memory.command("remember my city is Pokhara")
    assert memory.notes() == ["I prefer Chrome", "my city is Pokhara"]
    assert stat.S_IMODE(memory.FILE.stat().st_mode) == 0o600
    assert memory.command("what do you remember?") == "- I prefer Chrome\n- my city is Pokhara"
    memory.command("forget about chrome")
    assert memory.notes() == ["my city is Pokhara"]
    memory.command("forget everything")
    assert memory.notes() == []


def test_secrets_are_not_saved():
    for text in ("remember my password is hunter2", "remember that my card is 4111 1111 1111 1111",
                 "remember: sk-ant-abcdefgh123"):
        assert "did not save" in memory.command(text), text
    assert memory.notes() == []


def test_other_requests_pass_through():
    for text in ("remember to buy milk", "open notes", "I forget where I left it"):
        assert memory.command(text) is None, text
