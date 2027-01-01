import asyncio
import json
import os
import sqlite3
import sys
import tomllib
from datetime import datetime
from aiohttp import ClientSession, ClientTimeout


from datetime import datetime, time

import discord
from aiohttp import web
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv
from statscc import StatsCC, verify_webhook, WebhookVerificationError

from database import saveMatches
from grader import grade, grade_breakdown
from requester import fetchMatches

try:
    from probelog import log_probe
except ImportError:
    log_probe = None  # optional, not in the public repo. For cybersecurity research not part of this bot

load_dotenv()

with open("config.toml", "rb") as f:
    config = tomllib.load(f)

TOKEN = os.environ["DISCORD_BOT_TOKEN"]
CHANNEL_ID = int(os.environ["DISCORD_CHANNEL_ID"])
GUILD = discord.Object(id=int(os.environ["DISCORD_GUILD_ID"]))
RANKS = "psabcdfz"
WEBHOOK_SECRET = os.environ["STATSCC_WEBHOOK_SECRET"]
WEBHOOK_PORT = int(os.environ["WEBHOOK_PORT"])

stats = StatsCC(os.environ["STATSCC_API_KEY"])

VERSION = "0.4.2"


# Each game gets the next colour in this cycle
# Ideally this makes it easier to tell games apart should messages be sent too quickly 
GAME_COLORS = [
    discord.Color.red(),
    discord.Color.blue(),
    discord.Color.gold(),
    discord.Color.green(),
]

db = sqlite3.connect("bigbrother.db")
db.row_factory = sqlite3.Row

intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

RANK_EMOJIS = {}


def log(*args):
    # PebbleHost's console only shows stderr, so every message goes there
    print(*args, file=sys.stderr, flush=True)


# ---------- Rank emojis ----------

SIEGE_RANK_EMOJIS = {}

async def sync_emoji_folder(folder, prefix, store):
    existing = {e.name: e for e in await client.fetch_application_emojis()}
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".png"):
            continue
        key = filename[:-4]              # "copper1.png" -> "copper1"
        name = f"{prefix}{key}"          # -> "sr_copper1"
        if name not in existing:
            with open(os.path.join(folder, filename), "rb") as f:
                existing[name] = await client.create_application_emoji(name=name, image=f.read())
            log(f"Uploaded emoji {name}")
        store[key] = str(existing[name])

async def sync_rank_emojis():
    existing = {e.name: e for e in await client.fetch_application_emojis()}
    for rank in RANKS:
        name = f"rank_{rank}"
        if name not in existing:
            path = f"assets/ranks/{rank}.png"
            if not os.path.exists(path): # Image file for this rank is missing. Should be formatted as follows, [lowercase letter].png (example: a.png)
                log(f"Missing {path}, using the letter instead")
                continue
            with open(path, "rb") as f:
                existing[name] = await client.create_application_emoji(name=name, image=f.read()) #Adds grade emoji to the discord bot should it not be present yet
            log(f"Uploaded emoji {name}")
        RANK_EMOJIS[rank] = str(existing[name])


def rank_display(letter):
    return RANK_EMOJIS.get(letter, letter.upper())

def rank_key(elo):
    rankString = ""
    if elo is None or elo == 0:
        rankString = "unranked" # no ranked data or still in placements
        return rankString
    if elo < 1500: rankString = "copper"
    elif elo < 2000: rankString = "bronze"
    elif elo < 2500: rankString = "silver"
    elif elo < 3000: rankString = "gold"
    elif elo < 3500: rankString = "plat"
    elif elo < 4000: rankString = "emerald"
    elif elo < 4500: rankString = "diamond"
    else: rankString = "champ"

    bracketElo = elo % 1000
    if (bracketElo >= 500):
        bracketElo = bracketElo - 500
    if (elo < 4500): # Seperate from champ since champ can have infinite elo
        if (bracketElo < 100): rankString = rankString + "5"
        elif (bracketElo < 200): rankString = rankString + "4"
        elif (bracketElo < 300): rankString = rankString + "3"
        elif (bracketElo < 400): rankString = rankString + "2"
        else: rankString = rankString + "1"
    else:
        if (elo < 4600): rankString = rankString + "5"
        elif (elo < 4700): rankString = rankString + "4"
        elif (elo < 4800): rankString = rankString + "3"
        elif (elo < 4900): rankString = rankString + "2"
        else: rankString = rankString + "1"

    return rankString

