# oGraf-Quizshow

Grafiken für eine Studio-Quizshow als oGraf-Komponenten nach
[EBU OGraf v1](https://ograf.ebu.io/v1/specification/docs/Specification.html).
Zwei Teams spielen abwechselnd: Kategorie auf der Wand wählen, Frage mit drei Antworten,
einloggen, auflösen. Richtig = 100 Punkte und das Foto des Prominenten im Feld,
falsch = Feld ausgegraut mit Strich.

Aufbau wie beim Rundschau Talk, aber mit **drei Ausgängen**:

```
Controller (Browser, Operator) ──► grafik_server.py :8798
                                        │
          ┌─────────────────────────────┼──────────────────────────────┐
  /renderer?ausgang=sendung    /renderer?ausgang=wand      /renderer?ausgang=moderator
  1920×1080, Fill/Key          1600×1200 (4:3)             1920×1080, deckend, MIT LÖSUNG
  CasparCG Kanal 1 → Kayenne   CasparCG Kanal 2 → Wand     CasparCG Kanal 3 → Moderationsmonitor
```

Der Monitor für die Teams ist einfach eine Abnahme des Sendebilds. Der Moderationsmonitor ist ein
eigener Renderer – die Lösung steht nur in seinen Daten, nie in denen des Sendebilds.

## Starten

```bash
./"Quiz starten.sh"          # Linux (Produktion)
```
Auf dem Mac `Quiz starten.command` doppelklicken. Ohne CasparCG laufen die Renderer-Seiten im
Browser, der Controller zeigt alle drei Ausgänge als Vorschau.

| Seite | Adresse |
|---|---|
| Controller | <http://localhost:8798/> |
| Renderer | `/renderer?ausgang=sendung` · `wand` · `moderator` (`&test=1` = Prüfraster) |
| oGraf-Server-API | <http://localhost:8798/ograf/v1/> |

## Ablauf für den Operator

| Schritt | Controller | Wand | Sendebild | Moderation |
|---|---|---|---|---|
| Start | Wand EIN, Sendebild Felder | 12 Felder | 12 Felder | Teams, Punkte, Felder |
| Team wählt | Feld anklicken | Kategorie gross | Frage + A/B/C | Frage, **Lösung markiert** |
| Einloggen | A / B / C (Tasten A, B, C) | – | Rahmen in Teamfarbe | Rahmen |
| Auflösen | Auflösen (Enter) | – | richtige Antwort grün | Ergebnis |
| Weiter | Übersicht (U) | Feld: Foto oder Strich | Felder | anderes Team am Zug |

Korrekturen: ±100 an jedem Team, «am Zug» umstellen, Rechtsklick auf ein gespieltes Feld setzt es zurück
(Punkte werden abgezogen). Vor der Auflösung heisst «Übersicht» «Abbrechen» – dann zählt nichts.

Punkte und gespielte Felder stehen nach jedem Schritt in `Daten/spielstand.json`. Stürzt der Server ab,
geht es mit demselben Stand weiter; verbindet sich eine Renderer-Seite neu, baut der Server ihren Stand
von selbst wieder auf.

Alle Befehle gehen auch per HTTP (für Companion): `/quiz/feld/5`, `/quiz/einloggen/B`, `/quiz/aufloesen`,
`/quiz/uebersicht`, `/quiz/hervor/5` bzw. `/quiz/hervor/aus`, `/quiz/aufdecken` (nächste Antwort), `/quiz/wand/logo|felder|aus` (`wand/ein` = felder), `/quiz/sendebild/felder|antworten|aus`, `/quiz/moderator/ein`,
`/quiz/punkte/1/100`, `/quiz/dran/2`, `/quiz/sendung/S02`, `/quiz/neues-spiel`, `/quiz/status`.

## Daten

Kategorien, Sendungen und Fragen kommen aus **Grist** – Einrichtung und Arbeitsweise der Redaktion in
[GRIST.md](GRIST.md). Der Server holt beim Start und bei «Aus Grist neu laden» und speichert den Stand in
`Daten/quiz.json` (nicht im Repo). Ohne Grist und ohne `quiz.json` gelten die Beispieldaten
`Daten/beispiel.json`.

- **sendungen**: `id`, `name`, `datum`, `teams` (je `name`, `prominent`, `foto`)
- **fragen**: `id`, `kategorie`, `frage`, `A`, `B`, `C`, `richtig`, `status`, `sendung`, `feld` (1–12).
  Fragen ohne `sendung` liegen im Pool. Eine Kategorie wie «Clever» darf beliebig oft vorkommen,
  jede Frage ist ein eigener Eintrag.

Fotos: aus Grist als Anhang (landen in `Daten/fotos/grist/`), sonst Dateiname in `Daten/fotos/`.

## Design

Der Look ist ein **neutraler Platzhalter**. Alle Farben, Schrift, Rahmen und Strich sind Variablen
(`DESIGN` in `Komponenten/_gemeinsam/js/gemeinsam.mjs`). Überschreiben in `Daten/design.json`,
z. B. `{ "akzent": "#ffcc00", "team1": "#d03030" }` – dann «Daten neu laden». Zeiten in `ZEIT`,
alle Vielfache von 20 ms (50p).

## Inhalt

```
Komponenten/
  felder/      Wand und Sendebild: 12 Felder, grosse Kategorie, Foto/Strich
  antworten/   Sendebild: Kopfzeile mit Frage, A/B/C, Rahmen, Grün
  moderator/   Moderationsmonitor mit Lösung (nie auf Sendung)
  _gemeinsam/  gemeinsam.mjs (Design, Lebenszyklus) + verteilen.py (kopiert es in jede Grafik)
  _server/     grafik_server.py, renderer.html, controller.html
  _server/grist_quiz.py   Grist-Anbindung (einrichten, holen, pruefen), test/ mit Mock-Grist
Daten/         beispiel.json, design.json, fotos/ · quiz.json und spielstand.json (nicht im Repo)
```

## Offen

- Grist-Anbindung gegen das echte Grist ausprobieren (getestet bisher gegen den Mock)
- `casparcg.config` mit drei Kanälen; die Wand mit 1600×1200 braucht einen eigenen Videomodus
  und wohl einen Screen-Consumer statt SDI
- endgültiges Design, Schrift, Zusatzgrafiken (Punktestand, Bauchbinden …)

## 📄 Nutzung & Lizenz / Usage & License

**Deutsch:**

Alle Rechte vorbehalten (All Rights Reserved).

Du bist herzlich eingeladen, Dir den Code anzusehen, Dich inspirieren zu lassen oder mir Feedback zu geben! Falls Du das Projekt oder Teile davon für eigene Zwecke nutzen, kopieren oder weiterentwickeln möchtest, schreib mir bitte vorher kurz – ich gebe den Code nach Absprache gerne frei.

**English:**

All Rights Reserved.

You are very welcome to look through the code, draw inspiration from it, or share your thoughts! However, if you would like to use, copy, or build upon this project (or parts of it) for your own purposes, please reach out and ask me first – I am happy to share it upon request.

## 🤝 Feedback & Beiträge / Feedback & Contributions

**Deutsch:**

Ich freue mich sehr über konstruktive Kritik, Verbesserungsvorschläge oder Hinweise auf Fehler:

- **Bugs & Ideen:** Erstelle gerne einfach ein [Issue](https://github.com/ThommiTechnik2/oGraf-Quizshow/issues) direkt hier auf GitHub.
- **Nutzungsanfragen:** Erstelle bitte ebenfalls ein [Issue](https://github.com/ThommiTechnik2/oGraf-Quizshow/issues).

**English:**

I greatly appreciate constructive criticism, suggestions for improvement, or bug reports:

- **Bugs & Ideas:** Feel free to open an [Issue](https://github.com/ThommiTechnik2/oGraf-Quizshow/issues) directly here on GitHub.
- **Usage Requests:** Please open an [Issue](https://github.com/ThommiTechnik2/oGraf-Quizshow/issues) as well.
