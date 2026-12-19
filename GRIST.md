# Quiz-Daten in Grist

Die Redaktion pflegt Kategorien, Sendungen und Fragen in Grist. Der Grafik-Server holt sie beim
Start und auf Knopfdruck («Aus Grist neu laden» im Controller) und legt sie als `Daten/quiz.json`
ab. Diese Datei ist der Zwischenspeicher: Ist Grist während der Sendung nicht erreichbar, gilt der
zuletzt geholte Stand. Gibt es noch keine `quiz.json`, startet das Quiz mit `Daten/beispiel.json`.

## Einrichten (einmalig, Technik)

1. In Grist ein **neues, leeres Dokument** anlegen, z. B. «Quiz Staffel 1».
   Die Dokument-ID steht in der Adresse nach `/doc/` bzw. `/o/docs/`.
2. API-Schlüssel: in Grist oben rechts Profil → **API** → Schlüssel erzeugen.
3. Zugang in eine Datei **im Benutzerordner** schreiben (nicht ins Projekt – das geht in Git und OneDrive):
   ```
   cp grist.example.json ~/.quiz-grist.json
   chmod 600 ~/.quiz-grist.json
   open -e ~/.quiz-grist.json        # doc und key eintragen, speichern
   ```
   Statt `"key"` geht auch `"key_datei": "~/.grist_api_key"`, wenn der Schlüssel schon in einer Datei liegt.
4. Tabellen anlegen:
   ```
   python3 Komponenten/_server/grist_quiz.py einrichten              # nur Tabellen
   python3 Komponenten/_server/grist_quiz.py einrichten --beispiel   # mit den Beispielfragen zum Ausprobieren
   ```
   Darf jederzeit wiederholt werden: fehlende Spalten werden ergänzt, nichts wird gelöscht oder doppelt angelegt.
   Die leere «Table1» des neuen Dokuments kann gelöscht werden.
5. Quiz neu starten. Im Terminal steht dann `(aus Grist …)`, im Controller unten «Daten: Grist, Stand …».

Für einen Test mit anderem Zugang haben Umgebungsvariablen Vorrang:
`QUIZ_GRIST_URL`, `QUIZ_GRIST_DOC`, `QUIZ_GRIST_KEY`, `QUIZ_GRIST_CONFIG`. Ohne Grist starten: `--ohne-grist`.

## Grist-Server (Technik)

Ein Grist für alle Projekte (Quizshow, Fussball, Wahlen – je ein Dokument), Container `grist`, Port 8484,
Daten im Ordner `~/grist`. Erstmals anlegen (auf AlmaLinux mit SELinux `:Z` hinter `/persist`):
```
docker run -d --name grist --restart unless-stopped -p 8484:8484 -v ~/grist:/persist gristlabs/grist
```
Aktualisieren mit `./grist-update.sh` (Docker oder Podman): holt die neue Version, sichert `~/grist` nach
`~/grist-sicherungen/` (die letzten 5 bleiben), startet neu und geht zurück, falls Grist danach nicht antwortet.
`./grist-update.sh --pruefen` sieht nur nach, ob es eine neue Version gibt.

Umzug auf einen anderen Rechner: Grist anhalten, den Ordner `~/grist` kopieren, dort wie oben anlegen.
Dokument-IDs und API-Schlüssel bleiben gleich, nur `url` in `~/.quiz-grist.json` ändert sich.

## Die Tabellen (Redaktion)

| Tabelle | Spalten | Hinweis |
|---|---|---|
| **Kategorien** | Kategorie · *Im Pool* · *Fragen gesamt* | eine Zeile pro Kategorie (CLEVER, TRICK 17 …). Die Zähler zeigen, wo der Vorrat knapp wird |
| **Sendungen** | Nr. · Titel · Datum · Team 1 · Prominent 1 · Foto 1 · Team 2 · Prominent 2 · Foto 2 · *Bezeichnung* · *Stand* | Fotos als Anhang hochladen. *Stand* zeigt «7 von 12 Feldern», «2 Fragen mit Problemen» oder «bereit» |
| **Fragen** | Kategorie · Frage · A · B · C · Richtig · Status · Sendung · Feld · Quelle · Notiz · *Prüfung* | eine Zeile pro Frage |

*Kursiv* = Formel, wird von Grist berechnet.

**So wird gearbeitet:**

1. **Vorrat anlegen:** Fragen erfassen, Kategorie aus der Liste wählen, Sendung und Feld leer lassen –
   die Frage liegt im Pool. Eine Kategorie darf beliebig viele Fragen haben.
2. **Prüfen:** Status auf «Geprüft» setzen, wenn Frage und Lösung gegengecheckt sind (Quelle eintragen).
3. **Sendung planen:** zwölf Fragen die Sendung und ein Feld 1–12 geben. Die Spalte *Prüfung* meldet sofort:
   Feld doppelt, Kategorie doppelt in derselben Sendung, Lösung oder Text fehlt, nicht geprüft.
4. Wenn bei der Sendung *Stand* = «bereit» steht, ist alles komplett.

Eine Frage gehört immer nur zu einer Sendung, sie kann also nicht versehentlich zweimal gespielt werden.

Tipp für Grist: eine Seite «Sendung planen» mit der Tabelle Sendungen oben und darunter Fragen,
**verknüpft über «Sendung»** (Widget hinzufügen → Fragen → «Daten auswählen von: Sendungen»). Dann zeigt
die untere Tabelle nur die Fragen der angeklickten Sendung. Eine zweite Ansicht der Fragen, gefiltert auf
leere Sendung, zeigt den Pool.

Beschriftungen dürfen umbenannt werden, die Spalten werden über ihre feste ID gefunden.
Die Spalten selbst nicht löschen.

Zeigen die Spalten Kategorie oder Sendung in den Fragen Zahlen statt Namen: Spalte anklicken →
Spalteneinstellungen → «Anzeigen» auf *Kategorie* bzw. *Bezeichnung* stellen.

## Während der Sendung

Änderungen in Grist landen erst mit **«Aus Grist neu laden»** im Quiz. Das ist Absicht: So ändert sich mitten
in einer Frage nichts. Während eine Kategorie gewählt ist, ist der Knopf gesperrt. Empfehlung: vor der
Aufzeichnung einmal neu laden und im Controller die Hinweise oben prüfen (fehlende Felder, nicht geprüft).

## Prüfen ohne Quiz

```
python3 Komponenten/_server/grist_quiz.py pruefen
```
Holt die Daten und listet pro Sendung, was noch fehlt.

## Test ohne echtes Grist

```
python3 Komponenten/_server/test/test_grist.py
```
Läuft gegen einen nachgebauten Grist (`test/mock_grist.py`) und prüft Einrichten, Beispieldaten,
Holen mit Fotos, die Prüfung und das Verhalten, wenn Grist weg ist.
