# BigBrother
A Rainbow Six Siege Discord bot to grade your friends
(Not affiliated with Stats.cc or Ubisoft)


## Overview
BigBrother is a configurable self hosted Discord bot that sends a message to a specified discord channel with a grade based on their performance during the match.
Currently the bot supports 8 included ranks, containing the standard S-F ranking scale, with an additional P and Z rank for outstanding and extremely poor performance respectively

![Example match post](assets/docs/ranks.png)

Disclaimer: The grade given is not a true reflection of a user’s performance. Everyone contributes to the team in their own way, and this bot just so happens to focus on the K/D/A aspect of the game. Do not harass any user due to a low grade. Expect grades to be of varying quality while the project is in alpha

## Features
- Automatically grades matches of logged players, generally within a minute
- Webhook support for instant data updates (currently required)
- Player profiles, both with official stats and unofficial stats

More information can be learned by running /help or /about

![Example match post](assets/docs/messageExample.png)


## Setup
- Requires Python 3.11+ 
- Copy example.env to .env and exampleConfig.toml to config.toml before running the bot

Important note: Webhooks are currently NOT optional, however will be in the future. Please note that due to rate limiting, a webhook is highly advised. You currently need an HTTPS protected domain to use the bot

Suggested Docs for beginners:
- Discord bot setup: https://docs.discord.com/developers/quick-start/getting-started
- Brief webhook summary: https://timkimutai.medium.com/webhooks-explained-what-they-are-how-they-work-and-why-developers-love-them-3ad8f45db14d
- Stats.cc docs: https://developers.stats.cc/docs


### Setting up Stats.cc
You will need to create a stats.cc account for this project. 
Once there, create a new application in the developer dashboard (found at https://developers.stats.cc/apps)

You will need to add your friends (or whoever is to be tracked) as “profiles”. Currently, stats.cc allows 5 profiles to be tracked for free, as well as allowing one free webhook. You will need to add their profile ID. The easiest way I have found to obtain this is to search their account on https://r6.tracker.network/ (*) and click “share profile”. The end of the URL is their profile ID. Please note that profile ID is platform specific
(Please note that applying for production will remove your free webhook at the benefit of your daily rate limit being increased from 100 a day to roughly 250. I do not advise doing this unless you plan on paying for the hobby tier webhook)
* BigBrother is not affiliated with Tracker Network

### Config Explained
- Platform: The platform where games are played. If a console player is playing in pc lobbies, specify pc. Try not to mix and match pc and console versions.

- match_limit: For the polling version of the bot (coming soon™). Advised to set it to 10. This is the amount of matches that will be scanned at once

- check_every_minutes: Also for the eventual polling version of the bot. This is how often it will poll player data. 180 minutes is recommended for the standard sandbox tier of the API.

- players: A list of usernames of players that will be scanned

- profile_ids: An array of profile IDs for scanned players. Put them in order of most active to least active to minimise rate limit use. Please only add players who agree to be tracked

### Configuring the webhook in Stats.cc
On the left hand side of the app dashboard, you should see a webhooks tab. Create a webhook with the events “match.ended”. Set the address to your HTTPS protected domain with the end of the URL having /webhook. Then add all profiles you created in the previous step here under the webhook profiles.

Before downloading the bot, you will first need to obtain the following for the .env:
- A stats.cc API key along with its webhook secret. Note that these may only be shown ONCE, so copy them immediately!
- The channel ID that the discord bot will use, along with the server’s guild ID
- Discord bot token
- A valid port for the webhook. Specifically the port your host's reverse proxy forwards HTTPS traffic to 

All of those go in their respective lines in your .env. See example.env for the structure.


### Configuring the Discord bot
- Scopes: bot, applications.commands
- Permissions: Send Messages, Embed Links, Attach Files

## How it Works

```mermaid
flowchart LR
    A[Match ends] --> B[stats.cc]
    B -- match.ended webhook --> C[BigBrother webhook server]
    C -- verify signature --> D[Look up match stats]
    E[Daily backup poll] --> D
    D --> F[(SQLite database)]
    F --> G[Grader]
    G --> H[Discord post]
```

## Installation


```bash
git clone https://github.com/IanMDeveloper/BigBrother.git
cd BigBrother
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python bot.py
```



## FAQ
**Q: Why don’t you just use Ubisoft’s artwork instead of your own?**

A: I cannot legally distribute artwork that is not mine. As a result, I used Aseprite to draw pixel art for the bot. If you do not like the artwork in the discord bot, you are always free to change it to something else. Just make sure the file type and format matches what is expected by the bot. 

**Q: Why do I need to set this bot up myself? Why can’t someone else host it for me?**

A: The rate limit prevents me from hosting this bot to the public without a high monthly fee. Making the bot public/open source is the only way I can realistically share it with other users.

**Q: This bot is unfairly grading me! Why did it give me such a low grade?**

A: There are a few problems with the grading system, some of which I cannot fix. Take a Monty player with the goal of planting the defuser. I cannot track if Monty planted the defuser in the API, really I only see stats regarding kills and round wins. As a result, all I can go off of is that this player got very few kills, and potentially died many times. I am actively looking into solutions for this issue, and there are many other cases similar to this one. Remember, the grades are just for fun, so please don’t feel bad if the bot gives you an F. You are always free to change the grading system. grader.py is very well documented and configurable

**Q: How do I acquire this hidden P rank?**

A: Reaching P rank has additional requirements beyond S rank. You need the minimum score needed for S rank, zero deaths, zero rounds lost, zero team kills, and zero disconnects. Pretty much what would be considered a perfect game

**Q: When will the bot reach 1.0?**

A: The bot will reach 1.0 when I feel like it is in a state where I am satisfied with other users using the bot. Currently I have been working hard at updating the bot, so things rapidly change. This doesn’t mean I am suggesting you avoid the bot until it reaches 1.0, just know that it will not be in its desired state until then

**Q: What’s with that unused “probe logging” stuff in bot.py?**

A: While I was developing the bot, I saw an intriguing amount of bot traffic on my domain. Almost 5000 bot probes in one day! In an effort to learn more about those probes, there is a separate probelog.py not included in the repo that logs these connections in a JSON for analysis. I am considering releasing this file separately, since it has nothing to do with the BigBrother project. Just be careful with the logs, many of those probes appear to be malicious

**Q: Why did you choose the name "BigBrother"?**

A: This bot is named after Lion's EE-ONE-D, or as he nicknames it, "Big Brother". Yes, Lion is most likely referencing George Orwell's 1984. Big Brother is always watching

## Credits
The project is powered by stats.cc API. This project is NOT affiliated with Ubisoft or stats.cc.
MIT, see LICENSE 
