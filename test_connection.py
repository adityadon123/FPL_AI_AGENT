
from app.database import supabase

try:
    response = supabase.table("fpl_players").select("*").limit(1).execute()

    print("SUCCESS! Connected to Supabase.")

    if response.data:
        print("Player data retrieved successfully!")
        print(response.data[0])
    else:
        print("Connected, but no player records were returned.")

except Exception as e:
    print("CONNECTION FAILED:")
    print(e)
