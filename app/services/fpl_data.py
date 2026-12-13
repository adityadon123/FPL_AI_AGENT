
from app.database import supabase


def get_all_players():
    response = (
        supabase
        .table("fpl_players")
        .select("*")
        .execute()
    )
    return response.data


def get_all_teams():
    response = (
        supabase
        .table("fpl_teams")
        .select("*")
        .execute()
    )
    return response.data


def get_all_gameweeks():
    response = (
        supabase
        .table("fpl_gameweeks")
        .select("*")
        .execute()
    )
    return response.data


def get_player_columns():
    players = get_all_players()

    if not players:
        return []

    return list(players[0].keys())


def get_team_columns():
    teams = get_all_teams()

    if not teams:
        return []

    return list(teams[0].keys())


def get_gameweek_columns():
    gameweeks = get_all_gameweeks()

    if not gameweeks:
        return []

    return list(gameweeks[0].keys())


import requests


def get_fpl_fixtures():
    url = "https://fantasy.premierleague.com/api/fixtures/"

    response = requests.get(url, timeout=20)
    response.raise_for_status()

    return response.json()

def sync_fpl_fixtures():
    fixtures = get_fpl_fixtures()

    fixture_rows = []

    for fixture in fixtures:
        fixture_rows.append({
            "id": fixture["id"],
            "code": fixture["code"],
            "event": fixture["event"],
            "finished": fixture["finished"],
            "kickoff_time": fixture["kickoff_time"],
            "team_h": fixture["team_h"],
            "team_a": fixture["team_a"],
            "team_h_score": fixture["team_h_score"],
            "team_a_score": fixture["team_a_score"],
            "team_h_difficulty": fixture["team_h_difficulty"],
            "team_a_difficulty": fixture["team_a_difficulty"],
            "started": fixture["started"]
        })

    supabase.table("fpl_fixtures").upsert(
        fixture_rows
    ).execute()

    return len(fixture_rows)
