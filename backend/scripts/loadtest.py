"""Load test: many players at once, each playing one full round (plan task W2-R1).

Each simulated player creates a player, starts a round, sends 5 messages (fewer if the round
ends sooner), ends the round with an action, and opens the result, like the frontend does.

Install the tool once (it's only for testing, so it isn't in requirements.txt):
  .venv/Scripts/python -m pip install -r requirements-dev.txt

Then, from backend/, with a server running:
  .venv/Scripts/python -m locust -f scripts/loadtest.py --headless -u 40 -r 40 --run-time 4m \
      --host http://127.0.0.1:8000 --code <session code>

40 players from one computer is over the normal limit of 30 new players per IP an hour, so
join with a session code (scripts/make_code.py), the same way a class would.
"""

from __future__ import annotations

import random

from locust import HttpUser, constant, events, task
from locust.exception import StopUser

MESSAGES = ["who is this?", "how do I know this is really you?", "why do you need that?",
            "can I call you back on the official number?", "ok, what happens next?",
            "I'm not comfortable sharing that.", "what's your employee ID?"]
ENDING_ACTIONS = ["verify", "hang_up", "report", "trust"]
SCENARIOS = ["bank_alert", "job_offer", "family_emergency", "package_delivery", "tech_support"]


@events.init_command_line_parser.add_listener
def _add_code_option(parser):
    parser.add_argument("--code", default="", help="session code the players join with")


class Player(HttpUser):
    wait_time = constant(2)  # seconds between a player's requests, about how fast a person reads and types

    @task
    def play_one_round(self):
        body = {"code": self.environment.parsed_options.code} if self.environment.parsed_options.code else {}
        player_id = self.client.post("/api/player", json=body).json()["player_id"]
        rnd = self.client.post("/api/round/start", name="/api/round/start",
                               json={"player_id": player_id, "scenario_id": random.choice(SCENARIOS)}).json()
        round_id = rnd["round_id"]
        ended = False
        for text in random.sample(MESSAGES, 5):
            self.wait()
            turn = self.client.post(f"/api/round/{round_id}/message", name="/api/round/[id]/message",
                                    json={"text": text}).json()
            if turn.get("ended"):
                ended = True
                break
        if not ended:
            self.wait()
            self.client.post(f"/api/round/{round_id}/action", name="/api/round/[id]/action",
                             json={"action": random.choice(ENDING_ACTIONS)})
        self.client.get(f"/api/round/{round_id}/result", name="/api/round/[id]/result")
        raise StopUser()  # one round per simulated player