def rank_to_emoji(elo):
    return SIEGE_RANK_EMOJIS.get(rank_key(elo), "")

# ---------- Building messages ----------

def game_color(match_id):
    position = db.execute(
        "SELECT COUNT(*) FROM matches "
        "WHERE endTime < (SELECT endTime FROM matches WHERE id = ?)",
        (match_id,),
    ).fetchone()[0]
    return GAME_COLORS[position % len(GAME_COLORS)]


def format_time(end_time):
    ts = int(datetime.fromisoformat(end_time).timestamp())
    return f"<t:{ts}:f>"


def build_match_message(match_id):
    match = db.execute(
        "SELECT map, endTime FROM matches WHERE id = ?", (match_id,)
    ).fetchone()
    players = db.execute(
        "SELECT player, kills, deaths, assists, roundsWon, roundsLost, outcome, netElo, elo, rounds "
        "FROM match_players WHERE matchID = ?",
        (match_id,),
    ).fetchall()

    first = players[0]
    map_name = match["map"].replace("-", " ").title()
    result = "Win" if first["outcome"] == "win" else "Loss"
    content = (
        f"**{map_name}: {first['roundsWon']}-{first['roundsLost']} {result}** "
        f"({format_time(match['endTime'])})"
    )


    color = game_color(match_id)
    embeds = []
    files = []
    for i, p in enumerate(players[:10]):
        if (p['deaths'] == 0):
            kd = p['kills'] # P rank viable
        else:
            kd = p['kills']/p['deaths']
        kd = round(kd, 2)

        if (p['rounds'] == 0):
            kpr = 0 # Should NEVER happen, since 0 round games are not logged
        else:
            kpr = p['kills']/p['rounds']
        kpr = round(kpr, 2)
        letter, score = grade(p["player"], match_id)
        description = (f"Grade **{letter.upper()}** · {p['kills']}/{p['deaths']}/{p['assists']}\nScore: ({score})\n"
        f"K/D: {kd}\n"
        f"KPR: {kpr}"
        )
        if p["netElo"] is not None and p["netElo"] != 0:
            description += f"\nNet RP: {p['netElo']:+d}"

        embed = discord.Embed(
            title=p["player"],
            description=description,
            color=color,
        )

        path = f"assets/ranks/{letter}.png"
        if os.path.exists(path):
            filename = f"rank_{i}.png"
            files.append(discord.File(path, filename=filename))
            embed.set_thumbnail(url=f"attachment://{filename}")

        embeds.append(embed)

    embeds[-1].set_footer(text="Powered by stats.cc")
    return content, embeds, files


def build_stats_embed(match_id):
    players = db.execute(
        "SELECT * FROM match_players WHERE matchID = ?", (match_id,)
    ).fetchall()

    embed = discord.Embed(title="Full Stats", color=game_color(match_id))

    for p in players:
        letter, score = grade(p["player"], match_id)
        lines = [
            f"Grade: {rank_display(letter)} {letter.upper()}",
            f"K/D/A: {p['kills']}/{p['deaths']}/{p['assists']}",
            f"Headshots: {p['headshots']}",
            f"Opening kills/deaths: {p['openingKills']}/{p['openingDeaths']}",
            f"3K/4K/Ace: {p['kills3k']}/{p['kills4k']}/{p['kills5k']}",
            f"Team kills: {p['teamKills']} ({p['forgivenTeamKills']} forgiven)",
            f"Suicides: {p['suicides']} · Abandons: {p['abandons']}",
            f"Rounds: {p['roundsWon']} won, {p['roundsLost']} lost",
        ]
        embed.add_field(name=p["player"], value="\n".join(lines), inline=True)

    embed.set_footer(text="Powered by stats.cc")
    return embed

