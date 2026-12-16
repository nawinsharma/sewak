from sewak.instant import match, normalize, split_open


def lines(text):
    cmds = match(text)
    return [c.line for c in cmds] if cmds else None


def test_normalize_strips_filler_and_punctuation():
    assert normalize("Hey Sewak, please Scroll down.") == "scroll down"
    assert normalize("  New   tab please!") == "new tab"


def test_keys_and_scroll():
    assert lines("new tab") == ["press cmd+t"]
    assert lines("Go back.") == ["press cmd+["]
    assert lines("scroll down") == ["scroll 5"]
    assert lines("scroll up a lot") == ["scroll -15"]


def test_open_apps_with_aliases():
    assert lines("open chrome") == ['open "Google Chrome"']
    assert lines("open camera") == ['open "Photo Booth"']
    assert lines("launch spotify") == ['open "Spotify"']


def test_type_keeps_casing():
    assert lines("type Hello World.") == ['type "Hello World"']


def test_real_tasks_go_to_the_model():
    for text in ("open chrome and search for weather", "open the settings page for wifi now please",
                 "how many fingers am I holding up", "scroll to the comments", "send it"):
        assert match(text) is None, text


def test_split_open_hands_the_rest_to_the_model():
    cmds, rest = split_open("Hey Sewak, open chrome and search for weather in London")
    assert cmds[0].line == 'open "Google Chrome"' and rest == "search for weather in London"
    assert split_open("open slack, then find Buy Milk")[1] == "find Buy Milk"
    assert split_open("please open mail and find milk please")[1] == "find milk please"
    assert split_open("search for cats and dogs") is None
    assert split_open("open chrome") is None


def test_note_goes_into_a_new_note():
    cmds, rest = split_open("open notes and write Buy Milk")
    assert [c.line for c in cmds] == ['open "Notes"', "press cmd+n", 'type "Buy Milk"'] and rest == ""
