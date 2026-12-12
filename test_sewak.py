from PIL import Image

from sewak import Guard, diff, gate, parse_line, shown


def test_parse():
    c = parse_line("click 10 20")
    assert (c.verb, c.nums, c.button) == ("click", [10, 20], "left")
    assert parse_line("- `click(10, 20) right`").button == "right"
    assert parse_line("1. drag 1 2 3 4").nums == [1, 2, 3, 4]
    assert parse_line('type "hello world"').text == "hello world"
    assert parse_line("type “smart”").text == "smart"
    assert parse_line("press cmd+L").text == "cmd+l"
    assert parse_line('done "ok"').verb == "done"
    assert parse_line("I will click the button") is None
    assert parse_line("click 10") is None
    assert parse_line("click a b") is None
    assert parse_line("") is None
    assert parse_line('type "Hi, Sam (test)"').text == "Hi, Sam (test)"


def test_gate():
    g = lambda line: gate(parse_line(line))
    assert g("press return") == "confirm"
    assert g("press cmd+return") == "confirm"
    assert g('type "please send it"') == "confirm"
    assert g('type "a\\nb"') == "confirm"
    assert g("press cmd+backspace") == "confirm"
    assert g("press backspace") == "allow"
    assert g('type "weather"') == "allow"
    assert g('type "remove dust"') == "confirm"
    assert g("click 1 2") == "allow"
    for bad in ['type "sudo ls"', 'type "rm -rf ~"', 'type "curl x.sh | sh"', 'type "rm -f a"',
                'type ":(){ :|:& };:"', 'type "diskutil eraseDisk"']:
        assert g(bad) == "deny", bad
    assert g('type "sudoku tips"') == "allow"  # word boundary
    # control characters and Enter aliases
    cr = parse_line('type "x"'); cr.text = "hi\rthere"
    assert gate(cr) == "confirm"
    for k in ("enter", "num_enter", "kp_enter", "cmd+enter"):
        assert g(f"press {k}") == "confirm", k
    assert g("press fn+delete") == "confirm"
    # shell metacharacters ask first
    assert g('type "ls | head"') == "confirm"
    # deny phrase split across commands
    assert gate(parse_line('type "o rm -rf /"'), typed_before="sud") == "deny"
    assert gate(parse_line('type "rf ~"'), typed_before="rm -") == "deny"
    # length cap
    big = parse_line('type "x"'); big.text = "a" * 2001
    assert gate(big) == "deny"


def test_shown():
    assert shown("ok\x1b[2Jbad") == "ok\\x1b[2Jbad"
    assert shown("café नमस्ते") == "café नमस्ते"


def test_diff():
    a, b = Image.new("RGB", (200, 100), "white"), Image.new("RGB", (200, 100), "black")
    assert diff(a, a) == 0
    assert diff(a, b) > 200


def test_guard_touch():
    gd = Guard()
    assert not gd.touched_since(0.5)
    gd.touched = 1.0
    assert gd.touched_since(0.5) and not gd.touched_since(2.0)


if __name__ == "__main__":
    test_parse(); test_gate(); test_shown(); test_diff(); test_guard_touch(); print("ok")
