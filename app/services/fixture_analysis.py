
from app.database import supabase
from app.services.match_history import (
    build_team_match_history,
    calculate_recent_team_form,
    calculate_home_away_form
)

import math


# ------------------------------------------
# 1. DATA RETRIEVAL
# ------------------------------------------

def get_all_fixtures():
    return (
        supabase.table("fpl_fixtures")
        .select("*")
        .execute()
        .data
    )


def get_all_teams():
    return (
        supabase.table("fpl_teams")
        .select("*")
        .execute()
        .data
    )


def get_all_gameweeks():
    return (
        supabase.table("fpl_gameweeks")
        .select("*")
        .execute()
        .data
    )


# ------------------------------------------
# 2. SEASON AND RECENT TEAM PERFORMANCE
# ------------------------------------------

def get_team_performance_stats(history=None):

    if history is None:
        history = build_team_match_history()

    team_stats = {}

    for team_id, matches in history.items():

        if not matches:
            continue

        team_stats[team_id] = {
            "matches_played": len(matches),

            "expected_goals": sum(
                float(m.get("expected_goals") or 0)
                for m in matches
            ),

            "expected_assists": sum(
                float(m.get("expected_assists") or 0)
                for m in matches
            ),

            "goalkeeper_xgc": sum(
                float(m.get("goalkeeper_xgc") or 0)
                for m in matches
            ),

            "goals_scored": sum(
                float(m.get("goals_scored") or 0)
                for m in matches
            ),

            "goals_conceded": sum(
                float(m.get("goals_conceded") or 0)
                for m in matches
            )
        }

    return team_stats


# ------------------------------------------
# 3. DYNAMIC TEAM STRENGTH RATINGS
# ------------------------------------------

