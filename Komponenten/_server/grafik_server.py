#!/usr/bin/env python3
"""
Grafik-Server Quiz – nur Python-Standardbibliothek.

Auf einem Port (Standard 8798):

1. oGraf-Server (Teilmenge der EBU OGraf Server API v1) unter /ograf/v1, mit drei Renderern:
     sendung    Sendebild 1920×1080, Fill/Key (CasparCG Kanal 1 → DeckLink → Kayenne)
     wand       Studiowand 1600×1200 (4:3), eigener Ausspielkanal (CasparCG Kanal 2)
     moderator  Moderationsmonitor 1920×1080, deckend, MIT Lösung – nie auf den Sendeweg (Kanal 3)
   GET  /ograf/v1/  |  /graphics  |  /graphics/{id}  |  /renderers  |  /renderers/{id}
   GET  /ograf/v1/renderers/{id}/target?renderTarget=...
   POST /ograf/v1/renderers/{id}/target/graphicInstance/load | playAction | stopAction | updateAction
   POST /ograf/v1/renderers/{id}/target/graphicInstance/customActions/{customActionId}
   PUT  /ograf/v1/renderers/{id}/target/graphicInstance/clear
   RenderTarget: {"layer": <Zahl>}

2. Renderer-Seite:  /renderer?ausgang=sendung | wand | moderator
   Holt Befehle per Server-Sent Events und ruft die oGraf-Methoden der Grafiken auf.

3. Quiz-Steuerung für den Operator:  /  (Web-App)  und  /quiz/<befehl>  (auch für Companion)
   Ablauf: Feld wählen → Antwort einloggen → auflösen → Übersicht. Punkte und Feldzustände
   werden nach jedem Schritt in Daten/spielstand.json gespeichert (übersteht einen Neustart).

Start:
    python3 grafik_server.py [--casparcg 127.0.0.1:5250]
"""
import argparse
import json
import os
import queue
import socket
import sys
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import grist_quiz  # noqa: E402  (liegt neben diesem Skript)

GRIST = None            # Grist-Verbindung, None = nur Daten/quiz.json
ARGS = None
API_PREFIX = "/ograf/v1"
ANTWORT_TIMEOUT = 8     # s, bis der Renderer auf einen Befehl geantwortet haben muss
SSE_PING = 3            # s zwischen Lebenszeichen an die Renderer-Seiten

GRAFIK_FELDER = "io.github.thommitechnik2.quiz.felder"
GRAFIK_ANTWORTEN = "io.github.thommitechnik2.quiz.antworten"
GRAFIK_MODERATOR = "io.github.thommitechnik2.quiz.moderator"
ANZAHL_FELDER = 12
BUCHSTABEN = ("A", "B", "C")
LAYER = 1               # jede Ausgabe hat eine Grafik zur Zeit


# =============================================================================
# 1. oGraf-Server
# =============================================================================
class ServerFehler(Exception):
    def __init__(self, code, meldung):
        super().__init__(meldung)
        self.code, self.meldung = code, meldung


class Renderer:
    """Ein Ausgang. Verbindung zu seinen Renderer-Seiten per SSE, Antworten kommen per POST zurück."""

    def __init__(self, rid, name, breite, hoehe):
        self.id, self.name, self.breite, self.hoehe = rid, name, breite, hoehe
        self.verbindungen = {}         # verbindung_id -> queue.Queue
        self.quellen = {}              # verbindung_id -> «casparcg», «vorschau» … (aus ?quelle=)
        self.antworten = {}            # befehl_id -> (Event, [Antwort], [Anzahl «unbekannt»], Anzahl Empfänger)
        self.instanzen = {}            # instance_id -> {"graphicId", "layer"}
        # Was gerade pro Layer geladen und sichtbar ist. Eine Seite, die später verbindet
        # (CasparCG-Neustart, Browser neu geladen), bekommt damit sofort den aktuellen Stand.
        self.stand = {}                # layer -> {"load": befehl, "schritt": int | None}
        self.lock = threading.Lock()

    def wiederherstellen_befehle(self):
        with self.lock:
            return [{"typ": "wiederherstellen", "id": uuid.uuid4().hex, "layer": layer,
                     "load": dict(st["load"]), "schritt": st["schritt"]}
                    for layer, st in sorted(self.stand.items())]

    def verbunden(self):
        return bool(self.verbindungen)

    def verbunden_mit(self, quelle):
        with self.lock:
            return any(q == quelle for q in self.quellen.values())

    def senden(self, befehl):
        if not self.verbindungen:
            raise ServerFehler(503, f"{self.name}: kein Renderer verbunden")
        befehl["id"] = uuid.uuid4().hex
        ev, ablage = threading.Event(), []
        with self.lock:
            self.antworten[befehl["id"]] = (ev, ablage, [0], len(self.verbindungen))
            for q in self.verbindungen.values():
                q.put(befehl)
        if not ev.wait(ANTWORT_TIMEOUT):
            with self.lock:
                self.antworten.pop(befehl["id"], None)
            raise ServerFehler(504, f"{self.name}: Renderer antwortet nicht")
        with self.lock:
            self.antworten.pop(befehl["id"], None)
        if ablage[0].get("fehler") == "GraphicInstance in keinem Renderer vorhanden":
            raise ServerFehler(404, ablage[0]["fehler"])
        return ablage[0]

    def antwort(self, befehl_id, daten):
        with self.lock:
            eintrag = self.antworten.get(befehl_id)
        if not eintrag:
            return
        ev, ablage, unbekannt, empfaenger = eintrag
        if daten.get("unbekannt"):
            unbekannt[0] += 1
            if unbekannt[0] >= empfaenger and not ablage:
                ablage.append({"fehler": "GraphicInstance in keinem Renderer vorhanden"})
                ev.set()
            return
        if not ablage:   # mehrere Seiten (CasparCG und Vorschau): die erste gültige Antwort zählt
            ablage.append(daten)
            ev.set()


RENDERER = {}           # id -> Renderer, in main() angelegt


class GrafikHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        art = sys.exc_info()[0]
        if art and issubclass(art, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


def grafiken():
    """Alle *.ograf.json unter dem Komponenten-Ordner (eine Ebene tief)."""
    out = {}
    basis = ARGS.komponenten
    for name in sorted(os.listdir(basis)):
        ordner = os.path.join(basis, name)
        if not os.path.isdir(ordner) or name.startswith(("_", ".")):
            continue
        for f in os.listdir(ordner):
            if f.endswith(".ograf.json") and not f.startswith("."):
                try:
                    with open(os.path.join(ordner, f), encoding="utf-8") as fh:
                        m = json.load(fh)
                    out[m["id"]] = {"manifest": m, "ordner": name, "datei": f}
                except (OSError, ValueError, KeyError) as e:
                    print(f"Manifest {name}/{f} ungültig: {e}", file=sys.stderr)
    return out


def render_target(wert):
    if isinstance(wert, str):
        wert = json.loads(wert)
    if not isinstance(wert, dict) or not isinstance(wert.get("layer"), int):
        raise ServerFehler(404, 'RenderTarget unbekannt: erwartet {"layer": <Zahl>}')
    return wert


def ograf_api(methode, pfad, query, body):
    """Gibt (status, json) zurück."""
    teile = [urllib.parse.unquote(t) for t in pfad.strip("/").split("/") if t]
    if methode == "GET" and not teile:
        return 200, {"name": "Grafik-Server Quiz", "description": "Teilmenge der OGraf Server API v1",
                     "author": {"name": "ThommiTechnik2"}}
    if teile[:1] == ["graphics"]:
        g = grafiken()
        if methode == "GET" and len(teile) == 1:
            return 200, {"graphics": [{"id": k, "version": v["manifest"].get("version"),
                                       "name": v["manifest"].get("name"),
                                       "description": v["manifest"].get("description")} for k, v in g.items()]}
        if methode == "GET" and len(teile) == 2:
            if teile[1] not in g:
                raise ServerFehler(404, f"Grafik {teile[1]} nicht gefunden")
            return 200, {"graphic": {"id": teile[1]}, "manifest": g[teile[1]]["manifest"]}
        raise ServerFehler(405, "Nicht unterstützt")
    if teile[:1] == ["renderers"]:
        if methode == "GET" and len(teile) == 1:
            return 200, {"renderers": [{"id": r.id, "name": r.name} for r in RENDERER.values()]}
        R = RENDERER.get(teile[1]) if len(teile) > 1 else None
        if not R:
            raise ServerFehler(404, "Renderer nicht gefunden")
        info = {"id": R.id, "name": R.name, "description": f"{R.name}, {R.breite}×{R.hoehe}",
                "status": {"connected": R.verbunden()},
                "renderTargetSchema": {"type": "object",
                                       "properties": {"layer": {"type": "integer", "minimum": 0, "maximum": 9}},
                                       "required": ["layer"]}}
        if methode == "GET" and len(teile) == 2:
            return 200, {"renderer": info}
        if methode == "GET" and teile[2:] == ["target"]:
            rt = render_target(query.get("renderTarget"))
            inst = [{"graphicInstanceId": i, "graphic": {"id": v["graphicId"]}}
                    for i, v in R.instanzen.items() if v["layer"] == rt["layer"]]
            return 200, {"renderTarget": rt, "name": f"Layer {rt['layer']}", "graphicInstances": inst}
        if teile[2:4] == ["target", "graphicInstance"]:
            aktion = teile[4] if len(teile) > 4 else None
            rt = render_target(body.get("renderTarget"))
            if aktion == "load" and methode == "POST":
                g = grafiken()
                gid = body.get("graphicId")
                if gid not in g:
                    raise ServerFehler(404, f"Grafik {gid} nicht gefunden")
                params = body.get("params") or {}
                if "data" not in params:
                    raise ServerFehler(400, "params.data fehlt")
                iid = f"{gid}-{uuid.uuid4().hex[:8]}"
                main = f"/grafiken/{urllib.parse.quote(g[gid]['ordner'])}/{g[gid]['manifest']['main']}"
                befehl = {"typ": "load", "layer": rt["layer"], "graphicId": gid, "instanceId": iid, "main": main,
                          "breite": R.breite, "hoehe": R.hoehe,
                          "version": g[gid]["manifest"].get("version", ""), "data": params["data"]}
                a = R.senden(dict(befehl))
                if a.get("fehler"):
                    raise ServerFehler(550, a["fehler"])
                for i in [i for i, v in R.instanzen.items() if v["layer"] == rt["layer"]]:
                    R.instanzen.pop(i, None)
                R.instanzen[iid] = {"graphicId": gid, "layer": rt["layer"]}
                with R.lock:
                    R.stand[rt["layer"]] = {"load": befehl, "schritt": None}
                return 200, {"graphicInstanceId": iid, **(a.get("ergebnis") or {"statusCode": 200})}
            if aktion == "clear" and methode == "PUT":
                a = R.senden({"typ": "clear", "layer": rt["layer"]}) if R.verbunden() else {}
                for i in [i for i, v in R.instanzen.items() if v["layer"] == rt["layer"]]:
                    R.instanzen.pop(i, None)
                with R.lock:
                    R.stand.pop(rt["layer"], None)
                return 200, {"graphicInstances": a.get("entfernt", [])}
            methoden = {"playAction": "playAction", "stopAction": "stopAction", "updateAction": "updateAction"}
            if methode == "POST" and (aktion in methoden or aktion == "customActions"):
                iid = body.get("graphicInstanceId")
                if iid not in R.instanzen or R.instanzen[iid]["layer"] != rt["layer"]:
                    raise ServerFehler(404, "GraphicInstance nicht gefunden")
                if aktion == "customActions":
                    params = {"id": teile[5], "payload": body.get("payload"),
                              "skipAnimation": body.get("skipAnimation", False)}
                    m = "customAction"
                else:
                    params, m = body.get("params") or {}, methoden[aktion]
                if m == "stopAction" and not R.verbunden():
                    with R.lock:
                        st = R.stand.get(rt["layer"])
                        if st and st["load"]["instanceId"] == iid:
                            st["schritt"] = None
                    return 200, {"graphicInstanceId": iid, "statusCode": 200,
                                 "statusMessage": "Kein Renderer verbunden, Stand zurückgesetzt"}
                a = R.senden({"typ": "aktion", "instanceId": iid, "methode": m, "params": params})
                if a.get("fehler"):
                    raise ServerFehler(550, a["fehler"])
                erg = a.get("ergebnis") or {"statusCode": 200}
                with R.lock:
                    st = R.stand.get(rt["layer"])
                    if st and st["load"]["instanceId"] == iid:
                        if m == "playAction":
                            st["schritt"] = erg.get("currentStep")
                        elif m == "stopAction":
                            st["schritt"] = None
                        elif m == "updateAction" and "data" in params:
                            st["load"]["data"] = {**st["load"]["data"], **params["data"]}
                return 200, {"graphicInstanceId": iid, **erg}
    raise ServerFehler(404, "Unbekannter Pfad")


def api(methode, ausgang, aktion, body):
    """Kurzform für den Quiz-Controller: oGraf-Server-API im selben Prozess."""
    return ograf_api(methode, f"/renderers/{ausgang}/target/graphicInstance/{aktion}", {},
                     {"renderTarget": {"layer": LAYER}, **body})[1]


# =============================================================================
# 2. Quiz
# =============================================================================
def json_lesen(pfad, standard):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return standard


def json_schreiben(pfad, daten):
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, pfad)        # atomar: nie eine halbe Datei


