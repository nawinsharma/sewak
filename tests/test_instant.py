from sewak.instant import match, normalize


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
