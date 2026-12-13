
from app.services.fpl_data import (
    get_all_players,
    get_all_teams,
    get_all_gameweeks
)

try:
    players = get_all_players()
    teams = get_all_teams()
    gameweeks = get_all_gameweeks()

    print("\n--- FPL DATA TEST ---")
    print("Players retrieved:", len(players))
    print("Teams retrieved:", len(teams))
    print("Gameweeks retrieved:", len(gameweeks))

    print("\nSample player:", players[0]["web_name"])

    print("\nSUCCESS! All FPL data retrieved.")

except Exception as e:
    print("ERROR:", e)


from app.services.fpl_data import get_player_columns

columns = get_player_columns()

print("\n--- AVAILABLE PLAYER DATA ---")

for column in columns:
    print("-", column)

print("\nTotal columns:", len(columns))


from app.services.fpl_data import (
    get_team_columns,
    get_gameweek_columns
)

print("\n--- TEAM COLUMNS ---")
for column in get_team_columns():
    print("-", column)

print("\n--- GAMEWEEK COLUMNS ---")
for column in get_gameweek_columns():
    print("-", column)

from app.services.fpl_data import sync_fpl_fixtures

try:
    result = sync_fpl_fixtures()
    print("Fixtures synchronised:", result)

except Exception as e:
    print("ERROR:", e)


from app.services.fixture_analysis import (
    get_fixture_ticker,
    get_all_teams
)

try:
    teams = get_all_teams()
    ticker = get_fixture_ticker()

    print("\n--- FIXTURE TICKER TEST ---")

    print("Teams analysed:", len(ticker))

    first_team_id = teams[0]["id"]

    print("\nSample team:", ticker[first_team_id]["team"])
    print("Upcoming fixtures:")

    for fixture in ticker[first_team_id]["fixtures"][:8]:
        print(fixture)

except Exception as e:
    print("ERROR:", e)
