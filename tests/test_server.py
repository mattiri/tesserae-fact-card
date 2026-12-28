"""Checks for the widget's server side. Nothing here goes online: wikis, the
Wikipedia's feed and the AI answer from fakes. Run from anywhere:

    python3 tests/test_server.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402

TRICERATOPS = (
    "Der Triceratops gehört zu den bekanntesten Dinosauriern. Er lebte in der "
    "späten Kreidezeit vor ungefähr 65 Millionen Jahren. Er war etwa neun Meter "
    "lang und vier Meter hoch. Er brachte ein Gewicht von bis zu 12 Tonnen auf "
    "die Waage. Damit wog er so viel wie 12 kleine Autos.\n"
    "Übersetzt heißt Triceratops Dreihorngesicht, weil er drei Hörner am Kopf trägt.\n"
    "Man hat ihn bislang nur in Nordamerika gefunden."
)
DAILY = {"rotation": "daily"}
OWN = {"source": "own"}
# what the operator entered once, under Settings → Widgets
MY_WIKI = {"own_sources": "My wiki | https://wiki.example.org"}


def data_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="fact_card_test_"))


class Answer:
    """What the sites answer, and how often they were asked.

    ``wiki(**params)`` stands in for the API of a wiki; ``feed`` is what the
    Wikipedia's feed for featured content says. A wiki that is ``down`` answers
    nothing. Requests are counted per host."""

    def __init__(self, **fields: Any) -> None:
        self.down = fields.pop("down", "")            # a host that cannot be reached
        self.refuse = fields.pop("refuse", False)     # every request gets a 429
        self.calls: dict[str, int] = {}
        self.asked: list[dict[str, str]] = []  # what every request asked for
        self.article_title = "Triceratops"
        self.article_text = TRICERATOPS
        self.description = ""
        self.categories = ["Tiere und Natur"]
        self.files = ["Lead.jpg"]       # the pictures in an article, in order
        self.pageimage = "Lead.jpg"     # the lead picture the wiki names, if any
        self.titles = ["Triceratops", "Ameisen", "Orion (Begriffsklärung)"]
        self.random_titles = ["Ameisen"]  # what list=random answers, in turn
        self.api_paths = ("/api.php",)   # where the wiki keeps its API
        self.feed_title = "Schenkelhalsfraktur"
        for name, value in fields.items():
            setattr(self, name, value)

    def __call__(self, url: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        host = url.split("/")[2]
        self.calls[host] = self.calls.get(host, 0) + 1
        if host == self.down:
            raise OSError("the site is down")
        if self.refuse:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "120"}, None)
        if "/feed/featured/" in url:
            return {"tfa": {"title": self.feed_title}}
        params = params or {}
        self.asked.append(params)
        if params.get("action") == "query" and params.get("meta") == "siteinfo":
            if not any(url.endswith(path) for path in self.api_paths):
                raise OSError("no API here")
            base = url.split("/api.php")[0]
            return {"query": {"general": {"base": base + "/wiki/Main_Page"},
                              "namespaces": {"14": {"id": 14, "name": "Kategorie"}}}}
        if params.get("list") == "random":
            title = self.random_titles.pop(0) if len(self.random_titles) > 1 else self.random_titles[0]
            return {"query": {"random": [{"title": title}]}}
        if params.get("list") == "categorymembers":
            return {"query": {"categorymembers": [{"title": title} for title in self.titles]}}
        if params.get("prop") == "imageinfo":
            info = {"extmetadata": {"Artist": {"value": "<a>User:Someone (someone@example.org)</a>"},
                                    "LicenseShortName": {"value": "CC BY-SA 4.0"}}}
            if params.get("iiurlwidth"):
                info["thumburl"] = "https://" + host + "/800px-" + str(params.get("titles")).split(":")[-1]
            return {"query": {"pages": [{"imageinfo": [info]}]}}
        if "extracts" in str(params.get("prop")):
            asked = str(params.get("titles") or "").split("|")[0]
            return {"query": {"pages": [{
                "title": asked or self.article_title, "extract": self.article_text,
                "fullurl": "https://" + host + "/wiki/" + (asked or self.article_title),
                "pageimage": self.pageimage,
                "thumbnail": {"source": "https://" + host + "/960px-" + self.pageimage} if self.pageimage else {},
                "images": [{"title": "Datei:" + name} for name in self.files],
                "categories": [{"title": "Kategorie:" + name} for name in self.categories],
                "description": self.description,
            }]}}
        raise AssertionError(f"unexpected request: {url} {params}")

    def asked(self, host: str) -> int:
        return self.calls.get(host, 0)


class Reply:
    """What urlopen hands back: the answer as JSON bytes."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def __enter__(self) -> "Reply":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def network(answer: Answer):
    """Every request the widget makes goes to ``answer`` instead of the
    internet, through the widget's own request function, so that its
    handling of refusals is tested too."""

    def urlopen(req, timeout=None):
        parsed = urllib.parse.urlparse(req.full_url)
        params = {key: values[0] for key, values in urllib.parse.parse_qs(parsed.query).items()}
        url = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
        return Reply(answer(url, params))

    return patch("urllib.request.urlopen", urlopen)


