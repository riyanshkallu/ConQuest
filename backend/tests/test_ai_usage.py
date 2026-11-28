"""ai_usage: one row for every live AI call, under the round it belongs to. Fake clients, no network."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import db, game, store
from app.ai import usage
from app.ai.live import CharacterOut
from app.ai.mock import MockAI
from tests.test_live_ai import llm_with, rate_limit


@pytest.fixture(autouse=True)
def empty_store():
    store.clear()


def reply(content: str, tokens_in: int = 120, tokens_out: int = 30):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
                           usage=SimpleNamespace(prompt_tokens=tokens_in, completion_tokens=tokens_out))


class TokenClient:
    """Stands in for AsyncOpenAI, with token counts on each reply like a real provider sends."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


GOOD = json.dumps({"message": "This is the fraud team. Please confirm a charge.", "tactic": "urgency",
                   "pressure": 60})


def usage_rows() -> list[dict]:
    with db.get_engine().connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(db.ai_usage).order_by(db.ai_usage.c.id))]


def call(llm, models):
    return asyncio.run(llm.json_call(models, "sys", "user", CharacterOut, role="character"))


def test_each_reply_is_logged_with_its_round_role_model_and_tokens():
    usage.current_round.set("r_test")
    out = call(llm_with(groq=TokenClient([reply(GOOD, 150, 40)])), [("groq", "m1")])

    assert out is not None
    row, = usage_rows()
    assert (row["round_id"], row["role"], row["provider"], row["model"]) == ("r_test", "character", "groq", "m1")
    assert (row["tokens_in"], row["tokens_out"]) == (150, 40)
    assert row["created_at"] is not None


def test_a_rejected_reply_is_logged_too_because_it_cost_tokens():
    usage.current_round.set("r_test")
    call(llm_with(groq=TokenClient([reply("not json", 100, 5), reply(GOOD)])), [("groq", "m1")])

    assert len(usage_rows()) == 2


def test_a_failed_request_logs_nothing():
    usage.current_round.set("r_test")
    # m1 is rate limited (no reply, so no tokens); m2 answers.
    call(llm_with(groq=TokenClient([rate_limit(), reply(GOOD)])), [("groq", "m1"), ("groq", "m2")])

    assert [r["model"] for r in usage_rows()] == ["m2"]


def test_missing_token_counts_are_stored_as_empty():
    usage.current_round.set("r_test")
    no_usage = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=GOOD))])
    call(llm_with(groq=TokenClient([no_usage])), [("groq", "m1")])

    row, = usage_rows()
    assert (row["tokens_in"], row["tokens_out"]) == (None, None)


class RoundSpy(MockAI):
    """The mock AI, noting which round each AI request is made for."""

    def __init__(self):
        self.seen: list[tuple[str, str | None]] = []

    async def scenario_vars(self, scenario):
        self.seen.append(("generator", usage.current_round.get()))
        return await super().scenario_vars(scenario)

    async def analyze(self, ctx):
        self.seen.append(("analyzer", usage.current_round.get()))
        return await super().analyze(ctx)

    async def character_move(self, ctx):
        self.seen.append(("character", usage.current_round.get()))
        return await super().character_move(ctx)

    async def explain(self, request):
        self.seen.append(("explainer", usage.current_round.get()))
        return await super().explain(request)


def test_every_ai_request_in_a_round_knows_its_round():
    async def play():
        ai = RoundSpy()
        player = game.create_player(None)
        start = await game.start_round(player, "bank_alert", ai)
        usage.current_round.set(None)  # each request starts fresh
        rnd = game.require_round(start.round_id)
        await game.send_message(rnd, "who is this?", ai)
        usage.current_round.set(None)
        await game.do_action(rnd, "hang_up", None, ai)
        usage.current_round.set(None)
        await game.get_result(rnd, ai)
        return start.round_id, ai.seen

    round_id, seen = asyncio.run(play())

    assert {role for role, _ in seen} == {"generator", "analyzer", "character", "explainer"}
    assert all(rid == round_id for _, rid in seen)
