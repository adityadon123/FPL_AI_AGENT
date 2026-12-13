
import math
import numpy as np

from app.services.fpl_data import get_all_players
from app.services.match_history import load_history_cache
import app.services.player_predictions as predictions


# ============================================================
# STEP 82: INDEPENDENT GW15 HOLDOUT
# ============================================================

START_GW = 6
TRAINING_END_GW = 14
HOLDOUT_GW = 15

CALIBRATION_THRESHOLD = 3.0
TEST_RECENCY_DECAY = 0.75

POSITION_NAMES = {
    1: "GK",
    2: "DEF",
    3: "MID",
    4: "FWD",
}

NEUTRAL_FIXTURE = {
    "attacking_difficulty": 3,
    "defensive_difficulty": 3,
}


# ============================================================
# CACHE HELPERS
# ============================================================

def normalise_history_cache(cache):
    if not isinstance(cache, dict):
        raise ValueError("History cache is not a dictionary.")

    if "players" in cache:
        cache = cache["players"]

    if not isinstance(cache, dict):
        raise ValueError("Player history data is not a dictionary.")

    return cache


def get_player_history(history_cache, player_id):
    history = history_cache.get(str(player_id))

    if history is None:
        history = history_cache.get(player_id)

    if isinstance(history, dict):
        history = history.get("history", [])

    return history if isinstance(history, list) else []


# ============================================================
# GENERAL HELPERS
# ============================================================

def safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def is_completed_match(match):
    return (
        match.get("team_h_score") is not None
        and match.get("team_a_score") is not None
    )


def calculate_metrics(samples, prediction_key):
    if not samples:
        return None

    errors = [
        sample[prediction_key] - sample["actual"]
        for sample in samples
    ]

    return {
        "count": len(samples),
        "mae": sum(abs(error) for error in errors) / len(errors),
        "rmse": math.sqrt(
            sum(error ** 2 for error in errors) / len(errors)
        ),
        "bias": sum(errors) / len(errors),
        "predicted_average": sum(
            sample[prediction_key] for sample in samples
        ) / len(samples),
        "actual_average": sum(
            sample["actual"] for sample in samples
        ) / len(samples),
    }


def print_metrics(label, metrics):
    if metrics is None:
        print(f"{label}: No samples")
        return

    print(
        f"{label}: "
        f"N={metrics['count']} | "
        f"MAE={metrics['mae']:.3f} | "
        f"RMSE={metrics['rmse']:.3f} | "
        f"Bias={metrics['bias']:+.3f} | "
        f"Pred={metrics['predicted_average']:.3f} | "
        f"Actual={metrics['actual_average']:.3f}"
    )


# ============================================================
# GENERATE HISTORICAL PREDICTIONS
# ============================================================

def generate_backtest_samples(players, history_cache):
    samples = []
    holdout_fixture_ids = set()

    print("\nGenerating historical predictions...")

    original_decay = predictions.RECENCY_DECAY
    predictions.RECENCY_DECAY = TEST_RECENCY_DECAY

    try:
        for player in players:
            player_id = player.get("id")

            if player_id is None:
                continue

            position = safe_int(player.get("element_type"))
            history = get_player_history(history_cache, player_id)

            if not history:
                continue

            for gw in range(START_GW, HOLDOUT_GW + 1):

                previous_matches = [
                    match for match in history
                    if safe_int(match.get("round"), -1) < gw
                    and is_completed_match(match)
                ]

                target_matches = [
                    match for match in history
                    if safe_int(match.get("round"), -1) == gw
                    and is_completed_match(match)
                ]

                if not previous_matches or not target_matches:
                    continue

                rates = predictions.calculate_player_rates(
                    previous_matches,
                    position,
                )

                test_player = dict(player)
                test_player["chance_of_playing_this_round"] = 100
                test_player["chance_of_playing_next_round"] = 100
                test_player["status"] = "a"

                breakdown = (
                    predictions.calculate_expected_points_breakdown(
                        test_player,
                        rates,
                        NEUTRAL_FIXTURE,
                    )
                )

                predicted = (
                    breakdown["expected_points"] * len(target_matches)
                )

                actual = sum(
                    float(match.get("total_points", 0) or 0)
                    for match in target_matches
                )

                samples.append({
                    "player_id": player_id,
                    "player_name": player.get("web_name", "Unknown"),
                    "position": position,
                    "position_name": POSITION_NAMES.get(
                        position, "Unknown"
                    ),
                    "gameweek": gw,
                    "predicted": float(predicted),
                    "actual": float(actual),
                    "fixture_count": len(target_matches),
                })

                if gw == HOLDOUT_GW:
                    for match in target_matches:
                        fixture_id = match.get("fixture")

                        if fixture_id is not None:
                            holdout_fixture_ids.add(fixture_id)

    finally:
        predictions.RECENCY_DECAY = original_decay

    print(f"Samples generated: {len(samples)}")
    print(
        f"Completed GW{HOLDOUT_GW} fixture IDs found in player histories: "
        f"{len(holdout_fixture_ids)}"
    )

    return samples, holdout_fixture_ids


# ============================================================
# FIT CALIBRATION ON GW6-14 ONLY
# ============================================================

