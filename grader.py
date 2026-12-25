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
    openingKills = stats["openingKills"]*15 #Each opening kill is worth 15 score (in addition to the 30)
    assistScore = stats["assists"] * 10 #Each assist is worth 10 score
    killScore = min((stats["kills"]*45)+ openingKills + assistScore,350) #Each kill is worth 45 score

    #Tracks how many of those kills are headshots. Somewhat positively affects grade
    #Caps at 50
    if (stats["headshots"] == 0): 
        headshotScore = 0
    else:
        headshotScore = int(stats["headshots"] / stats["kills"] * 50)

    #Tracks how many of deaths the user has. Negatively affects grade
    #Some deaths are forgiven should they have enough kills. One death is forgiven per 4 kills
    #Opening deaths hurt your score more than a regular death
    #Caps at -100
    openingDeaths = stats["openingDeaths"]*-5 #Each opening death is -5 extra score (in addition to the initial -15)
    forgivenDeaths = min(stats["kills"] // 4, stats["deaths"]) * 7 # +7 score if a death is present
    deathScore = max(openingDeaths + forgivenDeaths - (stats["deaths"]*7),-100) # -7 score



    #Tracks how many team kills a player has. Negatively affects score, though less so if it is forgiven
    teamKillScore = stats["teamKills"]*-50 # -50 score
    forgivenTeamKills = stats["forgivenTeamKills"]*-30 # -30 score
    tkScore = teamKillScore + forgivenTeamKills

    #Misc heroics (UNCAPPED)
    threeKs = stats["kills3k"]*40 #worth 40 bonus score
    fourKs = stats["kills4k"]*65 #worth 65 bonus score
    aces = stats["kills5k"]*130 #worth 130 bonus score
    heroicScore = threeKs + fourKs + aces

    #Misc incompetencies
    suicides = stats["suicides"]*-25 # -25 score
    abandons = stats["abandons"]*-50 # -50 score
    incompetentScore = suicides + abandons




    totalScore = killScore + headshotScore + deathScore + heroicScore + incompetentScore + tkScore
    totalScore *= 6 / max(stats["rounds"], 4)
    totalScore = int(totalScore)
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
    if (incompetentScore == 0 and stats["deaths"] == 0 and headshotScore == 50 and stats["roundsLost"] == 0 and tkScore == 0 and totalScore >= 500):
        return "p", totalScore
    elif (totalScore >= 500):
        return "s", totalScore
    elif (totalScore >= 400):
        return "a", totalScore
    elif (totalScore >= 300):
        return "b", totalScore
    elif (totalScore >= 200):
        return "c", totalScore
    elif (totalScore >= 100):
        return "d", totalScore
    elif (totalScore >= -100):
        return "f", totalScore
    else:
        return "z", totalScore

