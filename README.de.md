# Fact Card

Ein Artikel auf einer Karte für E-Ink-Displays, als Widget für [Tesserae](https://docs.tesserae.ink).

Die Karte kommt aus der Wikipedia, aus Wikis deiner Wahl oder im Wechsel aus beiden:

- aus der **deutschen Wikipedia**: ihr Artikel des Tages oder ein Artikel, den sie als exzellent oder lesenswert auszeichnet.
- aus **eigenen Quellen**: jedem Wiki, das mit MediaWiki läuft und das du einmal in den Einstellungen des Widgets einträgst, etwa ein Kinderlexikon oder ein eigenes Wiki.

[English](README.md)

## Herkunft

Fact Card ist von „Kids Fact Card“ inspiriert, einer Integration für
[paperlesspaper](https://paperlesspaper.de) ([`paperlesspaper/integrations`](https://github.com/paperlesspaper/integrations/tree/main/applications/kids-fact-card)):
eine Tatsache auf einer Karte, dazu eine Frage zum Nachdenken. Fact Card nimmt die Idee mit in die Wikipedia und in
Wikis deiner Wahl. Code, Texte und Bilder teilt es mit jener Integration nicht.


![Eine Karte mit dem Wikipedia-Artikel „Palais Thurn und Taxis“](docs/screenshots/lg.png)

Weitere Bilder: [eine Karte mit Absatz](docs/screenshots/extra-1.png), [dunkles Design](docs/screenshots/extra-2.png), [ohne Bild](docs/screenshots/extra-3.png), [mittel](docs/screenshots/md.png), [klein](docs/screenshots/sm.png), [sehr klein](docs/screenshots/xs.png).

Das erste Bild und die drei letzten zeigen den Artikel eines Tages der Wikipedia. Die drei anderen zeigen Beispielkarten (`tools/fixtures/cards.json`): erfundener Text und für dieses Widget gezeichnete Bilder, eingesetzt, als hätte eine KI die Felder der Karte geschrieben.

## Was auf der Karte steht

- Ein farbiger Kasten nennt Quelle, Datum und Thema, jedes Thema mit eigener Farbe. Rechts füllt das Bild des Artikels den Kasten bis oben und unten aus. Hat ein Artikel kein Foto oder lässt es sich nicht laden, rückt ein Symbol zum Thema an seine Stelle.
- Titel, Fakt und „Mini-Extra“ sind die ersten Sätze des Artikels. Ein Absatz setzt den Fakt fort. Fakt und Absatz stehen in einer Schriftgröße; die Schrift wird kleiner, bis 80 % ihrer Größe, und danach der Absatz kürzer, bis der Text in die Zelle passt.
- Unter „Denk mal drüber nach“ steht eine Frage zum Thema. Ohne KI gibt es je Thema mehrere Fragen, damit nicht alle Artikel eines Themas dieselbe stellen.

Ein Wiki sortiert seine Artikel in Tausende Kategorien, die für eine Karte alle nicht passen. Die Karte nennt deshalb eines von neun Themen: Wissenschaft und Technik, Geschichte, Natur und Umwelt, Geografie, Kunst und Kultur, Biografie, Politik und Gesellschaft, Sport und Gesundheit. Ohne KI wird das Thema aus Wörtern in der Kurzbeschreibung, im Titel und in den Kategorien des Artikels geschätzt. Weist nichts auf ein Thema hin, nennt der Kasten eine Kategorie des Artikels.

## Einstellungen

| Einstellung | Werte | Bedeutung |
| --- | --- | --- |
| Quelle | nur Wikipedia, nur eigene Quellen, Wikipedia und eigene Quellen | woher die Karte kommt. Ist eine Quelle nicht erreichbar, springt die andere ein. |
| Artikelwahl | ein zufälliger Artikel, der Artikel des Tages | ein zufälliger Artikel wird bei jedem Bildaufbau neu ausgelost. Der Artikel des Tages bleibt bis Mitternacht gleich. |
| Welche eigenen Quellen | alle eigenen Quellen oder eine davon | die Wikis deiner Wahl, aus denen die Zelle zieht. Sie werden einmal in den Einstellungen des Widgets eingetragen, siehe unten. |
| Kategorien der eigenen Quellen (unter More options) | eine Kategorie je Zeile | die Kategorien, aus denen die Artikel gezogen werden. Leer: jeder Artikel der Website. |
| Bild aus dem Artikel zeigen | an, aus | zeigt das Titelbild mit Bildautor und Lizenz. |
| Denkfrage anzeigen | an, aus | blendet die Frage ein oder aus. |
| Mit KI zusammenfassen | an, aus | lässt den Artikel zusammenfassen, siehe unten. |
| Sprache (unter More options) | Deutsch, Englisch | die Sprache der Zusammenfassungen und der Meldungen. |
| Rotations-Seed (unter More options) | beliebiger Text | gibt einer Zelle eine eigene Reihe. |

Die Abfragen eines Bildaufbaus teilen sich eine Karte, damit Panel, Vorschau und Vorschaubild denselben Artikel zeigen. Ein späterer Bildaufbau lost neu aus.

### Eigene Quellen

Öffne in Tesserae **Einstellungen → Widgets**. Trage im Abschnitt **Plugin: Fact Card** unter **Eigene Quellen** jedes Wiki in einer Zeile mit einem Namen und der Adresse der Website ein:

```
Mein Wiki | https://wiki.example.org
```

Die Website muss mit MediaWiki laufen. Speichere die Einstellungen. Bei der ersten Karte fragt das Widget, wo die Website ihre Schnittstelle hat, und merkt sich das.

In der Zelle wählst du unter **Welche eigenen Quellen**, ob sie aus allen Quellen zieht oder aus einer bestimmten. Beim Artikel des Tages wird für den Tag eines der Wikis ausgewählt. Bei einem zufälligen Artikel wird bei jedem Bildaufbau ein Wiki ausgelost, und ist es nicht erreichbar, springt ein anderes ein.

**Kategorien** schränken die Artikel ein. Schreibe sie so, wie die Website sie nennt, eine je Zeile, etwa `Tiere und Natur`. Sie gelten für jede eigene Quelle der Zelle.

Von einer eigenen Quelle ist nichts Teil des Widgets. Sie bleibt in den Einstellungen deines Tesserae, und jede Zelle kann sie nutzen.

## Zusammenfassung mit KI

Ohne weitere Einrichtung zeigt die Karte die ersten Sätze des Artikels. Mit einem Zugang zu einer OpenAI-kompatiblen API, etwa Mistral, wird der Artikel in die Felder der Karte zusammengefasst: eine Überschrift, der Fakt, ein zweites Detail, eine Frage und das Thema.

Die Einstellungen stehen in Tesserae unter **Einstellungen → Widgets** im Abschnitt **Plugin: Fact Card**:

| Einstellung | Bedeutung |
| --- | --- |
| Eigene Quellen | die Wikis deiner Wahl, siehe oben. |
| KI-Adresse | die Basisadresse der API, voreingestellt `https://api.mistral.ai/v1`. Das Widget ruft dort `/chat/completions` auf. |
| KI-API-Schlüssel | der Zugangsschlüssel. Tesserae speichert ihn als Geheimnis. |
| KI-Modell | der Name des Modells, voreingestellt `mistral-small-latest`. |
| Kontakt für die Wikipedia (unter More options) | eine E-Mail-Adresse oder eine Website, unter der du erreichbar bist. Das Widget nennt sie der Wikipedia, wenn es einen Artikel anfragt. |

Jeder Artikel wird nur einmal zusammengefasst, die Antwort wird gespeichert. Die Karte zeigt außerdem einen kurzen Absatz, den das Modell zum Artikel schreibt, so weit die Zelle Platz dafür hat. Das Modell wird angehalten, nur zu verwenden, was im Artikel steht. Trotzdem kann eine Zusammenfassung etwas hinzufügen. Schau dir ein paar Karten an, bevor du dich darauf verlässt. Ohne Schlüssel oder wenn die API nicht antwortet, übernehmen die ersten Sätze des Artikels.

Jeder neue Artikel kostet einen Aufruf der API. Bei einer neuen Karte nach jedem Bildaufbau sind das mehr Aufrufe als beim Artikel des Tages. Der Text des Artikels wird an die API geschickt, auch bei einer eigenen Quelle.

## Wie es funktioniert

- **Den Artikel des Tages** liest das Widget aus dem Feed für ausgewählte Inhalte der Wikipedia. Das ist die Schnittstelle, die die Wikipedia dafür selbst dokumentiert.
- **Ein zufälliger Wikipedia-Artikel** wird aus den Artikeln gezogen, die die Wikipedia als exzellent oder lesenswert auszeichnet. Eine Liste von Kandidaten holt das Widget mit einer Anfrage und behält sie einen halben Tag.
- **Ein zufälliger Artikel einer eigenen Quelle** ist jeder Artikel der Website oder einer aus den angegebenen Kategorien. Listen von Kategorien werden einen halben Tag behalten.
- Der Browser, der die Karte zeichnet, lädt das Bild des Artikels vom Bildserver des Wikis.
- Antworten bleiben im Datenordner des Widgets liegen: der Artikel des Tages einen Tag, jede Zusammenfassung dauerhaft. Eine Karte des Tages kostet wenige Anfragen.
- Ist eine Quelle nicht erreichbar, wird der zuletzt geladene Artikel gezeigt. Bei einem Mix springt die andere Quelle ein. Steht nichts bereit, sagt die Karte das.

Die Wikipedia lehnt eine Folge von Anfragen schnell ab. Nach einer solchen Antwort lässt das Widget die Website so lange in Ruhe, wie die Antwort es verlangt, mindestens jedoch eine Viertelstunde, und zeigt den vorher geladenen Artikel. Wer einen Kontakt angibt, darf deutlich mehr Anfragen stellen, siehe die Tabelle oben.

## Was das Widget darf

- Es verbindet sich mit den Adressen der Wikis, die ihm genannt werden: denen der Wikipedia und denen unter Eigene Quellen. Deshalb erklärt es in `plugin.json` uneingeschränkten Netzwerkzugriff.
- Es verbindet sich mit der Adresse der KI, wenn das Zusammenfassen eingeschaltet und ein Schlüssel eingetragen ist.
- Es liest und schreibt Dateien nur in seinem eigenen Datenordner.
- Es liest außer seinen eigenen Einstellungen keine anderen.

## Lizenz und Quellen

Der Code des Widgets steht unter [AGPL-3.0-or-later](LICENSE).

Die Artikel der Wikipedia stehen unter CC BY-SA 4.0, und jede Karte aus der Wikipedia sagt das. Eine Karte aus einer eigenen Quelle zeigt die Artikel dieses Wikis. Prüfe, ob das Wiki erlaubt, seine Artikel und Bilder anderswo zu zeigen. Unter dem Bild stehen Bildautor und Lizenz. Das Widget zeigt Teile der Artikel so, wie sie sind, oder vom eingestellten Modell zusammengefasst.

## Stabilität

Die Wikipedia wird über Schnittstellen gefragt, die sie dokumentiert. Wo sie die Artikel ablegt, die sie als exzellent oder lesenswert auszeichnet, ist jedoch eine Gewohnheit und kann sich ohne Ankündigung ändern. Tut sie das, ist ein zufälliger Wikipedia-Artikel jeder Artikel der Enzyklopädie.

Eine eigene Quelle hängt von der Website ab: davon, dass sie MediaWiki verwendet, wie alle, und dass sie erreichbar bleibt.

## Für Entwickler

```sh
python3 tests/test_server.py            # die Serverseite, ohne Internet
python3 tools/preview.py --help         # Karten im Headless-Chrome darstellen
python3 tools/build_zip.py              # fact_card.zip für Widgets → Upload widget bauen
```

`tools/preview.py` braucht ein laufendes Tesserae für Styles und Schriften sowie Google Chrome. Es stellt Zellen so dar wie der Tesserae-Komposer. Mit `--solo` wird eine einzelne Zelle ohne Rand dargestellt, so wie für die Screenshots in `docs/screenshots/`.

Das Widget ist beim Community-Katalog von Tesserae ([`dmellok/tesserae-widgets`](https://github.com/dmellok/tesserae-widgets)) vorgeschlagen: [Pull Request #267](https://github.com/dmellok/tesserae-widgets/pull/267), für Version 0.8.2. Bis der Vorschlag angenommen ist, steht es nicht im Katalog. Der Entwurf des Eintrags liegt in [docs/catalog-entry.json](docs/catalog-entry.json).