def leerer_spielstand():
    return {
        "sendung": None,         # ID der aktiven Sendung
        "status": {},            # sendung -> feld (str) -> {"status", "team", "antwort"}
        "punkte": [0, 0],
        "dran": 0,               # Team 0 oder 1
        "aktiv": None,           # gewähltes Feld 1–12
        "hervor": None,          # Feld 1–12, das auf Wand und Sendebild aufleuchtet (Vorstellen)
        "aufgedeckt": 0,         # so viele Antworten sind auf dem Sendebild lesbar (0–3)
        "eingeloggt": None,      # "A" | "B" | "C"
        "aufgeloest": False,
        "wand": "aus",           # Wand: aus | logo (Ruhebild) | felder
        "sendebild": "aus",      # aus | felder | antworten
        "moderator": True,       # Moderationsmonitor (läuft normalerweise immer)
    }


class Quiz:
    def __init__(self):
        self.lock = threading.RLock()
        self.daten = {"sendungen": [], "fragen": []}
        self.design = {}
        self.meldung = ""
        self.warnungen = []
        self.quelle, self.datenstand = "Datei", ""
        self.sp = leerer_spielstand()
        # Was der Controller auf den Ausgängen geladen hat
        self.ausgabe = {a: {"instanz": None, "grafik": None, "sichtbar": False, "daten": None} for a in RENDERER}

    # ---------- Daten ----------
    def daten_laden(self):
        with self.lock:
            roh = json_lesen(ARGS.quiz, None)
            if roh is None:            # noch nie aus Grist geholt: mit den Beispieldaten starten
                roh = json_lesen(ARGS.beispiel, None)
            if roh is None:
                raise ServerFehler(500, f"Quizdaten nicht gefunden: {ARGS.quiz}")
            self.quelle = roh.get("_quelle") or "Datei"
            self.datenstand = roh.get("_stand") or ""
            self.daten = {"punkteRichtig": int(roh.get("punkteRichtig") or 100),
                          "sendungen": [s for s in roh.get("sendungen", []) if s.get("id")],
                          "fragen": roh.get("fragen", [])}
            self.design = {k: v for k, v in json_lesen(ARGS.design, {}).items() if not k.startswith("_")}
            gespeichert = json_lesen(ARGS.spielstand, None)
            if gespeichert and self.sp == leerer_spielstand():
                self.sp = {**leerer_spielstand(), **gespeichert}
                if isinstance(self.sp["wand"], bool):      # alter Spielstand: Wand war ein/aus
                    self.sp["wand"] = "felder" if self.sp["wand"] else "aus"
            ids = [s["id"] for s in self.daten["sendungen"]]
            if self.sp["sendung"] not in ids:
                self.sp["sendung"] = ids[0] if ids else None
            self.meldung = self._pruefen()
            return self.zustand()

    def _pruefen(self):
        """Hinweise zur aktiven Sendung: fehlende/doppelte Felder, Lösung fehlt, nicht geprüft."""
        return "; ".join(grist_quiz.sendung_pruefen(self.daten["fragen"], self.sp["sendung"]))

    def sendung(self):
        return next((s for s in self.daten["sendungen"] if s["id"] == self.sp["sendung"]), None)

    def teams(self):
        s = self.sendung() or {}
        t = (s.get("teams") or []) + [{}, {}]
        return [{"name": t[i].get("name") or f"Team {i + 1}", "prominent": t[i].get("prominent", ""),
                 "foto": self._foto_url(t[i].get("foto", "")), "farbe": t[i].get("farbe", ""), "index": i}
                for i in range(2)]

    @staticmethod
    def _foto_url(foto):
        if not foto or foto.startswith(("http://", "https://", "/")):
            return foto
        return "/daten/fotos/" + urllib.parse.quote(foto)

    def frage(self, nr):
        for f in self.daten["fragen"]:
            if f.get("sendung") == self.sp["sendung"] and f.get("feld") and int(f["feld"]) == nr:
                return f
        return None

    def _status(self):
        return self.sp["status"].setdefault(self.sp["sendung"] or "", {})

    # ---------- Daten für die Grafiken ----------
    # Kein None in diesen Daten: OGraf-Schemas kennen kein null. -1, 0 bzw. "" heisst «keins».
    def _felder_daten(self, ausgang):
        teams = self.teams()
        status = self._status()
        felder = []
        for nr in range(1, ANZAHL_FELDER + 1):
            f = self.frage(nr)
            st = status.get(str(nr)) or {}
            zustand = st.get("status", "offen")
            # Das gewählte Feld bleibt «offen», bis die Übersicht kommt – dort läuft dann die Animation
            if self.sp["aktiv"] == nr:
                zustand = "offen"
            eintrag = {"nr": nr, "kategorie": (f or {}).get("kategorie", ""), "status": zustand}
            if zustand in ("richtig", "falsch") and st.get("team") in (0, 1):
                t = teams[st["team"]]
                eintrag["team"] = {"index": t["index"], "farbe": t["farbe"]}
                if zustand == "richtig":
                    eintrag["foto"] = t["foto"]
                    eintrag["punkte"] = st.get("punkte", self.daten["punkteRichtig"])
            felder.append(eintrag)
        gross = self.sp["aktiv"] - 1 if ausgang in ("wand", "sendung") and self.sp["aktiv"] else -1
        hervor = self.sp.get("hervor")
        hervor = hervor - 1 if hervor and not self.sp["aktiv"] else -1
        # logo immer mitschicken: updateAction ändert nur mitgeschickte Werte, das Ruhebild bliebe sonst stehen
        return {"ausgang": ausgang, "felder": felder, "logo": False, "gross": gross, "hervor": hervor, "design": self.design}

    def _moderator_daten(self):
        teams = self.teams()
        aktiv = self.sp["aktiv"]
        f = (self.frage(aktiv) or {}) if aktiv else {}
        felder = self._felder_daten("moderator")["felder"]
        status = self._status()
        for e in felder:      # der Monitor zeigt den echten Zustand, auch beim gewählten Feld
            st = status.get(str(e["nr"])) or {}
            if st.get("status") and e["kategorie"]:
                e["status"] = st["status"]
                if st.get("team") in (0, 1):
                    e["team"] = {"index": st["team"], "farbe": teams[st["team"]]["farbe"]}
        ergebnis = (status.get(str(aktiv)) or {}).get("status") if aktiv and self.sp["aufgeloest"] else None
        return {"teams": [{"name": t["name"], "prominent": t["prominent"], "index": t["index"], "farbe": t["farbe"],
                           "punkte": self.sp["punkte"][i], "dran": self.sp["dran"] == i} for i, t in enumerate(teams)],
                "felder": felder,
                "offen": sum(1 for e in felder if e["kategorie"] and e["status"] == "offen"),
                "feld": aktiv or 0, "kategorie": f.get("kategorie", ""), "frage": f.get("frage", ""),
                "antworten": {b: f.get(b, "") for b in BUCHSTABEN},
                "richtig": str(f.get("richtig") or "").upper(),
                "eingeloggt": self.sp["eingeloggt"] or "", "ergebnis": ergebnis or "",
                "punkteRichtig": self.daten["punkteRichtig"], "design": self.design}

    def _antworten_daten(self):
        f = self.frage(self.sp["aktiv"]) or {}
        t = self.teams()[self.sp["dran"]]
        return {"kategorie": f.get("kategorie", ""), "frage": f.get("frage", ""),
                "antworten": {b: f.get(b, "") for b in BUCHSTABEN},
                "team": {"name": t["name"], "index": t["index"], "farbe": t["farbe"]},
                "aufgedeckt": self.sp.get("aufgedeckt", len(BUCHSTABEN)),
                "eingeloggt": self.sp["eingeloggt"] or "",
                "richtig": str(f.get("richtig") or "").upper() if self.sp["aufgeloest"] else "",
                "design": self.design}

    # ---------- Ausgänge ----------
    def _zeigen(self, ausgang, grafik, daten, skip=False):
        a = self.ausgabe[ausgang]
        try:
            if a["sichtbar"] and a["grafik"] == grafik:
                if a["daten"] != daten:
                    api("POST", ausgang, "updateAction",
                        {"graphicInstanceId": a["instanz"], "params": {"data": daten, "skipAnimation": skip}})
                    a["daten"] = daten
                return
            if a["sichtbar"]:
                self._ausblenden(ausgang)
            r = api("POST", ausgang, "load", {"graphicId": grafik, "params": {"data": daten}})
            a.update(instanz=r["graphicInstanceId"], grafik=grafik, daten=daten, sichtbar=True)
            api("POST", ausgang, "playAction",
                {"graphicInstanceId": a["instanz"], "params": {"goto": 0, "skipAnimation": skip}})
        except ServerFehler as e:
            if e.code == 504 and a["instanz"]:
                # Die Seite ist da, aber langsam (z. B. unsichtbar und gedrosselt). Der Befehl ist
                # unterwegs und wird ausgeführt – den Stand NICHT verwerfen, sonst würde die Grafik
                # beim nächsten Schritt neu geladen.
                self.warnungen.append(f"{e.meldung} (langsam – Seite im Hintergrund?)")
                return
            # Ausgang nicht erreichbar: der Ablauf geht trotzdem weiter. Verbindet die Seite wieder,
            # baut ausgang_herstellen() den Stand neu auf.
            a.update(instanz=None, grafik=None, sichtbar=False, daten=None)
            self.warnungen.append(e.meldung)

    def _ausblenden(self, ausgang):
        a = self.ausgabe[ausgang]
        if a["sichtbar"] and a["instanz"]:
            try:
                api("POST", ausgang, "stopAction", {"graphicInstanceId": a["instanz"], "params": {}})
            except ServerFehler as e:
                self.warnungen.append(e.meldung)
        a["sichtbar"] = False

    def _wand(self, skip=False):
        w = self.sp["wand"]
        if w in (True, "felder"):
            self._zeigen("wand", GRAFIK_FELDER, self._felder_daten("wand"), skip)
        elif w == "logo":
            # dieselbe Grafik, damit der Aufbau Logo → Felder darin animiert werden kann
            self._zeigen("wand", GRAFIK_FELDER, {**self._felder_daten("wand"), "logo": True, "gross": -1, "hervor": -1}, skip)
        else:
            self._ausblenden("wand")

    def _sendebild(self, skip=False):
        was = self.sp["sendebild"]
        if was == "felder":
            self._zeigen("sendung", GRAFIK_FELDER, self._felder_daten("sendung"), skip)
        elif was == "antworten" and self.sp["aktiv"]:
            self._zeigen("sendung", GRAFIK_ANTWORTEN, self._antworten_daten(), skip)
        else:
            self._ausblenden("sendung")

    def _moderator(self, skip=False):
        if self.sp["moderator"]:
            self._zeigen("moderator", GRAFIK_MODERATOR, self._moderator_daten(), skip)
        else:
            self._ausblenden("moderator")

    def ausgang_herstellen(self, ausgang, skip=True):
        """Den gewünschten Stand auf einem Ausgang neu aufbauen (nach Neustart, neuer Verbindung, von Hand)."""
        with self.lock:
            self.ausgabe[ausgang].update(instanz=None, grafik=None, sichtbar=False, daten=None)
            {"wand": self._wand, "sendung": self._sendebild, "moderator": self._moderator}[ausgang](skip)

    # ---------- Befehle ----------
    def _befehl(self, fn):
        with self.lock:
            self.warnungen = []
            fn()
            self._moderator()          # der Moderationsmonitor folgt jedem Schritt
            json_schreiben(ARGS.spielstand, self.sp)
            return self.zustand()

    def wand_setzen(self, was):
        if was not in ("aus", "logo", "felder"):
            raise ServerFehler(400, "Wand: aus, logo oder felder")

        def f():
            self.sp["wand"] = was
            self._wand()
        return self._befehl(f)

    def moderator_setzen(self, an):
        def f():
            self.sp["moderator"] = an
        return self._befehl(f)

    def sendebild_setzen(self, was):
        if was not in ("aus", "felder", "antworten"):
            raise ServerFehler(400, "Sendebild: aus, felder oder antworten")
        if was == "antworten" and not self.sp["aktiv"]:
            raise ServerFehler(409, "Keine Kategorie gewählt")
        if was == "felder" and self.sp["aktiv"] and self.sp["aufgeloest"]:
            # Nach dem Auflösen heisst «Felder» dasselbe wie «Übersicht»: Frage abschliessen,
            # Wand zurück, Ergebnis ins Feld, anderes Team am Zug.
            return self.uebersicht()

        def f():
            self.sp["sendebild"] = was
            self._sendebild()
        return self._befehl(f)

    def feld_waehlen(self, nr, erzwingen=False):
        if not 1 <= nr <= ANZAHL_FELDER:
            raise ServerFehler(400, f"Feld {nr} gibt es nicht")
        if not self.frage(nr):
            raise ServerFehler(409, f"Feld {nr} hat keine Frage")
        if self.sp["aktiv"] and self.sp["aufgeloest"] and self.sp["aktiv"] != nr:
            raise ServerFehler(409, "Erst «Übersicht», dann die nächste Kategorie")
        if self._status().get(str(nr)) and not erzwingen:
            raise ServerFehler(409, f"Feld {nr} ist schon gespielt")

        def f():
            if erzwingen:
                self._status().pop(str(nr), None)
            # Stehen die Felder auf Sendung, wächst dort die Kategorie (die Frage kommt mit «Antworten»).
            # Sonst geht das Sendebild gleich zu den Antworten.
            sendebild = "felder" if self.sp["sendebild"] == "felder" else "antworten"
            self.sp.update(aktiv=nr, hervor=None, aufgedeckt=0, eingeloggt=None, aufgeloest=False, sendebild=sendebild)
            self._wand()
            self._sendebild()
        return self._befehl(f)

    def hervor_setzen(self, nr):
        """Ein Feld aufleuchten lassen (Vorstellen der Kategorien), None = keins."""
        if nr is not None:
            if not 1 <= nr <= ANZAHL_FELDER:
                raise ServerFehler(400, f"Feld {nr} gibt es nicht")
            if not (self.frage(nr) or {}).get("kategorie"):
                raise ServerFehler(409, f"Feld {nr} hat keine Kategorie")
            if self.sp["aktiv"]:
                raise ServerFehler(409, "Während einer Frage nicht möglich")

        def f():
            self.sp["hervor"] = nr
            self._wand()
            self._sendebild()
        return self._befehl(f)

    def einloggen(self, b):
        b = (b or "").upper()
        if b not in BUCHSTABEN:
            raise ServerFehler(400, "Antwort A, B oder C")
        if not self.sp["aktiv"]:
            raise ServerFehler(409, "Keine Kategorie gewählt")
        if self.sp["aufgeloest"]:
            raise ServerFehler(409, "Schon aufgelöst")

        def f():
            self.sp["eingeloggt"] = b
            self.sp["aufgedeckt"] = len(BUCHSTABEN)   # spätestens jetzt sind alle Antworten zu sehen
            self._sendebild()
        return self._befehl(f)

    def aufdecken(self, anzahl=None):
        """Nächste Antwort lesbar machen (anzahl=None) oder eine feste Anzahl 0–3."""
        if not self.sp["aktiv"]:
            raise ServerFehler(409, "Keine Kategorie gewählt")
        jetzt = self.sp.get("aufgedeckt", len(BUCHSTABEN))
        neu = min(jetzt + 1, len(BUCHSTABEN)) if anzahl is None else anzahl
        if not 0 <= neu <= len(BUCHSTABEN):
            raise ServerFehler(400, "Anzahl 0 bis 3")
        if self.sp["sendebild"] != "antworten":
            raise ServerFehler(409, "Erst die Frage aufs Sendebild («Antworten»)")
        if self.sp["eingeloggt"] and neu < len(BUCHSTABEN):
            raise ServerFehler(409, "Schon eingeloggt – alle Antworten bleiben sichtbar")

        def f():
            self.sp["aufgedeckt"] = neu
            self._sendebild()
        return self._befehl(f)

    def aufloesen(self):
        if not self.sp["aktiv"]:
            raise ServerFehler(409, "Keine Kategorie gewählt")
        if not self.sp["eingeloggt"]:
            raise ServerFehler(409, "Noch nicht eingeloggt")
        if self.sp["aufgeloest"]:
            raise ServerFehler(409, "Schon aufgelöst")
        fr = self.frage(self.sp["aktiv"])
        richtig = str(fr.get("richtig", "")).upper()
        if richtig not in BUCHSTABEN:
            raise ServerFehler(409, f"Feld {self.sp['aktiv']}: in den Daten fehlt die Lösung")

        def f():
            korrekt = self.sp["eingeloggt"] == richtig
            team = self.sp["dran"]
            self._status()[str(self.sp["aktiv"])] = {"status": "richtig" if korrekt else "falsch",
                                                     "team": team, "antwort": self.sp["eingeloggt"],
                                                     "punkte": self.daten["punkteRichtig"] if korrekt else 0}
            if korrekt:
                self.sp["punkte"][team] += self.daten["punkteRichtig"]
            self.sp["aufgeloest"] = True
            self._sendebild()
        return self._befehl(f)

    def uebersicht(self):
        """Zurück zu den Feldern. Nach dem Auflösen ist das andere Team dran; ohne Auflösen = Abbruch."""
        def f():
            if self.sp["aktiv"] and self.sp["aufgeloest"]:
                self.sp["dran"] = 1 - self.sp["dran"]
            self.sp.update(aktiv=None, hervor=None, eingeloggt=None, aufgeloest=False, sendebild="felder")
            self._wand()
            self._sendebild()
        return self._befehl(f)

    def dran_setzen(self, team):
        if team not in (0, 1):
            raise ServerFehler(400, "Team 1 oder 2")
        if self.sp["aktiv"]:
            raise ServerFehler(409, "Während einer Frage nicht änderbar")

        def f():
            self.sp["dran"] = team
        return self._befehl(f)

    def punkte_korrigieren(self, team, delta):
        if team not in (0, 1):
            raise ServerFehler(400, "Team 1 oder 2")

        def f():
            self.sp["punkte"][team] += delta
        return self._befehl(f)

    def feld_zuruecksetzen(self, nr):
        """Korrektur: Feld wieder offen, Punkte einer richtigen Antwort werden abgezogen."""
        if self.sp["aktiv"] == nr:
            raise ServerFehler(409, "Feld ist gerade gewählt")

        def f():
            st = self._status().pop(str(nr), None)
            if st and st.get("status") == "richtig" and st.get("team") in (0, 1):
                self.sp["punkte"][st["team"]] -= st.get("punkte", self.daten["punkteRichtig"])
            self._wand()
            self._sendebild()
        return self._befehl(f)

    def sendung_waehlen(self, sid):
        if sid not in [s["id"] for s in self.daten["sendungen"]]:
            raise ServerFehler(404, f"Sendung {sid} nicht gefunden")
        if self.sp["aktiv"]:
            raise ServerFehler(409, "Erst die laufende Frage abschliessen")

        def f():
            self.sp["sendung"] = sid
            self.sp["hervor"] = None
            self.meldung = self._pruefen()
            self._wand()
            self._sendebild()
        return self._befehl(f)

    def neues_spiel(self):
        """Punkte und Felder der aktiven Sendung auf null. Ausgänge bleiben, wie sie sind."""
        def f():
            self.sp["status"][self.sp["sendung"] or ""] = {}
            self.sp.update(punkte=[0, 0], dran=0, aktiv=None, hervor=None, eingeloggt=None, aufgeloest=False)
            if self.sp["sendebild"] == "antworten":
                self.sp["sendebild"] = "felder"
            self._wand()
            self._sendebild()
        return self._befehl(f)

    def grist_holen(self):
        """Grist → quiz.json. Gibt eine Warnung zurück oder None. Ohne Grist: nichts zu tun."""
        if not GRIST:
            return None
        try:
            n = grist_quiz.holen(GRIST, ARGS.quiz, ARGS.fotos)
            print(f"Grist: {n['sendungen']} Sendungen, {n['fragen']} Fragen geholt")
            return None
        except (grist_quiz.GristFehler, OSError, ValueError) as e:
            return f"Grist: {e} – es gelten die zuletzt geholten Daten"

    def neu_laden(self):
        if self.sp["aktiv"]:
            raise ServerFehler(409, "Erst die laufende Frage abschliessen, dann neu laden")

        def f():
            w = self.grist_holen()
            if w:
                self.warnungen.append(w)
            self.daten_laden()
            self._wand()
            self._sendebild()
        return self._befehl(f)

    def neu_aufbauen(self):
        def f():
            for a in RENDERER:
                self.ausgang_herstellen(a, skip=False)
        return self._befehl(f)

    def leeren(self):
        def f():
            for a in RENDERER:
                try:
                    api("PUT", a, "clear", {})
                except ServerFehler as e:
                    self.warnungen.append(e.meldung)
                self.ausgabe[a].update(instanz=None, grafik=None, sichtbar=False, daten=None)
            self.sp.update(wand="aus", sendebild="aus", moderator=False)
        return self._befehl(f)

    # ---------- Zustand für den Controller ----------
    def zustand(self):
        teams = self.teams()
        status = self._status()
        aktiv = self.sp["aktiv"]
        fr = self.frage(aktiv) if aktiv else None
        ergebnis = None
        if aktiv and self.sp["aufgeloest"]:
            ergebnis = (status.get(str(aktiv)) or {}).get("status")
        return {
            "sendungen": [{"id": s["id"], "name": s.get("name") or s["id"], "datum": s.get("datum", "")}
                          for s in self.daten["sendungen"]],
            "sendung": self.sp["sendung"],
            "teams": [{**t, "punkte": self.sp["punkte"][i], "dran": self.sp["dran"] == i}
                      for i, t in enumerate(teams)],
            "felder": [{"nr": nr, "kategorie": (self.frage(nr) or {}).get("kategorie", ""),
                        **(status.get(str(nr)) or {"status": "offen"})} for nr in range(1, ANZAHL_FELDER + 1)],
            "aktiv": aktiv,
            "hervor": self.sp.get("hervor"),
            "frage": {k: fr.get(k, "") for k in ("kategorie", "frage", "A", "B", "C", "richtig")} if fr else None,
            "aufgedeckt": self.sp.get("aufgedeckt", len(BUCHSTABEN)),
            "eingeloggt": self.sp["eingeloggt"],
            "aufgeloest": self.sp["aufgeloest"],
            "ergebnis": ergebnis,
            "wand": {True: "felder", False: "aus"}.get(self.sp["wand"], self.sp["wand"]),
            "sendebild": self.sp["sendebild"],
            "moderator": self.sp["moderator"],
            "punkteRichtig": self.daten["punkteRichtig"],
            "renderer": {a: {"verbunden": r.verbunden(), "casparcg": r.verbunden_mit("casparcg"),
                             "name": r.name} for a, r in RENDERER.items()},
            "casparcg": [c.zustand() for c in CASPAR],
            "meldung": self.meldung,
            "warnungen": self.warnungen,
            "daten": {"quelle": self.quelle, "stand": self.datenstand, "grist": bool(GRIST)},
        }


