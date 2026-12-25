import json
import os
import time
import tomllib

from dotenv import load_dotenv
from statscc import StatsCC

load_dotenv()

with open("config.toml", "rb") as f:
    config = tomllib.load(f)

def fetchMatches():
    players = config["players"]
    client = StatsCC(os.environ["STATSCC_API_KEY"])

    counter = 0
    os.makedirs("data", exist_ok=True)
    while (counter < len(players)):
        profile = client.profiles.get_by_username("pc", players[counter])
        time.sleep(1)
        page = client.profiles.list_matches(profile.id, limit=config["match_limit"])
        time.sleep(1)
        with open("data/" + players[counter]+".json", "w", encoding="utf-8") as f:
            json.dump([m.model_dump(mode="json") for m in page.items], f, indent=2)
        counter = counter + 1

    quota = client.last_response.quota
    print("Requests left:", quota.remaining if quota else "unknown")

if __name__ == "__main__":
    fetchMatches()