def build_score_summary(match_id):
    players = db.execute(
        "SELECT * FROM match_players WHERE matchID = ?", (match_id,)
    ).fetchall()

    embed = discord.Embed(title="Score Breakdown", color=game_color(match_id))

    for p in players:
        letter, score, breakdown = grade_breakdown(p["player"], match_id)
        lines = []
        for name, value in breakdown.items():
            if name == "Round Scaling":
                lines.append(f"{name}: ×{value:.2f}")
            else:
                lines.append(f"{name}: {value:+}")
        embed.add_field(name=p["player"], value="\n".join(lines), inline=True)
    return embed


class StatsButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"stats:(?P<match_id>[0-9a-f\-]+)",
):
    def __init__(self, match_id):
        super().__init__(
            discord.ui.Button(
                label="Request more stats",
                style=discord.ButtonStyle.secondary,
                custom_id=f"stats:{match_id}",
            )
        )
        self.match_id = match_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["match_id"])

    async def callback(self, interaction):
        await interaction.response.send_message(
            embed=build_stats_embed(self.match_id), ephemeral=True
        )

class scoreSummaryButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"score summary:(?P<match_id>[0-9a-f\-]+)",
):
    def __init__(self, match_id):
        super().__init__(
            discord.ui.Button(
                label="Score summary",
                style=discord.ButtonStyle.secondary,
                custom_id=f"score summary:{match_id}",
            )
        )
        self.match_id = match_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["match_id"])

    async def callback(self, interaction):
        await interaction.response.send_message(
            embed=build_score_summary(self.match_id), ephemeral=True
        )



def stats_view(match_id):
    view = discord.ui.View(timeout=None)
    view.add_item(StatsButton(match_id))
    view.add_item(scoreSummaryButton(match_id))
    return view

# ---------- Posting ----------

async def post_unposted(channel):
    unposted = db.execute("""
        SELECT DISTINCT match_players.matchID
        FROM match_players
        JOIN matches ON matches.id = match_players.matchID
        WHERE match_players.posted = 0
        ORDER BY matches.endTime
    """).fetchall()

    for row in unposted:
        match_id = row["matchID"]
        content, embeds, files = build_match_message(match_id)
        await channel.send(content=content, embeds=embeds, files=files, view=stats_view(match_id))

        db.execute(
            "UPDATE match_players SET posted = 1 WHERE matchID = ?",
            (match_id,),
        )
        db.commit()


# ---------- Daily backup poll (webhooks do the fast posting) ----------

@tasks.loop(minutes=1440)
async def check_matches():
    try:
        channel = client.get_channel(CHANNEL_ID)
        if check_matches.current_loop > 0:
            await asyncio.to_thread(fetchMatches)
            await asyncio.to_thread(saveMatches)
        await post_unposted(channel)
    except Exception as e:
        log("Check failed:", e)


@check_matches.before_loop
async def wait_for_login():
    await client.wait_until_ready()


# ---------- Webhooks ----------

async def handle_root(request):
    return web.Response(text="BigBrother is running")

async def handle_webhook(request):
    body = await request.read()
    try:
        event = verify_webhook(body, request.headers, WEBHOOK_SECRET)
    except WebhookVerificationError:
        log("Webhook rejected: bad signature")
        return web.Response(status=401)

    log("Webhook verified:", event.type)
    if event.type == "match.ended":
        asyncio.create_task(process_match(event.data))
    return web.Response(status=204)


async def process_match(data):
    try:
        log("Webhook received for match", data.match_id)

        existing = db.execute(
            "SELECT id FROM matches WHERE id = ?", (data.match_id,)
        ).fetchone()
        if existing is not None:
            log("Already have it, skipping")
            return

        # Check each squad member's recent matches for this one
        # (the webhook's profile IDs can be stale, so use our own list)
        found = []
        for pid in config["profile_ids"]:
            page = await asyncio.to_thread(stats.profiles.list_matches, pid, limit=5)
            for m in page.items:
                if m.id == data.match_id:
                    found.append(m.model_dump(mode="json"))
            if len(found) == len(data.profiles):
                break 
            await asyncio.sleep(1)  # sandbox: 1 request per second

        if not found:
            log("Match not found in squad match lists, skipping")
            return

        os.makedirs("data/webhooks", exist_ok=True)
        path = f"data/webhooks/{data.match_id}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(found, f, indent=2)
        log("Saved", data.match_id, "for", len(found), "players")

        save_webhook_file(path)
        channel = client.get_channel(CHANNEL_ID)
        await post_unposted(channel)
        log("Posted", data.match_id)
    except Exception as e:
        log("Webhook processing failed:", e)


