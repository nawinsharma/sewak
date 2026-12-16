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
    assert lines("launch spotify") in (['open "Spotify"'], None)  # only if it is installed here


def test_type_keeps_casing():
    assert lines("type Hello World.") == ['type "Hello World"']


def test_real_tasks_go_to_the_model():
    for text in ("open chrome and search for weather", "open the settings page for wifi now please",
                 "how many fingers am I holding up", "scroll to the comments", "send it"):
        assert match(text) is None, text


def test_split_open_hands_the_rest_to_the_model():
    cmds, rest = split_open("Hey Sewak, open chrome and find the cheapest flight")
    assert cmds[0].line == 'open "Google Chrome"' and rest == "find the cheapest flight"
    assert split_open("open slack, then find Buy Milk")[1] == "find Buy Milk"
    assert split_open("please open mail and find milk please")[1] == "find milk please"
    assert split_open("search for cats and dogs") is None
    assert split_open("open chrome") is None


def test_note_goes_into_a_new_note():
    cmds, rest = split_open("open notes and write Buy Milk")
    assert [c.line for c in cmds] == ['open "Notes"', "press cmd+n", 'type "Buy Milk"'] and rest == ""


def test_web_searches_and_sites_need_no_model():
    g, y = "https://www.google.com/search?q=", "https://www.youtube.com/results?search_query="
    assert lines("google flights to Delhi") == [f'open "{g}flights+to+Delhi"']
    assert lines("search youtube for lofi & chill") == [f'open "{y}lofi+%26+chill"']
    assert lines("play Shape of You on YouTube.") == [f'open "{y}Shape+of+You"']
    assert lines("go to apple.com") == ['open "https://apple.com"']
    assert lines("open youtube") == ['open "https://www.youtube.com"']
    cmds, rest = split_open("open chrome and search for weather in London")
    assert [c.line for c in cmds] == ['open "Google Chrome"', f'open "{g}weather+in+London"'] and rest == ""
    assert split_open("open chrome and search for cats and open the first result")[1] != ""  # more than a search


def test_media_and_windows():
    assert lines("next song") == ["press nexttrack"] and lines("Volume up") == ["press volumeup"]
    assert lines("move the window to the left half") == ["window left"]
    assert lines("maximize") == ["window full"] and lines("center the window") == ["window center"]


def test_spoken_app_names_match_installed_apps():
    from sewak.instant import app_named
    apps = ("Calculator", "Google Chrome", "Notes", "Photo Booth")
    assert app_named("gelkulator", apps) == "Calculator"
    assert app_named("calculater", apps) == "Calculator"
    assert app_named("notes", apps) == "Notes"
    assert app_named("spotify", apps) is None  # not installed


def test_sites_misheard_and_in_a_browser():
    assert lines("Open Excalator in Chrome") == ['open "Google Chrome"', 'open "https://excalidraw.com"']
    assert lines("open excalidraw") == ['open "https://excalidraw.com"']
    assert lines("open zzqx") is None  # unknown: the model decides
    cmds, rest = split_open("Open Excalator in Chrome and Draw Cat.")
    assert [c.line for c in cmds] == ['open "Google Chrome"', 'open "https://excalidraw.com"'] and rest == "Draw Cat."