def fit_selective_calibration(training_samples):
    selected = [
        sample for sample in training_samples
        if sample["predicted"] >= CALIBRATION_THRESHOLD
    ]

    if len(selected) < 30:
        return None

    x = np.array(
        [sample["predicted"] for sample in selected],
        dtype=float,
    )

    y = np.array(
        [sample["actual"] for sample in selected],
        dtype=float,
    )

    slope, intercept = np.polyfit(x, y, 1)

    return {
        "intercept": float(intercept),
        "slope": float(slope),
        "sample_count": len(selected),
    }


# ============================================================
# APPLY CALIBRATION TO HOLDOUT
# ============================================================

def apply_calibration(predicted, calibration, strength):
    if predicted < CALIBRATION_THRESHOLD:
        return predicted

    if calibration is None:
        return predicted

    calibrated = (
        calibration["intercept"]
        + calibration["slope"] * predicted
    )

    adjusted = predicted + strength * (
        calibrated - predicted
    )

    return max(0.0, adjusted)


# ============================================================
# REPORTING
# ============================================================

def analyse_overall(holdout_samples):
    print("\n" + "=" * 70)
    print("GW15: OVERALL HOLDOUT PERFORMANCE")
    print("=" * 70)

    print_metrics(
        "Original",
        calculate_metrics(holdout_samples, "predicted"),
    )

    print_metrics(
        "Full correction",
        calculate_metrics(holdout_samples, "full_calibrated"),
    )

    print_metrics(
        "Conservative correction",
        calculate_metrics(holdout_samples, "conservative_calibrated"),
    )


def analyse_positions(holdout_samples):
    print("\n" + "=" * 70)
    print("GW15: PERFORMANCE BY POSITION")
    print("=" * 70)

    for position in [1, 2, 3, 4]:
        group = [
            sample for sample in holdout_samples
            if sample["position"] == position
        ]

        if not group:
            continue

        print(f"\n--- {POSITION_NAMES[position]} ---")

        print_metrics(
            "Original",
            calculate_metrics(group, "predicted"),
        )

        print_metrics(
            "Full correction",
            calculate_metrics(group, "full_calibrated"),
        )

        print_metrics(
            "Conservative correction",
            calculate_metrics(group, "conservative_calibrated"),
        )


def analyse_high_predictions(holdout_samples):
    print("\n" + "=" * 70)
    print("GW15: HIGH-PREDICTION GROUP (3+)")
    print("=" * 70)

    group = [
        sample for sample in holdout_samples
        if sample["predicted"] >= CALIBRATION_THRESHOLD
    ]

    print(f"Samples: {len(group)}")

    print_metrics(
        "Original",
        calculate_metrics(group, "predicted"),
    )

    print_metrics(
        "Full correction",
        calculate_metrics(group, "full_calibrated"),
    )

    print_metrics(
        "Conservative correction",
        calculate_metrics(group, "conservative_calibrated"),
    )


def analyse_training( training_samples, calibration):
    print("\n" + "=" * 70)
    print("TRAINING INFORMATION")
    print("=" * 70)

    print(f"Training samples: {len(training_samples)}")

    if calibration is None:
        print("Calibration could not be fitted.")
        return

    print(
        f"High-prediction training samples: "
        f"{calibration['sample_count']}"
    )
    print(f"Intercept: {calibration['intercept']:.5f}")
    print(f"Slope: {calibration['slope']:.5f}")


# ============================================================
# MAIN
# ============================================================

def run_backtest():
    print("Loading players...")
    players = get_all_players()

    print("Loading historical player data...")
    raw_cache = load_history_cache()
    history_cache = normalise_history_cache(raw_cache)

    print(f"Players loaded: {len(players)}")
    print(f"Player histories loaded: {len(history_cache)}")

    samples, fixture_ids = generate_backtest_samples(
        players,
        history_cache,
    )

    training_samples = [
        sample for sample in samples
        if START_GW <= sample["gameweek"] <= TRAINING_END_GW
    ]

    holdout_samples = [
        sample for sample in samples
        if sample["gameweek"] == HOLDOUT_GW
    ]

    print("\n" + "=" * 70)
    print("DATA SPLIT")
    print("=" * 70)

    print(
        f"Training GW {START_GW}-{TRAINING_END_GW}: "
        f"{len(training_samples)} samples"
    )

    print(
        f"Untouched holdout GW {HOLDOUT_GW}: "
        f"{len(holdout_samples)} samples"
    )

    if not training_samples:
        print("No training samples available.")
        return

    if not holdout_samples:
        print(
            f"No completed player matches found for GW{HOLDOUT_GW}. "
            "The holdout cannot be evaluated yet."
        )
        return

    calibration = fit_selective_calibration(training_samples)

    analyse_training(training_samples, calibration)

    for sample in holdout_samples:
        sample["full_calibrated"] = apply_calibration(
            sample["predicted"],
            calibration,
            1.0,
        )

        sample["conservative_calibrated"] = apply_calibration(
            sample["predicted"],
            calibration,
            0.25,
        )

    analyse_overall(holdout_samples)
    analyse_positions(holdout_samples)
    analyse_high_predictions(holdout_samples)

    print("\n" + "=" * 70)
    print("STEP 82 COMPLETE")
    print("=" * 70)

    print("Training used GW6-14 only.")
    print("GW15 was not used to fit the calibration.")
    print("Production prediction code was not modified.")
    print(
        f"Production recency decay: "
        f"{predictions.RECENCY_DECAY}"
    )


if __name__ == "__main__":
    run_backtest()
