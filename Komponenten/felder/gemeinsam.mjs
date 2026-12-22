/**
 * Gemeinsames Modul aller Quiz-Grafiken.
 *
 * Wird von verteilen.py in jede Grafik als «gemeinsam.mjs» kopiert – jede oGraf-Grafik muss
 * ein vollständiges Paket sein, deshalb Kopien statt Verknüpfungen.
 * Gepflegt wird die Datei nur hier: Komponenten/_gemeinsam/js/gemeinsam.mjs
 *
 * Enthält den Look (alle Farben, Schrift, Masse als Variablen), die Zeiten und den
 * oGraf-Lebenszyklus (load/dispose/play/stop/update/custom).
 */

// ---------------------------------------------------------------------------
// Look. Das ist ein neutraler Platzhalter, bis das endgültige Design steht.
// Überschrieben wird er über data.design – der Server schickt dort den Inhalt
// von Daten/design.json mit (später aus Grist). Hier nur die Standardwerte.
// Jeder Schlüssel wird zur CSS-Variable --<schlüssel>.
// ---------------------------------------------------------------------------
export const DESIGN = {
  schrift: '"Inter", "Helvetica Neue", Arial, sans-serif',
  schriftGewicht: 800,
  versalien: 'uppercase',      // uppercase | none
  hintergrund: '#15121f',      // Wand: Fläche hinter den Feldern
  logo: '',                    // Wand-Ruhebild: Adresse eines Bildes, z. B. /daten/fotos/logo.png
  titel: 'Quiz',               // Wand-Ruhebild ohne Logo: dieser Text
  feld: '#2b2542',             // Feld auf der Wand / Antwortbalken
  feldRand: '#4a4170',
  feldText: '#ffffff',
  akzent: '#3dd6c4',           // Rand der grossen Kategorie, Buchstaben A/B/C
  akzentText: '#15121f',
  hervor: '#f5a524',           // hervorgehobene Kategorie (Vorstellen, Wahl)
  hervorText: '#15121f',
  frage: '#ffffff',            // Kopfzeile mit dem Fragetext
  frageText: '#15121f',
  richtig: '#2fbf71',          // richtige Antwort
  richtigText: '#ffffff',
  falsch: '#e5484d',           // eingeloggte Antwort, wenn sie falsch war
  falschText: '#ffffff',
  strich: '#ff5a5f',           // diagonaler Strich bei falscher Antwort
  strichBreite: 14,
  falschDeckkraft: 0.35,       // ausgegraute Kategorie
  team1: '#e8634a',            // Teamfarben: Rahmen beim Einloggen, Rahmen um das Foto
  team2: '#4a9de8',
  rahmenBreite: 8,
  punkteEinheit: 'P',          // hinter den Punkten im gewonnenen Feld, leer = nur die Zahl
  radius: 14
}

// Werte, die in Pixel gemeint sind
const PX = new Set(['strichBreite', 'rahmenBreite', 'radius'])

// Zeiten in ms, alle Vielfache von 20 (Produktion 50p)
export const ZEIT = {
  ein: 400,
  aus: 280,
  versatz: 60,       // Felder kommen nacheinander
  gross: 480,        // Feld wächst zur grossen Kategorie
  ergebnis: 600,     // Foto / Strich im Feld
  wechsel: 240,
  hervor: 160,       // Feld leuchtet auf / geht aus
  aufleuchten: 400,  // gewähltes Feld leuchtet, bevor es gross wird
  aufbau: 200        // Wand-Aufbau: Abstand, in dem die Kategorien erscheinen
}

export const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))

/** Design auf ein Element anwenden (CSS-Variablen). Gibt das zusammengeführte Design zurück. */
export function designAnwenden (el, design = {}) {
  const d = { ...DESIGN, ...(design || {}) }
  for (const [k, v] of Object.entries(d)) {
    if (v === undefined || v === null || v === '') continue
    el.style.setProperty(`--${k}`, PX.has(k) && typeof v === 'number' ? `${v}px` : String(v))
  }
  return d
}

/** Teamfarbe aus dem Design (Team 0 oder 1), eine Farbe im Team selbst hat Vorrang. */
export function teamFarbe (design, team) {
  if (team && team.farbe) return team.farbe
  return (team && team.index === 1) ? design.team2 : design.team1
}

/**
 * Schrift so lange verkleinern, bis der Text in sein Element passt.
 * Das Element braucht feste Masse und overflow:hidden.
 */
export function einpassen (el, gross, klein) {
  let s = Math.round(gross)
  el.style.fontSize = `${s}px`
  while (s > klein && (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1)) {
    s -= 2
    el.style.fontSize = `${s}px`
  }
  return s
}

const BASIS_CSS = `
  :host { position:absolute; inset:0; display:block; pointer-events:none; }
  .buehne { position:absolute; left:0; top:0; overflow:hidden;
            font-family:var(--schrift); font-weight:var(--schriftGewicht); color:var(--feldText); }
  .alles { position:absolute; inset:0; }
  img { display:block; }
`

/**
 * Basis aller Quiz-Grafiken: oGraf-Lebenszyklus, Warteschlange und Animationshilfen.
 *
 * Eine Unterklasse liefert:
 *   _css()                    Stylesheet
 *   _aufbauen()               DOM einmal aufbauen (this.W, this.H sind gesetzt)
 *   _setzen()                 Zustand aus this._data ohne Animation herstellen
 *   _ein(skip)                einblenden
 *   _aus(skip)                ausblenden
 *   _wechseln(alt, neu, skip) Änderung, während die Grafik auf Sendung ist
 *
 * Auflösung: aus renderCharacteristics.resolution (Sendebild 1920×1080, Wand 1600×1200).
 */
