#!/usr/bin/env python3
"""
Grist-Anbindung für das Quiz – nur Python-Standardbibliothek.

Die Redaktion pflegt in Grist drei Tabellen:
  Kategorien  Name                                       Auswahlliste (CLEVER, TRICK 17 …), mit Zählern
  Sendungen   Nr, Titel, Datum, Team 1/2, Prominent 1/2, Foto 1/2 (Anhang), Stand (Formel)
  Fragen      Kategorie, Frage, A, B, C, Richtig, Status, Sendung, Feld, Quelle, Notiz, Prüfung (Formel)

Jede Frage ist eine Zeile. Eine Kategorie kann beliebig oft vorkommen, jede Frage nur in einer Sendung.
Fragen ohne Sendung liegen im Pool; für eine Sendung bekommen zwölf davon Sendung und Feld (1–12).

Befehle:
  python3 grist_quiz.py einrichten [--beispiel]
        Tabellen und Spalten anlegen. Fehlendes wird ergänzt, nichts gelöscht, darf wiederholt werden.
        --beispiel: die Beispieldaten aus Daten/beispiel.json übernehmen (nur wenn die Tabellen leer sind)
  python3 grist_quiz.py holen
        Grist → Daten/quiz.json, Fotos nach Daten/fotos/grist/. Dasselbe macht der Grafik-Server
        beim Start und bei «Daten neu laden».
  python3 grist_quiz.py pruefen
        Holt die Daten und zeigt pro Sendung, was noch fehlt.

Konfiguration (JSON) in ~/.quiz-grist.json – ausserhalb von Repo und OneDrive:
  { "url": "http://localhost:8484", "doc": "<Dokument-ID>" }
Der Schlüssel steht nicht hier drin: automatisch aus ~/.grist_api_key (eine Datei, die nur
den Schlüssel enthält und für alle oGraf-Projekte denselben Grist-Account bedient), oder bei
Bedarf abweichend über "key" bzw. "key_datei" in dieser Konfiguration.
Umgebungsvariablen haben Vorrang: QUIZ_GRIST_URL, QUIZ_GRIST_DOC, QUIZ_GRIST_KEY, QUIZ_GRIST_CONFIG (andere Datei).
Ohne Dokument-ID und Schlüssel bleibt Grist aus, das Quiz liest dann nur Daten/quiz.json.
"""
import datetime as dt
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(os.path.dirname(HIER))
STAPEL = 500
ANZAHL_FELDER = 12
BUCHSTABEN = ("A", "B", "C")
STATUS_GEPRUEFT = "Geprüft"

# ---------------------------------------------------------------------------
# Tabellen in Grist: (Spalten-ID, Typ, Beschriftung, Formel oder None)
# Die Spalten-IDs sind von der Beschriftung entkoppelt: Die Redaktion darf Beschriftungen ändern,
# der Abgleich findet die Spalten trotzdem.
# Reihenfolge wichtig: Fragen verweist auf Kategorien und Sendungen.
# ---------------------------------------------------------------------------
F_KAT_POOL = "len(Fragen.lookupRecords(Kategorie=$id, Sendung=0))"
F_KAT_GESAMT = "len(Fragen.lookupRecords(Kategorie=$id))"
F_SENDUNG_NAME = 'u"Sendung %d%s" % ($Nr or 0, (u" – " + $Titel) if $Titel else u"")'
F_SENDUNG_STAND = """fr = Fragen.lookupRecords(Sendung=$id)
belegt = set(f.Feld for f in fr if 1 <= (f.Feld or 0) <= 12)
if len(belegt) < 12:
  return u"%d von 12 Feldern" % len(belegt)
n = len([f for f in fr if f.Pruefung])
return (u"%d Fragen mit Problemen" % n) if n else u"bereit\""""
F_FRAGE_PRUEFUNG = """if not $Sendung:
  return u""
p = []
if not (1 <= ($Feld or 0) <= 12):
  p.append(u"Feld 1–12 fehlt")
elif len(Fragen.lookupRecords(Sendung=$Sendung.id, Feld=$Feld)) > 1:
  p.append(u"Feld doppelt")
if $Kategorie and len(Fragen.lookupRecords(Sendung=$Sendung.id, Kategorie=$Kategorie.id)) > 1:
  p.append(u"Kategorie doppelt in der Sendung")
if not $Kategorie:
  p.append(u"Kategorie fehlt")
if not ($Frage and $A and $B and $C):
  p.append(u"Text fehlt")
if $Richtig not in ("A", "B", "C"):
  p.append(u"Lösung fehlt")
if $Status != u"Geprüft":
  p.append(u"nicht geprüft")
return u", ".join(p)"""

