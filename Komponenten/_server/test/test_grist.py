#!/usr/bin/env python3
"""Test der Grist-Anbindung gegen den Mock-Grist (kein echtes Grist nötig).

    python3 Komponenten/_server/test/test_grist.py

Prüft: einrichten (Tabellen, Formeln, Anzeige-Spalten), Beispieldaten übernehmen, erneutes Einrichten
ändert nichts, holen (Kategorie-Namen, Sendungs-IDs, Pool, Datum, Foto als Anhang), Prüfung."""
import json
import os
import shutil
import sys
import tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
sys.path.insert(0, os.path.dirname(HIER))
import mock_grist  # noqa: E402
import grist_quiz  # noqa: E402

BEISPIEL = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HIER))), "Daten", "beispiel.json")
ok = 0


def pruefe(bedingung, text):
    global ok
    if not bedingung:
        sys.exit(f"✘ {text}")
    ok += 1
    print(f"✔ {text}")


srv = mock_grist.starten()
g = grist_quiz.Grist(f"http://127.0.0.1:{srv.server_address[1]}", "testdoc", mock_grist.KEY)
ausgaben = []
tmp = tempfile.mkdtemp()
try:
    grist_quiz.einrichten(g, BEISPIEL, ausgabe=ausgaben.append)
    doc = mock_grist.DOCS["testdoc"]
    pruefe(set(doc) == {"Kategorien", "Sendungen", "Fragen"}, "drei Tabellen angelegt")
    pruefe(doc["Fragen"]["columns"]["Pruefung"].get("isFormula"), "Prüfung ist eine Formelspalte")
    pruefe(doc["Fragen"]["columns"]["Kategorie"].get("visibleCol") == doc["Kategorien"]["columns"]["Name"]["colRef"],
           "Fragen.Kategorie zeigt den Namen")
    pruefe(doc["Fragen"]["columns"]["Kategorie"].get("displayFormula") == "$Kategorie.Name"
           and doc["Fragen"]["columns"]["Sendung"].get("displayFormula") == "$Sendung.Bezeichnung",
           "Anzeigespalten angelegt (SetDisplayFormula)")
    pruefe(all(c.get("untieColIdFromLabel") for c in doc["Fragen"]["columns"].values()), "Spalten-IDs von Beschriftung entkoppelt")
    beispiel = json.load(open(BEISPIEL, encoding="utf-8"))
    pruefe(len(doc["Fragen"]["rows"]) == len(beispiel["fragen"]), f"{len(beispiel['fragen'])} Beispielfragen übernommen")

    ausgaben.clear()
    grist_quiz.einrichten(g, BEISPIEL, ausgabe=ausgaben.append)
    pruefe(len(doc["Fragen"]["rows"]) == len(beispiel["fragen"]) and any("NICHT" in a for a in ausgaben),
           "zweites Einrichten verdoppelt nichts")

    # Foto als Anhang und ein Datum bei Sendung 1
    mock_grist.ANHAENGE[7] = ("Promi Eins.png", b"\x89PNG test")
    s1 = next(i for i, r in doc["Sendungen"]["rows"].items() if r["Nr"] == 1)
    doc["Sendungen"]["rows"][s1].update(Foto1=["L", 7], Datum=1767225600, Titel="Auftakt")   # 1.1.2026

    quiz = os.path.join(tmp, "quiz.json")
    fotos = os.path.join(tmp, "fotos")
    n = grist_quiz.holen(g, quiz, fotos)
    d = json.load(open(quiz, encoding="utf-8"))
    pruefe(n["sendungen"] == 2 and n["pool"] == 2, "2 Sendungen, 2 Fragen im Pool")
    s = d["sendungen"][0]
    pruefe(s["id"] == "S01" and s["name"] == "Sendung 1 – Auftakt" and s["datum"] == "01.01.2026", "Sendung: ID, Name, Datum")
    pruefe(s["teams"][0]["foto"] == "grist/7-Promi_Eins.png" and
           open(os.path.join(fotos, "grist", "7-Promi_Eins.png"), "rb").read() == b"\x89PNG test", "Foto aus Anhang geladen")
    f1 = next(q for q in d["fragen"] if q["sendung"] == "S01" and q["feld"] == 1)
    pruefe(f1["kategorie"] == "Clever" and f1["richtig"] == "C" and f1["status"] == "Geprüft", "Frage mit Kategorie-Namen")
    pruefe(sum(1 for q in d["fragen"] if q["kategorie"] == "Clever") == 2, "Kategorie «Clever» zweimal (S01 und S02)")
    pruefe(grist_quiz.sendung_pruefen(d["fragen"], "S01") == [], "Sendung 1 ist bereit")
    p2 = grist_quiz.sendung_pruefen(d["fragen"], "S02")
    pruefe(any("Felder ohne Frage" in x for x in p2), "Sendung 2: fehlende Felder gemeldet")

    # Fehler der Redaktion: Feld doppelt, Kategorie doppelt, nicht geprüft
    zeilen = doc["Fragen"]["rows"]
    pool = next(i for i, r in zeilen.items() if not r.get("Sendung"))
    zeilen[pool].update(Sendung=s1, Feld=3, Status="Entwurf",
                        Kategorie=next(i for i, r in doc["Kategorien"]["rows"].items() if r["Name"] == "Tierwelt"))
    grist_quiz.holen(g, quiz, fotos)
    p1 = grist_quiz.sendung_pruefen(json.load(open(quiz, encoding="utf-8"))["fragen"], "S01")
    pruefe(any("Feld 3 doppelt" in x for x in p1) and any("Tierwelt" in x for x in p1) and any("nicht geprüft" in x for x in p1),
           "Prüfung meldet Feld doppelt, Kategorie doppelt, nicht geprüft")

    # Grist weg: quiz.json bleibt
    vorher = open(quiz, encoding="utf-8").read()
    weg = grist_quiz.Grist("http://127.0.0.1:9", "testdoc", "x", timeout=1)
    try:
        grist_quiz.holen(weg, quiz, fotos)
        pruefe(False, "Fehler erwartet")
    except grist_quiz.GristFehler:
        pruefe(open(quiz, encoding="utf-8").read() == vorher, "Grist nicht erreichbar: quiz.json unverändert")
    falsch = grist_quiz.Grist(g.url, "testdoc", "falsch")
    try:
        falsch.tabellen()
    except grist_quiz.GristFehler as e:
        pruefe("Schlüssel" in str(e), "falscher Schlüssel: verständliche Meldung")
finally:
    shutil.rmtree(tmp)
    srv.shutdown()
print(f"\nAlle {ok} Prüfungen bestanden.")
