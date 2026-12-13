
import json
from pathlib import Path

from app.services.fpl_data import get_all_players
from app.services.fixture_analysis import get_fixture_ticker


CACHE_PATH = Path("app/data/player_history_cache.json")

POSITION_NAMES = {
    1: "Goalkeeper",
    2: "Defender",
    3: "Midfielder",
    4: "Forward",
}

GOAL_POINTS = {
    1: 10,
    2: 6,
    3: 5,
    4: 4,
}

CLEAN_SHEET_POINTS = {
    1: 4,
    2: 4,
    3: 1,
    4: 0,
}

FIXTURE_MULTIPLIERS = {
    1: 1.15,
    2: 1.10,
    3: 1.00,
    4: 0.90,
    5: 0.85,
}

RECENT_MATCHES = 10
RECENCY_DECAY = 0.85


def load_player_history():
    with open(CACHE_PATH, "r") as file:
        data = json.load(file)

    return data["players"]


def weighted_recent_matches(history):
    ordered = sorted(
        history,
        key=lambda match: (
            match.get("round", 0) or 0,
            match.get("kickoff_time", ""),
        ),
    )

    recent = ordered[-RECENT_MATCHES:]

    weighted = []

    for index, match in enumerate(recent):
        age = len(recent) - 1 - index
        weight = RECENCY_DECAY ** age
        weighted.append((match, weight))

    return weighted


def weighted_per_90(weighted_matches, field):
    total_minutes = sum(
        (match.get("minutes", 0) or 0) * weight
        for match, weight in weighted_matches
    )

    if total_minutes == 0:
        return 0

    total_stat = sum(
        float(match.get(field, 0) or 0) * weight
        for match, weight in weighted_matches
    )

    return total_stat / total_minutes * 90


def weighted_probability(weighted_matches, condition):
    if not weighted_matches:
        return 0

    total_weight = sum(
        weight for _, weight in weighted_matches
    )

    if total_weight == 0:
        return 0

    successful_weight = sum(
        weight
        for match, weight in weighted_matches
        if condition(match)
    )

    return successful_weight / total_weight


def empty_rates():
    return {
        "minutes": 0,
        "appearance_rate": 0,
        "start_rate": 0,
        "sixty_minute_rate": 0,
        "xg": 0,
        "xa": 0,
        "clean_sheet_rate": 0,
        "saves": 0,
        "goals_conceded": 0,
        "penalties_saved": 0,
        "defensive_contribution_rate": 0,
        "bonus": 0,
        "yellow_cards": 0,
        "red_cards": 0,
        "own_goals": 0,
        "penalties_missed": 0,
    }


