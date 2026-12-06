from adapters.services.ea import ea_cookies_from


def test_a_bare_remid_is_the_remid_cookie():
    assert ea_cookies_from("  abc123  ") == {"remid": "abc123"}


def test_a_cookie_line_keeps_only_the_login_cookies():
    assert ea_cookies_from("_ga=GA1; remid=abc; sid=xyz; isa=1") == {
        "remid": "abc",
        "sid": "xyz",
    }


def test_nothing_pasted_is_no_cookie():
    assert ea_cookies_from("   ") == {}
    assert ea_cookies_from("_ga=GA1") == {}
