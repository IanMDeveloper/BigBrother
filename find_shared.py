#This file checks to see if players in the "Stack" have played together in any of these matches
import json
import os
import tomllib
import json


with open("config.toml", "rb") as f:
    config = tomllib.load(f)

players = config["players"]
playerCounter = 0
matchCounter = 0
matchIDs = {}
while (playerCounter < len(players)):
    name = players[playerCounter]
    matchCounter = 0
    with open("data/" + players[playerCounter] + ".json", encoding="utf-8") as f:
        matches = json.load(f)
    while (matchCounter <  len(matches)):
        match_id = matches[matchCounter]["id"]

        if match_id not in matchIDs:
            matchIDs[match_id] = [name]
        else:
            matchIDs[match_id].append(name)

        matchCounter = matchCounter + 1
    playerCounter = playerCounter + 1