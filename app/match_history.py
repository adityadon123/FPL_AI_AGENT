
import json
import time
from pathlib import Path
from datetime import datetime, timezone, timedelta

import requests

from app.services.fpl_data import get_all_players, get_fpl_fixtures


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

CACHE_FILE = Path("app/data/player_history_cache.json")

BASE_URL = "https://fantasy.premierleague.com/api/element-summary"

CACHE_HOURS = 12
REQUEST_DELAY = 0.15


# --------------------------------------------------
# CACHE FUNCTIONS
# --------------------------------------------------

def load_history_cache():

    if not CACHE_FILE.exists():
        return {"players": {}}

    try:
        with open(CACHE_FILE, "r") as file:
            return json.load(file)

    except (json.JSONDecodeError, OSError):
        print("Cache could not be read. Starting a new cache.")
        return {"players": {}}


def save_history_cache(cache):

    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)

    temporary_file = CACHE_FILE.with_suffix(".tmp")

    with open(temporary_file, "w") as file:
        json.dump(cache, file)

    temporary_file.replace(CACHE_FILE)


# --------------------------------------------------
# PLAYER HISTORY REQUEST
# --------------------------------------------------

def fetch_player_history(player_id, session):

    url = f"{BASE_URL}/{player_id}/"

    for attempt in range(3):

        try:
            response = session.get(url, timeout=20)

            if response.status_code == 429:
                wait_time = 5 * (attempt + 1)
                print(f"Rate limited. Waiting {wait_time} seconds.")
                time.sleep(wait_time)
                continue

            response.raise_for_status()

            data = response.json()

            return data.get("history", [])

        except requests.RequestException as error:

            if attempt == 2:
                print(f"Failed player {player_id}: {error}")
                return None

            time.sleep(2 * (attempt + 1))

    return None


# --------------------------------------------------
# COLLECT ALL PLAYER HISTORIES
# --------------------------------------------------

def collect_player_histories(
    force_refresh=False,
    max_players=None,
    cache_hours=CACHE_HOURS
):

    players = get_all_players()

    if not players:
        print("No players found in Supabase.")
        return {}

    if max_players is not None:
        players = players[:max_players]

    cache = load_history_cache()

    cached_players = cache.setdefault("players", {})

    session = requests.Session()

    now = datetime.now(timezone.utc)

    successful = 0
    failed = 0
    refreshed = 0

    print(f"Players to process: {len(players)}")

    for index, player in enumerate(players, start=1):

        player_id = player["id"]

        cached_entry = cached_players.get(str(player_id))

        use_cache = False

        if cached_entry and not force_refresh:

            try:
                fetched_at = datetime.fromisoformat(
                    cached_entry["fetched_at"]
                )

                if now - fetched_at < timedelta(hours=cache_hours):
                    use_cache = True

            except (ValueError, KeyError):
                use_cache = False

        if use_cache:
            successful += 1
            continue

        history = fetch_player_history(player_id, session)

        if history is None:
            failed += 1
            continue

        cached_players[str(player_id)] = {
            "fetched_at": now.isoformat(),
            "history": history
        }

        successful += 1
        refreshed += 1

        if index % 10 == 0:
            save_history_cache(cache)

        time.sleep(REQUEST_DELAY)

        if index % 50 == 0:
            print(f"Processed {index}/{len(players)} players")

    save_history_cache(cache)

    session.close()

    print("\nCollection complete.")
    print("Successful:", successful)
    print("Failed:", failed)
    print("Newly downloaded:", refreshed)
    print("Cached players:", len(cached_players))

    return cached_players


# --------------------------------------------------
# BUILD TEAM MATCH HISTORY
# --------------------------------------------------

