"""Check Steam prices for the games in games.txt and post new sales to Discord."""
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

GAMES_FILE = Path("games.txt")
STATE_FILE = Path("state.json")          # remembers which sales were already announced
COUNTRY = os.environ.get("STEAM_COUNTRY", "se")  # store region -> currency (se = SEK)
WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL")
UA = {"User-Agent": "steam-sale-monitor/1.0"}


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load_games():
    """Return {appid: label} from games.txt. Accepts store URLs or bare IDs."""
    games = {}
    for line in GAMES_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.search(r"/app/(\d+)(?:/([^/\s]+))?", line) or re.match(r"(\d+)\s*(.*)", line)
        if not m:
            print(f"Skipping unrecognised line: {line}")
            continue
        label = (m.group(2) or "").replace("_", " ").strip()
        games[m.group(1)] = label
    return games


def fetch_prices(appids):
    """Steam allows many appids in one call only with filters=price_overview."""
    prices = {}
    for i in range(0, len(appids), 50):
        chunk = appids[i:i + 50]
        url = ("https://store.steampowered.com/api/appdetails"
               f"?appids={','.join(chunk)}&cc={COUNTRY}&filters=price_overview")
        data = get_json(url) or {}
        for appid in chunk:
            entry = data.get(appid) or {}
            d = entry.get("data")
            if entry.get("success") and isinstance(d, dict) and "price_overview" in d:
                prices[appid] = d["price_overview"]
        time.sleep(1)
    return prices


def fetch_name(appid, fallback):
    try:
        d = get_json(f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=basic")
        return d[appid]["data"]["name"]
    except Exception:
        return fallback or f"App {appid}"


def post_to_discord(embeds):
    for i in range(0, len(embeds), 10):  # Discord allows max 10 embeds per message
        body = json.dumps({"username": "Steam Sales", "embeds": embeds[i:i + 10]}).encode()
        req = urllib.request.Request(WEBHOOK, data=body,
                                     headers={**UA, "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30)
        time.sleep(1)


def main():
    if not WEBHOOK:
        sys.exit("DISCORD_WEBHOOK_URL is not set")
    games = load_games()
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    prices = fetch_prices(list(games))

    new_state, embeds = {}, []
    for appid, p in prices.items():
        pct = p.get("discount_percent", 0)
        if pct <= 0:
            continue
        new_state[appid] = pct
        if pct > state.get(appid, 0):  # new sale, or a deeper discount than last announced
            name = fetch_name(appid, games.get(appid))
            embeds.append({
                "title": f"{name} is {pct}% off",
                "url": f"https://store.steampowered.com/app/{appid}/",
                "description": f"~~{p['initial_formatted']}~~ → **{p['final_formatted']}**",
                "color": 0x4C6B22,
                "thumbnail": {"url": f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"},
            })

    if embeds:
        post_to_discord(embeds)
    print(f"Checked {len(games)} games, {len(new_state)} on sale, {len(embeds)} announced.")
    STATE_FILE.write_text(json.dumps(new_state, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