def calculate_player_rates(history, position):
    weighted_all = weighted_recent_matches(history)

    if not weighted_all:
        return empty_rates()

    appearance_rate = weighted_probability(
        weighted_all,
        lambda match: (match.get("minutes", 0) or 0) > 0,
    )

    weighted_played = [
        (match, weight)
        for match, weight in weighted_all
        if (match.get("minutes", 0) or 0) > 0
    ]

    if not weighted_played:
        rates = empty_rates()
        rates["appearance_rate"] = appearance_rate
        return rates

    total_played_weight = sum(
        weight for _, weight in weighted_played
    )

    average_minutes = sum(
        (match.get("minutes", 0) or 0) * weight
        for match, weight in weighted_played
    ) / total_played_weight

    start_rate = weighted_probability(
        weighted_played,
        lambda match: (match.get("starts", 0) or 0) > 0,
    )

    sixty_minute_rate = weighted_probability(
        weighted_played,
        lambda match: (match.get("minutes", 0) or 0) >= 60,
    )

    threshold = 10 if position == 2 else 12

    clean_sheet_rate = weighted_probability(
        weighted_played,
        lambda match: (
            (match.get("minutes", 0) or 0) >= 60
            and (match.get("clean_sheets", 0) or 0) > 0
        ),
    )

    defensive_rate = weighted_probability(
        weighted_played,
        lambda match: (
            (match.get("defensive_contribution", 0) or 0)
            >= threshold
        ),
    )

    return {
        "minutes": average_minutes,
        "appearance_rate": appearance_rate,
        "start_rate": start_rate,
        "sixty_minute_rate": sixty_minute_rate,
        "xg": weighted_per_90(
            weighted_played, "expected_goals"
        ),
        "xa": weighted_per_90(
            weighted_played, "expected_assists"
        ),
        "clean_sheet_rate": clean_sheet_rate,
        "saves": weighted_per_90(
            weighted_played, "saves"
        ),
        "goals_conceded": weighted_per_90(
            weighted_played, "goals_conceded"
        ),
        "penalties_saved": weighted_per_90(
            weighted_played, "penalties_saved"
        ),
        "defensive_contribution_rate": defensive_rate,
        "bonus": weighted_per_90(
            weighted_played, "bonus"
        ),
        "yellow_cards": weighted_per_90(
            weighted_played, "yellow_cards"
        ),
        "red_cards": weighted_per_90(
            weighted_played, "red_cards"
        ),
        "own_goals": weighted_per_90(
            weighted_played, "own_goals"
        ),
        "penalties_missed": weighted_per_90(
            weighted_played, "penalties_missed"
        ),
    }


def calculate_minutes_if_appears(rates):
    predicted = (
        rates["minutes"] * 0.7
        + 90 * rates["start_rate"] * 0.3
    )

    return max(0, min(90, predicted))


def calculate_predicted_minutes(rates):
    minutes_if_appears = calculate_minutes_if_appears(rates)

    expected_minutes = (
        minutes_if_appears * rates["appearance_rate"]
    )

    return round(max(0, min(90, expected_minutes)))


def calculate_availability(player):
    status = player.get("status")
    chance = player.get("chance_of_playing_next_round")

    if status in ["i", "s", "u"]:
        return 0.0

    if chance is None:
        return 0.5 if status == "d" else 1.0

    return max(0, min(100, chance)) / 100