export class QuizGrafik extends HTMLElement {
  constructor () {
    super()
    this._data = {}
    this._sichtbar = false
    this._laufend = new Set()
    this._warteschlange = Promise.resolve()
    this.W = 1920
    this.H = 1080
  }

  // ---------------- oGraf ----------------

  async load (params = {}) {
    const r = params.renderCharacteristics && params.renderCharacteristics.resolution
    if (r && r.width && r.height) { this.W = r.width; this.H = r.height }
    this._data = { ...(params.data || {}) }
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' })
    this.shadowRoot.innerHTML = `<style>${BASIS_CSS}${this._css()}</style>
      <div class="buehne" lang="de" style="width:${this.W}px;height:${this.H}px"><div class="alles"></div></div>`
    this._buehne = this.shadowRoot.querySelector('.buehne')
    this._alles = this.shadowRoot.querySelector('.alles')
    this._design = designAnwenden(this, this._data.design)
    this._aufbauen()
    try { await document.fonts.ready } catch (e) { /* egal */ }
    this._setzen()
    return { statusCode: 200, statusMessage: 'Geladen' }
  }

  async dispose () {
    this._alleAnimationenBeenden()
    if (this.shadowRoot) this.shadowRoot.innerHTML = ''
    return { statusCode: 200, statusMessage: 'Entladen' }
  }

  playAction (params = {}) {
    return this._einreihen(async () => {
      const skip = !!params.skipAnimation
      const ziel = (Number.isInteger(params.goto) && params.goto >= 0)
        ? params.goto
        : (this._sichtbar ? 0 : -1) + (Number.isInteger(params.delta) ? params.delta : 1)
      if (ziel >= 1) {           // ein Schritt: ein weiterer playAction blendet aus
        if (this._sichtbar) await this._aus(skip)
        this._sichtbar = false
        return { statusCode: 200, statusMessage: 'Ausgeblendet', currentStep: undefined }
      }
      if (!this._sichtbar) {
        await this._ein(skip)
        this._sichtbar = true
      }
      return { statusCode: 200, statusMessage: 'OK', currentStep: 0 }
    })
  }

  stopAction (params = {}) {
    return this._einreihen(async () => {
      if (this._sichtbar) await this._aus(!!params.skipAnimation)
      this._sichtbar = false
      return { statusCode: 200, statusMessage: 'Ausgeblendet' }
    })
  }

  updateAction (params = {}) {
    return this._einreihen(() => this._aktualisieren(params.data || {}, !!params.skipAnimation))
  }

  customAction (params = {}) {
    const daten = this._customDaten(params.id, params.payload || {})
    if (!daten) return Promise.resolve({ statusCode: 400, statusMessage: `Unbekannte customAction: ${params.id}` })
    return this._einreihen(() => this._aktualisieren(daten, !!params.skipAnimation))
  }

  // ---------------- Hilfen ----------------

  /** customAction-ID und Payload in eine Datenänderung übersetzen (null = unbekannt). */
  _customDaten (id, payload) { return null }

  async _aktualisieren (daten, skip) {
    const alt = this._data
    const neu = { ...alt, ...daten }
    this._data = neu
    if ('design' in daten) this._design = designAnwenden(this, neu.design)
    if (!this._sichtbar) { this._setzen(); return { statusCode: 200, statusMessage: 'Aktualisiert' } }
    if (JSON.stringify(alt) === JSON.stringify(neu)) return { statusCode: 200, statusMessage: 'Unverändert' }
    await this._wechseln(alt, neu, skip)
    return { statusCode: 200, statusMessage: 'Aktualisiert' }
  }

  _anim (el, keyframes, optionen, skip) {
    // Ohne Animation, oder die Seite ist gerade unsichtbar (Hintergrund-Tab, minimiertes Fenster):
    // Endzustand sofort setzen. Eine Web-Animation würde dort erst beim nächsten Bild fertig –
    // und das kommt in einer unsichtbaren Seite nicht, die Grafik würde dem Server nie antworten.
    const ende = keyframes[keyframes.length - 1] || {}
    const endzustand = () => {
      for (const [k, v] of Object.entries(ende)) if (k !== 'offset' && k !== 'easing') el.style[k] = String(v)
    }
    if (skip || document.hidden) {
      endzustand()
      return Promise.resolve()
    }
    const a = el.animate(keyframes, { fill: 'forwards', ...optionen })
    this._laufend.add(a)
    // Endzustand selbst setzen statt commitStyles(): Safari übernimmt damit z. B. strokeDashoffset
    // (SVG) nicht, nach cancel() sprang der Strich bei falscher Antwort wieder zurück.
    return a.finished.then(() => {
      endzustand()
      a.cancel()
    }).catch(() => {}).finally(() => this._laufend.delete(a))
  }

  _alleAnimationenBeenden () {
    for (const a of [...this._laufend]) { try { a.finish() } catch (e) { /* bereits beendet */ } }
  }

  _einreihen (fn) {
    const p = this._warteschlange.then(fn, fn)
    this._warteschlange = p.catch(() => {})
    return p.catch(e => ({ statusCode: 500, statusMessage: String(e && e.message ? e.message : e) }))
  }
}
