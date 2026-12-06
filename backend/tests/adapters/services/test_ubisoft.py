import json

from adapters.services.ubisoft import _owned_on_pc, ubisoft_ticket_from


def test_the_ticket_is_read_from_login_data_or_taken_as_is():
    login_data = json.dumps({"ticket": "short", "rememberMeTicket": "long"})

    assert ubisoft_ticket_from(login_data) == "long"
    assert ubisoft_ticket_from(json.dumps({"ticket": "only"})) == "only"
    assert ubisoft_ticket_from("  raw-ticket ") == "raw-ticket"
    assert ubisoft_ticket_from(json.dumps(["nope"])) == ""


def test_only_games_owned_on_pc_count():
    def node(*groups):
        return {"viewer": {"meta": {"ownedPlatformGroups": list(groups)}}}

    assert _owned_on_pc(node([{"type": "PS4"}], [{"type": "PC"}]))
    assert not _owned_on_pc(node([{"type": "PS4"}, {"type": "XONE"}]))
    assert not _owned_on_pc({"viewer": None})