def calculate_expected_points_breakdown(player, rates, fixture):
    position = player["element_type"]

    availability = calculate_availability(player)
    appearance_probability = rates["appearance_rate"]

    minutes_if_appears = calculate_minutes_if_appears(rates)

    if minutes_if_appears <= 0:
        appearance_probability = 0

    if availability == 0 or appearance_probability == 0:
        return {
            "expected_points": 0,
            "appearance_probability": appearance_probability,
            "availability": availability,
            "minutes_if_appears": round(minutes_if_appears, 1),
            "appearance_points": 0,
            "attacking_points": 0,
            "clean_sheet_points": 0,
            "goalkeeper_points": 0,
            "goals_conceded_points": 0,
            "defensive_points": 0,
            "bonus_points": 0,
            "deductions": 0,
        }

    minutes_factor = minutes_if_appears / 90

    appearance_points = (
        1 + rates["sixty_minute_rate"]
    )

    expected_goals = (
        rates["xg"] * GOAL_POINTS[position]
    )

    expected_assists = rates["xa"] * 3

    attacking_multiplier = FIXTURE_MULTIPLIERS.get(
        fixture.get("attacking_difficulty"), 1.0
    )

    attacking_points = (
        (expected_goals + expected_assists)
        * minutes_factor
        * attacking_multiplier
    )

    defensive_multiplier = FIXTURE_MULTIPLIERS.get(
        fixture.get("defensive_difficulty"), 1.0
    )

    clean_sheet_points = (
        rates["clean_sheet_rate"]
        * CLEAN_SHEET_POINTS[position]
        * defensive_multiplier
    )

    goalkeeper_points = 0

    if position == 1:
        expected_saves = rates["saves"] * minutes_factor

        goalkeeper_points += expected_saves / 3

        goalkeeper_points += (
            rates["penalties_saved"]
            * minutes_factor
            * 5
        )

    # Restore the previous best-performing approximation.
    goals_conceded_points = 0

    if position in [1, 2]:
        goals_conceded_points = (
            rates["goals_conceded"]
            * minutes_factor
            * -0.5
        )

    defensive_points = 0

    if position in [2, 3, 4]:
        defensive_points = (
            rates["defensive_contribution_rate"] * 2
        )

    bonus_points = rates["bonus"] * minutes_factor

    deductions = (
        rates["yellow_cards"] * minutes_factor
        + rates["red_cards"] * minutes_factor * 3
        + rates["own_goals"] * minutes_factor * 2
        + rates["penalties_missed"] * minutes_factor * 2
    )

    conditional_points = (
        appearance_points
        + attacking_points
        + clean_sheet_points
        + goalkeeper_points
        + goals_conceded_points
        + defensive_points
        + bonus_points
        - deductions
    )

    probability_factor = (
        appearance_probability * availability
    )

    expected_points = (
        conditional_points * probability_factor
    )

    return {
        "expected_points": round(expected_points, 2),
        "appearance_probability": round(
            appearance_probability, 3
        ),
        "availability": round(availability, 3),
        "minutes_if_appears": round(minutes_if_appears, 1),
        "appearance_points": round(
            appearance_points * probability_factor, 3
        ),
        "attacking_points": round(
            attacking_points * probability_factor, 3
        ),
        "clean_sheet_points": round(
            clean_sheet_points * probability_factor, 3
        ),
        "goalkeeper_points": round(
            goalkeeper_points * probability_factor, 3
        ),
        "goals_conceded_points": round(
            goals_conceded_points * probability_factor, 3
        ),
        "defensive_points": round(
            defensive_points * probability_factor, 3
        ),
        "bonus_points": round(
            bonus_points * probability_factor, 3
        ),
        "deductions": round(
            deductions * probability_factor, 3
        ),
    }


def calculate_expected_points(player, rates, fixture):
    breakdown = calculate_expected_points_breakdown(
        player, rates, fixture
    )

    return breakdown["expected_points"]


def generate_player_predictions():
    players = get_all_players()
    histories = load_player_history()
    fixtures = get_fixture_ticker()

    predictions = []

    for player in players:
        player_id = str(player["id"])
        position = player["element_type"]

        history_data = histories.get(player_id, {})
        history = history_data.get("history", [])

        rates = calculate_player_rates(history, position)

        team_id = player["team_id"]

        team_fixtures = fixtures.get(
            team_id, {}
        ).get("fixtures", [])

        next_fixture = (
            team_fixtures[0] if team_fixtures else None
        )

        predicted_minutes = calculate_predicted_minutes(rates)

        breakdown = {
            "expected_points": 0,
            "appearance_probability": rates["appearance_rate"],
            "minutes_if_appears": round(
                calculate_minutes_if_appears(rates), 1
            ),
        }

        if next_fixture:
            breakdown = calculate_expected_points_breakdown(
                player,
                rates,
                next_fixture,
            )

        predictions.append({
            "player_id": player["id"],
            "name": player["web_name"],
            "team_id": team_id,
            "position": POSITION_NAMES[position],
            "price": player["now_cost"] / 10,
            "availability": player.get(
                "chance_of_playing_next_round"
            ),
            "appearance_probability": rates["appearance_rate"],
            "predicted_minutes": predicted_minutes,
            "minutes_if_appears": round(
                calculate_minutes_if_appears(rates), 1
            ),
            "expected_points": breakdown["expected_points"],
            "scoring_breakdown": breakdown,
            "next_opponent": (
                next_fixture["opponent"]
                if next_fixture else None
            ),
        })

    return sorted(
        predictions,
        key=lambda x: x["expected_points"],
        reverse=True,
    )
