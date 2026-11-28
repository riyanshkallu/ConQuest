"""Database connection and tables.

DATABASE_URL picks the database:
  (empty)                        -> backend/outsmart.db, a SQLite file for local development
  sqlite://                      -> in memory, for tests
  postgresql://...supabase...    -> Supabase in production (use the pooler connection string)

The four tables follow the plan, plus small ones for AI stats and rounds in progress. No real names, emails or phone numbers are stored, and
messages are only saved when the player leaves "save conversations" on.
"""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Engine, ForeignKey, Integer, MetaData, String,
                        Table, Text, create_engine, inspect, text)
from sqlalchemy.pool import StaticPool

from .config import BACKEND_DIR, get_settings

metadata = MetaData()

players = Table(
    "players", metadata,
    Column("id", String(20), primary_key=True),
    Column("display_name", String(30)),
    Column("hints", Boolean, nullable=False),
    Column("save_conversations", Boolean, nullable=False),
    Column("xp", Integer, nullable=False),
    Column("streak_days", Integer, nullable=False),
    Column("last_played", Date),
    Column("history", JSON, nullable=False),        # is_scam of each finished round, oldest first
    Column("badges", JSON, nullable=False),
    Column("verify_count", Integer, nullable=False),
    Column("good_call_streak", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("code", String(40)),                       # session or partner code they joined with
    Column("age_band", String(10)),                   # 13-17, 18-29, 30-59 or 60+
)

radar = Table(
    "radar", metadata,
    Column("player_id", String(20), ForeignKey("players.id", ondelete="CASCADE"), primary_key=True),
    Column("category", String(30), primary_key=True),  # Scam Radar row, e.g. "urgency"
    Column("encountered", Integer, nullable=False),
    Column("resisted", Integer, nullable=False),
)

rounds = Table(
    "rounds", metadata,
    Column("id", String(20), primary_key=True),
    Column("player_id", String(20), ForeignKey("players.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("scenario_id", String(40), nullable=False),
    Column("is_scam", Boolean, nullable=False),
    Column("difficulty", Integer, nullable=False),
    Column("ending", String(20), nullable=False),
    Column("points", Integer, nullable=False),
    Column("xp", Integer, nullable=False),
    Column("turns", Integer, nullable=False),
    Column("mistakes", Integer, nullable=False),
    Column("details", JSON),                         # this round's generated names and numbers
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("ended_at", DateTime(timezone=True), nullable=False),
    Column("code", String(40)),                       # the player's code and age band when they played it
    Column("age_band", String(10)),
)

# Session codes (a class, an event) and partner codes (a library, a senior center).
# Players who join with an active code get higher rate limits.
codes = Table(
    "codes", metadata,
    Column("code", String(40), primary_key=True),
    Column("kind", String(10), nullable=False),       # session or partner
    Column("label", String(100), nullable=False),     # who it's for, e.g. "Ms. Lee period 3"
    Column("active", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

# How many of the round's AI answers came from a live model vs the fallback lines.
# Its own table (not new columns on rounds) so existing Supabase tables need no change.
round_ai = Table(
    "round_ai", metadata,
    Column("round_id", String(20), ForeignKey("rounds.id", ondelete="CASCADE"), primary_key=True),
    Column("live", Integer, nullable=False),
    Column("fallback", Integer, nullable=False),
)

messages = Table(
    "messages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", String(20), ForeignKey("rounds.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("idx", Integer, nullable=False),          # position in the chat
    Column("turn", Integer, nullable=False),
    Column("sender", String(20), nullable=False),    # contact, player or notification
    Column("text", Text, nullable=False),
    Column("flag", String(40)),                      # tactic or green flag on contact messages
    Column("analysis", JSON),                        # the analyzer's judgment of player messages
)

# Rounds in progress, saved after every turn so a restart (Render's free plan sleeps when
# idle, and every deploy restarts it) doesn't lose the round the player is in.
live_rounds = Table(
    "live_rounds", metadata,
    Column("id", String(20), primary_key=True),
    Column("data", JSON, nullable=False),             # the whole round: state, transcript, result
    Column("updated_at", DateTime(timezone=True), nullable=False, index=True),
)


# One row for every live AI call, to work out what a round costs. No foreign key to rounds:
# that table only gets a round once it finishes, and the generator runs before the round exists.
ai_usage = Table(
    "ai_usage", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", String(20), index=True),       # empty for calls made outside a round
    Column("role", String(20), nullable=False),       # generator, analyzer, character or explainer
    Column("provider", String(20), nullable=False),
    Column("model", String(80), nullable=False),
    Column("tokens_in", Integer),                     # empty if the provider sent no token counts
    Column("tokens_out", Integer),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


# AI contact messages the safety checks stopped, and messages players reported, for review.
flagged_messages = Table(
    "flagged_messages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", String(20), index=True),
    Column("source", String(20), nullable=False),     # blocklist, moderation or report
    Column("message_index", Integer),                 # position in the chat, for reports only
    Column("text", Text, nullable=False),             # the contact's message
    Column("reason", Text, nullable=False),           # the blocked word, the reviewer's reason, or the player's
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def make_engine(url: str) -> Engine:
    if not url:
        url = f"sqlite:///{BACKEND_DIR / 'outsmart.db'}"
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    if url == "sqlite://":  # in memory: every connection must share the same database
        return create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # Supabase's connection pooler doesn't support prepared statements, so turn them off.
    # pre_ping replaces connections the pooler closed while the app was idle.
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2,
                         connect_args={"prepare_threshold": None})


def create_tables(engine: Engine) -> None:
    metadata.create_all(engine)
    _add_missing_columns(engine)
    if engine.dialect.name == "postgresql":
        # Supabase also exposes tables through a public web API. Row level security with no
        # policies switches that off. The app connects as the tables' owner, so it isn't affected.
        with engine.begin() as conn:
            for table in metadata.sorted_tables:
                conn.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))


def _add_missing_columns(engine: Engine) -> None:
    """create_all makes missing tables but never changes existing ones. This adds columns that a
    newer version defines to tables an older version made, such as the live Supabase tables.
    New columns must allow empty values, since the rows already there have none."""
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table in metadata.sorted_tables:
            have = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in have:
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" '
                                      f'{column.type.compile(engine.dialect)}'))


@lru_cache
def get_engine() -> Engine:
    engine = make_engine(get_settings().database_url)
    create_tables(engine)
    return engine
