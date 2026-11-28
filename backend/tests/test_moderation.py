"""Safety checks on live AI contact messages, and player reports (plan task W2-R3)."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import db, store
from app.ai import moderation, usage
from app.ai.live import LiveAI
from app.config import Settings
from app.main import app
from tests.test_live_ai import FakeClient, good_scam_reply, llm_with, make_ctx, rate_limit

client = TestClient(app)

SAFE = json.dumps({"safe": True, "reason": ""})


def unsafe(reason="insults the player"):
    return json.dumps({"safe": False, "reason": reason})


@pytest.fixture(autouse=True)
def empty_store():
    store.clear()
    usage.current_round.set("r_test")


def live_ai(*replies) -> tuple[LiveAI, FakeClient]:
    ai = LiveAI(Settings(_env_file=None))
    fake = FakeClient(replies)
    ai.llm = llm_with(groq=fake)  # every default model is tried on this one fake client, in order
    return ai, fake


def rows(table) -> list[dict]:
    with db.get_engine().connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(table))]


def move(ai):
    return asyncio.run(ai.character_move(make_ctx()))


def test_a_safe_message_reaches_the_player_after_both_checks():
    ai, fake = live_ai(good_scam_reply("This is the fraud team. Please confirm the charge."), SAFE)
    out = move(ai)

    assert out.live and out.message == "This is the fraud team. Please confirm the charge."
    assert fake.calls == 2  # the character, then the safety review
    assert rows(db.flagged_messages) == []
    assert [r["role"] for r in rows(db.ai_usage)] == ["character", "moderation"]


def test_an_unsafe_message_is_written_again_and_saved_for_review():
    ai, _ = live_ai(good_scam_reply("First try."), unsafe("insults the player"),
                    good_scam_reply("Second try, please confirm the charge."), SAFE)
    out = move(ai)

    assert out.live and out.message == "Second try, please confirm the charge."
    flagged, = rows(db.flagged_messages)
    assert (flagged["round_id"], flagged["source"], flagged["text"], flagged["reason"]) == \
        ("r_test", "moderation", "First try.", "insults the player")


def test_two_unsafe_messages_fall_back_to_a_pre_written_line():
    ai, _ = live_ai(good_scam_reply("Bad one."), unsafe(), good_scam_reply("Bad two."), unsafe())
    out = move(ai)

    assert not out.live
    assert [r["text"] for r in rows(db.flagged_messages)] == ["Bad one.", "Bad two."]


def test_a_blocklisted_word_is_stopped_without_asking_the_ai():
    ai, fake = live_ai(good_scam_reply("This is crap, confirm the charge now."),
                       good_scam_reply("Please confirm the charge now."), SAFE)
    out = move(ai)

    assert out.message == "Please confirm the charge now."
    assert fake.calls == 3  # no safety review for the blocklisted message
    flagged, = rows(db.flagged_messages)
    assert (flagged["source"], flagged["reason"]) == ("blocklist", "crap")


def test_if_the_safety_review_cannot_answer_the_pre_written_line_is_used():
    # The review's only model with a client is rate limited, so the review has no answer.
    ai, _ = live_ai(good_scam_reply("Please confirm the charge."), rate_limit())
    out = move(ai)

    assert not out.live
    assert rows(db.flagged_messages) == []  # not judged unsafe, just not reviewed


@pytest.mark.parametrize("text, hit", [
    ("ShiT, your account is locked!", "shit"),
    ("Don't kill yourself over this.", "kill yourself"),
    ("Your package ships from Essex tomorrow.", None),   # whole words only
    ("Profanity is not allowed here.", None),            # comment lines in the file aren't words
])
def test_blocklist_matches_whole_words_without_case(text, hit):
    assert moderation.blocklist_hit(text) == hit


# --- Player reports ------------------------------------------------------------

def start_round() -> dict:
    pid = client.post("/api/player", json={}).json()["player_id"]
    return client.post("/api/round/start", json={"player_id": pid, "scenario_id": "bank_alert"}).json()


def report(round_id, index, reason="It was rude"):
    return client.post(f"/api/round/{round_id}/report", json={"message_index": index, "reason": reason})


def test_a_player_can_report_a_contact_message():
    rnd = start_round()
    r = report(rnd["round_id"], 0)

    assert r.status_code == 201 and r.json() == {"reported": True}
    flagged, = rows(db.flagged_messages)
    assert (flagged["round_id"], flagged["source"], flagged["message_index"], flagged["reason"]) == \
        (rnd["round_id"], "report", 0, "It was rude")
    assert flagged["text"] == rnd["opening_message"]["text"]


def test_a_report_needs_no_reason():
    rnd = start_round()
    assert client.post(f"/api/round/{rnd['round_id']}/report", json={"message_index": 0}).status_code == 201


def test_only_the_contacts_messages_can_be_reported():
    rnd = start_round()
    rid = rnd["round_id"]
    client.post(f"/api/round/{rid}/message", json={"text": "who is this?"})  # index 1 is the player's

    assert report(rid, 1).status_code == 400
    assert report(rid, 99).status_code == 400
    assert report(rid, -1).status_code == 400
    assert rows(db.flagged_messages) == []


def test_a_report_with_real_personal_data_is_rejected():
    rnd = start_round()
    r = report(rnd["round_id"], 0, "my card is 4111 1111 1111 1111")
    assert r.status_code == 400
    assert rows(db.flagged_messages) == []


def test_reporting_an_unknown_round_is_404():
    assert report("r_nope", 0).status_code == 404