QUIZ = None


# =============================================================================
# 3. CasparCG-Wächter (je Ausgang einer)
# CasparCG ist hier nur der «Browser mit Ausgang»: sein HTML-Producer spielt die Renderer-Seite.
# An CasparCG geht nur «PLAY <Kanal-Layer> [HTML] <Renderer-Adresse>» – beim Start, nach einem
# Neustart von CasparCG und wenn die Seite nicht (mehr) verbunden ist.
# =============================================================================
class CasparWaechter:
    PRUEF_INTERVALL = 5
    WARTEN_AUF_SEITE = 15
    MIN_ABSTAND_NEU = 30

    def __init__(self, adresse, kanal, ausgang, url_basis):
        host, _, port = adresse.partition(":")
        self.host, self.port = host or "127.0.0.1", int(port or 5250)
        self.kanal = kanal                       # «1-10» = Kanal 1, Layer 10
        self.ausgang = ausgang
        self.url_basis = url_basis.rstrip("/")
        self.sock, self.puffer = None, b""
        self.lock = threading.Lock()
        self.verbunden, self.version, self.meldung = False, None, "startet …"
        self.letztes_play = 0
        self.protokoll = []

    def _log(self, text):
        print(f"CasparCG {self.ausgang}: {text}")
        self.protokoll = (self.protokoll + [f"{time.strftime('%H:%M:%S')} {text}"])[-8:]

    def _zeile(self):
        while b"\r\n" not in self.puffer:
            teil = self.sock.recv(4096)
            if not teil:
                raise ConnectionError("Verbindung von CasparCG geschlossen")
            self.puffer += teil
        zeile, self.puffer = self.puffer.split(b"\r\n", 1)
        return zeile.decode("utf-8", "replace")

    def befehl(self, text):
        with self.lock:
            if not self.sock:
                raise ConnectionError("nicht verbunden")
            self.sock.sendall((text + "\r\n").encode("utf-8"))
            erste = self._zeile()
            code = int(erste[:3]) if erste[:3].isdigit() else 0
            daten = []
            if code == 201:
                daten.append(self._zeile())
            elif code == 200:
                while True:
                    z = self._zeile()
                    if z == "":
                        break
                    daten.append(z)
            return code, [erste] + daten

    def _verbinden(self):
        s = socket.create_connection((self.host, self.port), timeout=5)
        s.settimeout(10)
        self.sock, self.puffer = s, b""
        code, z = self.befehl("VERSION")
        self.version = z[1] if code == 201 and len(z) > 1 else None
        self.verbunden = True
        self._log(f"verbunden mit {self.host}:{self.port}" + (f" (Version {self.version})" if self.version else ""))

    def _trennen(self, grund):
        if self.verbunden:
            self._log(f"Verbindung weg: {grund}")
        self.verbunden = False
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        self.sock = None

    def url(self):
        return f"{self.url_basis}/renderer?ausgang={self.ausgang}&quelle=casparcg"

    def seite_laden(self, grund):
        code, z = self.befehl(f'PLAY {self.kanal} [HTML] "{self.url()}"')
        self.letztes_play = time.time()
        if code in (200, 201, 202):
            self._log(f"Kanal {self.kanal}: Renderer geladen ({grund})")
        else:
            self._log(f"Kanal {self.kanal}: PLAY abgelehnt – {z[0]}")
            self.meldung = f"PLAY auf {self.kanal} abgelehnt: {z[0]}"

    def schleife(self):
        R = RENDERER[self.ausgang]
        while True:
            try:
                if not self.verbunden:
                    self._verbinden()
                    self.seite_laden("Start bzw. CasparCG neu gestartet")
                    self.meldung = ""
                else:
                    self.befehl("VERSION")
                if not R.verbunden_mit("casparcg"):
                    if time.time() - self.letztes_play > max(self.WARTEN_AUF_SEITE, self.MIN_ABSTAND_NEU):
                        self.seite_laden("Seite war nicht verbunden")
                    self.meldung = "warte auf die Renderer-Seite in CasparCG …"
                else:
                    self.meldung = ""
            except (OSError, ConnectionError, ValueError) as e:
                self._trennen(e)
                self.meldung = f"CasparCG nicht erreichbar ({self.host}:{self.port})"
            time.sleep(self.PRUEF_INTERVALL)

    def zustand(self):
        return {"ausgang": self.ausgang, "verbunden": self.verbunden, "version": self.version,
                "meldung": self.meldung, "adresse": f"{self.host}:{self.port}", "kanal": self.kanal,
                "protokoll": self.protokoll, "seite_verbunden": RENDERER[self.ausgang].verbunden_mit("casparcg")}


