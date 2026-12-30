import json
import sqlite3
import tomllib

with open("config.toml", "rb") as f:
    config = tomllib.load(f)


def saveMatches():
    db = sqlite3.connect("bigbrother.db")

    db.execute("""
        CREATE TABLE IF NOT EXISTS matches (
            id       TEXT PRIMARY KEY,
            map      TEXT,
            mode     TEXT,
            endTime  TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS match_players (
            matchID                     TEXT,
            profileID                   TEXT,
            player                      TEXT,
            team                        INTEGER,
            outcome                     TEXT,
            kills                       INTEGER,
            deaths                      INTEGER,
            assists                     INTEGER,
            teamKills                   INTEGER,
            headshots                   INTEGER,
            elo                         INTEGER,
            netElo                      INTEGER,
            rounds                      INTEGER,
            openingKills                INTEGER,
            openingDeaths               INTEGER,
            forgivenTeamKills           INTEGER,
            suicides                    INTEGER,
            abandons                    INTEGER,
            kills3k                     INTEGER,
            kills4k                     INTEGER,
            kills5k                     INTEGER,
            roundsWon                   INTEGER,
            roundsLost                  INTEGER,
            posted                      INTEGER,

            PRIMARY KEY (matchID, profileID)
        )
    """)

    counter = 0
    while (counter < len(config["players"])):
        with open("data/" + config["players"][counter] + ".json", encoding="utf-8") as f:
            matches = json.load(f)
        for match in matches:
            if match.get("end_reason") != "finished": # Game is cancelled for example
                continue
            db.execute(
                "INSERT OR IGNORE INTO matches VALUES (?, ?, ?, ?)",
                (match["id"], match["map"], match["mode"], match["ended_at"]),
            )
            me = match["player_summary"]
            session = match.get("ranked_session") or match.get("ranked_solo_session")
            net_elo = session.get("rank_points_delta") if session else None
            elo = session.get("rank_points") if session else None
            db.execute(
                "INSERT OR IGNORE INTO match_players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (match["id"], me["profile_id"], me["username"], me["team"], me["outcome"], me["kills"], me["deaths"], me["assists"], me["team_kills"], me["headshots"], elo, net_elo, me["rounds"], me["opening_kills"], me["opening_deaths"], me["forgiven_team_kills"], me["suicides"], me["round_abandons"], me["kills_3k"], me["kills_4k"], me["kills_5k"], me["round_wins"], me["round_losses"], 0),
            )
        counter = counter + 1

    db.commit()

    print(db.execute("SELECT COUNT(*) FROM matches").fetchone()[0], "matches")
    print(db.execute("SELECT COUNT(*) FROM match_players").fetchone()[0], "player rows")

    db.close()

if __name__ == "__main__":
    saveMatches()
