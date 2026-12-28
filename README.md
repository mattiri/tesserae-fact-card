# Fact Card

An article on an e-ink card, as a widget for [Tesserae](https://docs.tesserae.ink).

The card comes from the Wikipedia, from wikis of your own choice, or from either by turns:

- **The German Wikipedia**: its article of the day, or an article it calls excellent or worth reading.
- **Own sources**: any wiki that runs MediaWiki and that you enter once in the widget's settings, such as a wiki for children or a wiki of your own.

[Deutsch](README.de.md)

## Origin

Fact Card was inspired by *Kids Fact Card*, an integration for
[paperlesspaper](https://paperlesspaper.de) ([`paperlesspaper/integrations`](https://github.com/paperlesspaper/integrations/tree/main/applications/kids-fact-card)):
a fact on a card, with a question to think about. Fact Card takes the idea to the Wikipedia and to wikis of your own
choice. It shares no code, text or pictures with that integration.


![A card with the Wikipedia article “Palais Thurn und Taxis”](docs/screenshots/lg.png)

More pictures: [a card with a passage](docs/screenshots/extra-1.png), [dark theme](docs/screenshots/extra-2.png), [without a picture](docs/screenshots/extra-3.png), [medium](docs/screenshots/md.png), [small](docs/screenshots/sm.png), [extra small](docs/screenshots/xs.png).

The first picture and the last three show the Wikipedia's article of a day. The other three show example cards (`tools/fixtures/cards.json`): invented text and drawings made for this widget, set as if an AI had written the card's fields.

## What is on the card

- A coloured band names the source, the date and the topic, each topic with its own colour. The article's picture sits at its right edge, flush with its top and bottom. When an article has no photograph, or the picture cannot be loaded, an icon for the topic takes its place.
- The title, the fact and a "Tiny extra" are the first sentences of the article. A passage goes on from the fact. Fact and passage are set in one size; the type gets smaller, down to 80 % of its size, and then the passage shorter, until the text fits the cell.
- "Think about it" holds a question on the topic. Without an AI, there are several questions per topic, so that articles of one topic do not all ask the same thing.

A wiki sorts its articles into thousands of categories, none of which would do for a card. So the card names one of nine topics instead: science and technology, history, nature and the environment, geography, arts and culture, biography, politics and society, sport and health. Without an AI, the topic is a guess from words in the article's short description, its title and its categories. When nothing points at a topic, the band names one of the article's categories.

## Options

| Option | Values | What it does |
| --- | --- | --- |
| Source | Wikipedia only, Own sources only, Wikipedia and own sources | where the card comes from. When a source cannot be reached, the other steps in. |
| Choice of article | A random article, The article of the day | a random article is drawn anew on every render. The article of the day stays the same until midnight. |
| Which own sources | All own sources, or one of them | the wikis of your own choice that the cell draws from. They are entered once in the widget's settings, see below. |
| Categories of the own sources (under More options) | one category per line | the categories the articles are drawn from. Empty: any article of the site. |
| Show the article's picture | on, off | shows the lead picture with the name of its maker and its licence. |
| Show thinking prompt | on, off | shows or hides the question. |
| Summarise with AI | on, off | has the article summarised, see below. |
| Language (under More options) | Deutsch, English | the language of the summaries and of messages. |
| Rotation seed (under More options) | any text | gives a cell a rotation of its own. |

The fetches of one rendering share one card, so that the panel, the preview and a thumbnail show the same article. A later rendering draws again.

### Own sources

In Tesserae, open **Settings → Widgets**. In the section **Plugin: Fact Card**, under **Own sources**, give each wiki a line with a name and the address of the site:

```
My wiki | https://wiki.example.org
```

The site has to run MediaWiki. Save the settings. On the first card, the widget looks where the site keeps its API, and remembers it.

In a cell, choose under **Which own sources** whether it draws cards from all of them or from one of them. With the article of the day, one of the wikis is picked for the day. With a random article, a wiki is drawn on every render, and when it cannot be reached, another one steps in.

**Categories** narrow the articles down. Write them as the site names them, one per line, for example `Tiere und Natur`. They apply to every own source of the cell.

Nothing about an own source is part of the widget. It stays in the settings of your Tesserae, and every cell can use it.

## Summaries with AI

Without further setup, the card shows the article's first sentences. With an access to an OpenAI-compatible API, such as Mistral, the article is summarised into the card's fields: a headline, the fact, a second detail, a question and the topic.

The settings are in Tesserae under **Settings → Widgets**, in the section **Plugin: Fact Card**:

| Setting | Meaning |
| --- | --- |
| Own sources | the wikis of your own choice, see above. |
| AI address | the base address of the API, by default `https://api.mistral.ai/v1`. The widget calls its `/chat/completions`. |
| AI API key | the access key. Tesserae stores it as a secret. |
| AI model | the name of the model, by default `mistral-small-latest`. |
| Contact for the Wikipedia (under More options) | an e-mail address or a website where you can be reached. The widget names it to the Wikipedia when it asks for an article. |

Every article is summarised once; the answer is kept. The card also shows a short passage that the model writes about the article, as far as the cell has room. The model is asked to use only what the article says, but a summary can still add something: check a few cards before you rely on it. Without a key, or when the API does not answer, the article's first sentences are used.

Each new article costs one call to the API. With a new card on every render, that is more calls than with the article of the day. The text of the article, also from an own source, is sent to the API.

## How it works

- **The article of the day** is read from the Wikipedia's own feed for featured content. That is the interface the Wikipedia documents for this purpose.
- **A random Wikipedia article** is drawn from the articles the Wikipedia calls excellent or worth reading. A list of candidates is fetched with one request and kept for half a day.
- **A random article of an own source** is any article of the site, or one from the categories given. Lists of categories are kept for half a day.
- The browser that draws the card loads the article's picture from the wiki's image server.
- Answers are kept in the widget's data directory: the article of the day for the day, each summary for good. A card of the day costs a few requests.
- When a source cannot be reached, the last article that was fetched is shown. In a mix, the other source steps in. When nothing is at hand, the card says so.

The Wikipedia is quick to refuse a burst of requests. After such an answer, the widget leaves the site alone for as long as the answer says, or for a quarter of an hour, and shows the article it fetched before. The Wikipedia allows far more requests to a client that names a contact, see the table above.

## What the widget may do

- It connects to the addresses of the wikis it is told to use: the Wikipedia's, and those entered under Own sources. That is why it declares unrestricted network access in `plugin.json`.
- It connects to the address of the AI, when summarising is switched on and a key is set.
- It reads and writes files only in its own data directory.
- It reads no setting other than its own.

## Licence and sources

The widget's code is under [AGPL-3.0-or-later](LICENSE).

The articles of the Wikipedia are under CC BY-SA 4.0, and every card from the Wikipedia says so. A card from an own source shows that wiki's articles; check that the wiki allows its articles and pictures to be shown elsewhere. The maker and the licence of a picture are under the picture. The widget shows parts of the articles as they are, or summarised by the model that is set up.

## Stability

The Wikipedia is asked through interfaces it documents. Where it keeps the articles it calls excellent or worth reading is a convention, though, and can change without notice. When it does, a random Wikipedia article is any article of the encyclopedia.

An own source depends on the site: on MediaWiki, which all of them share, and on the site staying reachable.

## For developers

```sh
python3 tests/test_server.py            # the server side, without internet
python3 tools/preview.py --help         # render cards in headless Chrome
python3 tools/build_zip.py              # build fact_card.zip for Widgets → Upload widget
```

`tools/preview.py` needs a running Tesserae for the styles and fonts, and Google Chrome. It renders cells the way Tesserae's composer does. With `--solo` it renders a single cell without a margin, as for the screenshots in `docs/screenshots/`.

The widget has been proposed for the community catalog of Tesserae ([`dmellok/tesserae-widgets`](https://github.com/dmellok/tesserae-widgets)): [pull request #267](https://github.com/dmellok/tesserae-widgets/pull/267), for version 0.8.2. Until the proposal is accepted, the widget is not in the catalog. The draft of its entry is in [docs/catalog-entry.json](docs/catalog-entry.json).