def save_webhook_file(path):
    with open(path, encoding="utf-8") as f:
        matches = json.load(f)

    for match in matches:
        if match.get("end_reason") != "finished": # A cancelled game
            continue
        me = match["player_summary"]
        db.execute(
            "INSERT OR IGNORE INTO matches VALUES (?, ?, ?, ?)",
            (match["id"], match["map"], match["mode"], match["ended_at"]),
        )
        session = match.get("ranked_session") or match.get("ranked_solo_session")
        net_elo = session.get("rank_points_delta") if session else None
        elo = session.get("rank_points") if session else None
        db.execute(
            "INSERT OR IGNORE INTO match_players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (match["id"], me["profile_id"], me["username"], me["team"], me["outcome"],
             me["kills"], me["deaths"], me["assists"], me["team_kills"], me["headshots"],
             elo, net_elo, me["rounds"], me["opening_kills"], me["opening_deaths"],
             me["forgiven_team_kills"], me["suicides"], me["round_abandons"],
             me["kills_3k"], me["kills_4k"], me["kills_5k"],
             me["round_wins"], me["round_losses"], 0),
        )
    db.commit()



probe_count = 0


@web.middleware
async def count_probes(request, handler):
    global probe_count
    try:
        response = await handler(request)
    except web.HTTPException as e:
        probe_count += 1  # unknown page or wrong method (404/405)
        if log_probe:
            await log_probe(request, e.status)
        raise
    if response.status == 401:
        probe_count += 1  # bad signature
        if log_probe:
            await log_probe(request, 401)
    return response

@tree.command(name="probe_stats", description="Shows how many probing attempts have failed on the web address since upkeep", guild=GUILD)
async def probe_report(interaction: discord.Interaction):
    await interaction.response.send_message(
        f"{probe_count} failed probing attempts since the bot has been online"
    )




async def start_webhook_server():
    app = web.Application(middlewares=[count_probes])
    app.router.add_post("/webhook", handle_webhook)
    app.router.add_get("/", handle_root)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", WEBHOOK_PORT).start()
    log(f"Webhook server listening on port {WEBHOOK_PORT}")


# ---------- Commands and startup ----------

def as_tuple(v):
    return tuple(int(x) for x in v.split("."))

async def latest_version():
    try:
        async with ClientSession(timeout=ClientTimeout(total=5)) as session:
            async with session.get("https://api.github.com/repos/IanMDeveloper/BigBrother/releases/latest") as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
                return data["tag_name"].lstrip("v")
    except Exception:
        return None


@tree.command(name="about", description="Information regarding the bot", guild=GUILD)
async def about(interaction: discord.Interaction):
    await interaction.response.defer()
    title = "About Big Brother"
    latest = await latest_version()
    embeds = []

    if latest is None:
        version_line = f"Version: {VERSION}"
    elif as_tuple(latest) > as_tuple(VERSION):
        version_line = f"Version: {VERSION} (update available: {latest})"
    else:
        version_line = f"Version: {VERSION} (up to date)"

    description = (
        f"A discord bot to track and grade your friends in R6!\n"
        f"Github: https://api.github.com/repos/IanMDeveloper/BigBrother/releases/latest\n" 
        + version_line +
        "\n\nThank you so much for using my bot, it really means a lot to me!\nKeep pushing to champ, you got this!"
        )
    embed = discord.Embed(
                title=title,
                description=description,
                color=discord.Color.green(),
            )
    embeds.append(embed)
    embeds[-1].set_footer(text="Powered by stats.cc. Not affiliated with stats.cc or Ubisoft")

    await interaction.followup.send(embed=embed)


