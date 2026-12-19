"""Minimaler Nachbau der Grist-REST-API – nur die Endpunkte, die grist_quiz.py nutzt. Nur für Tests.
Übernommen aus oGraf-NationaleWahlen27, ergänzt um colRef, PATCH auf Spalten und Anhänge."""
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "testschluessel"
DOCS = {}         # doc_id -> {tabelle: {"columns": {id: fields}, "rows": {rowid: fields}, "next": int}}
ANHAENGE = {}     # id -> (dateiname, bytes)
LOCK = threading.Lock()
_colref = [0]


def _neue_spalte(fields):
    _colref[0] += 1
    return {**fields, "colRef": _colref[0]}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _antwort(self, code, daten=None, roh=None):
        body = roh if roh is not None else (json.dumps(daten).encode() if daten is not None else b"")
        self.send_response(code)
        self.send_header("Content-Type", "application/octet-stream" if roh is not None else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"null")

    def _route(self, methode):
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self._antwort(401, {"error": "Unauthorized"})
        pfad = self.path.split("?")[0]
        a = re.fullmatch(r"/api/docs/[^/]+/attachments/(\d+)(/download)?", pfad)
        if a and methode == "GET":
            aid = int(a.group(1))
            if aid not in ANHAENGE:
                return self._antwort(404, {"error": "no attachment"})
            name, inhalt = ANHAENGE[aid]
            return self._antwort(200, roh=inhalt) if a.group(2) else self._antwort(200, {"fileName": name, "fileSize": len(inhalt)})
        ap = re.fullmatch(r"/api/docs/([^/]+)/apply", pfad)
        if ap and methode == "POST":
            # nur SetDisplayFormula: Formel an der Spalte vermerken (colRef -> Spalte suchen)
            with LOCK:
                d = DOCS.setdefault(ap.group(1), {})
                for akt in self._body():
                    if akt[0] != "SetDisplayFormula":
                        return self._antwort(400, {"error": f"action {akt[0]} not supported by mock"})
                    _, tab, _feld, colref, formel = akt
                    for f in d.get(tab, {}).get("columns", {}).values():
                        if f.get("colRef") == colref:
                            f["displayFormula"] = formel
            return self._antwort(200, {"actionNum": 1, "retValues": [None]})
        m = re.fullmatch(r"/api/docs/([^/]+)/tables(?:/([^/]+)(?:/(records|columns)(/delete)?)?)?", pfad)
        if not m:
            return self._antwort(404, {"error": "Not found"})
        doc, tab, art, dele = m.groups()
        with LOCK:
            d = DOCS.setdefault(doc, {})
            if tab is None:
                if methode == "GET":
                    return self._antwort(200, {"tables": [{"id": t, "fields": {}} for t in d]})
                if methode == "POST":
                    for t in self._body()["tables"]:
                        if not re.fullmatch(r"[A-Z][A-Za-z0-9_]*", t["id"]):
                            return self._antwort(400, {"error": f"bad table id {t['id']}"})
                        d[t["id"]] = {"columns": {c["id"]: _neue_spalte(c.get("fields", {})) for c in t["columns"]},
                                      "rows": {}, "next": 1}
                    return self._antwort(200, {"tables": [{"id": t} for t in d]})
            if tab not in d:
                return self._antwort(404, {"error": f"table {tab} not found"})
            t = d[tab]
            if art == "columns":
                if methode == "GET":
                    return self._antwort(200, {"columns": [{"id": c, "fields": f} for c, f in t["columns"].items()]})
                if methode == "POST":
                    for c in self._body()["columns"]:
                        t["columns"][c["id"]] = _neue_spalte(c.get("fields", {}))
                    return self._antwort(200, {"columns": []})
                if methode == "PATCH":
                    for c in self._body()["columns"]:
                        if c["id"] not in t["columns"]:
                            return self._antwort(400, {"error": f"Invalid column {c['id']}"})
                        t["columns"][c["id"]].update(c.get("fields", {}))
                    return self._antwort(200)
            if art == "records":
                if dele and methode == "POST":
                    for rid in self._body():
                        t["rows"].pop(rid, None)
                    return self._antwort(200)
                if methode == "GET":
                    return self._antwort(200, {"records": [{"id": i, "fields": {c: f.get(c) for c in t["columns"]}}
                                                           for i, f in sorted(t["rows"].items())]})
                body = self._body()
                for rec in body["records"]:
                    for c in list(rec.get("fields", {})) + list(rec.get("require", {})):
                        if c not in t["columns"]:
                            return self._antwort(400, {"error": f"Invalid column {c}"})
                if methode == "POST":
                    ids = []
                    for rec in body["records"]:
                        i = t["next"]; t["next"] += 1
                        t["rows"][i] = dict(rec.get("fields", {})); ids.append({"id": i})
                    return self._antwort(200, {"records": ids})
                if methode == "PATCH":
                    for rec in body["records"]:
                        t["rows"][rec["id"]].update(rec["fields"])
                    return self._antwort(200)
        return self._antwort(405, {"error": "method"})

    def do_GET(self): self._route("GET")
    def do_POST(self): self._route("POST")
    def do_PATCH(self): self._route("PATCH")


def starten(port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8484
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
