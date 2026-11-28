"""Tests always use the mock AI, even if .env says AI_PROVIDER=live, so they never spend free-tier quota."""

import os

os.environ["AI_PROVIDER"] = "mock"
os.environ["SENTRY_DSN"] = ""  # tests trigger errors on purpose; never send them to Sentry
# In-memory SQLite by default. Set TEST_DATABASE_URL to run the suite against a throwaway
# Postgres (the same database Supabase uses). Never point it at real data: tests delete rows.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite://")


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    """The whole suite shares one test IP, so each test starts with empty rate-limit history."""
    from app.ratelimit import limiter
    limiter.clear()