def calculate_team_strength_ratings():

    # Build match history only once.
    history = build_team_match_history()

    season_stats = get_team_performance_stats(history)

    last_5 = calculate_recent_team_form(history, 5)
    last_10 = calculate_recent_team_form(history, 10)
    home_away = calculate_home_away_form(history, 10)

    if not season_stats:
        return {}

    season_data = {}

    for team_id, stats in season_stats.items():

        matches = stats["matches_played"]

        if matches <= 0:
            continue

        season_data[team_id] = {
            "xg": stats["expected_goals"] / matches,
            "xa": stats["expected_assists"] / matches,
            "xgc": stats["goalkeeper_xgc"] / matches
        }

    if not season_data:
        return {}

    # League-wide baselines.
    league_attack = sum(
        0.7 * stats["xg"] + 0.3 * stats["xa"]
        for stats in season_data.values()
    ) / len(season_data)

    league_xgc = sum(
        stats["xgc"]
        for stats in season_data.values()
    ) / len(season_data)

    ratings = {}

    # Calculate overall dynamic ratings.
    for team_id, season in season_data.items():

        recent5 = last_5.get(team_id)
        recent10 = last_10.get(team_id)

        if not recent5 or not recent10:
            continue

        season_attack = (
            0.7 * season["xg"]
            + 0.3 * season["xa"]
        )

        attack5 = (
            0.7 * float(recent5.get("average_xg") or 0)
            + 0.3 * float(recent5.get("average_xa") or 0)
        )

        attack10 = (
            0.7 * float(recent10.get("average_xg") or 0)
            + 0.3 * float(recent10.get("average_xa") or 0)
        )

        combined_attack = (
            0.60 * season_attack
            + 0.15 * attack5
            + 0.25 * attack10
        )

        combined_xgc = (
            0.60 * season["xgc"]
            + 0.15 * float(recent5.get("average_xgc") or 0)
            + 0.25 * float(recent10.get("average_xgc") or 0)
        )

        attacking_strength = (
            combined_attack / league_attack * 100
            if league_attack > 0 else 100
        )

        defensive_strength = (
            league_xgc / combined_xgc * 100
            if combined_xgc > 0 else 100
        )

        ratings[team_id] = {
            "attacking_strength": round(
                attacking_strength, 2
            ),

            "defensive_strength": round(
                defensive_strength, 2
            ),

            "season_xg": round(season["xg"], 3),
            "season_xa": round(season["xa"], 3),
            "season_xgc": round(season["xgc"], 3),

            "last_5_xg": round(
                float(recent5.get("average_xg") or 0), 3
            ),

            "last_5_xa": round(
                float(recent5.get("average_xa") or 0), 3
            ),

            "last_5_xgc": round(
                float(recent5.get("average_xgc") or 0), 3
            ),

            "last_10_xg": round(
                float(recent10.get("average_xg") or 0), 3
            ),

            "last_10_xa": round(
                float(recent10.get("average_xa") or 0), 3
            ),

            "last_10_xgc": round(
                float(recent10.get("average_xgc") or 0), 3
            ),

            "home_away": {},

            "matches_played": season_stats[team_id][
                "matches_played"
            ]
        }

    # --------------------------------------
    # Calculate venue-specific league baselines.
    # --------------------------------------

    venue_baselines = {}

    for venue in ["home", "away"]:

        attack_values = []
        xgc_values = []

        for team_id in ratings:

            venue_stats = (
                home_away.get(team_id, {}).get(venue, {})
            )

            if venue_stats.get("matches", 0) <= 0:
                continue

            venue_attack = (
                0.7 * float(venue_stats.get("average_xg") or 0)
                + 0.3 * float(venue_stats.get("average_xa") or 0)
            )

            venue_xgc = float(
                venue_stats.get("average_xgc") or 0
            )

            attack_values.append(venue_attack)
            xgc_values.append(venue_xgc)

        if not attack_values or not xgc_values:
            continue

        venue_baselines[venue] = {
            "attack": sum(attack_values) / len(attack_values),
            "xgc": sum(xgc_values) / len(xgc_values)
        }

    # --------------------------------------
    # Calculate smoothed home/away strengths.
    # --------------------------------------

    PRIOR_MATCHES = 4

    for team_id, rating in ratings.items():

        for venue in ["home", "away"]:

            venue_stats = (
                home_away.get(team_id, {}).get(venue, {})
            )

            sample_size = venue_stats.get("matches", 0)

            if sample_size <= 0:
                continue

            if venue not in venue_baselines:
                continue

            weight = (
                sample_size / (sample_size + PRIOR_MATCHES)
            )

            venue_attack = (
                0.7 * float(venue_stats.get("average_xg") or 0)
                + 0.3 * float(venue_stats.get("average_xa") or 0)
            )

            venue_xgc = float(
                venue_stats.get("average_xgc") or 0
            )

            # Convert overall strengths back into per-match values.
            overall_attack = (
                rating["attacking_strength"] / 100 * league_attack
            )

            overall_xgc = (
                league_xgc / (rating["defensive_strength"] / 100)
                if rating["defensive_strength"] > 0
                else league_xgc
            )

            # Smooth small venue samples towards overall performance.
            adjusted_attack = (
                weight * venue_attack
                + (1 - weight) * overall_attack
            )

            adjusted_xgc = (
                weight * venue_xgc
                + (1 - weight) * overall_xgc
            )

            baseline = venue_baselines[venue]

            venue_attack_strength = (
                adjusted_attack / baseline["attack"] * 100
                if baseline["attack"] > 0 else 100
            )

            venue_defensive_strength = (
                baseline["xgc"] / adjusted_xgc * 100
                if adjusted_xgc > 0 else 100
            )

            rating["home_away"][venue] = {
                "attacking_strength": round(
                    venue_attack_strength, 2
                ),

                "defensive_strength": round(
                    venue_defensive_strength, 2
                ),

                "matches": sample_size
            }

    return ratings


# ------------------------------------------
# 4. FIXTURE DIFFICULTY CALCULATIONS
# ------------------------------------------

def convert_to_difficulty_rating(strength, is_home):

    if strength is None:
        return 3

    try:
        strength = float(strength)
    except (TypeError, ValueError):
        return 3

    venue_adjustment = -0.25 if is_home else 0.25

    raw_rating = (
        3 + ((strength - 100) / 20)
        + venue_adjustment
    )

    rating = math.floor(raw_rating + 0.5)

    return max(1, min(5, rating))


def calculate_attacking_difficulty(
    opponent_strength,
    is_home
):
    """
    Measures how difficult it is to attack against
    the opponent's defensive performance at their venue.

    If our team is at home, the opponent plays away.
    If our team is away, the opponent plays at home.
    """

    venue = "away" if is_home else "home"

    if isinstance(opponent_strength, dict):

        venue_rating = opponent_strength.get(
            "home_away", {}
        ).get(venue, {})

        strength = venue_rating.get(
            "defensive_strength",
            opponent_strength.get("defensive_strength", 100)
        )

    else:
        strength = opponent_strength

    return convert_to_difficulty_rating(
        strength,
        is_home
    )


