"""fact_card: an article of the day on an e-ink card, for Tesserae.

The card comes from the Wikipedia, from wikis of the operator's own choice,
or from either by turns:

* The Wikipedia, built in: the article of the day, as the Wikipedia's own
  feed for featured content names it, or with a random rotation an article
  that the Wikipedia calls excellent or worth reading.

* Own sources: any MediaWiki site the operator enters once in the widget's
  settings, one per line with a name and its address. Every cell can then
  draw cards from all of them or from one of them, from any article of the
  site or from categories the cell names.

Without further setup, the first sentences of an article fill the card's
title, fact and detail. When an OpenAI-compatible API is set up in the
widget's settings, the article is summarised into the card's fields instead,
including a question to think about.

Every card names a topic in its band, with a colour of its own. Without an
AI the topic is a guess from words in the article's short description, its
title and its categories.

The cell's ``source`` option picks where the card comes from, and
``own_source`` which of the own sources. With the
``rotation`` option ``random``, the default, every rendering draws a new
card; with ``daily`` the day decides, so the card stays the same until
midnight. When one source cannot be reached, another steps in.

Answers are kept in the widget's data directory, so that a card of the day
costs a few requests, an article is summarised once, and a failure can fall
back on an older answer. After an answer that there were too many requests,
the site is left alone for a while.
"""

from __future__ import annotations

import html
import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:  # the server's configured timezone picks the day, as its bundled widgets do
    from app.tz_resolve import app_timezone
except Exception:  # noqa: BLE001 - an older server: the host's local time then
    app_timezone = None  # type: ignore[assignment]

VERSION = "0.6.0"

# --------------------------------------------------------------------------
# The Wikipedia, built in. A language edition is added here.
# --------------------------------------------------------------------------
WIKIPEDIA: dict[str, dict[str, Any]] = {
    "de": {
        "name": "Wikipedia",
        "api": "https://de.wikipedia.org/w/api.php",
        "wiki": "https://de.wikipedia.org/wiki/",
        "feed": "https://de.wikipedia.org/api/rest_v1/feed/featured",
        "category": "Kategorie",
        # a random article is drawn from the articles the Wikipedia calls
        # excellent (exzellent) or worth reading (lesenswert)
        "pools": ("Wikipedia:Exzellent", "Wikipedia:Lesenswert"),
    },
}

HTTP_TIMEOUT_S = 8
AI_TIMEOUT_S = 25
SETTING_NAME = "own_sources"  # the widget's setting that holds the own sources
SETTING_FIELDS = json.loads((Path(__file__).resolve().parent / "plugin.json").read_text(
    encoding="utf-8")).get("settings", [])
DEFAULT_AI_BASE = "https://api.mistral.ai/v1"
DEFAULT_AI_MODEL = "mistral-small-latest"
PROMPT_VERSION = "7"
AI_TEXT_CHARS = 5000

SITE_CACHE_S = 12 * 3600
ARTICLE_LIST_CACHE_S = 12 * 3600
BURST_CACHE_S = 3  # the fetches of one rendering share one card
CATEGORY_PAGES = 5  # at most this many pages of titles per category
FIELDS = ("title", "fact", "detail", "question")

# A wiki sorts its articles into thousands of categories, none of which
# would do for a card. The card names one of these topics instead, each
# with an accent slot (1..6 of the page theme) and an icon.
TOPICS: dict[str, dict[str, Any]] = {
    "sport": {"de": "Sport", "en": "Sport", "accent": 2, "icon": "ph-soccer-ball"},
    "health": {"de": "Gesundheit", "en": "Health", "accent": 3, "icon": "ph-heartbeat"},
    "science": {"de": "Wissenschaft und Technik", "en": "Science and technology",
                "accent": 5, "icon": "ph-flask"},
    "nature": {"de": "Natur und Umwelt", "en": "Nature and the environment",
               "accent": 3, "icon": "ph-paw-print"},
    "culture": {"de": "Kunst und Kultur", "en": "Arts and culture", "accent": 2, "icon": "ph-palette"},
    "geography": {"de": "Geografie", "en": "Geography", "accent": 4, "icon": "ph-globe-hemisphere-west"},
    "history": {"de": "Geschichte", "en": "History", "accent": 1, "icon": "ph-scroll"},
    "society": {"de": "Politik und Gesellschaft", "en": "Politics and society",
                "accent": 1, "icon": "ph-users-three"},
    "people": {"de": "Biografie", "en": "Biography", "accent": 6, "icon": "ph-person"},
}
DEFAULT_ACCENT, DEFAULT_ICON = 6, "ph-book-open"


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def _hash(value: str) -> int:
    """FNV-1a, 32 bit, over the UTF-16 code units of ``value``."""
    result = 0x811C9DC5
    for unit in memoryview(value.encode("utf-16-le", "surrogatepass")).cast("H"):
        result ^= unit
        result = (result * 0x01000193) & 0xFFFFFFFF
    return result


def _today() -> datetime:
    get_tz = app_timezone
    if callable(get_tz):
        tz = get_tz()
        if tz is not None:
            return datetime.now(tz)
    return datetime.now()


def _is_on(value: Any) -> bool:
    return not (value is False or value == 0 or str(value).lower() in ("false", "0"))


def _language(options: dict[str, Any]) -> str:
    return "en" if str(options.get("language") or "de") == "en" else "de"


def _say(english: str, german: str, lang: str) -> str:
    return english if lang == "en" else german


def _plain(markup: str) -> str:
    """The text of an HTML fragment, as the MediaWiki API hands it out."""
    text = re.sub(r"<[^>]+>", " ", markup)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


# --------------------------------------------------------------------------
# Requests
# --------------------------------------------------------------------------
class RateLimited(Exception):
    """The site has said that there were too many requests, and is left
    alone for a while."""


TOO_MANY_REQUESTS_S = 15 * 60  # a quarter of an hour, unless the site says otherwise
_COOLDOWN: dict[str, float] = {}  # host -> until when, as a Unix time
_AGENT = {"contact": ""}  # set by fetch() from the widget's settings


