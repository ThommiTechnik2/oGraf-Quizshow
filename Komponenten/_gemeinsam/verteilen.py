#!/usr/bin/env python3
"""
Gemeinsame Dateien in alle oGraf-Grafiken des Quiz verteilen.

  Komponenten/_gemeinsam/fonts/ → <grafik>/fonts/          (in jede Grafik)
  Komponenten/_gemeinsam/js/    → <grafik>/gemeinsam.mjs   (in jede Grafik)

Jede oGraf-Grafik muss ein eigenständiges Paket sein (EBU OGraf), deshalb Kopien statt Verknüpfungen.
Kopiert wird nur, was fehlt oder sich geändert hat. Nichts wird gelöscht.

  python3 verteilen.py           # mit Ausgabe
  python3 verteilen.py --still   # nur Änderungen melden
"""
import filecmp, os, shutil, sys

HIER = os.path.dirname(os.path.abspath(__file__))
KOMPONENTEN = os.path.dirname(HIER)
SCHRIFT_ENDUNGEN = (".woff2", ".woff", ".otf", ".ttf")
JS_ENDUNGEN = (".mjs",)


def grafiken():
    for name in sorted(os.listdir(KOMPONENTEN)):
        pfad = os.path.join(KOMPONENTEN, name)
        if name.startswith(("_", ".")) or not os.path.isdir(pfad):
            continue
        if any(f.endswith(".ograf.json") and not f.startswith(".") for f in os.listdir(pfad)):
            yield name, pfad


def kopieren(quelle, ziel_ordner, endungen, extra=()):
    if not os.path.isdir(quelle):
        return 0
    os.makedirs(ziel_ordner, exist_ok=True)
    neu = 0
    for f in sorted(os.listdir(quelle)):
        q = os.path.join(quelle, f)
        if f.startswith(".") or not os.path.isfile(q) or not (f.lower().endswith(endungen) or f in extra):
            continue
        z = os.path.join(ziel_ordner, f)
        if os.path.exists(z) and filecmp.cmp(q, z, shallow=False):
            continue
        shutil.copyfile(q, z)
        neu += 1
    return neu


def main():
    still = "--still" in sys.argv
    fonts = os.path.join(HIER, "fonts")
    js = os.path.join(HIER, "js")
    summe = 0
    for name, pfad in grafiken():
        n = kopieren(fonts, os.path.join(pfad, "fonts"), SCHRIFT_ENDUNGEN, extra=("fonts.json",))
        j = kopieren(js, pfad, JS_ENDUNGEN)
        summe += n + j
        if n or j or not still:
            teile = [f"{n} Schriftdatei(en)" if n else "", "gemeinsam.mjs" if j else ""]
            print(f"  {name}: " + (", ".join(t for t in teile if t) + " aktualisiert" if n or j else "aktuell"))
    if summe or not still:
        print(f"Gemeinsame Dateien verteilt ({summe} kopiert).")


if __name__ == "__main__":
    main()