CASPAR = []


# =============================================================================
# 4. HTTP
# =============================================================================
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "QuizGrafikServer/1.0"

    def log_message(self, fmt, *a):
        if ARGS.log:
            sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % a))

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, PUT, POST, HEAD, OPTIONS, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept")
        self.send_header("Access-Control-Max-Age", "3600")

    def _json(self, code, daten):
        body = json.dumps(daten, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _fehler(self, code, meldung):
        self._json(code, {"type": "about:blank", "title": meldung, "status": code})

    def _datei(self, pfad):
        typen = {".html": "text/html; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".webp": "image/webp", ".woff2": "font/woff2", ".woff": "font/woff", ".otf": "font/otf",
                 ".ttf": "font/ttf", ".css": "text/css"}
        try:
            with open(pfad, "rb") as f:
                body = f.read()
        except OSError:
            return self._fehler(404, "Datei nicht gefunden")
        self.send_response(200)
        self.send_header("Content-Type", typen.get(os.path.splitext(pfad)[1].lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _datei_in(self, basis, rel):
        ziel = os.path.realpath(os.path.join(basis, rel))
        if not ziel.startswith(os.path.realpath(basis) + os.sep):
            return self._fehler(403, "Verboten")
        return self._datei(ziel)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n))
        except ValueError:
            raise ServerFehler(400, "Ungültiges JSON")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def _route(self, methode):
        url = urllib.parse.urlsplit(self.path)
        pfad = url.path
        query = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            if pfad == API_PREFIX or pfad.startswith(API_PREFIX + "/"):
                body = self._body() if methode in ("POST", "PUT") else {}
                code, daten = ograf_api(methode, pfad[len(API_PREFIX):], query, body)
                return self._json(code, daten)
            if pfad == "/renderer" and methode == "GET":
                return self._datei(os.path.join(HIER, "renderer.html"))
            if pfad == "/renderer/ereignisse" and methode == "GET":
                R = RENDERER.get(query.get("ausgang") or "sendung")
                if not R:
                    raise ServerFehler(404, "Ausgang unbekannt (sendung, wand oder moderator)")
                return self._sse(R, (query.get("quelle") or "")[:30])
            if pfad.startswith("/renderer/antwort/") and methode == "POST":
                _, _, ausgang, bid = pfad.strip("/").split("/")
                if ausgang in RENDERER:
                    RENDERER[ausgang].antwort(bid, self._body())
                return self._json(200, {"ok": True})
            if pfad.startswith("/grafiken/") and methode == "GET":
                return self._datei_in(ARGS.komponenten, urllib.parse.unquote(pfad[len("/grafiken/"):]))
            if pfad.startswith("/daten/fotos/") and methode == "GET":
                return self._datei_in(ARGS.fotos, urllib.parse.unquote(pfad[len("/daten/fotos/"):]))
            if pfad in ("/", "/controller") and methode == "GET":
                return self._datei(os.path.join(HIER, "controller.html"))
            if pfad.startswith("/quiz/"):
                return self._json(200, self._steuerung(pfad[len("/quiz/"):], query))
            return self._fehler(404, "Nicht gefunden")
        except ServerFehler as e:
            return self._fehler(e.code, e.meldung)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _steuerung(self, befehl, query):
        """Befehle für den Controller und Companion (GET oder POST, gleiche Wirkung)."""
        q = QUIZ
        t = [urllib.parse.unquote(x) for x in befehl.strip("/").split("/")]
        b, arg = t[0], (t[1] if len(t) > 1 else None)

        def zahl(x):
            return int(x) if x is not None and x.lstrip("-").isdigit() else None

        if b in ("status", "zustand"):
            with q.lock:
                return q.zustand()
        if b == "feld" and zahl(arg):
            if len(t) > 2 and t[2] == "zuruecksetzen":
                return q.feld_zuruecksetzen(zahl(arg))
            return q.feld_waehlen(zahl(arg), erzwingen=query.get("erzwingen") == "1")
        if b == "hervor" and (zahl(arg) or arg == "aus"):
            return q.hervor_setzen(zahl(arg) if arg != "aus" else None)
        if b == "aufdecken":
            return q.aufdecken(zahl(arg) if arg not in (None, "weiter") else None)
        if b == "einloggen":
            return q.einloggen(arg)
        if b == "aufloesen":
            return q.aufloesen()
        if b in ("uebersicht", "abbrechen"):
            return q.uebersicht()
        if b == "wand" and arg in ("ein", "aus", "logo", "felder"):
            return q.wand_setzen("felder" if arg == "ein" else arg)
        if b == "moderator" and arg in ("ein", "aus"):
            return q.moderator_setzen(arg == "ein")
        if b == "sendebild" and arg:
            return q.sendebild_setzen(arg)
        if b == "dran" and zahl(arg) in (1, 2):
            return q.dran_setzen(zahl(arg) - 1)
        if b == "punkte" and zahl(arg) in (1, 2) and len(t) > 2 and zahl(t[2]) is not None:
            return q.punkte_korrigieren(zahl(arg) - 1, zahl(t[2]))
        if b == "sendung" and arg:
            return q.sendung_waehlen(arg)
        if b == "neues-spiel":
            return q.neues_spiel()
        if b == "neu-laden":
            return q.neu_laden()
        if b == "neu-aufbauen":
            return q.neu_aufbauen()
        if b == "leeren":
            return q.leeren()
        raise ServerFehler(404, f"Unbekannter Befehl: {befehl}")

    def _sse(self, R, quelle=""):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self._cors()
        self.end_headers()
        vid, q = uuid.uuid4().hex, queue.Queue()
        with R.lock:
            R.verbindungen[vid] = q
            R.quellen[vid] = quelle
            leer = not R.stand
        print(f"Renderer {R.id} verbunden{' (' + quelle + ')' if quelle else ''} ({len(R.verbindungen)})")
        if leer:
            # Nichts gemerkt (Server neu gestartet, Ausgang war weg): gewünschten Stand neu aufbauen
            threading.Thread(target=self._nachholen, args=(R.id,), daemon=True).start()
        else:
            for b in R.wiederherstellen_befehle():
                q.put(b)
        try:
            self.wfile.write(b"retry: 1000\n\n")
            self.wfile.flush()
            while True:
                try:
                    befehl = q.get(timeout=SSE_PING)
                    self.wfile.write(f"data: {json.dumps(befehl, ensure_ascii=False)}\n\n".encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with R.lock:
                R.verbindungen.pop(vid, None)
                R.quellen.pop(vid, None)
            print(f"Renderer {R.id} getrennt ({len(R.verbindungen)})")

    @staticmethod
    def _nachholen(ausgang):
        time.sleep(0.5)
        try:
            QUIZ.ausgang_herstellen(ausgang)
        except Exception as e:     # darf den Server nie stören
            print(f"Ausgang {ausgang} nicht hergestellt: {e}", file=sys.stderr)


def main():
    global ARGS, QUIZ, GRIST
    wurzel = os.path.dirname(os.path.dirname(HIER))
    daten = os.path.join(wurzel, "Daten")
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--komponenten", default=os.path.dirname(HIER), help="Ordner mit den oGraf-Grafiken")
    a.add_argument("--quiz", default=os.path.join(daten, "quiz.json"), help="Sendungen und Fragen (JSON, aus Grist geholt)")
    a.add_argument("--beispiel", default=os.path.join(daten, "beispiel.json"), help="Beispieldaten, solange es keine quiz.json gibt")
    a.add_argument("--design", default=os.path.join(daten, "design.json"), help="Design-Überschreibungen (JSON)")
    a.add_argument("--fotos", default=os.path.join(daten, "fotos"), help="Ordner mit den Fotos der Prominenten")
    a.add_argument("--spielstand", default=os.path.join(daten, "spielstand.json"), help="Gespeicherter Spielstand")
    a.add_argument("--host", default="127.0.0.1", help="0.0.0.0 = im Netz erreichbar")
    a.add_argument("--port", type=int, default=8798)
    a.add_argument("--wand", default="1600x1200", help="Auflösung der Wand, BREITExHÖHE")
    a.add_argument("--casparcg", default="", help="CasparCG (AMCP) host:port – leer = ohne CasparCG")
    a.add_argument("--caspar-sendung", default="1-10", help="CasparCG Kanal-Layer fürs Sendebild")
    a.add_argument("--caspar-wand", default="2-10", help="CasparCG Kanal-Layer für die Wand")
    a.add_argument("--caspar-moderator", default="3-10", help="CasparCG Kanal-Layer für den Moderationsmonitor")
    a.add_argument("--caspar-url", default="", help="Adresse, unter der CasparCG diesen Server erreicht")
    a.add_argument("--ohne-grist", action="store_true", help="Grist nicht abfragen, nur Daten/quiz.json")
    a.add_argument("--log", action="store_true")
    ARGS = a.parse_args()
    for k in ("komponenten", "quiz", "beispiel", "design", "fotos", "spielstand"):
        setattr(ARGS, k, os.path.abspath(getattr(ARGS, k)))
    wb, _, wh = ARGS.wand.lower().partition("x")

    RENDERER["sendung"] = Renderer("sendung", "Sendebild", 1920, 1080)
    RENDERER["wand"] = Renderer("wand", "Wand", int(wb), int(wh))
    RENDERER["moderator"] = Renderer("moderator", "Moderationsmonitor", 1920, 1080)

    GRIST = None if ARGS.ohne_grist else grist_quiz.verbindung()
    QUIZ = Quiz()
    warnung = QUIZ.grist_holen()
    if warnung:
        print(warnung, file=sys.stderr)
    try:
        QUIZ.daten_laden()
    except ServerFehler as e:
        QUIZ.meldung = e.meldung
        print(e.meldung, file=sys.stderr)

    if ARGS.casparcg:
        basis = ARGS.caspar_url or f"http://127.0.0.1:{ARGS.port}"
        for ausgang, kanal in (("sendung", ARGS.caspar_sendung), ("wand", ARGS.caspar_wand),
                               ("moderator", ARGS.caspar_moderator)):
            w = CasparWaechter(ARGS.casparcg, kanal, ausgang, basis)
            CASPAR.append(w)
            threading.Thread(target=w.schleife, daemon=True).start()

    srv = GrafikHTTPServer((ARGS.host, ARGS.port), Handler)
    basis = f"http://{'127.0.0.1' if ARGS.host in ('0.0.0.0', '') else ARGS.host}:{ARGS.port}"
    print("Grafik-Server Quiz")
    print(f"  Controller:          {basis}/")
    print(f"  Renderer Sendebild:  {basis}/renderer?ausgang=sendung   (1920×1080)")
    print(f"  Renderer Wand:       {basis}/renderer?ausgang=wand      ({wb}×{wh})")
    print(f"  Renderer Moderation: {basis}/renderer?ausgang=moderator (1920×1080, mit Lösung)")
    print(f"  oGraf-Server-API:    {basis}{API_PREFIX}/")
    print(f"  Daten:               {ARGS.quiz}" + (f"  (aus Grist {GRIST.url})" if GRIST else "  (ohne Grist)"))
    print(f"  Grafiken: {', '.join(grafiken()) or '(keine gefunden)'}")
    for w in CASPAR:
        print(f"  CasparCG {w.ausgang}:  {w.host}:{w.port}, Kanal {w.kanal}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")


if __name__ == "__main__":
    main()