def run(options: dict, folder: Path, settings: dict | None = None, answer: Answer | None = None):
    """fetch() with every site replaced by one answer."""
    with network(answer or Answer()):
        return server.fetch(options, settings or {}, ctx={"data_dir": str(folder)})


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def test_hash_is_the_same_every_time() -> None:
    assert server._hash("2026-12-09:mixed:") == 1668325412
    assert server._hash("2027-01-31:animals:Zoo König") == 9746883


def test_sentences_stay_whole_at_numbers_and_abbreviations() -> None:
    got = server._sentences(
        "Ein Blauwal wird bis zu 33.5 Meter lang, z. B. im Pazifik. Er wiegt ca. 200 Tonnen. "
        "Das sind ungefähr 12 kleine Autos!"
    )
    assert got == [
        "Ein Blauwal wird bis zu 33.5 Meter lang, z. B. im Pazifik.",
        "Er wiegt ca. 200 Tonnen.",
        "Das sind ungefähr 12 kleine Autos!",
    ]


def test_fields_come_from_the_first_sentences() -> None:
    article = {"article": "Triceratops", "text": TRICERATOPS, "url": "https://wiki.example.org/wiki/Triceratops",
               "categories": ["Tiere und Natur"]}
    fields = server._fields_without_ai(article, "de")
    assert fields["title"] == "Triceratops"
    assert fields["fact"].startswith("Der Triceratops gehört zu den bekanntesten Dinosauriern.")
    assert fields["fact"].endswith("vor ungefähr 65 Millionen Jahren.")

    # the passage goes on from the fact, the detail comes after it
    assert fields["passage"].startswith("Er war etwa neun Meter lang")
    assert fields["passage"].endswith("auf die Waage.")
    assert fields["passage"].count(".") == 2 and len(fields["passage"]) <= 320
    assert fields["detail"].startswith("Damit wog er so viel wie 12 kleine Autos.")


def test_the_question_comes_from_the_topic_and_varies() -> None:
    def questions(categories, title="X", lang="de"):
        return {
            server._fields_without_ai(
                {"article": title, "text": "Ein Satz.", "url": f"https://wiki.example.org/wiki/{title}{n}",
                 "categories": categories}, lang
            )["question"]
            for n in range(12)
        }

    nature = questions(["Tiere und Natur"])
    assert nature and all("Pflanze" in q or "erstaunlich" in q or "Tag" in q for q in nature), (
        "the questions belong to the topic"
    )
    assert 2 <= len(nature) <= 3, "articles of one topic do not all ask the same thing"
    assert set(nature) <= set(server._QUESTIONS["nature"]["de"])
    history = questions([], "Seilbahnunfall von Cavalese (1976)")
    assert all("Zeit" in q or "Geschichte" in q or "Moment" in q for q in history)
    english = questions(["Baudenkmal in Berlin"], "Palais Thurn und Taxis", "en")
    assert english <= set(server._QUESTIONS["culture"]["en"])
    for key, words in server._QUESTIONS.items():
        for lang in ("de", "en"):
            assert len(words[lang]) >= 3 and key in server.TOPICS or key == "any", key