def _user_agent() -> str:
    """How the widget names itself. The Wikipedia asks for a way to contact
    the operator, as an e-mail address or a website; without one it allows
    far fewer requests."""
    contact = _AGENT["contact"].strip()
    return f"fact-card-bot/{VERSION} ({contact})" if contact else f"fact-card/{VERSION} (+tesserae)"


def _retry_after(err: urllib.error.HTTPError) -> float:
    """How long to wait, from the answer's Retry-After, else the default."""
    value = err.headers.get("Retry-After") if err.headers else None
    try:
        return min(float(value), 3600) if value else TOO_MANY_REQUESTS_S
    except ValueError:
        return TOO_MANY_REQUESTS_S


def _cooldown_path(host: str) -> Path | None:
    return _cache_path(f"cooldown_{_hash(host):x}.json")


def _blocked(host: str) -> bool:
    until = _COOLDOWN.get(host)
    if until is None:
        kept = _cache_read(_cooldown_path(host), None) or {}
        until = float(kept.get("until") or 0)
        _COOLDOWN[host] = until
    return until > time.time()


def _block(host: str, seconds: float) -> None:
    _COOLDOWN[host] = time.time() + seconds
    _cache_write(_cooldown_path(host), {"until": _COOLDOWN[host]})


def _get_json(url: str, params: dict[str, Any] | None = None, timeout: float = HTTP_TIMEOUT_S) -> dict[str, Any]:
    """One request. After an answer that there were too many requests, later
    requests to that site raise RateLimited until it may be asked again."""
    host = urllib.parse.urlparse(url).netloc
    if _blocked(host):
        raise RateLimited(f"{host} is left alone for now")
    query = ("?" + urllib.parse.urlencode({k: str(v) for k, v in params.items()})) if params else ""
    req = urllib.request.Request(
        url + query,
        headers={"User-Agent": _user_agent(), "Accept": "application/json", "Accept-Encoding": "identity"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - the operator's own addresses
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code == 429:
            _block(host, _retry_after(err))
        raise


def _post_json(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={**headers, "User-Agent": _user_agent(), "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - the operator's own address
        return json.loads(resp.read().decode("utf-8"))


def _ask(api: str, **params: Any) -> dict[str, Any]:
    """One request to the API of a MediaWiki site."""
    params.setdefault("format", "json")
    params.setdefault("formatversion", "2")
    return _get_json(api, params)


# --------------------------------------------------------------------------
# Files in data_dir
# --------------------------------------------------------------------------
_DATA_DIR: Path | None = None  # set by fetch()


def _cache_read(path: Path | None, max_age_s: float | None) -> dict[str, Any] | None:
    """The JSON object in ``path`` when it is no older than ``max_age_s``
    (any age when that is None), else None."""
    if path is None:
        return None
    try:
        if max_age_s is not None and time.time() - path.stat().st_mtime > max_age_s:
            return None
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else None
    except (OSError, ValueError):
        return None


def _cache_write(path: Path | None, data: dict[str, Any]) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass  # a cache that cannot be written is only slower, never wrong


def _cache_path(name: str) -> Path | None:
    return None if _DATA_DIR is None else _DATA_DIR / name


# --------------------------------------------------------------------------
# Sources
# --------------------------------------------------------------------------
def _own_sources(settings: dict[str, Any], chosen: str = "") -> list[dict[str, str]]:
    """The wikis the operator entered in the widget's settings, one per line
    as ``name | address``. Lines without both are left out. With ``chosen``,
    only the wiki of that name."""
    sources: list[dict[str, str]] = []
    for line in str(settings.get(SETTING_NAME) or "").splitlines():
        parts = [part.strip() for part in line.split("|")]
        if len(parts) < 2 or not parts[0] or not parts[1].startswith(("http://", "https://")):
            continue
        address = parts[1].rstrip("/")
        if not any(source["address"] == address for source in sources):
            sources.append({"name": parts[0][:40], "address": address})
    if chosen:
        sources = [source for source in sources if source["name"] == chosen]
    return sources


def _own_source_rows(settings: dict[str, Any]) -> list[dict[str, str]]:
    """What the editor offers for the own sources of a cell: all of them, or
    one by its name. When none is entered yet, a row that says where to."""
    sources = _own_sources(settings)
    if not sources:
        return [{"value": "", "label": "Enter own sources under Settings → Widgets.", "note": True}]
    rows = [{"value": "", "label": "All own sources"}]
    rows += [{"value": source["name"], "label": source["name"]} for source in sources]
    return rows


def _settings_from_host() -> dict[str, Any]:
    """The widget's own settings, as the host hands them to fetch(). Asked
    for outside of fetch(), for the editor."""
    try:
        from flask import current_app  # noqa: PLC0415 - only the host has Flask
    except ImportError as err:  # outside the host, as in the tests
        raise LookupError("outside the host there is no Flask") from err

    store = current_app.config.get("SETTINGS_STORE") if current_app else None
    if store is None:
        raise LookupError("the host keeps no settings")
    return dict(store.get_for_runtime("plugins", "fact_card", SETTING_FIELDS))


def choices(name: str, options: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """What the editor offers for a ``choices_from`` option."""
    del options
    if name != SETTING_NAME:
        return []
    try:
        return _own_source_rows(_settings_from_host())
    except Exception:  # noqa: BLE001 - outside the host, or an older one: the copy fetch() kept
        kept = _cache_read(_cache_path("own_sources.json"), None) or {}
        return _own_source_rows({SETTING_NAME: kept.get(SETTING_NAME) or ""})


def _own_categories(options: dict[str, Any]) -> list[str]:
    """The categories the operator entered, one per line, without the
    category prefix should it be given."""
    categories: list[str] = []
    for line in str(options.get("custom_topics") or "").splitlines():
        name = re.sub(r"^(Kategorie|Category)\s*:\s*", "", line.strip(), flags=re.IGNORECASE)
        if name and name not in categories:
            categories.append(name)
    return categories


def _site(source: dict[str, str], data_dir: Path) -> dict[str, str]:
    """Where the API of a wiki is, and what it calls its categories. Asked
    once, then kept for half a day."""
    cache = data_dir / f"site_{_hash(source['address']):x}.json"
    kept = _cache_read(cache, SITE_CACHE_S)
    if isinstance(kept, dict) and kept.get("api") and kept.get("category"):
        return {key: str(kept.get(key) or "") for key in ("api", "wiki", "category")}
    address = source["address"]
    for api in (address + "/api.php", address + "/w/api.php"):
        try:
            data = _ask(api, action="query", meta="siteinfo", siprop="general|namespaces")
        except Exception:  # noqa: BLE001 - the next address is tried
            continue
        info = (data.get("query") or {}).get("general") or {}
        namespaces = (data.get("query") or {}).get("namespaces") or {}
        rows = namespaces.values() if isinstance(namespaces, dict) else namespaces
        category = next((str(row.get("name")) for row in rows if row.get("id") == 14), "Category")
        site = {
            "api": api,
            "wiki": str(info.get("base") or address + "/wiki/").split("/wiki/")[0] + "/wiki/",
            "category": category,
        }
        _cache_write(cache, site)
        return site
    raise ValueError("not a MediaWiki site")


def _random_title(api: str) -> str:
    """Any article of a wiki."""
    data = _ask(api, action="query", list="random", rnnamespace="0", rnlimit="1", rnfilterredir="nonredirects")
    members = data.get("query", {}).get("random") or []
    if not members:
        raise ValueError("the wiki names no article")
    return str(members[0]["title"])


def _titles_of_category(api: str, category: str, data_dir: Path) -> list[str]:
    """The articles of a category, kept for half a day. Long lists are cut
    off after a few pages."""
    cache = data_dir / f"category_{_hash(api + '|' + category):x}.json"
    kept = _cache_read(cache, ARTICLE_LIST_CACHE_S)
    if isinstance(kept, dict) and isinstance(kept.get("titles"), list):
        return [str(title) for title in kept["titles"]]
    titles: list[str] = []
    more: dict[str, Any] = {}
    for _ in range(CATEGORY_PAGES):
        data = _ask(
            api, action="query", list="categorymembers", cmtitle=category,
            cmnamespace="0", cmtype="page", cmlimit="500", **more,
        )
        titles += [str(member["title"]) for member in data.get("query", {}).get("categorymembers") or []]
        more = data.get("continue") or {}
        if not more:
            break
    _cache_write(cache, {"titles": titles})
    return titles


def _pool_title(edition: dict[str, Any], data_dir: Path) -> str:
    """A random article from those the Wikipedia calls excellent or worth
    reading. A list of candidates is kept for half a day, so that a random
    article costs no more requests than any other. The list is one request:
    the titles that follow a random place in the alphabet, in one of the
    pools."""
    cache = data_dir / f"pool_{_hash(edition['api']):x}.json"
    kept = _cache_read(cache, ARTICLE_LIST_CACHE_S)
    titles: list[str] = [str(title) for title in kept["titles"]] if isinstance(kept, dict) \
        and isinstance(kept.get("titles"), list) else []
    if not titles:
        data = _ask(
            edition["api"], action="query", list="categorymembers",
            cmtitle=edition["category"] + ":" + random.choice(edition["pools"]),
            cmnamespace="0", cmtype="page", cmprop="title", cmlimit="500",
            cmstartsortkeyprefix=random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
        )
        titles = [str(member["title"]) for member in data.get("query", {}).get("categorymembers") or []
                  if "(Begriffsklärung)" not in member["title"]]
        if titles:
            _cache_write(cache, {"titles": titles})
    if not titles:
        return _random_title(edition["api"])
    return random.choice(titles)


def _featured_title(edition: dict[str, Any], day_key: str) -> str:
    """The article of the day, as the Wikipedia's feed for featured content
    names it."""
    # the feed changes at midnight UTC, so it is asked for the day in UTC
    today = datetime.now(timezone.utc)
    url = f"{edition['feed']}/{today.year:04d}/{today.month:02d}/{today.day:02d}"
    del day_key
    data = _get_json(url)
    title = str(((data or {}).get("tfa") or {}).get("title") or "")
    if not title:
        raise ValueError("the Wikipedia names no article of the day")
    return title


_NO_PICTURE = re.compile(r"logo|icon|ambox|symbol|question|padlock|edit-clear|commons|oojs|stub|"
                          r"speaker|sound|button|pictogram|sign|kit_|flag", re.IGNORECASE)
_PICTURE_ENDINGS = (".jpg", ".jpeg", ".png", ".gif", ".webp")


def _looks_like_a_picture(file_title: str) -> bool:
    """Whether a file of an article can be its lead picture: a photograph or
    a drawing, not a badge, a icon or a sound."""
    name = file_title.split(":", 1)[-1].lower()
    return name.endswith(_PICTURE_ENDINGS) and not _NO_PICTURE.search(name)


def _picture(file_title: str, api: str, fallback: str) -> dict[str, str]:
    """A picture of an article with its address, its maker and its licence.
    For an article whose lead picture the wiki has not at hand."""
    data = _ask(api, action="query", titles=file_title, prop="imageinfo",
                iiprop="url|extmetadata", iiurlwidth="800")
    pages = data.get("query", {}).get("pages") or []
    info = (pages[0].get("imageinfo") or [{}])[0] if pages else {}
    if not info.get("thumburl"):
        return {}
    return {"src": str(info["thumburl"]), **_credit(info.get("extmetadata") or {}, fallback)}


def _credit(meta: dict[str, Any], fallback: str) -> dict[str, str]:
    """Who made a picture and under which licence it is used."""
    artist = _plain(str((meta.get("Artist") or {}).get("value") or ""))
    # an e-mail address in brackets is no one's business on a display
    artist = re.sub(r"\s+", " ", re.sub(r"\s*\([^)]*@[^)]*\)", "", artist)).strip()
    if len(artist) > 60:  # the end of a word, never the middle of one
        artist = artist[:60].rsplit(" ", 1)[0]
    licence = _plain(str((meta.get("LicenseShortName") or {}).get("value") or ""))
    return {"credit": artist or fallback, "license": licence}


def _image_credit(file_title: str, api: str, fallback: str) -> dict[str, str]:
    data = _ask(api, action="query", titles=file_title, prop="imageinfo", iiprop="extmetadata")
    pages = data.get("query", {}).get("pages") or []
    info = (pages[0].get("imageinfo") or [{}])[0] if pages else {}
    return _credit(info.get("extmetadata") or {}, fallback)


def _article(
    title: str, api: str, wiki: str, source: str, described: bool = False, category: str = "Kategorie"
) -> dict[str, Any]:
    """An article: its text, its address, its lead picture, its categories
    and, where the wiki has it, its short description."""
    data = _ask(
        api, action="query", titles=title,
        prop="extracts|pageimages|info|categories|images" + ("|description" if described else ""),
        explaintext="1", piprop="thumbnail|name", pithumbsize="800",
        inprop="url", cllimit="50", imlimit="50", redirects="1",
    )
    pages = data.get("query", {}).get("pages") or []
    page = pages[0] if pages else {}
    text = str(page.get("extract") or "").strip()
    if page.get("missing") or not text:
        raise ValueError("the wiki has no text for this article")
    name = str(page["title"])
    article: dict[str, Any] = {
        "article": name,
        "text": text,
        "url": str(page.get("fullurl") or wiki + urllib.parse.quote(name.replace(" ", "_"))),
        "categories": [re.sub(r"^" + re.escape(category) + r":", "", str(cat.get("title") or ""))
                       for cat in page.get("categories") or []],
    }
    if page.get("description"):
        article["description"] = str(page["description"])
    # The lead picture. The wiki names it when it has it at hand; otherwise
    # the first photograph or drawing of the article is taken.
    files = [str(image.get("title") or "") for image in page.get("images") or []]
    named = str(page.get("pageimage") or "")
    thumb = page.get("thumbnail") or {}
    lead = next((file for file in files if named and file.split(":", 1)[-1] == named), "")
    if lead and thumb.get("source"):
        article["image"] = {"src": str(thumb["source"]), **_image_credit(lead, api, source)}
    else:
        for file in files:
            if _looks_like_a_picture(file):
                picture = _picture(file, api, source)
                if picture:
                    article["image"] = picture
                break
    return article


# --------------------------------------------------------------------------
# Text
# --------------------------------------------------------------------------
_DOT = "\u2024"  # stands in for a period that does not end a sentence
_ABBREVIATIONS = r"z\.\s?B|u\.\s?a|d\.\s?h|v\.\s?a|usw|bzw|ca|evtl|ggf|inkl|bspw|Nr|St|Dr|Prof|approx|etc"


def _sentences(paragraph: str) -> list[str]:
    text = re.sub(r"\b(\d)\.(\d)", rf"\1{_DOT}\2", paragraph)
    text = re.sub(rf"\b({_ABBREVIATIONS})\.", lambda m: m.group(0).replace(".", _DOT), text)
    parts = re.split(r"(?<=[.!?…])[\"»”’)]*\s+(?=[„\"‘'(]*[A-ZÄÖÜ0-9])", text)
    return [part.replace(_DOT, ".") for part in parts if part.strip()]


def _take(
    sentences: list[str], start: int, min_chars: int, max_sentences: int, limit: int
) -> tuple[str, int]:
    """Up to ``max_sentences`` sentences from ``start``: at least ``min_chars``
    long together and never longer than ``limit``. Returns the text and how
    many sentences it used."""
    out: list[str] = []
    for sentence in sentences[start:]:
        if len(out) >= max_sentences:
            break
        joined = " ".join(out)
        if out and (len(joined) >= min_chars or len(joined + " " + sentence) > limit):
            break
        out.append(sentence)
    return " ".join(out), len(out)


# The fields without AI come from the article's first sentences: the fact,
# a passage that goes on from it (a card shows as much of it as fits) and a
# detail after that.
def _fields_without_ai(article: dict[str, Any], lang: str) -> dict[str, str]:
    sentences: list[str] = []
    for paragraph in [part.strip() for part in article["text"].split("\n") if part.strip()][:3]:
        sentences += _sentences(paragraph)
    fact, used = _take(sentences, 0, 100, 2, 280)
    passage, more = _take(sentences, used, 60, 3, 320)
    detail, _ = _take(sentences, used + more, 70, 2, 220)
    return {
        "title": article["article"],
        "fact": fact,
        "passage": passage,
        "detail": detail,
        "question": _question_without_ai(article, lang),
    }


# What there is to think about, by topic, for a card without an AI: several
# questions per topic, one of which is drawn for each article. A question
# names the topic, not the article: a title would need a grammar of its own.
_QUESTIONS: dict[str, dict[str, list[str]]] = {
    "any": {
        "de": ["Was aus dem Artikel überrascht dich am meisten?",
               "Was davon wusstest du schon, und was ist neu für dich?",
               "Woran erinnert dich der Artikel?"],
        "en": ["What in the article surprises you most?",
               "What did you know already, and what is new to you?",
               "What does the article remind you of?"],
    },
    "people": {
        "de": ["Welche Entscheidung im Leben dieser Person würdest du gern einmal genauer verstehen?",
               "Was in diesem Leben würde dich am meisten überraschen?",
               "Wen kennst du, der dich an diese Person erinnert?"],
        "en": ["Which decision in this person's life would you like to understand better?",
               "What in this life would surprise you most?",
               "Who do you know who reminds you of this person?"],
    },
    "history": {
        "de": ["Was aus dieser Zeit würdest du heute gern noch einmal erleben, und was lieber nicht?",
               "Wo begegnet dir diese Geschichte noch heute?",
               "Was wäre geschehen, wenn es diesen Moment nicht gegeben hätte?"],
        "en": ["What from this time would you like to experience today, and what rather not?",
               "Where do you come across this story today?",
               "What would have happened without this moment?"],
    },
    "science": {
        "de": ["Wo im Alltag begegnest du dieser Sache?",
               "Welche Frage dazu würdest du gern einer Forscherin oder einem Forscher stellen?",
               "Was wäre anders, wenn es diese Entdeckung nicht gäbe?"],
        "en": ["Where do you come across this in daily life?",
               "What question about it would you like to ask a scientist?",
               "What would be different without this discovery?"],
    },
    "nature": {
        "de": ["Welches Tier oder welche Pflanze in deiner Nähe siehst du dir gern einmal genauer an?",
               "Was daran findest du am meisten erstaunlich?",
               "Wie sähe dein Tag aus, wenn es das nicht gäbe?"],
        "en": ["Which animal or plant near you would you like to look at more closely?",
               "What about it amazes you most?",
               "What would your day be like without it?"],
    },
    "geography": {
        "de": ["Was glaubst du, würde dich dort am meisten überraschen?",
               "Was unterscheidet diesen Ort von deinem Zuhause?",
               "Wen würdest du gern einmal dorthin mitnehmen?"],
        "en": ["What do you think would surprise you most there?",
               "What sets this place apart from your home?",
               "Who would you like to take there one day?"],
    },
    "culture": {
        "de": ["Womit aus Musik, Film oder Kunst beschäftigst du dich gerade?",
               "Was würde dir auffallen, wenn du dieses Werk ein zweites Mal ansiehst oder anhörst?",
               "Welche Geschichte dazu würdest du gern einmal erzählt bekommen?"],
        "en": ["What music, film or art are you into these days?",
               "What would you notice if you watched or listened to this work a second time?",
               "What story about it would you like to be told?"],
    },
    "society": {
        "de": ["Wen in deinem Umfeld betrifft das, und wie?",
               "Was würdest du daran ändern, wenn du es könntest?",
               "Wo wird das bei dir gerade besprochen?"],
        "en": ["Who around you does this concern, and how?",
               "What would you change about it if you could?",
               "Where is this being talked about where you are?"],
    },
    "sport": {
        "de": ["Welche Sportart würdest du gern einmal selbst ausprobieren?",
               "Was macht für dich einen guten Wettkampf aus?",
               "Wer in deiner Nähe treibt Sport, und warum?"],
        "en": ["Which sport would you like to try yourself one day?",
               "What makes a good competition for you?",
               "Who near you does sport, and why?"],
    },
    "health": {
        "de": ["Was tust du schon, um dich gesund zu halten, und was fehlt noch?",
               "Was hast du dazu schon einmal gehört oder erlebt?",
               "Welche Frage dazu würdest du einer Ärztin oder einem Arzt stellen?"],
        "en": ["What do you already do to stay healthy, and what is missing?",
               "What have you heard or experienced about it?",
               "What question about it would you ask a doctor?"],
    },
}


def _question_without_ai(article: dict[str, Any], lang: str) -> str:
    """One of the questions on the topic of an article, drawn so that
    articles of one topic do not all ask the same."""
    topic = _topic_key(article) or "any"
    questions = _QUESTIONS.get(topic) or _QUESTIONS["any"]
    wording = questions.get(lang) or questions["en"]
    return wording[_hash(str(article.get("url") or article.get("article") or "")) % len(wording)]


# --------------------------------------------------------------------------
# The topic of a card
# --------------------------------------------------------------------------
# What points at a topic, in the short description, the title and the
# categories of an article. A life's work points at a biography.
_RULES: dict[str, str] = {
    "sport": r"sport|fußball|handball|tennis|olympia|wettkampf|meisterschaft|turnier|balls?piel",
    "health": (r"krankheit|krank\b|syndrom|knochen|bruch|fraktur|medizin|arzt|ärztin|therapie|impfung|"
               r"virus|bakteri|parasit|anatomie|verletzung|symptom|infektion"),
    "science": (r"element|physik|chemie|mathematik|informatik|technik|technolog|astronom|wissenschaft|"
                r"forschung|algorithmus|elektr|maschine|fahrzeug|luftfahrt|raumfahrt|software|protokoll|"
                r"edelgas|theorem|theorie"),
    "nature": (r"art der|vogel|säugetier|insekt|fisch|pflanze|tier|biologie|ökolog|naturschutz|lebewesen|"
               r"gattung|pilz|baum|wetter|klima|landschaft|natur"),
    "geography": (r"gemeinde|stadt|ort\b|dorf|fluss|gebirge|berg|see\b|insel|bezirk|kanton|bundesland|region|"
                  r"landkreis|kreis\b|geograph|geograf|staat|tal\b|meer|halbinsel|platz\b|einwohner"),
    "culture": (r"musik|film|literatur|roman\b|schriftstell|kunst|maler|architektur|theater|oper\b|band\b|album|"
                r"schauspiel|comic|fernseh|zeitung|zeitschrift|religio|mytho|museum|denkm|kirche|dom\b|schloss|"
                r"palast|bauwerk|gebäude|stil\b|klassizist|barock|gotisch|skulptur|lied\b|sinfonie|gedicht|"
                r"märchen|tor\b"),
    "history": (r"krieg|schlacht|antike|mittelalter|jahrhundert|kaiserreich|nationalsozialis|revolution|vertrag|"
                r"dynastie|geschichte|historisch|bündnis|attentat|ermordung|\(1[0-9]{3}\)"),
    "society": (r"politik|politisch|partei|parlament|recht\b|gericht|verfassung|gesellschaft|soziolog|bildung|"
                r"schule|universität|hochschule|organisation|unternehmen|wirtschaft|bank\b"),
}
_LIFE = (r"\(\s*\d{3,4}\s*[–-−]\s*\d{0,4}\s*\)|\b\d{3,4}\s*[–-−]\s*\d{3,4}\b|politiker|schriftsteller|physiker|"
         r"chemiker|biologe|mathematiker|informatiker|maler|komponist|musiker|sänger|schauspieler|regisseur|"
         r"architekt|historiker|philosoph|mediziner|forscher|wissenschaftler|erfinder|ingenieur|fußballspieler|"
         r"sportler|unternehmer|ökonom|jurist|theologe|dichter|künstler|bildhauer|fotograf|journalist|autor|"
         r"dramatiker|entdecker|admiral|general|kaiser|könig|fürst|herzog|papst|professor|nobelpreis")
_PERSON_CATEGORY = r"^(mann|frau)$|geboren\s+\d|gestorben\s+\d|person\b|preisträger|träger\b|mitglied\b"


def _topic_key(article: dict[str, Any]) -> str | None:
    """Which of the topics an article belongs to, or None when nothing points
    at one."""
    description = str(article.get("description") or "")
    title = str(article.get("article") or "")
    categories = " ".join(article.get("categories") or [])
    scores: dict[str, int] = {}
    for key, pattern in _RULES.items():
        rule = re.compile(pattern, re.IGNORECASE)
        scores[key] = (3 * len(rule.findall(description)) + 2 * len(rule.findall(title))
                       + len(rule.findall(categories)))
    life = re.compile(_LIFE, re.IGNORECASE)
    person = re.compile(_PERSON_CATEGORY, re.IGNORECASE)
    scores["people"] = 5 * (len(life.findall(description)) + len(life.findall(title))) \
        + 2 * len(person.findall(categories))
    best = max(scores, key=lambda key: (scores[key], -list(scores).index(key)))
    return best if scores[best] > 0 else None


def _topic(article: dict[str, Any], lang: str, fallback: str) -> tuple[str, int, str]:
    """The topic of a card for an article: its name, its accent slot and its
    icon. When nothing points at a topic, the card names the article's first
    category, or else ``fallback``."""
    key = _topic_key(article)
    if key and key in TOPICS:
        style = TOPICS[key]
        return str(style[lang]), int(style["accent"]), str(style["icon"])
    for category in article.get("categories") or []:
        if category and not re.search(r"wiki|vorlage|template|!|publiziert|artikel", category, re.IGNORECASE):
            return category[:40], DEFAULT_ACCENT, DEFAULT_ICON
    return fallback, DEFAULT_ACCENT, DEFAULT_ICON


# --------------------------------------------------------------------------
# Summaries from an OpenAI-compatible API
# --------------------------------------------------------------------------
def _prompt(lang: str) -> tuple[str, str]:
    """The system prompt and the user prompt (with ``{title}`` and ``{text}``)."""
    language = "Deutsch" if lang == "de" else "Englisch"
    spec = (
        '"title": eine kurze, prägnante Überschrift, höchstens 6 Wörter.\n'
        '"fact": die wichtigste und interessanteste Tatsache aus dem Artikel, '
        "in ein bis zwei kurzen, einfachen Sätzen, höchstens 180 Zeichen.\n"
        '"detail": eine zweite, überraschende Tatsache aus dem Artikel, '
        "in ein bis zwei Sätzen, höchstens 160 Zeichen.\n"
        '"question": eine Frage ohne Antwort, die zum Nachdenken über das Thema anregt, '
        "höchstens 100 Zeichen.\n"
        f'"topic": das Thema des Artikels, genau eines aus dieser Liste, genauso geschrieben: '
        f"{', '.join(topic[lang] for topic in TOPICS.values())}.\n"
        '"passage": zwei bis drei weitere Tatsachen aus dem Artikel, die weder unter "fact" noch unter '
        '"detail" stehen, als zusammenhängender Absatz in einfachen Worten. Wiederhole nichts daraus und '
        "nenne jede Information nur einmal. Höchstens 300 Zeichen.\n"
    )
    system = (
        "Du fasst Artikel aus Lexika und Wikis für eine kleine Karte zusammen. "
        "Antworte ausschließlich mit einem JSON-Objekt mit genau diesen Feldern, "
        f"alle als Zeichenketten in {language}:\n{spec}"
        "Nenne nur Inhalte, die im Artikel stehen. Denke dir keine Zahlen oder Fakten aus. "
        "Keine Markdown-Formatierung und keine Erläuterungen, nur das JSON-Objekt."
    )
    return system, "Artikel: {title}\n\n{text}"


def _parse_ai(content: str, topics: dict[str, str] | None = None) -> dict[str, str] | None:
    """The four fields from an answer, or None when it has other plans. With
    ``topics`` (a lowercase topic name -> its key) a fifth field, the topic,
    is kept when the answer names one of them, and a sixth, ``passage``,
    when the answer has it."""
    text = re.sub(r"^```(?:json)?\s*", "", content.strip())
    text = re.sub(r"\s*```$", "", text)
    try:
        got = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if end <= start:
            return None
        try:
            got = json.loads(text[start : end + 1])
        except ValueError:
            return None
    if not isinstance(got, dict):
        return None
    limits = {"title": 70, "fact": 280, "detail": 220, "question": 140}
    fields: dict[str, str] = {}
    for key, limit in limits.items():
        value = got.get(key)
        if not isinstance(value, str) or not value.strip():
            return None
        value = value.strip().strip('"„“')
        if len(value) > limit:  # the end of a word, never the middle of one
            value = value[:limit].rsplit(" ", 1)[0].rstrip(",;: ")
        fields[key] = value
    named = got.get("topic")
    if topics and isinstance(named, str) and named.strip().lower() in topics:
        fields["topic"] = topics[named.strip().lower()]
    passage = got.get("passage")
    if isinstance(passage, str) and passage.strip():
        passage = passage.strip()
        if len(passage) > 460:  # the end of a word, never the middle of one
            passage = passage[:460].rsplit(" ", 1)[0].rstrip(",;: ")
        fields["passage"] = passage
    return fields


def _failure(err: Exception) -> str:
    """Why a request failed, with nothing secret in it."""
    if type(err).__name__ == "CapabilityDenied":
        return "host_not_allowed"
    if isinstance(err, urllib.error.HTTPError):
        return f"HTTP {err.code}"
    return type(err).__name__ or "error"


def _ai_fields(
    article: dict[str, Any], settings: dict[str, Any], lang: str, data_dir: Path
) -> tuple[dict[str, str] | None, str]:
    """The card's fields as an AI summarised them, and how they were got:
    "api" or "cache", or else why not: "no_api_key", "host_not_allowed",
    "bad_answer" or the kind of error. Every answer is kept, so an article
    is summarised once."""
    key = str(settings.get("ai_api_key") or "").strip()
    if not key:
        return None, "no_api_key"
    model = str(settings.get("ai_model") or "").strip() or DEFAULT_AI_MODEL
    base = str(settings.get("ai_base_url") or "").strip().rstrip("/") or DEFAULT_AI_BASE
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"

    tag = _hash(f"{article['url']}|{lang}|{model}|{PROMPT_VERSION}")
    cache = data_dir / f"ai_{tag:x}.json"
    cached = _cache_read(cache, None)
    if isinstance(cached, dict) and isinstance(cached.get("fields"), dict):
        fields = {name: str(cached["fields"].get(name) or "") for name in FIELDS}
        if all(fields.values()):
            if cached["fields"].get("topic") in TOPICS:
                fields["topic"] = str(cached["fields"]["topic"])
            return fields, "cache"

    system, user = _prompt(lang)
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.3,
        "max_tokens": 500,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user.format(
                title=article["article"], text=article["text"][:AI_TEXT_CHARS]
            )},
        ],
    }
    headers = {"Authorization": f"Bearer {key}"}
    try:
        answer = _post_json(url, headers, {**payload, "response_format": {"type": "json_object"}},
                            AI_TIMEOUT_S)
    except urllib.error.HTTPError as err:
        if not 400 <= err.code < 500:
            return None, f"HTTP {err.code}"
        try:  # a server that does not know response_format refuses it: ask again without
            answer = _post_json(url, headers, payload, AI_TIMEOUT_S)
        except Exception as second:  # noqa: BLE001
            return None, _failure(second)
    except Exception as err:  # noqa: BLE001
        return None, _failure(err)

    choices = answer.get("choices") or [{}]
    content = str(((choices[0] or {}).get("message") or {}).get("content") or "")
    topics = {name[lang].lower(): key_ for key_, name in TOPICS.items()}
    fields = _parse_ai(content, topics)
    if fields is None:
        return None, "bad_answer"
    _cache_write(cache, {"fields": fields})
    return fields, "api"


def _card_fields(
    article: dict[str, Any], options: dict[str, Any], settings: dict[str, Any], lang: str, data_dir: Path,
) -> tuple[dict[str, str], dict[str, Any]]:
    """The card's four fields and the passage that goes on from the fact:
    as an AI wrote them when that is switched on and works, else from the
    article's first sentences. The topic the AI named, if any, is kept as
    ``fields["topic"]``. Also says which it was."""
    fields: dict[str, str] | None = None
    reason = "off"
    if _is_on(options.get("ai_summary", True)):
        fields, reason = _ai_fields(article, settings, lang, data_dir)
    if fields is None:
        fields = _fields_without_ai(article, lang)
    out = {name: str(fields.get(name) or "") for name in FIELDS}
    if fields.get("topic"):
        out["topic"] = str(fields["topic"])
    if fields.get("passage"):
        out["passage"] = str(fields["passage"])
    return out, {"used": reason in ("api", "cache"), "reason": reason}


# --------------------------------------------------------------------------
# The cards
# --------------------------------------------------------------------------
def _card(
    article: dict[str, Any], options: dict[str, Any], settings: dict[str, Any],
    lang: str, data_dir: Path, kind: str, source_name: str, random_mode: bool, day_key: str,
) -> dict[str, Any]:
    """A card from an article that was fetched."""
    fields, ai = _card_fields(article, options, settings, lang, data_dir)
    chosen = TOPICS.get(fields.pop("topic", "") or "")
    if chosen:
        topic, accent, icon = str(chosen[lang]), int(chosen["accent"]), str(chosen["icon"])
    else:
        topic, accent, icon = _topic(article, lang, source_name)
    return {
        "kind": kind,
        **fields,
        "topic": topic,
        "accent": accent,
        "icon": icon,
        "article": article["article"],
        "url": article["url"],
        "image": article.get("image"),
        "rotation": "random" if random_mode else "daily",
        "lang": lang,
        "date": day_key,
        "ai": ai,
        "source_name": source_name,
    }


def _wikipedia_card(
    options: dict[str, Any], settings: dict[str, Any], day_key: str, seed: str, data_dir: Path
) -> dict[str, Any]:
    """The card from the Wikipedia: its article of the day, which is the same
    all day, or with a random rotation an article that the Wikipedia calls
    excellent or worth reading."""
    edition = WIKIPEDIA["de"]
    lang = _language(options)
    random_mode = str(options.get("rotation") or "random") == "random"
    if random_mode:
        # every rendering fetches a new article; the fetches of one
        # rendering share it
        cache = data_dir / f"wikipedia_random_{_hash(seed):x}.json"
        cached = _cache_read(cache, BURST_CACHE_S)
        older = _cache_read(cache, None)
    else:
        cache = data_dir / "wikipedia.json"
        cached = _cache_read(cache, None)
        older = cached
    if isinstance(cached, dict) and (random_mode or (
        cached.get("date") == day_key and "categories" in cached
    )):
        article: dict[str, Any] = cached
    else:
        try:
            title = _pool_title(edition, data_dir) if random_mode else _featured_title(edition, day_key)
            fresh = _article(title, edition["api"], edition["wiki"], edition["name"], described=True,
                            category=edition["category"])
        except Exception:  # noqa: BLE001 - an older article beats none
            if not isinstance(older, dict):
                raise
            article = older
        else:
            article = {**fresh, "date": day_key}
            _cache_write(cache, article)
    return _card(article, options, settings, lang, data_dir, "wikipedia", edition["name"], random_mode, day_key)


# A page that only lists or sorts articles is no card.
_OVERVIEW = re.compile(
    r"übersicht|\bliste\b|\blist of\b|\bportal\b|begriffsklärung|disambiguation|\bindex\b"
    r"|\boverview\b|glossar|glossary|\btable of\b",
    re.IGNORECASE,
)


def _is_overview(title: str, categories: list[str] | None = None) -> bool:
    if _OVERVIEW.search(title):
        return True
    return any(_OVERVIEW.search(category) for category in categories or [])


def _own_article(
    source: dict[str, str], categories: list[str], options: dict[str, Any],
    day_key: str, seed: str, data_dir: Path,
) -> dict[str, Any]:
    """An article of one wiki of the operator's choice, with the day it was
    fetched for. With a random rotation every rendering fetches a new
    article, and the fetches of one rendering share it; with the article of
    the day, it is fetched once and kept for the day. When the wiki cannot
    be reached, the article that was fetched before is shown."""
    random_mode = str(options.get("rotation") or "random") == "random"
    site = _site(source, data_dir)
    api = site["api"]
    if random_mode:
        cache = data_dir / f"own_random_{_hash(api + ':' + seed):x}.json"
        cached = _cache_read(cache, BURST_CACHE_S)
        older = _cache_read(cache, None)
    else:
        cache = data_dir / f"own_day_{_hash(api + ':' + seed):x}.json"
        older = _cache_read(cache, None)
        cached = older if isinstance(older, dict) and older.get("date") == day_key else None
    if isinstance(cached, dict) and cached.get("text"):
        return cached
    try:
        if categories:
            titles: set[str] = set()
            for category in categories:
                titles.update(_titles_of_category(api, site["category"] + ":" + category, data_dir))
            if not titles:
                raise LookupError("the categories hold no article")
            ordered = sorted(title for title in titles if not _is_overview(title)) or sorted(titles)
            title = ordered[random.randrange(len(ordered))] if random_mode \
                else ordered[_hash(f"{day_key}:own:{len(ordered)}:{seed}") % len(ordered)]
        else:
            title = ""
        # A random article that turns out to be a page which only lists
        # articles is drawn again, up to three times.
        for _ in range(3):
            if not categories:
                title = _random_title(api)
            article = {**_article(title, api, site["wiki"], source["name"], category=site["category"]),
                       "date": day_key}
            if categories or not _is_overview(title, article.get("categories")):
                break
    except Exception:  # noqa: BLE001 - an older article beats none
        if not isinstance(older, dict):
            raise
        return older
    _cache_write(cache, article)
    return article


def _own_card(
    options: dict[str, Any], settings: dict[str, Any], day_key: str, seed: str, data_dir: Path
) -> dict[str, Any]:
    """The card from a wiki of the operator's own choice: from all the own
    sources of the settings, or from the one the cell names. With several
    wikis, one of them is drawn: by chance on every rendering, or by the
    day. When the wiki that was drawn cannot be reached, another one steps
    in."""
    lang = _language(options)
    random_mode = str(options.get("rotation") or "random") == "random"
    sources = _own_sources(settings, str(options.get("own_source") or ""))
    if not sources and not settings.get(SETTING_NAME):
        # a cell from before the own sources moved into the settings
        sources = _own_sources({SETTING_NAME: options.get("custom_sources")})
    if not sources:
        raise LookupError("no own source is entered")
    categories = _own_categories(options)
    if random_mode:
        first = random.choice(sources)
    else:
        key = f"{day_key}:own:{'|'.join(s['address'] for s in sources)}:{seed}"
        first = sources[_hash(key) % len(sources)]
    failures: list[BaseException] = []
    for source in [first] + [other for other in sources if other is not first]:
        try:
            article = _own_article(source, categories, options, day_key, seed, data_dir)
        except Exception as err:  # noqa: BLE001 - the next wiki is tried
            failures.append(err)
            continue
        return _card(article, options, settings, lang, data_dir, "own", source["name"], random_mode, day_key)
    raise failures[-1]


SOURCE_CARDS = {"wikipedia": _wikipedia_card, "own": _own_card}


# --------------------------------------------------------------------------
# fetch()
# --------------------------------------------------------------------------
def _order_of_the_day(sources: list[str], day_key: str, seed: str) -> list[str]:
    """The sources, starting with the one the day picks."""
    first = sources[_hash(f"{day_key}:mix:{seed}") % len(sources)]
    return [first] + [name for name in sources if name != first]


def _draw(sources: list[str], seed: str, day_key: str, data_dir: Path) -> list[str]:
    """The sources, starting with the one chance picks for this rendering.
    The fetches of one rendering share the draw."""
    cache = data_dir / f"draw_{_hash(':'.join(sources) + ':' + seed):x}.json"
    cached = _cache_read(cache, BURST_CACHE_S)
    first = None
    if isinstance(cached, dict) and cached.get("date") == day_key:
        first = str(cached.get("source") or "") or None
    if first not in sources:
        first = sources[random.randrange(len(sources))]
        _cache_write(cache, {"date": day_key, "source": first})
    return [first] + [name for name in sources if name != first]


def fetch(
    options: dict[str, Any], settings: dict[str, Any], *, ctx: dict[str, Any], **kw: Any
) -> dict[str, Any]:
    del kw
    global _DATA_DIR
    _DATA_DIR = Path(str(ctx.get("data_dir") or "."))
    _AGENT["contact"] = str(settings.get("contact") or "")
    day_key = _today().date().isoformat()
    seed = str(options.get("seed") or "")
    lang = _language(options)
    source = str(options.get("source") or "wikipedia")
    if source not in ("wikipedia", "own", "mix"):
        source = "wikipedia"
    # "random" (the default) shows a new card on every rendering; "daily"
    # keeps the card of the day.
    random_mode = str(options.get("rotation") or "random") == "random"

    _cache_write(_cache_path("own_sources.json"), {SETTING_NAME: settings.get(SETTING_NAME) or ""})
    if source == "own" and not _own_sources(settings) and not options.get("custom_sources"):
        return {"error": _say(
            "No own source is entered yet. Under Settings → Widgets, in the section Plugin: Fact Card, enter "
            "wikis of your own choice, one per line with a name and their address.",
            "Es ist noch keine eigene Quelle eingetragen. Trage unter Einstellungen → Widgets im Abschnitt "
            "Plugin: Fact Card Wikis deiner Wahl ein, eines je Zeile mit einem Namen und ihrer Adresse.",
            lang,
        )}
    sources = list(SOURCE_CARDS) if source == "mix" else [source]
    if len(sources) > 1:
        order = _draw(sources, seed, day_key, _DATA_DIR) if random_mode \
            else _order_of_the_day(sources, day_key, seed)
    else:
        order = sources

    for name in order:
        try:
            return SOURCE_CARDS[name](options, settings, day_key, seed, _DATA_DIR)
        except Exception:  # noqa: BLE001 - in a mix the other source steps in
            if len(order) == 1:
                break
    if len(order) > 1:
        return {"error": _say(
            "Neither the Wikipedia nor the own sources can be reached right now.",
            "Weder die Wikipedia noch die eigenen Quellen sind gerade erreichbar.",
            lang,
        )}
    if order[0] == "own":
        return {"error": _say(
            "An own source cannot be reached right now.",
            "Eine eigene Quelle ist gerade nicht erreichbar.",
            lang,
        )}
    return {"error": _say(
        "The Wikipedia cannot be reached right now.",
        "Die Wikipedia ist gerade nicht erreichbar.",
        lang,
    )}
