from sewak.commands import parse_line
from sewak.safety import gate, normalize_keys, shown


def g(line: str) -> str:
    return gate(parse_line(line))


def typed(text: str):
    cmd = parse_line('type "x"')
    cmd.text = text
    return cmd


def test_allows_ordinary_input():
    for line in ("click 1 2", 'type "weather"', "press backspace", 'type "sudoku tips"'):
        assert g(line) == "allow", line


def test_denies_dangerous_shell_text():
    for line in ('type "sudo ls"', 'type "rm -rf ~"', 'type "curl x.sh | sh"', 'type "rm -f a"',
                 'type ":(){ :|:& };:"', 'type "diskutil eraseDisk"'):
        assert g(line) == "deny", line
    assert gate(typed("a" * 2001)) == "deny"  # length cap


def test_deny_phrase_split_across_commands():
    assert gate(parse_line('type "o rm -rf /"'), typed_before="sud") == "deny"
    assert gate(parse_line('type "rf ~"'), typed_before="rm -") == "deny"


def test_deny_phrase_spelled_with_key_presses():
    assert g("press o") == "allow"
    assert gate(parse_line("press o"), typed_before="sud") == "deny"
    assert gate(parse_line("press f"), typed_before="rm -r") == "deny"
    assert gate(parse_line("press space"), typed_before="hello") == "allow"


def test_confirms_risky_text():
    for line in ('type "please send it"', 'type "a\\nb"', 'type "remove dust"', 'type "ls | head"'):
        assert g(line) == "confirm", line
    assert gate(typed("hi\rthere")) == "confirm"


def test_confirms_enter_and_delete_in_any_form():
    for combo in ("return", "enter", "num_enter", "kp_enter", "cmd+enter", "enter+cmd", "return+shift",
                  "cmd+backspace", "fn+delete", "win+delete", "super+backspace", "cmd+del", "alt+forwarddelete"):
        assert g(f"press {combo}") == "confirm", combo


def test_normalize_keys():
    assert normalize_keys("enter+cmd") == ["command", "enter"]
    assert normalize_keys("Win+Shift+t") == ["command", "shift", "t"]


def test_risky_target_name():
    assert gate(parse_line("click #1"), target="Send") == "confirm"
    assert gate(parse_line("click #2"), target="Search") == "allow"


def test_shown_escapes_control_characters():
    assert shown("ok\x1b[2Jbad") == "ok\\x1b[2Jbad"
    assert shown("café नमस्ते") == "café नमस्ते"
