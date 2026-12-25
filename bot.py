import asyncio
import os
import sqlite3
import tomllib
from datetime import datetime
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv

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


async def sync_rank_emojis():
    existing = {e.name: e for e in await client.fetch_application_emojis()}
    for rank in RANKS:
        name = f"rank_{rank}"
        if name not in existing:
            path = f"assets/ranks/{rank}.png"
            if not os.path.exists(path):
                print(f"Missing {path}, using the letter instead")
                continue
            with open(path, "rb") as f:
                existing[name] = await client.create_application_emoji(name=name, image=f.read())
            print(f"Uploaded emoji {name}")
        RANK_EMOJIS[rank] = str(existing[name])


def rank_display(letter):
    return RANK_EMOJIS.get(letter, letter.upper())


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


@tasks.loop(minutes=180)
async def check_matches():
    try:
        channel = client.get_channel(CHANNEL_ID)
        if check_matches.current_loop > 0:
            await asyncio.to_thread(fetchMatches)
            await asyncio.to_thread(saveMatches)
        await post_unposted(channel)
    except Exception as e:
        print("Check failed:", e)


@check_matches.before_loop
async def wait_for_login():
    await client.wait_until_ready()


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
        print("Emoji sync failed, using letters:", e)

    client.add_dynamic_items(StatsButton)
    await tree.sync(guild=GUILD)
    check_matches.start()


@client.event
async def on_ready():
    print(f"Logged in as {client.user}")


client.run(TOKEN)