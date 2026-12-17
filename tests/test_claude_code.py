from pathlib import Path

import pytest

from sewak import claude_code, providers


@pytest.fixture(autouse=True)
def fake_cli(monkeypatch, tmp_path):
    monkeypatch.setattr(claude_code, "find", lambda: str(Path(__file__).parent / "fake_claude.py"))
    monkeypatch.setattr(claude_code, "WORKDIR", tmp_path)
    yield
    claude_code.close()


def ask(text="hi"):
    return providers.stream("claude-code:sonnet", "sys", [("text", text)])


def test_one_process_serves_a_task_and_the_next_starts_clean():
    assert "".join(ask()) == 'press cmd+t\nsay "turn 1"'
    assert "".join(ask()).endswith('"turn 2"')
    pid = claude_code._session.proc.pid
    providers.end_task()  # a fresh conversation, already started
    assert claude_code._session.proc.pid != pid
    assert "".join(ask()).endswith('"turn 1"')


def test_prewarm_is_reused():
    providers.prewarm("claude-code:sonnet", "sys")
    pid = claude_code._session.proc.pid
    assert "".join(ask()) == 'press cmd+t\nsay "turn 1"' and claude_code._session.proc.pid == pid


def test_rest_of_an_abandoned_reply_never_leaks_into_the_next():
    reply = ask()
    assert next(reply) == "press "
    reply.close()
    assert "".join(ask()) == 'press cmd+t\nsay "turn 2"'


def test_cli_errors_are_clear(monkeypatch):
    with pytest.raises(providers.ProviderError, match="Not logged in"):
        list(ask("fail"))

    def missing():
        raise claude_code.Failed("Claude Code is not installed.")
    claude_code.close()
    monkeypatch.setattr(claude_code, "find", missing)
    with pytest.raises(providers.ProviderError, match="not installed"):
        list(ask())


def test_environment_drops_keys_and_parent_session():
    env = claude_code.environment({"PATH": "/bin", "ANTHROPIC_API_KEY": "k", "CLAUDECODE": "1",
                                   "CLAUDE_CODE_SSE_PORT": "1", "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CONFIG_DIR": "/c"})
    assert env == {"PATH": "/bin", "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CONFIG_DIR": "/c"}


def test_bare_name_means_sonnet():
    assert providers.split("claude-code") == ("claude-code", "sonnet")
    assert providers.split("claude-code:haiku") == ("claude-code", "haiku")


def test_a_long_task_moves_to_a_spare_that_is_already_running():
    turns = []
    for _ in range(claude_code.SWAP_AFTER + 1):
        spare = claude_code._spare
        turns.append("".join(ask()).split('"')[1])
    assert turns == ["turn 1", "turn 2", "turn 3", "turn 1"]
    assert spare is not None and claude_code._session is spare