def build_team_match_history():

    players = get_all_players()
    fixtures = get_fpl_fixtures()

    cache = load_history_cache()
    cached_players = cache.get("players", {})

    if not cached_players:
        print("No player history cache found.")
        return {}

    player_lookup = {
        player["id"]: player
        for player in players
    }

    fixture_lookup = {
        fixture["id"]: fixture
        for fixture in fixtures
    }

    matches = {}

    for player_id, cached_entry in cached_players.items():

        player = player_lookup.get(int(player_id))

        if not player:
            continue

        element_type = player["element_type"]

        for performance in cached_entry.get("history", []):

            fixture_id = performance.get("fixture")

            fixture = fixture_lookup.get(fixture_id)

            if not fixture or not fixture.get("finished"):
                continue

            if performance.get("minutes", 0) <= 0:
                continue

            if performance.get("was_home"):
                team_id = fixture["team_h"]
                opponent_id = fixture["team_a"]
                goals_scored = fixture.get("team_h_score")
                goals_conceded = fixture.get("team_a_score")

            else:
                team_id = fixture["team_a"]
                opponent_id = fixture["team_h"]
                goals_scored = fixture.get("team_a_score")
                goals_conceded = fixture.get("team_h_score")

            key = (team_id, fixture_id)

            if key not in matches:

                matches[key] = {
                    "team_id": team_id,
                    "fixture_id": fixture_id,
                    "gameweek": performance.get("round"),
                    "opponent_id": opponent_id,
                    "was_home": performance.get("was_home"),
                    "kickoff_time": fixture.get("kickoff_time"),
                    "goals_scored": goals_scored,
                    "goals_conceded": goals_conceded,
                    "expected_goals": 0.0,
                    "expected_assists": 0.0,
                    "goalkeeper_xgc": 0.0,
                    "players_counted": 0
                }

            match = matches[key]

            match["expected_goals"] += float(
                performance.get("expected_goals") or 0
            )

            match["expected_assists"] += float(
                performance.get("expected_assists") or 0
            )

            if element_type == 1:

                match["goalkeeper_xgc"] += float(
                    performance.get("expected_goals_conceded") or 0
                )

            match["players_counted"] += 1

    team_history = {}

    for (team_id, fixture_id), match in matches.items():

        team_history.setdefault(team_id, []).append(match)

    for team_id in team_history:

        team_history[team_id].sort(
            key=lambda match: match["kickoff_time"] or ""
        )

    return team_history


# --------------------------------------------------
# RECENT TEAM FORM
# --------------------------------------------------

def calculate_recent_team_form(team_history, last_n=5):

    recent_form = {}

    for team_id, matches in team_history.items():

        recent_matches = matches[-last_n:]

        if not recent_matches:
            continue

        count = len(recent_matches)

        recent_form[team_id] = {
            "matches_played": count,

            "average_xg": round(
                sum(m["expected_goals"] for m in recent_matches) / count,
                3
            ),

            "average_xa": round(
                sum(m["expected_assists"] for m in recent_matches) / count,
                3
            ),

            "average_xgc": round(
                sum(m["goalkeeper_xgc"] for m in recent_matches) / count,
                3
            ),

            "average_goals_scored": round(
                sum(m["goals_scored"] or 0 for m in recent_matches) / count,
                3
            ),

            "average_goals_conceded": round(
                sum(m["goals_conceded"] or 0 for m in recent_matches) / count,
                3
            )
        }

    return recent_form


# --------------------------------------------------
# HOME / AWAY FORM
# --------------------------------------------------

def calculate_home_away_form(team_history, last_n=10):

    results = {}

    for team_id, matches in team_history.items():

        recent_matches = matches[-last_n:]

        home_matches = [
            m for m in recent_matches if m["was_home"]
        ]

        away_matches = [
            m for m in recent_matches if not m["was_home"]
        ]

        def calculate_averages(selected_matches):

            if not selected_matches:
                return {
                    "matches": 0,
                    "average_xg": 0,
                    "average_xa": 0,
                    "average_xgc": 0
                }

            count = len(selected_matches)

            return {
                "matches": count,

                "average_xg": round(
                    sum(m["expected_goals"] for m in selected_matches) / count,
                    3
                ),

                "average_xa": round(
                    sum(m["expected_assists"] for m in selected_matches) / count,
                    3
                ),

                "average_xgc": round(
                    sum(m["goalkeeper_xgc"] for m in selected_matches) / count,
                    3
                )
            }

        results[team_id] = {
            "home": calculate_averages(home_matches),
            "away": calculate_averages(away_matches)
        }

    return results