def test_own_sources_are_read_line_by_line() -> None:
    sources = server._own_sources({"own_sources": "\n".join([
        "My wiki | https://wiki.example.org/",
        "No address",
        "| https://no-name.example.org",
        "Bad address | wiki.example.org",
        "Second | http://second.example.org",
        "Again | https://wiki.example.org",
    ])})
    assert sources == [
        {"name": "My wiki", "address": "https://wiki.example.org"},
        {"name": "Second", "address": "http://second.example.org"},
    ]
    assert server._own_sources({}) == []
    assert server._own_sources({"own_sources": "One | https://one.example.org\nTwo | https://two.example.org"},
                               "Two") == [{"name": "Two", "address": "https://two.example.org"}]
    categories = server._own_categories({"custom_topics": "Tiere\nKategorie: Pflanzen\ncategory: Pilze\nTiere\n"})
    assert categories == ["Tiere", "Pflanzen", "Pilze"]


def test_the_user_agent_names_a_contact_when_one_is_given() -> None:
    server._AGENT["contact"] = ""
    assert server._user_agent() == f"fact-card/{server.VERSION} (+tesserae)"
    server._AGENT["contact"] = " me@example.org "
    assert server._user_agent() == f"fact-card-bot/{server.VERSION} (me@example.org)"
    server._AGENT["contact"] = ""


# --------------------------------------------------------------------------
# Topics
# --------------------------------------------------------------------------
def test_a_topic_is_found_from_words() -> None:
    def topic(title, description, categories):
        return server._topic(
            {"article": title, "description": description, "categories": categories}, "en", "Wikipedia"
        )[0]

    assert topic("Albert Einstein", "theoretischer Physiker (1879–1955)", ["Deutscher"]) == "Biography"
    assert topic("Schenkelhalsfraktur", "hüftgelenksnaher Knochenbruch", ["Knochenbruch"]) == "Health"
    assert topic("Xenon", "chemisches Element, Edelgas", ["Edelgas"]) == "Science and technology"
    assert topic("Wanderfalke", "Art der Gattung Falken", ["Falkenartige"]) == "Nature and the environment"
    assert topic("Bad Kleinkirchheim", "Gemeinde im Bezirk Spittal an der Drau", []) == "Geography"
    assert topic("1. FC Magdeburg", "Fußballverein aus Magdeburg", []) == "Sport"
    assert topic("Brandenburger Tor", "klassizistisches Triumphtor in Berlin", ["Baudenkmal"]) == "Arts and culture"
    assert topic("Seilbahnunfall von Cavalese (1976)", "Seilbahnunfall in Italien (1976)", []) == "History"
    assert topic("Grundgesetz", "Verfassung der Bundesrepublik Deutschland", []) == "Politics and society"
    style = server._topic({"article": "Albert Einstein", "description": "Physiker (1879–1955)"}, "de", "x")
    assert style == ("Biografie", 6, "ph-person")


def test_without_a_topic_the_card_names_a_category_or_the_source() -> None:
    article = {"article": "Young-Plan", "categories": ["Wikipedia:Lesenswert", "Zahlungsverkehr"]}
    assert server._topic(article, "de", "Wikipedia")[0] == "Zahlungsverkehr"
    assert server._topic({"article": "Young-Plan", "categories": ["Wikipedia:Lesenswert"]}, "de", "My wiki") == (
        "My wiki", server.DEFAULT_ACCENT, server.DEFAULT_ICON
    )


