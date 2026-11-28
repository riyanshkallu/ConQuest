"""Session and partner codes, and the age band (plan task W2-R2)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, MetaData, String, Table, create_engine, inspect, select

from app import db, store
from app.config import get_settings
from app.main import app
from scripts import make_code

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_store():
    store.clear()


@pytest.fixture
def small_limits(monkeypatch):
    """Tiny limits so the tests don't need hundreds of requests."""
    settings = get_settings()
    for name, value in {"players_per_ip_per_hour": 2, "coded_players_per_ip_per_hour": 4,
                        "rounds_per_ip_per_hour": 2, "coded_rounds_per_ip_per_hour": 4,
                        "rounds_per_player_per_hour": 100}.items():
        monkeypatch.setattr(settings, name, value)


def new_player(**body):
    return client.post("/api/player", json=body)


def row(table, key):
    with db.get_engine().connect() as conn:
        return conn.execute(select(table).where(table.c.id == key)).mappings().first()


def finish_round(player_id: str) -> str:
    rid = client.post("/api/round/start", json={"player_id": player_id, "scenario_id": "bank_alert"}).json()["round_id"]
    assert client.post(f"/api/round/{rid}/action", json={"action": "hang_up"}).status_code == 200
    return rid


def test_a_code_and_age_band_are_saved_on_the_player_and_their_rounds():
    code = make_code.make_code("session", "Ms. Lee period 3")
    r = new_player(code=code, age_band="13-17")
    assert r.status_code == 201, r.text
    pid = r.json()["player_id"]

    assert (row(db.players, pid)["code"], row(db.players, pid)["age_band"]) == (code, "13-17")
    rid = finish_round(pid)
    assert (row(db.rounds, rid)["code"], row(db.rounds, rid)["age_band"]) == (code, "13-17")


def test_both_fields_are_optional():
    pid = new_player().json()["player_id"]
    assert (row(db.players, pid)["code"], row(db.players, pid)["age_band"]) == (None, None)
    rid = finish_round(pid)
    assert (row(db.rounds, rid)["code"], row(db.rounds, rid)["age_band"]) == (None, None)


def test_codes_are_matched_without_case_or_spaces():
    code = make_code.make_code("partner", "Library")
    pid = new_player(code=f"  {code.lower()} ").json()["player_id"]
    assert row(db.players, pid)["code"] == code


@pytest.mark.parametrize("given", ["NOPE42", ""])
def test_an_unknown_code_is_rejected_and_makes_no_player(given):
    r = new_player(code=given)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_code"
    with db.get_engine().connect() as conn:
        assert conn.execute(select(db.players)).first() is None


def test_an_inactive_code_is_rejected():
    code = make_code.make_code("session", "Old class")
    with db.get_engine().begin() as conn:
        conn.execute(db.codes.update().where(db.codes.c.code == code).values(active=False))
    assert new_player(code=code).json()["error"]["code"] == "invalid_code"


@pytest.mark.parametrize("band", ["under-13", "12", "65+", "13 to 17"])
def test_only_the_four_age_bands_are_accepted(band):
    r = new_player(age_band=band)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_request"


def test_a_valid_code_raises_the_new_player_limit_per_ip(small_limits):
    code = make_code.make_code("session", "Class")
    assert [new_player().status_code for _ in range(3)] == [201, 201, 429]
    # Same IP, but with a code: the limit is 4 instead of 2 (2 used already).
    assert [new_player(code=code).status_code for _ in range(3)] == [201, 201, 429]


def test_a_valid_code_raises_the_round_limit_per_ip(small_limits):
    code = make_code.make_code("session", "Class")
    plain = new_player().json()["player_id"]
    coded = new_player(code=code).json()["player_id"]

    def start(pid):
        return client.post("/api/round/start", json={"player_id": pid, "scenario_id": "bank_alert"}).status_code

    assert [start(plain) for _ in range(3)] == [201, 201, 429]
    assert [start(coded) for _ in range(3)] == [201, 201, 429]  # 4 per IP with a code, 2 used already


def test_make_code_creates_an_active_code_of_each_kind():
    session = make_code.make_code("session", "Ms. Lee period 3")
    partner = make_code.make_code("partner", "Powell Library", code="POWELL-LIB")
    with db.get_engine().connect() as conn:
        rows = {r["code"]: r for r in conn.execute(select(db.codes)).mappings()}
    assert rows[session]["kind"] == "session" and rows[session]["active"]
    assert rows["POWELL-LIB"]["kind"] == "partner" and rows["POWELL-LIB"]["label"] == "Powell Library"
    with pytest.raises(ValueError):
        make_code.make_code("other", "x")


def test_new_columns_are_added_to_tables_from_an_older_version(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    old = MetaData()
    Table("players", old, Column("id", String(20), primary_key=True))  # v1.0 had no code or age_band
    old.create_all(engine)

    db.create_tables(engine)

    columns = {c["name"] for c in inspect(engine).get_columns("players")}
    assert {"code", "age_band"} <= columns