TABELLEN = [
    ("Kategorien", [
        ("Name", "Text", "Kategorie", None),
        ("Im_Pool", "Int", "Im Pool", F_KAT_POOL),
        ("Gesamt", "Int", "Fragen gesamt", F_KAT_GESAMT),
    ]),
    ("Sendungen", [
        ("Nr", "Int", "Nr.", None),
        ("Titel", "Text", "Titel", None),
        ("Datum", "Date", "Datum", None),
        ("Team1", "Text", "Team 1", None),
        ("Prominent1", "Text", "Prominent 1", None),
        ("Foto1", "Attachments", "Foto 1", None),
        ("Team2", "Text", "Team 2", None),
        ("Prominent2", "Text", "Prominent 2", None),
        ("Foto2", "Attachments", "Foto 2", None),
        ("Bezeichnung", "Text", "Bezeichnung", F_SENDUNG_NAME),
        ("Stand", "Text", "Stand", F_SENDUNG_STAND),
    ]),
    ("Fragen", [
        ("Kategorie", "Ref:Kategorien", "Kategorie", None),
        ("Frage", "Text", "Frage", None),
        ("A", "Text", "A", None),
        ("B", "Text", "B", None),
        ("C", "Text", "C", None),
        ("Richtig", "Choice", "Richtig", None),
        ("Status", "Choice", "Status", None),
        ("Sendung", "Ref:Sendungen", "Sendung", None),
        ("Feld", "Int", "Feld", None),
        ("Quelle", "Text", "Quelle", None),
        ("Notiz", "Text", "Notiz", None),
        ("Pruefung", "Text", "Prüfung", F_FRAGE_PRUEFUNG),
    ]),
]
AUSWAHL = {("Fragen", "Richtig"): list(BUCHSTABEN), ("Fragen", "Status"): ["Entwurf", STATUS_GEPRUEFT]}
# Was eine Verweis-Spalte anzeigt (statt der Zeilennummer)
ANZEIGE = {("Fragen", "Kategorie"): ("Kategorien", "Name"), ("Fragen", "Sendung"): ("Sendungen", "Bezeichnung")}


class GristFehler(Exception):
    pass