# --------------------------------------------------------------------------
# Summaries
# --------------------------------------------------------------------------
def test_ai_answer_is_read_or_refused() -> None:
    good = json.dumps({"title": "Dreihorngesicht", "fact": "Er hatte drei Hörner.", "detail": "Er wog 12 Tonnen.",
                       "question": "Wie viele Autos ist das?"})
    assert server._parse_ai(good)["title"] == "Dreihorngesicht"
    assert server._parse_ai(f"```json\n{good}\n```")["fact"] == "Er hatte drei Hörner."
    assert server._parse_ai("Hier ist dein JSON: " + good + " Fertig!")["detail"] == "Er wog 12 Tonnen."
    assert server._parse_ai("I cannot help with that.") is None
    assert server._parse_ai(json.dumps({"title": "x", "fact": ""})) is None
    long = server._parse_ai(json.dumps({"title": "x", "fact": "wort " * 200, "detail": "d", "question": "q"}))
    assert len(long["fact"]) <= 280 and "wort" in long["fact"]


def test_the_ai_may_name_the_topic() -> None:
    topics = {name["de"].lower(): key for key, name in server.TOPICS.items()}
    named = server._parse_ai(json.dumps({"title": "x", "fact": "f", "detail": "d", "question": "q",
                                         "topic": "Geschichte"}), topics)
    assert named["topic"] == "history"
    other = server._parse_ai(json.dumps({"title": "x", "fact": "f", "detail": "d", "question": "q",
                                         "topic": "Hausbau"}), topics)
    assert "topic" not in other
    system, user = server._prompt("en")
    for field in (*server.FIELDS, "topic"):
        assert f'"{field}"' in system
    assert "History, Politics and society, Biography" in system and user.startswith("Artikel: {title}")


class FakeAI:
    """An OpenAI-compatible answer, or a refusal."""

    def __init__(self, answer=None, error: Exception | None = None) -> None:
        self.answer = answer
        self.error = error
        self.bodies: list[dict] = []

    def __call__(self, url, headers, body, timeout):
        self.bodies.append(body)
        if self.error is not None:
            raise self.error
        return {"choices": [{"message": {"content": json.dumps(self.answer)}}]}


GOOD_ANSWER = {"title": "Das Nashorn unter den Sauriern", "fact": "Der Triceratops trug drei Hörner.",
               "detail": "Er wog so viel wie zwölf kleine Autos.", "question": "Wozu brauchte er die Hörner?"}


def test_ai_summary_is_asked_once_and_kept() -> None:
    server._DATA_DIR = folder = data_dir()
    fake = FakeAI(GOOD_ANSWER)
    settings = {**MY_WIKI, "ai_api_key": "secret-key", "ai_model": "mistral-small-latest"}
    with network(Answer()), patch.object(server, "_post_json", fake):
        card = server.fetch({**OWN, **DAILY}, settings, ctx={"data_dir": str(folder)})
        again = server.fetch({**OWN, **DAILY}, settings, ctx={"data_dir": str(folder)})
    assert card["title"] == "Das Nashorn unter den Sauriern" and card["fact"] == "Der Triceratops trug drei Hörner."
    assert card["ai"]["used"] is True
    assert card["ai"]["reason"] == "api" and again["ai"]["reason"] == "cache"
    assert len(fake.bodies) == 1, "an article is summarised once"
    sent = fake.bodies[0]
    assert sent["model"] == "mistral-small-latest" and sent["response_format"] == {"type": "json_object"}
    assert "Triceratops" in sent["messages"][1]["content"]