def calculate_defensive_difficulty(
    opponent_strength,
    is_home
):
    """
    Measures how difficult it is to defend against
    the opponent's attacking performance at their venue.
    """

    venue = "away" if is_home else "home"

    if isinstance(opponent_strength, dict):

        venue_rating = opponent_strength.get(
            "home_away", {}
        ).get(venue, {})

        strength = venue_rating.get(
            "attacking_strength",
            opponent_strength.get("attacking_strength", 100)
        )

    else:
        strength = opponent_strength

    return convert_to_difficulty_rating(
        strength,
        is_home
    )


# ------------------------------------------
# 5. OFFICIAL FPL FDR
# ------------------------------------------

def get_official_fdr(fixture, is_home):

    if is_home:
        return fixture.get("team_h_difficulty")

    return fixture.get("team_a_difficulty")


# ------------------------------------------
# 6. FIXTURE TICKER
# ------------------------------------------

def get_fixture_ticker(horizon=8):

    fixtures = get_all_fixtures()
    teams = get_all_teams()
    gameweeks = get_all_gameweeks()

    ratings = calculate_team_strength_ratings()

    team_lookup = {
        team["id"]: team for team in teams
    }

    # Find the next gameweek.
    current_gameweek = next(
        (
            gw["id"]
            for gw in gameweeks
            if gw.get("is_next")
        ),
        None
    )

    if current_gameweek is None:

        current_gameweek = next(
            (
                gw["id"]
                for gw in gameweeks
                if gw.get("is_current")
            ),
            1
        )

    current_gameweek = int(current_gameweek)
    horizon = max(1, int(horizon))

    ticker = {}

    # Initialize every team and gameweek.
    for team in teams:

        ticker[team["id"]] = {
            "team": team["name"],
            "fixtures": [],
            "strength": ratings.get(team["id"], {}),

            "gameweek_status": {
                gw: "BLANK"
                for gw in range(
                    current_gameweek,
                    current_gameweek + horizon
                )
            }
        }

    # Get upcoming fixtures.
    upcoming_fixtures = [
        fixture
        for fixture in fixtures
        if fixture.get("event") is not None
        and current_gameweek <= int(fixture["event"])
        < current_gameweek + horizon
        and not fixture.get("finished", False)
    ]

    upcoming_fixtures.sort(
        key=lambda fixture: (
            fixture["event"],
            fixture.get("kickoff_time") or ""
        )
    )

    # Process each fixture.
    for fixture in upcoming_fixtures:

        home_id = fixture.get("team_h")
        away_id = fixture.get("team_a")

        if home_id not in ticker or away_id not in ticker:
            continue

        home_team = team_lookup[home_id]
        away_team = team_lookup[away_id]

        gw = int(fixture["event"])

        # Update blank, normal, double or multiple status.
        for team_id in [home_id, away_id]:

            status = ticker[team_id]["gameweek_status"][gw]

            if status == "BLANK":
                ticker[team_id]["gameweek_status"][gw] = "NORMAL"

            elif status == "NORMAL":
                ticker[team_id]["gameweek_status"][gw] = "DOUBLE"

            else:
                ticker[team_id]["gameweek_status"][gw] = "MULTIPLE"

        home_opponent = ratings.get(away_id, {})
        away_opponent = ratings.get(home_id, {})

        # Home team's fixture difficulties.
        home_attack = calculate_attacking_difficulty(
            home_opponent,
            True
        )

        home_defence = calculate_defensive_difficulty(
            home_opponent,
            True
        )

        # Away team's fixture difficulties.
        away_attack = calculate_attacking_difficulty(
            away_opponent,
            False
        )

        away_defence = calculate_defensive_difficulty(
            away_opponent,
            False
        )

        # Add fixture to home team's ticker.
        ticker[home_id]["fixtures"].append({
            "gameweek": gw,
            "opponent": away_team["short_name"],
            "venue": "H",
            "attacking_difficulty": home_attack,
            "defensive_difficulty": home_defence,
            "official_fdr": get_official_fdr(fixture, True)
        })

        # Add fixture to away team's ticker.
        ticker[away_id]["fixtures"].append({
            "gameweek": gw,
            "opponent": home_team["short_name"],
            "venue": "A",
            "attacking_difficulty": away_attack,
            "defensive_difficulty": away_defence,
            "official_fdr": get_official_fdr(fixture, False)
        })

    return ticker
