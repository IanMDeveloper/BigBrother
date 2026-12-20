import json
import sqlite3
import tomllib

db = sqlite3.connect("bigbrother.db")
db.row_factory = sqlite3.Row


def grade(player, matchID):
    stats = db.execute(
    "SELECT * FROM match_players WHERE player = ? AND matchID = ?",
    (player, matchID),
    ).fetchone()
    #Consists of kills and assits. Positivley affects grade
    #Opening kills are worth more than a regular kill
    #Caps at 350
    openingKills = stats["openingKills"]*10 #Each opening kill is worth 10 score (in addition to the 30)
    assistScore = stats["assists"] * 10 #Each assist is worth 10 score
    killScore = min((stats["kills"]*30)+ openingKills + assistScore,350) #Each kill is worth 30 score

    #Tracks how many of those kills are headshots. Somewhat positively affects grade
    #Caps at 100
    if (stats["headshots"] == 0): 
        headshotScore = 0
    else:
        headshotScore = int(stats["headshots"] / stats["kills"] * 100)

    #Tracks how many of deaths the user has. Negatively affects grade
    #Some deaths are forgiven should they have enough kills. One death is forgiven per 4 kills
    #Opening deaths hurt your score more than a regular death
    #Caps at -150
    openingDeaths = stats["openingDeaths"]*-5 #Each opening death is -5 extra score (in addition to the initial -15)
    forgivenDeaths = min(stats["kills"] // 4, stats["deaths"]) * 15 # +15 score if a death is present
    deathScore = max(openingDeaths + forgivenDeaths - (stats["deaths"]*15),-150) # -15 score



    #Tracks how many team kills a player has. Negatively affects score, though less so if it is forgiven
    teamKillScore = stats["teamKills"]*-50 # -50 score
    forgivenTeamKills = stats["forgivenTeamKills"]*-30 # -30 score
    tkScore = teamKillScore + forgivenTeamKills

    #Misc heroics (UNCAPPED)
    threeKs = stats["kills3k"]*30 #worth 30 bonus score
    fourKs = stats["kills4k"]*50 #worth 50 bonus score
    aces = stats["kills5k"]*100 #worth 100 bonus score
    heroicScore = threeKs + fourKs + aces

    #Misc incompetencies
    suicides = stats["suicides"]*-25 # -25 score
    abandons = stats["abandons"]*-50 # -50 score
    incompetentScore = suicides + abandons




    totalScore = killScore + headshotScore + deathScore + heroicScore + incompetentScore + tkScore
    #Standard Ranks
    # S - 500+ score. Should be very hard to attain
    # A - 400-499 score
    # B - 300-399 score
    # C - 200-299 score
    # D - 100-199 score
    # F - 0-99 score

    #Secret Ranks
    # P - 500+ score, zero deaths, zero rounds lost, zero team kills, 100% headshots. Overall a flawless game
    # Z - Negative score. At this point you are actually more harmful to the team than helpful at any capacity

    #P rank scan first
    if (incompetentScore == 0 and stats["deaths"] == 0 and headshotScore == 100 and stats["roundsLost"] == 0 and tkScore == 0 and totalScore >= 500):
        return "p"
    elif (totalScore >= 500):
        return "s"
    elif (totalScore >= 400):
        return "a"
    elif (totalScore >= 300):
        return "b"
    elif (totalScore >= 200):
        return "c"
    elif (totalScore >= 100):
        return "d"
    elif (totalScore >= 0):
        return "f"
    else:
        return "z"