@tree.command(name="help", description="List of commands", guild=GUILD)
async def help(interaction: discord.Interaction):
        title = "List of commands:"
        description = (
        f"/help - A list of commands\n"
        f"/about - Information regarding the bot\n"
        f"/profile - Displays information regarding a player\n"
        f"/testlast - A developer command displaying the last played game\n"
        )

        embed = discord.Embed(
            title=title,
            description=description,
            color=discord.Color.green(),
                    )
        await interaction.response.send_message(embed=embed)

@tree.command(name="testlast", description="Show the most recent match", guild=GUILD)
async def testlast(interaction: discord.Interaction):
    latest = db.execute(
        "SELECT id FROM matches ORDER BY endTime DESC LIMIT 1"
    ).fetchone()

    if latest is None:
        await interaction.response.send_message("No matches in the database yet.")
        return

    content, embeds, files = build_match_message(latest["id"])
    await interaction.response.send_message(
        content=content, embeds=embeds, files=files, view=stats_view(latest["id"])
    )

@tree.command(name="profile", description="Shows the stats of a given player", guild=GUILD) # Does not reset after each season (as of now)
async def profile(interaction: discord.Interaction, player: str):
    totals = db.execute(
    "SELECT SUM(kills) AS kills, SUM(deaths) AS deaths, SUM(assists) AS assists, SUM(rounds) AS rounds "
    "FROM match_players WHERE player = ?",
    (player,),
    ).fetchone()
    if totals["kills"] is None:
        await interaction.response.send_message(f"No games found for {player}.")
        return
    kills = totals["kills"]
    deaths = totals["deaths"]
    assists = totals["assists"]
    rounds = totals["rounds"]
    if (deaths != 0):
        kd = kills/deaths
    else:
        kd = kills

    row = db.execute(
    "SELECT match_players.elo "
    "FROM match_players "
    "JOIN matches ON matches.id = match_players.matchID "
    "WHERE match_players.player = ? AND match_players.elo IS NOT NULL "
    "ORDER BY matches.endTime DESC "
    "LIMIT 1",
    (player,),
    ).fetchone()

    latest_elo = row['elo'] if row else None
    if (latest_elo == None):
        color =discord.Color.dark_grey() # Unranked
    elif (latest_elo < 1500):
        color = discord.Color.red() # Copper
    elif (latest_elo < 2000):
        color = discord.Color.orange() # Bronze
    elif (latest_elo < 2500):
        color = discord.Color.light_grey() # Silver
    elif (latest_elo < 3000):
        color = discord.Color.yellow() # Gold
    elif (latest_elo < 3500):
        color = discord.Color.teal() # Platinum
    elif (latest_elo < 4000):
        color = discord.Color.brand_green() # Emerald
    elif (latest_elo < 4500):
        color = discord.Color.magenta() # Diamond
    else:
        color = discord.Color.pink() # Champion

    rows = db.execute(
    "SELECT kills FROM match_players WHERE player = ?", #pretty sure this can be any stat
        (player,),
    ).fetchall()

    gamesPlayed = 0
    for row in rows:
        gamesPlayed = gamesPlayed + 1


    rows = db.execute(
    "SELECT elo FROM match_players WHERE player = ?",
        (player,),
    ).fetchall()
    
    peak_elo = 0
    for row in rows:
        if (row['elo'] != None and row['elo'] > peak_elo):
            peak_elo = row['elo']

    
    description = (
        f"Games Tracked: {gamesPlayed}\n"
        f"K/D/A: {kills}/{deaths}/{assists}\n"
        f"K/D: {kd:.2f}\n\n"
        f"KPR: {(kills/rounds):.2f}\n"
        f"Current Elo: {latest_elo} {rank_to_emoji(latest_elo)}\n"
        f"Peak Elo: {peak_elo} {rank_to_emoji(peak_elo)}"
    )

    #Official stats (Ubisoft stats)
    official = discord.Embed( # Will have an image of their rank once my own artwork for it is finished
                title=player + "'s Official Stats",
                description=description,
                color=color, # Will persist between embeds for visual clarity
            )

    #=========== BOT STATS ===========
    average_grade = 0
    p_counter = 0
    s_counter = 0
    a_counter = 0
    b_counter = 0
    c_counter = 0
    d_counter = 0
    f_counter = 0
    z_counter = 0

    rows = db.execute(
        "SELECT matchID FROM match_players WHERE player = ?", 
            (player,),
        ).fetchall()
    for row in rows:
        found_grade, score = grade(player, row['matchID'])
        average_grade = average_grade + score
        if (found_grade == 'p'): p_counter = p_counter + 1
        elif (found_grade == 's'): s_counter = s_counter + 1
        elif (found_grade == 'a'): a_counter = a_counter + 1
        elif (found_grade == 'b'): b_counter = b_counter + 1
        elif (found_grade == 'c'): c_counter = c_counter + 1
        elif (found_grade == 'd'): d_counter = d_counter + 1
        elif (found_grade == 'f'): f_counter = f_counter + 1
        elif (found_grade == 'z'): z_counter = z_counter + 1


    average_grade = int(average_grade/gamesPlayed) # gamesPlayed can't be 0 here, the check at the top already returned

    # Needs to be updated should grade requirements change too. P and Z are not to appear
    if (average_grade > 599):
        letter = "s"
    elif (average_grade > 399):
        letter = "a"
    elif (average_grade > 299):
        letter = "b"
    elif (average_grade > 199):
        letter = "c"
    elif (average_grade > 99):
        letter = "d"
    else:
        letter = "f"

    description = (
        f"Average Grade: {letter.upper()}\n"
        f"Average Score: {average_grade}"
    )

    if p_counter > 0: description += f"\n{rank_display('p')}: {p_counter}" # P is a "secret rank", so it is hidden by default
    description += f"\n{rank_display('s')}: {s_counter}"
    description += f"\n{rank_display('a')}: {a_counter}"
    description += f"\n{rank_display('b')}: {b_counter}"
    description += f"\n{rank_display('c')}: {c_counter}"
    description += f"\n{rank_display('d')}: {d_counter}"
    description += f"\n{rank_display('f')}: {f_counter}"
    if z_counter > 0: description += f"\n{rank_display('z')}: {z_counter}" # Z is a "secret rank", so it is hidden by default


    #Unofficial stats (BigBrother's grades)
    unofficial = discord.Embed(
        title=player + "'s Unofficial Stats",
        description=description,
        color=color,
    )

    files = []

    rank_path = f"assets/siege_ranks/{rank_key(latest_elo)}.png"
    if os.path.exists(rank_path):
        files.append(discord.File(rank_path, filename="siege_rank.png"))
        official.set_thumbnail(url="attachment://siege_rank.png")

    grade_path = f"assets/ranks/{letter}.png"
    if os.path.exists(grade_path):
        files.append(discord.File(grade_path, filename="grade.png"))
        unofficial.set_thumbnail(url="attachment://grade.png")

    await interaction.response.send_message(embeds=[official, unofficial], files=files)



@profile.autocomplete("player")
async def profile_player_autocomplete(interaction: discord.Interaction, current: str):
    rows = db.execute("SELECT DISTINCT player FROM match_players").fetchall()
    return [
        app_commands.Choice(name=row["player"], value=row["player"])
        for row in rows
        if current.lower() in row["player"].lower()
    ][:25]


@client.event
async def setup_hook():
    try:
        await sync_rank_emojis()
    except Exception as e:
        log("Grade emoji sync failed, using letters:", e)

    try:
        await sync_emoji_folder("assets/siege_ranks", "sr_", SIEGE_RANK_EMOJIS)
    except Exception as e:
        log("Siege rank emoji sync failed:", e)

    client.add_dynamic_items(StatsButton, scoreSummaryButton)
    await tree.sync(guild=GUILD)
    await start_webhook_server()
    check_matches.start()


@client.event
async def on_ready():
    log(f"Logged in as {client.user}")


client.run(TOKEN)