import json
import sqlite3
import tomllib

db = sqlite3.connect("bigbrother.db")
db.row_factory = sqlite3.Row




def grade_breakdown(player, matchID):
    stats = db.execute(
        "SELECT * FROM match_players WHERE player = ? AND matchID = ?",
        (player, matchID),
        ).fetchone()
    breakdown = {}
    #Consists of kills and assits. Positivley affects grade
    #Opening kills are worth more than a regular kill
    openingKills = stats["openingKills"]*15 #Each opening kill is worth 15 score (in addition to the 45)
    assistScore = stats["assists"] * 10 #Each assist is worth 10 score
    killScore = ((stats["kills"]*45)+ openingKills + assistScore) #Each kill is worth 45 score
    breakdown["Kills and Assists"] = killScore

    #Tracks how many of those kills are headshots. Somewhat positively affects grade
        #Caps at 50
    if (stats["headshots"] == 0): 
        headshotScore = 0
    else:
        headshotScore = int(stats["headshots"] / stats["kills"] * 50)
    breakdown["Headshot % Bonus"] = headshotScore

    #Misc heroics (UNCAPPED)
    threeKs = stats["kills3k"]*40 #worth 40 bonus score
    fourKs = stats["kills4k"]*65 #worth 65 bonus score
    aces = stats["kills5k"]*130 #worth 130 bonus score
    heroicScore = threeKs + fourKs + aces
    breakdown["Multi-Kill Bonus"] = killScore

    #Tracks how many of deaths the user has. Negatively affects grade
    #Some deaths are forgiven should they have enough kills. One death is forgiven per 4 kills
    #Opening deaths hurt your score more than a regular death
    #Caps at -100
    openingDeaths = stats["openingDeaths"]*-5 #Each opening death is -5 extra score (in addition to the initial -15)
    forgivenDeaths = min(stats["kills"] // 4, stats["deaths"]) * 7 # +7 score if a death is present
    deathScore = max(openingDeaths + forgivenDeaths - (stats["deaths"]*7),-100) # -7 score
    breakdown["Death Penalty"] = deathScore

    #Tracks how many team kills a player has. Negatively affects score, though less so if it is forgiven
    teamKillScore = stats["teamKills"]*-50 # -50 score
    forgivenTeamKills = stats["forgivenTeamKills"]*-30 # -30 score
    tkScore = teamKillScore + forgivenTeamKills
    breakdown["Teamkill Penalty"] = tkScore

    #Misc incompetencies
    suicides = stats["suicides"]*-25 # -25 score
    abandons = stats["abandons"]*-50 # -50 score
    incompetentScore = suicides + abandons
    breakdown["Incompetent Penalty"] = incompetentScore

    roundMult = (6 / max(stats["rounds"], 4)) ** 0.65
    breakdown["Round Scaling"] = round(roundMult, 2)

    totalScore = killScore + headshotScore + deathScore + heroicScore + incompetentScore + tkScore
    totalScore *= roundMult
    totalScore = int(totalScore)
    breakdown["Final Score"] = totalScore

    if (incompetentScore == 0 and stats["deaths"] == 0 and headshotScore == 50 and stats["roundsLost"] == 0 and tkScore == 0 and totalScore >= 500):
        letter = "p"
    elif (totalScore >= 600):
        letter = "s"
    elif (totalScore >= 400):
        letter = "a"
    elif (totalScore >= 300):
        letter = "b"
    elif (totalScore >= 200):
        letter = "c"
    elif (totalScore >= 100):
        letter = "d"
    elif (totalScore >= -100):
        letter = "f"
    else:
        letter = "z"
    
    return letter, totalScore, breakdown

def grade(player, matchID):
    letter, score, _ = grade_breakdown(player, matchID)
    return letter, score