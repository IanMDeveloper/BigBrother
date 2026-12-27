import asyncio
import json
import os
import sqlite3
import sys
import tomllib
from datetime import datetime
from zoneinfo import ZoneInfo

from datetime import datetime, time

import discord
from aiohttp import web
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv
from statscc import StatsCC, verify_webhook, WebhookVerificationError

from database import saveMatches
from grader import grade
from requester import fetchMatches

load_dotenv()

with open("config.toml", "rb") as f:
    config = tomllib.load(f)

TOKEN = os.environ["DISCORD_BOT_TOKEN"]
CHANNEL_ID = int(os.environ["DISCORD_CHANNEL_ID"])
GUILD = discord.Object(id=int(os.environ["DISCORD_GUILD_ID"]))
TIMEZONE = ZoneInfo(config.get("timezone", "UTC"))
RANKS = "psabcdfz"
WEBHOOK_SECRET = os.environ["STATSCC_WEBHOOK_SECRET"]
WEBHOOK_PORT = int(os.environ["WEBHOOK_PORT"])

stats = StatsCC(os.environ["STATSCC_API_KEY"])

# Each game gets the next colour in this cycle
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

async def sync_rank_emojis():
    existing = {e.name: e for e in await client.fetch_application_emojis()}
    for rank in RANKS:
        name = f"rank_{rank}"
        if name not in existing:
            path = f"assets/ranks/{rank}.png"
            if not os.path.exists(path):
                log(f"Missing {path}, using the letter instead")
                continue
            with open(path, "rb") as f:
                existing[name] = await client.create_application_emoji(name=name, image=f.read())
            log(f"Uploaded emoji {name}")
        RANK_EMOJIS[rank] = str(existing[name])


def rank_display(letter):
    return RANK_EMOJIS.get(letter, letter.upper())


# ---------- Building messages ----------

def game_color(match_id):
    position = db.execute(
        "SELECT COUNT(*) FROM matches "
        "WHERE endTime < (SELECT endTime FROM matches WHERE id = ?)",
        (match_id,),
    ).fetchone()[0]
    return GAME_COLORS[position % len(GAME_COLORS)]


def format_time(end_time):
    dt = datetime.fromisoformat(end_time).astimezone(TIMEZONE)
    hour = dt.strftime("%I").lstrip("0")
    return f"{dt.month}/{dt.day}, {hour}:{dt.strftime('%M')}{dt.strftime('%p').lower()}"


def build_match_message(match_id):
    match = db.execute(
        "SELECT map, endTime FROM matches WHERE id = ?", (match_id,)
    ).fetchone()
    players = db.execute(
        "SELECT player, kills, deaths, assists, roundsWon, roundsLost, outcome "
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
        letter, score = grade(p["player"], match_id)
        embed = discord.Embed(
            title=p["player"],
            description=f"Grade **{letter.upper()}** · {p['kills']}/{p['deaths']}/{p['assists']}\nScore: ({score})",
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

    embed = discord.Embed(title="Full stats", color=game_color(match_id))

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


def stats_view(match_id):
    view = discord.ui.View(timeout=None)
    view.add_item(StatsButton(match_id))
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
        me = match["player_summary"]
        db.execute(
            "INSERT OR IGNORE INTO matches VALUES (?, ?, ?, ?)",
            (match["id"], match["map"], match["mode"], match["ended_at"]),
        )
        db.execute(
            "INSERT OR IGNORE INTO match_players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (match["id"], me["profile_id"], me["username"], me["team"], me["outcome"],
             me["kills"], me["deaths"], me["assists"], me["team_kills"], me["headshots"],
             None, None, me["rounds"], me["opening_kills"], me["opening_deaths"],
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
    except web.HTTPException:
        probe_count += 1  # unknown page or wrong method (404/405)
        raise
    if response.status == 401:
        probe_count += 1  # bad signature
    return response


@tasks.loop(time=time(hour=23, minute=59, tzinfo=TIMEZONE))
async def probe_report():
    global probe_count
    if config.get("display_probing", False):
        channel = client.get_channel(CHANNEL_ID)
        await channel.send(f"{probe_count} failed probing attempts today")
    probe_count = 0


@probe_report.before_loop
async def wait_for_login_probes():
    await client.wait_until_ready()



async def start_webhook_server():
    app = web.Application(middlewares=[count_probes])
    app.router.add_post("/webhook", handle_webhook)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", WEBHOOK_PORT).start()
    log(f"Webhook server listening on port {WEBHOOK_PORT}")


# ---------- Commands and startup ----------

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


@client.event
async def setup_hook():
    try:
        await sync_rank_emojis()
    except Exception as e:
        log("Emoji sync failed, using letters:", e)

    client.add_dynamic_items(StatsButton)
    await tree.sync(guild=GUILD)
    await start_webhook_server()
    check_matches.start()
    probe_report.start()


@client.event
async def on_ready():
    log(f"Logged in as {client.user}")


client.run(TOKEN)
