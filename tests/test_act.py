from sewak import ax
from sewak.act import execute
from sewak.commands import parse_line

ELEMENTS = [ax.Element(1, "button", "Send", 100, 100, 50, 20)]


def test_dry_run_posts_nothing():
    assert execute(parse_line("click #1"), 1.0, live=False, elements=ELEMENTS) == "dry"
    assert execute(parse_line("click 5 5"), 1.0, live=False) == "dry"


def test_unknown_element_is_invalid():
    assert execute(parse_line("click #9"), 1.0, live=False, elements=ELEMENTS) == "invalid"


def test_denied_never_runs():
    assert execute(parse_line('type "sudo rm -rf /"'), 1.0, live=True) == "denied"


def test_open_rejects_option_like_names():
    assert execute(parse_line('open "-n /bin/sh"'), 1.0, live=True) == "denied"
    assert execute(parse_line('open "Photo Booth"'), 1.0, live=False) == "dry"


def test_stale_element_list_after_app_switch(monkeypatch):
    from sewak import act

    monkeypatch.setattr(act, "current_app", lambda fallback: "Terminal")
    assert execute(parse_line("click #1"), 1.0, live=False, elements=ELEMENTS, app="Notes") == "invalid"
    # either app being a terminal makes typing ask (dry-run shows "would ask", verdict stays dry)
    assert execute(parse_line('type "ls"'), 1.0, live=False, app="Notes") == "dry"