class Grist:
    def __init__(self, url, doc, key, timeout=6):
        self.url = url.rstrip("/")
        self.doc = doc
        self.basis = f"{self.url}/api/docs/{urllib.parse.quote(doc)}"
        self.key, self.timeout = key, timeout

    def _anfrage(self, methode, pfad, daten=None, versuche=2, roh=False):
        body = json.dumps(daten).encode("utf-8") if daten is not None else None
        for versuch in range(1, versuche + 1):
            req = urllib.request.Request(self.basis + pfad, data=body, method=methode, headers={
                "Authorization": f"Bearer {self.key}", "Content-Type": "application/json", "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    inhalt = r.read()
                    if roh:
                        return inhalt
                    text = inhalt.decode("utf-8")
                    return json.loads(text) if text.strip() else None
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                if e.code in (429, 500, 502, 503, 504) and versuch < versuche:
                    time.sleep(1.5 * versuch)
                    continue
                if e.code in (401, 403):
                    raise GristFehler(f"Zugriff verweigert (HTTP {e.code}) – API-Schlüssel prüfen") from None
                raise GristFehler(f"{methode} {pfad}: HTTP {e.code} {detail}") from None
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
                if versuch < versuche:
                    time.sleep(1.5 * versuch)
                    continue
                grund = getattr(e, "reason", None) or "keine Antwort (Zeitüberschreitung)"
                raise GristFehler(f"Grist nicht erreichbar ({self.url}): {grund}") from None

    def tabellen(self):
        return {t["id"] for t in (self._anfrage("GET", "/tables") or {}).get("tables", [])}

    def spalten(self, tabelle):
        """Spalten-ID -> fields (enthält colRef)."""
        return {c["id"]: c.get("fields", {}) for c in
                (self._anfrage("GET", f"/tables/{tabelle}/columns") or {}).get("columns", [])}

    def tabelle_anlegen(self, tabelle, spalten):
        self._anfrage("POST", "/tables", {"tables": [{"id": tabelle, "columns": spalten}]})

    def spalten_anlegen(self, tabelle, spalten):
        self._anfrage("POST", f"/tables/{tabelle}/columns", {"columns": spalten})

    def spalten_aendern(self, tabelle, spalten):
        self._anfrage("PATCH", f"/tables/{tabelle}/columns", {"columns": spalten})

    def aktionen(self, liste):
        """Grist-Benutzeraktionen direkt ausführen (wie die Oberfläche es tut)."""
        self._anfrage("POST", "/apply", liste)

    def zeilen(self, tabelle):
        return (self._anfrage("GET", f"/tables/{tabelle}/records") or {}).get("records", [])

    def anlegen(self, tabelle, felder):
        ids = []
        for i in range(0, len(felder), STAPEL):
            r = self._anfrage("POST", f"/tables/{tabelle}/records",
                              {"records": [{"fields": f} for f in felder[i:i + STAPEL]]})
            ids += [x["id"] for x in (r or {}).get("records", [])]
        return ids

    def anhang_info(self, aid):
        return self._anfrage("GET", f"/attachments/{int(aid)}") or {}

    def anhang_laden(self, aid):
        return self._anfrage("GET", f"/attachments/{int(aid)}/download", roh=True)


# ---------------------------------------------------------------------------
# Konfiguration
# ---------------------------------------------------------------------------
def verbindung(datei=None):
    """Grist-Verbindung aus Konfiguration und Umgebung, oder None, wenn Grist nicht eingerichtet ist."""
    k = {}
    for f in (datei, os.environ.get("QUIZ_GRIST_CONFIG"), "~/.quiz-grist.json"):
        if not f:
            continue
        pfad = os.path.expanduser(f)
        if os.path.exists(pfad):
            try:
                with open(pfad, encoding="utf-8") as fh:
                    k = json.load(fh)
            except (OSError, ValueError) as e:
                print(f"Grist-Konfiguration {pfad} nicht lesbar: {e}", file=sys.stderr)
            break
    url = os.environ.get("QUIZ_GRIST_URL") or k.get("url") or "http://localhost:8484"
    doc = os.environ.get("QUIZ_GRIST_DOC") or k.get("doc") or ""
    key = os.environ.get("QUIZ_GRIST_KEY") or k.get("key") or ""
    if not key:
        try:
            with open(os.path.expanduser(k.get("key_datei", "~/.grist_api_key")), encoding="utf-8") as fh:
                key = fh.read().strip()
        except OSError as e:
            if k.get("key_datei"):
                print(f"Schlüsseldatei nicht lesbar: {e}", file=sys.stderr)
    if not (doc and key) or "HIER" in key.upper():
        return None
    return Grist(url, doc, key)


# ---------------------------------------------------------------------------
# Einrichten
# ---------------------------------------------------------------------------
def _spalten_def(tabelle, spalten):
    out = []
    for sid, typ, label, formel in spalten:
        fields = {"label": label, "type": typ, "untieColIdFromLabel": True}
        if formel:
            fields.update(isFormula=True, formula=formel)
        if (tabelle, sid) in AUSWAHL:
            fields["widgetOptions"] = json.dumps({"choices": AUSWAHL[(tabelle, sid)]})
        out.append({"id": sid, "fields": fields})
    return out


def einrichten(grist, beispiel=None, ausgabe=print):
    vorhanden = grist.tabellen()
    for tabelle, spalten in TABELLEN:
        defs = _spalten_def(tabelle, spalten)
        if tabelle not in vorhanden:
            grist.tabelle_anlegen(tabelle, defs)
            ausgabe(f"  Tabelle {tabelle} angelegt")
            continue
        da = grist.spalten(tabelle)
        fehlend = [d for d in defs if d["id"] not in da]
        if fehlend:
            grist.spalten_anlegen(tabelle, fehlend)
            ausgabe(f"  {tabelle}: Spalten ergänzt: {', '.join(d['id'] for d in fehlend)}")
        else:
            ausgabe(f"  {tabelle}: vollständig")
    # Verweise sollen Namen zeigen, nicht Zeilennummern. visibleCol allein reicht nicht: Grist braucht
    # dazu eine (versteckte) Anzeigespalte, die die Oberfläche mit SetDisplayFormula anlegt – das tun wir auch.
    for (tabelle, spalte), (ziel, zielspalte) in ANZEIGE.items():
        ref = grist.spalten(ziel).get(zielspalte, {}).get("colRef")
        eigene = grist.spalten(tabelle).get(spalte, {}).get("colRef")
        if ref and eigene:
            grist.spalten_aendern(tabelle, [{"id": spalte, "fields": {"visibleCol": ref}}])
            try:
                grist.aktionen([["SetDisplayFormula", tabelle, None, eigene, f"${spalte}.{zielspalte}"]])
            except GristFehler as e:
                ausgabe(f"  ! {tabelle}.{spalte}: Anzeige nicht gesetzt ({e}) – in Grist: Spalte → «Spalte anzeigen: {zielspalte}»")
        else:
            ausgabe(f"  ! {tabelle}.{spalte}: Anzeige bitte in Grist einstellen (Spalte → «Anzeigen: {zielspalte}»)")
    if "Table1" in vorhanden:
        ausgabe("  Hinweis: die leere Tabelle «Table1» aus dem neuen Dokument kann in Grist gelöscht werden.")
    if beispiel:
        beispiel_uebernehmen(grist, beispiel, ausgabe)


def beispiel_uebernehmen(grist, pfad, ausgabe=print):
    if any(grist.zeilen(t) for t, _ in TABELLEN):
        ausgabe("  Beispieldaten NICHT übernommen: die Tabellen enthalten schon Daten.")
        return
    with open(pfad, encoding="utf-8") as f:
        roh = json.load(f)
    fragen = roh.get("fragen", [])
    namen = sorted({(q.get("kategorie") or "").strip() for q in fragen if q.get("kategorie")})
    kat_ids = dict(zip(namen, grist.anlegen("Kategorien", [{"Name": n} for n in namen])))
    sendungen = roh.get("sendungen", [])
    zeilen = []
    for i, s in enumerate(sendungen):
        nr = int(re.sub(r"\D", "", s.get("id", "")) or i + 1)
        t = (s.get("teams") or []) + [{}, {}]
        zeilen.append({"Nr": nr, "Titel": "", "Team1": t[0].get("name", ""), "Prominent1": t[0].get("prominent", ""),
                       "Team2": t[1].get("name", ""), "Prominent2": t[1].get("prominent", "")})
    s_ids = dict(zip([s["id"] for s in sendungen], grist.anlegen("Sendungen", zeilen)))
    grist.anlegen("Fragen", [{
        "Kategorie": kat_ids.get((q.get("kategorie") or "").strip(), 0),
        "Frage": q.get("frage", ""), "A": q.get("A", ""), "B": q.get("B", ""), "C": q.get("C", ""),
        "Richtig": q.get("richtig", ""), "Status": STATUS_GEPRUEFT,
        "Sendung": s_ids.get(q.get("sendung") or "", 0), "Feld": q.get("feld") or 0,
        "Quelle": "Beispieldaten"} for q in fragen])
    ausgabe(f"  Beispieldaten übernommen: {len(namen)} Kategorien, {len(sendungen)} Sendungen, {len(fragen)} Fragen")
    ausgabe("  (Fotos sind keine dabei – in Grist bei den Sendungen als Anhang hochladen)")


# ---------------------------------------------------------------------------
# Holen: Grist → quiz.json
# ---------------------------------------------------------------------------
def _text(v):
    return "" if v is None else str(v).strip()


def _datum(v):
    """Grist liefert Datum als Sekunden seit 1970 (UTC)."""
    if isinstance(v, (int, float)) and v:
        return dt.datetime.fromtimestamp(v, dt.timezone.utc).strftime("%d.%m.%Y")
    return _text(v)


def _foto(grist, wert, fotos):
    """Anhang ["L", id, …] → Datei in fotos/grist/ (nur laden, wenn neu). Text = Dateiname in fotos/."""
    if isinstance(wert, list) and len(wert) > 1 and wert[0] == "L":
        aid = wert[1]
        info = grist.anhang_info(aid)
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", info.get("fileName") or f"foto{aid}.jpg")
        rel = f"grist/{aid}-{name}"
        ziel = os.path.join(fotos, rel)
        if not os.path.exists(ziel):
            os.makedirs(os.path.dirname(ziel), exist_ok=True)
            inhalt = grist.anhang_laden(aid)
            with open(ziel + ".tmp", "wb") as fh:
                fh.write(inhalt)
            os.replace(ziel + ".tmp", ziel)
        return rel
    return _text(wert)


def holen(grist, quiz_pfad, fotos):
    """Liest alle drei Tabellen und schreibt quiz.json. Bei einem Fehler bleibt die alte Datei unverändert."""
    vorhanden = grist.tabellen()
    fehlt = [t for t, _ in TABELLEN if t not in vorhanden]
    if fehlt:
        raise GristFehler(f"Tabellen fehlen in Grist: {', '.join(fehlt)} – erst «grist_quiz.py einrichten»")
    kategorien = {r["id"]: _text(r["fields"].get("Name")) for r in grist.zeilen("Kategorien")}

    sendungen, s_ids, belegt = [], {}, set()
    for r in sorted(grist.zeilen("Sendungen"), key=lambda r: (r["fields"].get("Nr") or 0, r["id"])):
        f = r["fields"]
        nr = f.get("Nr") or r["id"]
        sid = f"S{int(nr):02d}"
        if sid in belegt:                       # Nr doppelt: trotzdem eindeutig
            sid = f"{sid}-{r['id']}"
        belegt.add(sid)
        s_ids[r["id"]] = sid
        titel = _text(f.get("Titel"))
        sendungen.append({
            "id": sid, "nr": nr, "name": f"Sendung {nr}" + (f" – {titel}" if titel else ""),
            "datum": _datum(f.get("Datum")),
            "teams": [{"name": _text(f.get(f"Team{i}")) or f"Team {i}", "prominent": _text(f.get(f"Prominent{i}")),
                       "foto": _foto(grist, f.get(f"Foto{i}"), fotos)} for i in (1, 2)]})

    fragen = []
    for r in grist.zeilen("Fragen"):
        f = r["fields"]
        fragen.append({
            "id": f"F{r['id']}", "kategorie": kategorien.get(f.get("Kategorie"), ""),
            "frage": _text(f.get("Frage")), "A": _text(f.get("A")), "B": _text(f.get("B")), "C": _text(f.get("C")),
            "richtig": _text(f.get("Richtig")).upper(), "status": _text(f.get("Status")),
            "sendung": s_ids.get(f.get("Sendung"), ""), "feld": f.get("Feld") or None})

    alt = {}
    try:
        with open(quiz_pfad, encoding="utf-8") as fh:
            alt = json.load(fh)
    except (OSError, ValueError):
        pass
    daten = {"_hinweis": "Von grist_quiz.py geschrieben – Änderungen in Grist machen, nicht hier.",
             "_quelle": "Grist", "_stand": time.strftime("%Y-%m-%d %H:%M:%S"),
             "punkteRichtig": alt.get("punkteRichtig", 100),
             "sendungen": sendungen, "fragen": fragen}
    tmp = quiz_pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(daten, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, quiz_pfad)
    return {"sendungen": len(sendungen), "fragen": len(fragen), "kategorien": len(kategorien),
            "pool": sum(1 for q in fragen if not q["sendung"])}


# ---------------------------------------------------------------------------
# Prüfen (auch vom Grafik-Server benutzt)
# ---------------------------------------------------------------------------
def sendung_pruefen(fragen, sid):
    """Liste von Hinweisen zu einer Sendung. Leer = bereit."""
    probleme, felder, kategorien = [], {}, {}
    for q in fragen:
        if q.get("sendung") != sid:
            continue
        try:
            nr = int(q.get("feld") or 0)
        except (TypeError, ValueError):
            nr = 0
        if not 1 <= nr <= ANZAHL_FELDER:
            probleme.append(f"«{q.get('kategorie') or '?'}» hat kein Feld")
            continue
        if nr in felder:
            probleme.append(f"Feld {nr} doppelt belegt")
        felder[nr] = q
        k = (q.get("kategorie") or "").strip().lower()
        if k and k in kategorien:
            probleme.append(f"Kategorie «{q['kategorie']}» doppelt (Feld {kategorien[k]} und {nr})")
        kategorien.setdefault(k, nr)
        if not q.get("kategorie"):
            probleme.append(f"Feld {nr}: Kategorie fehlt")
        if str(q.get("richtig", "")).upper() not in BUCHSTABEN:
            probleme.append(f"Feld {nr}: Lösung fehlt")
        if not all(q.get(x) for x in ("frage",) + BUCHSTABEN):
            probleme.append(f"Feld {nr}: Text fehlt")
        if "status" in q and q.get("status") != STATUS_GEPRUEFT:
            probleme.append(f"Feld {nr}: nicht geprüft")
    leer = [str(n) for n in range(1, ANZAHL_FELDER + 1) if n not in felder]
    if leer:
        probleme.append(f"Felder ohne Frage: {', '.join(leer)}")
    return probleme


# ---------------------------------------------------------------------------
def main():
    befehl = sys.argv[1] if len(sys.argv) > 1 else ""
    quiz = os.path.join(WURZEL, "Daten", "quiz.json")
    fotos = os.path.join(WURZEL, "Daten", "fotos")
    if befehl not in ("einrichten", "holen", "pruefen"):
        sys.exit(__doc__)
    grist = verbindung()
    if not grist:
        sys.exit("Grist ist nicht eingerichtet: ~/.quiz-grist.json mit url, doc und key anlegen (siehe GRIST.md).")
    try:
        if befehl == "einrichten":
            print(f"Grist {grist.url}, Dokument {grist.doc}")
            einrichten(grist, os.path.join(WURZEL, "Daten", "beispiel.json") if "--beispiel" in sys.argv else None)
        else:
            n = holen(grist, quiz, fotos)
            print(f"Geholt: {n['sendungen']} Sendungen, {n['fragen']} Fragen ({n['pool']} im Pool), "
                  f"{n['kategorien']} Kategorien → {quiz}")
            if befehl == "pruefen":
                with open(quiz, encoding="utf-8") as fh:
                    d = json.load(fh)
                for s in d["sendungen"]:
                    p = sendung_pruefen(d["fragen"], s["id"])
                    print(f"\n{s['name']}{' · ' + s['datum'] if s['datum'] else ''}: {'bereit' if not p else ''}")
                    for x in p:
                        print(f"  - {x}")
    except GristFehler as e:
        sys.exit(f"Fehler: {e}")


if __name__ == "__main__":
    main()