def test_ai_can_be_switched_off_or_unavailable() -> None:
    server._DATA_DIR = folder = data_dir()
    settings = {**MY_WIKI, "ai_api_key": "secret-key"}

    class CapabilityDenied(Exception):
        pass

    cases = [
        ({"ai_summary": False}, FakeAI(GOOD_ANSWER), "off"),
        ({"ai_summary": True}, FakeAI(error=CapabilityDenied("blocked")), "host_not_allowed"),
        ({"ai_summary": True}, FakeAI(answer={"title": "only this"}), "bad_answer"),
        ({"ai_summary": True}, FakeAI(error=OSError("no route")), "OSError"),
    ]
    for extra, ai, reason in cases:
        with network(Answer()), patch.object(server, "_post_json", ai):
            card = server.fetch({**OWN, **DAILY, **extra}, settings, ctx={"data_dir": str(folder)})
        assert card["ai"] == {"used": False, "reason": reason}, extra
        assert card["title"] == "Ameisen" and card["fact"], "the article's own sentences step in"

    with network(Answer()), patch.object(server, "_post_json", FakeAI(GOOD_ANSWER)) as ai:
        card = server.fetch({**OWN, **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert card["ai"] == {"used": False, "reason": "no_api_key"} and ai.bodies == []


def test_the_passage_of_the_ai_is_a_field_of_its_own() -> None:
    server._DATA_DIR = folder = data_dir()
    answer = {**GOOD_ANSWER, "passage": "Der Triceratops lebte vor 65 Millionen Jahren. Er fraß Pflanzen."}
    with network(Answer()), patch.object(server, "_post_json", FakeAI(answer)):
        card = server.fetch({**OWN, **DAILY}, {**MY_WIKI, "ai_api_key": "k"}, ctx={"data_dir": str(folder)})
    assert card["fact"] == GOOD_ANSWER["fact"], "the fact stays short; the card shows as much of the passage as fits"
    assert card["passage"] == answer["passage"]
    without = server.fetch({**OWN, **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert without["passage"] and without["passage"] != answer["passage"], "the article's own sentences step in"
    assert '"passage"' in server._prompt("de")[0]


def test_a_topic_named_by_the_ai_replaces_the_guess() -> None:
    server._DATA_DIR = folder = data_dir()
    answer = Answer(description="hüftgelenksnaher Knochenbruch")
    with network(answer), patch.object(
        server, "_post_json", FakeAI({**GOOD_ANSWER, "topic": "Geschichte"})
    ):
        card = server.fetch({**OWN, **DAILY}, {**MY_WIKI, "ai_api_key": "k"}, ctx={"data_dir": str(folder)})
    assert card["topic"] == "Geschichte" and card["accent"] == 1 and card["icon"] == "ph-scroll"


# --------------------------------------------------------------------------
# The Wikipedia
# --------------------------------------------------------------------------
def test_the_article_of_the_day_comes_from_the_feed() -> None:
    server._DATA_DIR = folder = data_dir()
    answer = Answer(description="hüftgelenksnaher Knochenbruch", categories=["Knochenbruch"])
    with network(answer):
        card = server.fetch({"source": "wikipedia", **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
        again = server.fetch({"source": "wikipedia", **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
        asked = sum(answer.calls.values())
        third = server.fetch({"source": "wikipedia", **DAILY, "seed": "other"}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert card["kind"] == "wikipedia" and card["article"] == "Schenkelhalsfraktur"
    assert card["topic"] == "Gesundheit" and card["accent"] == 3 and card["icon"] == "ph-heartbeat"
    assert card["rotation"] == "daily" and card["source_name"] == "Wikipedia"
    assert card["image"]["credit"] == "User:Someone"
    assert again == card and sum(answer.calls.values()) == asked, "the article of the day is fetched once a day"
    assert third["article"] == card["article"], "another cell shows the same article of the day"


def test_a_random_wikipedia_article_is_drawn_from_a_kept_list() -> None:
    server._DATA_DIR = folder = data_dir()
    answer = Answer()
    with network(answer), patch("random.choice", side_effect=lambda seq: seq[0]):
        first = server.fetch({"source": "wikipedia"}, MY_WIKI, ctx={"data_dir": str(folder)})
        asked = sum(answer.calls.values())
    assert first["rotation"] == "random" and first["article"] == "Triceratops"
    assert asked == 3, "one request for the list, one for the article, one for its picture"
    kept = json.loads(next(folder.glob("pool_*.json")).read_text())
    assert kept["titles"] == ["Triceratops", "Ameisen"], "disambiguation pages stay out"

    def last(seq):
        return seq[-1]

    with network(answer), patch("random.choice", side_effect=last), \
            patch.object(server, "BURST_CACHE_S", 0):
        second = server.fetch({"source": "wikipedia"}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert second["article"] == "Ameisen", "a later rendering draws again"
    assert sum(answer.calls.values()) - asked == 2, "the list is not asked for again"


def test_the_wikipedia_falls_back_on_an_older_article() -> None:
    server._DATA_DIR = folder = data_dir()
    with network(Answer()):
        first = server.fetch({"source": "wikipedia", **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
    with network(Answer(down="de.wikipedia.org")):
        kept = server.fetch({"source": "wikipedia", **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
        broken = server.fetch({"source": "wikipedia", **DAILY}, MY_WIKI, ctx={"data_dir": str(data_dir())})
        english = server.fetch({"source": "wikipedia", **DAILY, "language": "en"}, {},
                               ctx={"data_dir": str(data_dir())})
    assert first == kept
    assert broken == {"error": "Die Wikipedia ist gerade nicht erreichbar."}
    assert english == {"error": "The Wikipedia cannot be reached right now."}


def test_after_too_many_requests_the_site_is_left_alone() -> None:
    server._DATA_DIR = folder = data_dir()
    server._COOLDOWN.pop("de.wikipedia.org", None)
    answer = Answer()
    refusing = {"on": False}
    asked = {"n": 0}

    def reply(url, params=None):
        if refusing["on"]:
            asked["n"] += 1
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "120"}, None)
        return answer(url, params)

    with network(reply):
        first = server.fetch({"source": "wikipedia"}, MY_WIKI, ctx={"data_dir": str(folder)})
        refusing["on"] = True
        with patch.object(server, "BURST_CACHE_S", 0):
            second = server.fetch({"source": "wikipedia"}, MY_WIKI, ctx={"data_dir": str(folder)})
            third = server.fetch({"source": "wikipedia"}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert first == second == third, "the article that was fetched before is shown"
    assert asked["n"] == 1, "one request is refused, then the site is left alone for two minutes"
    assert 0 < server._COOLDOWN["de.wikipedia.org"] - server.time.time() <= 120
    server._COOLDOWN["de.wikipedia.org"] = 0
    refusing["on"] = False
    with network(reply), patch.object(server, "BURST_CACHE_S", 0):
        assert server.fetch({"source": "wikipedia"}, MY_WIKI, ctx={"data_dir": str(folder)})["rotation"] == "random"
    server._COOLDOWN.pop("de.wikipedia.org", None)


# --------------------------------------------------------------------------
# Own sources
# --------------------------------------------------------------------------
def test_a_wiki_of_the_operator_is_found_and_asked() -> None:
    server._DATA_DIR = folder = data_dir()
    answer = Answer(api_paths=("/w/api.php",))
    with network(answer):
        card = server.fetch({**OWN, **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
        asked = sum(answer.calls.values())
        again = server.fetch({**OWN, **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert card["kind"] == "own" and card["source_name"] == "My wiki"
    assert card["article"] == "Ameisen" and card["topic"] == "Natur und Umwelt"
    assert card["image"]["credit"] == "User:Someone" and card["rotation"] == "daily"
    assert card["image"]["src"].endswith("960px-Lead.jpg")
    assert again == card and asked == 5, (
        "where the API is (asked twice here), an article and its picture: once"
    )
    assert sum(answer.calls.values()) == asked, "the article of the day is not asked for again"
    assert (folder / f"site_{server._hash('https://wiki.example.org'):x}.json").is_file()


def test_categories_narrow_the_own_articles() -> None:
    server._DATA_DIR = folder = data_dir()
    answer = Answer()
    options = {"source": "own", "custom_topics": "Kategorie:Tiere", **DAILY}
    with network(answer):
        card = server.fetch(options, MY_WIKI, ctx={"data_dir": str(folder)})
        asked = sum(answer.calls.values())
        second = server.fetch(options, MY_WIKI, ctx={"data_dir": str(folder)})
    assert card["kind"] == "own" and card["article"] in answer.titles
    assert any(params.get("cmtitle") == "Kategorie:Tiere" for params in answer.asked)
    assert second == card and sum(answer.calls.values()) == asked, (
        "the list of the category and the article of the day are kept"
    )

    with network(Answer(titles=[])):
        empty = server.fetch(options, MY_WIKI, ctx={"data_dir": str(data_dir())})
    assert empty == {"error": "Eine eigene Quelle ist gerade nicht erreichbar."}


def test_the_lead_picture_falls_back_to_the_first_photograph() -> None:
    server._DATA_DIR = folder = data_dir()
    # the wiki does not name a lead picture, and badges come first in the article
    answer = Answer(pageimage="", files=["Edit-clear.svg", "Question book.svg", "Foto.JPG", "Anderes.png"])
    with network(answer):
        card = server.fetch({**OWN, **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert card["image"]["src"].endswith("800px-Foto.JPG")
    assert card["image"]["credit"] == "User:Someone", "an e-mail address stays out of the credit"
    asked = [params.get("titles") for params in answer.asked if params.get("prop") == "imageinfo"]
    assert asked == ["Datei:Foto.JPG"], "one request, for the photograph only"

    with network(Answer(pageimage="", files=["Edit-clear.svg", "Ton.ogg"])):
        plain = server.fetch({**OWN, **DAILY}, MY_WIKI, ctx={"data_dir": str(data_dir())})
    assert plain.get("image") is None, "a card without a photograph shows the topic's icon instead"


def test_own_sources_are_drawn_and_step_in_for_each_other() -> None:
    server._DATA_DIR = folder = data_dir()
    two = {"own_sources": "First | https://first.example.org\nSecond | https://second.example.org"}
    answer = Answer(down="first.example.org")
    with network(answer):
        for seed in ("a", "b", "c", "d"):
            card = server.fetch({**OWN, **DAILY, "seed": seed}, two, ctx={"data_dir": str(folder)})
            assert card["source_name"] == "Second", "a source that is down is left for the other"
        chosen = server.fetch({**OWN, **DAILY, "own_source": "First"}, two, ctx={"data_dir": str(folder)})
    assert chosen == {"error": "Eine eigene Quelle ist gerade nicht erreichbar."}, "the cell names one source"

    with network(Answer(down="wiki.example.org")):
        broken = server.fetch({**OWN, **DAILY}, MY_WIKI, ctx={"data_dir": str(data_dir())})
        mix = server.fetch({"source": "mix"}, MY_WIKI, ctx={"data_dir": str(data_dir())})
    assert broken == {"error": "Eine eigene Quelle ist gerade nicht erreichbar."}
    assert mix["kind"] == "wikipedia", "in a mix the Wikipedia steps in"

    guidance = server.fetch(OWN, {}, ctx={"data_dir": str(data_dir())})
    assert "Einstellungen → Widgets" in guidance["error"] and "Adresse" in guidance["error"]

    # a cell from before the own sources moved into the settings keeps working
    old = {"source": "own", "custom_sources": MY_WIKI["own_sources"], **DAILY}
    with network(Answer()):
        kept = server.fetch(old, {}, ctx={"data_dir": str(data_dir())})
    assert kept["kind"] == "own" and kept["source_name"] == "My wiki"


def test_the_editor_offers_the_own_sources() -> None:
    rows = server._own_source_rows({})
    assert rows == [{"value": "", "label": "Enter own sources under Settings → Widgets.", "note": True}]
    two = {"own_sources": "First | https://first.example.org\nSecond | https://second.example.org\nbroken"}
    assert server._own_source_rows(two) == [
        {"value": "", "label": "All own sources"},
        {"value": "First", "label": "First"},
        {"value": "Second", "label": "Second"},
    ]
    # outside the host, the editor is offered the copy that fetch() kept
    server._DATA_DIR = folder = data_dir()
    assert server.choices("own_sources") == [{"value": "", "label": "Enter own sources under Settings → Widgets.",
                                              "note": True}]
    with network(Answer()):
        server.fetch({**OWN, **DAILY}, two, ctx={"data_dir": str(folder)})
    assert [row["value"] for row in server.choices("own_sources")] == ["", "First", "Second"]
    assert server.choices("something_else") == []
    server._DATA_DIR = None
    try:
        server._settings_from_host()
    except LookupError:
        pass
    else:
        raise AssertionError("outside the host there are no settings to ask for")


def test_mix_lets_chance_or_the_day_decide() -> None:
    server._DATA_DIR = folder = data_dir()
    mix = {"source": "mix"}
    with network(Answer()), patch("random.randrange", side_effect=[1, 0]):
        first = server.fetch({**mix, "seed": "x"}, MY_WIKI, ctx={"data_dir": str(folder)})
        second = server.fetch({**mix, "seed": "y"}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert [first["kind"], second["kind"]] == ["own", "wikipedia"]

    wikipedia_days = [day for day in (f"2026-01-{d:02d}" for d in range(1, 29))
                      if server._hash(f"{day}:mix:") % 2 == 0]
    with network(Answer()), patch.object(server, "_today") as today:
        today.return_value = server.datetime.fromisoformat(f"{wikipedia_days[0]}T12:00:00")
        card = server.fetch({**mix, **DAILY}, MY_WIKI, ctx={"data_dir": str(folder)})
    assert card["kind"] == "wikipedia", "on a Wikipedia day the mix starts there"


def test_a_page_that_only_lists_articles_is_drawn_again() -> None:
    assert server._is_overview("Artikelübersicht Großbritannien")
    assert server._is_overview("Glossar", []) and server._is_overview("X", ["Übersichtsseite"])
    assert not server._is_overview("Deutscher Orden", ["Geschichte"])
    server._DATA_DIR = folder = data_dir()
    answer = Answer(random_titles=["Artikelübersicht", "Liste der Flüsse", "Tiger", "Vögel"])
    with network(answer):
        card = server.fetch(OWN, MY_WIKI, ctx={"data_dir": str(folder)})
    assert card["article"] == "Tiger", "a page that only lists articles is no card"
    with network(Answer(titles=["Artikelübersicht Europa", "Tiger"])):
        listed = server.fetch({**OWN, **DAILY, "custom_topics": "Tiere", "seed": "s"}, MY_WIKI,
                              ctx={"data_dir": str(data_dir())})
    assert listed["article"] == "Tiger", "a category leaves such pages out too"


def test_a_later_rendering_of_an_own_source_draws_again() -> None:
    server._DATA_DIR = folder = data_dir()
    answer = Answer(random_titles=["Ameisen", "Bienen", "Faultiere"])
    with network(answer):
        first = server.fetch(OWN, MY_WIKI, ctx={"data_dir": str(folder)})
        second = server.fetch({**OWN, "seed": "other"}, MY_WIKI, ctx={"data_dir": str(folder)})
        third = server.fetch(OWN, MY_WIKI, ctx={"data_dir": str(folder)})
    assert first["article"] == "Ameisen" and second["article"] == "Bienen", "every rendering draws again"
    assert third == first, "a later rendering may draw the same article again by chance"


if __name__ == "__main__":
    failed = 0
    for name, check in sorted(globals().items()):
        if name.startswith("test_") and callable(check):
            try:
                check()
            except Exception as err:  # noqa: BLE001
                failed += 1
                print(f"FAIL {name}: {type(err).__name__}: {str(err)[:200]}")
            else:
                print(f"ok  {name}")
    print(f"{failed} failed")
    sys.exit(1 if failed else 0)
