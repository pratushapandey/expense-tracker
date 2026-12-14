"""Tools that look something up outside Cashlume: Wikipedia, Wikivoyage, the weather and exchange rates. Free, and without keys.

Only a few search words leave this server, never who asked, their records or the whole message. The research agent decides what
may be looked up. Switch all of it off with AI_WEB=no.
"""

import re
import time
from typing import Annotated, Literal

import httpx
from flask import current_app
from pydantic import Field, field_validator

from ai.security.guard import holds_secret
from ai.tools.registry import Args, ToolError, tool

AGENT = {"User-Agent": "personal-finance-site/1.0"}
KEEP = 3600  # seconds an answer is reused
kept, paused = {}, {}  # answers, and sites that asked us to slow down, until when


def fetch(address, **params):
    if not current_app.config["AI_SETTINGS"].web:
        raise ToolError("Looking things up online is switched off.")
    key = (address, tuple(sorted(params.items())))
    if key in kept and time.time() - kept[key][0] < KEEP:
        return kept[key][1]
    if time.time() < paused.get(address, 0):
        raise ToolError("The source online is busy. Try again in a minute.")
    try:
        reply = httpx.get(address, params=params, headers=AGENT, timeout=6, follow_redirects=False)
        if reply.status_code == 429:
            wait = reply.headers.get("retry-after", "")
            paused[address] = time.time() + (min(600, int(wait)) if wait.isdigit() else 60)
        reply.raise_for_status()
        data = reply.json()
    except (httpx.HTTPError, ValueError) as error:
        raise ToolError("I couldn't reach the source online just now.") from error
    if len(kept) > 300:
        kept.clear()
    kept[key] = (time.time(), data)
    return data


class Words(Args):
    words: Annotated[str, Field(min_length=2, max_length=100)]
    source: Literal["wikipedia", "wikivoyage"] = "wikipedia"

    @field_validator("words")
    @classmethod
    def harmless(cls, words):
        if holds_secret(words) or re.search(r"\d{5}|@|₹", words):
            raise ValueError("leave private details and amounts out of a search")
        return words


@tool(Words)
def look_up(args):
    """Up to three pages: each one's opening, and the whole text of the best match."""
    address = f"https://en.{args.source}.org/w/api.php"
    wanted = dict(action="query", format="json", formatversion=2, prop="extracts", explaintext=1, redirects=1)
    for words in (args.words, " OR ".join(args.words.split())):
        pages = fetch(address, **wanted, generator="search", gsrsearch=words, gsrlimit=8, exintro=1, exlimit=8).get("query", {}).get("pages", [])
        if pages:
            break
    asked = set(re.findall(r"[a-z0-9]+", args.words.lower()))
    def fits(page):
        """A title made only of words they used ("Taj Mahal") beats a longer one ("Taj Mahal Palace Hotel")."""
        title = set(re.findall(r"[a-z0-9]+", page["title"].lower())) - {"of", "the", "in", "and", "a", "list"}
        return -len(title & asked) / (len(title) or 1) - len(title & asked) / (len(asked) or 1) + page.get("index", 9) / 20
    pages = sorted((page for page in pages if page.get("extract")), key=fits)[:3]
    if not pages:
        return []
    whole = fetch(address, **wanted, titles=pages[0]["title"], exlimit=1).get("query", {}).get("pages", [{}])[0].get("extract", "")
    if args.source == "wikivoyage" and (sights := re.findall(r"(?ms)^== (?:See|Do) ==\n(.*?)(?=^== |\Z)", whole)):
        whole = pages[0]["extract"] + "\n" + "\n".join(sights)  # a travel guide's page is long, and these are the parts about what to visit
    # In paragraphs, so the registry's check can take out one that gives orders and keep the rest.
    return [{"title": page["title"], "opening": sum(len(part.strip()) > 60 for part in page["extract"].split("\n")), "parts": [part.strip() for part in (whole if i == 0 and whole else page["extract"])[:60000].split("\n") if len(part.strip()) > 60 and not part.startswith("=")][:250]}
            for i, page in enumerate(pages)]


class Place(Args):
    place: Annotated[str, Field(min_length=2, max_length=60, pattern=r"^[^\d@/]+$")]


# States and regions the map service doesn't know as towns.
TOWNS = {"goa": "Margao", "kerala": "Kochi", "kashmir": "Srinagar", "ladakh": "Leh", "coorg": "Madikeri", "andaman": "Port Blair", "rajasthan": "Jaipur", "himachal": "Shimla", "sikkim": "Gangtok", "meghalaya": "Shillong", "bali": "Denpasar"}
SKY = {0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "heavy showers", 95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


@tool(Place)
def get_weather(args):
    """Now and the next three days, from open-meteo.com."""
    name = TOWNS.get(args.place.lower(), args.place)
    for more in ({"countryCode": "IN"}, {}):
        found = fetch("https://geocoding-api.open-meteo.com/v1/search", name=name, count=10, **more).get("results")
        if found:
            break
    if not found:
        raise ToolError(f"I couldn't find a place called {args.place}.")
    spot = max(found, key=lambda one: one.get("population") or 0)
    data = fetch("https://api.open-meteo.com/v1/forecast", latitude=round(spot["latitude"], 2), longitude=round(spot["longitude"], 2), timezone="auto", forecast_days=4,
                 current="temperature_2m,weather_code", daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max")
    days = data["daily"]
    return {"place": ", ".join(dict.fromkeys(filter(None, (spot["name"], spot.get("admin1"), spot.get("country"))))), "now": round(data["current"]["temperature_2m"]), "sky": SKY.get(data["current"]["weather_code"], "mixed"),
            "days": [{"date": day, "sky": SKY.get(code, "mixed"), "high": round(high), "low": round(low), "rain": rain or 0} for day, code, high, low, rain in
                     zip(days["time"], days["weather_code"], days["temperature_2m_max"], days["temperature_2m_min"], days["precipitation_probability_max"])]}


class Currency(Args):
    code: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


@tool(Currency)
def get_exchange_rate(args):
    """Rupees for one unit, from the same daily rates as the Currency page."""
    from currency_pages import NAMES, rates_now
    row = rates_now().get(args.code)
    if not row:
        raise ToolError("I don't have a rate for that currency.")
    return {"name": NAMES[args.code], "rate": row["rupees"], "day": row["day"]}
