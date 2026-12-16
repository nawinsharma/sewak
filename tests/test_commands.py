from sewak.commands import parse_line


def test_pixel_commands():
    c = parse_line("click 10 20")
    assert (c.verb, c.nums, c.button) == ("click", [10, 20], "left")
    assert parse_line("- `click(10, 20) right`").button == "right"
    assert parse_line("1. drag 1 2 3 4").nums == [1, 2, 3, 4]


def test_text_commands():
    assert parse_line('type "hello world"').text == "hello world"
    assert parse_line("type “smart”").text == "smart"
    assert parse_line('type "Hi, Sam (test)"').text == "Hi, Sam (test)"  # punctuation kept
    assert parse_line("press cmd+L").text == "cmd+l"
    assert parse_line('done "ok"').verb == "done"
    assert parse_line('open "Photo Booth"').text == "Photo Booth"
    assert parse_line("look").verb == "look"


def test_element_commands():
    c = parse_line("click #12")
    assert (c.verb, c.element, c.nums) == ("click", 12, [])
    assert parse_line("- `click(#3)`").element == 3
    t = parse_line('type #4 "hello, world"')
    assert (t.element, t.text) == (4, "hello, world")


def test_type_takes_only_the_quoted_text():
    t = parse_line('type "London weather" at #1')
    assert (t.text, t.element) == ("London weather", 1)
    assert parse_line('type "a" into #3').element == 3
    assert parse_line('type "a" "b"').text == "a"
    assert parse_line("type hello world").text == "hello world"  # unquoted: the whole rest


def test_rejects_prose_and_garbage():
    for line in ("I will click the button", "click 10", "click a b", "", "type #4", "click #x"):
        assert parse_line(line) is None, line


def test_small_model_habits():
    c = parse_line("press #11")
    assert (c.verb, c.element) == ("click", 11)
    assert parse_line("type") is None and parse_line('type ""') is None


def test_set_and_window():
    c = parse_line('set #3 "new text"')
    assert (c.verb, c.element, c.text, c.replace) == ("type", 3, "new text", True)
    assert parse_line('set "x"') is None and parse_line("window sideways") is None
    assert parse_line("window left").text == "left"


def test_draw_path():
    c = parse_line("draw 10 10 20 15 30 10")
    assert (c.verb, c.nums) == ("draw", [10, 10, 20, 15, 30, 10])
    for bad in ("draw 1 2", "draw 1 2 3", "draw a b c d", "draw " + " ".join(["1"] * 402)):
        assert parse_line(bad) is None, bad[:20]
