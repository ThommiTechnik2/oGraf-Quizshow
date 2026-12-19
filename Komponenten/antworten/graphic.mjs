/**
 * Quiz – Antworten (Sendebild 1920×1080, Fill/Key)
 *
 * Oben ein Etikett (Team, das dran ist · Kategorie), darunter die Kopfzeile mit dem Fragetext,
 * darunter die drei Antworten A, B, C nebeneinander.
 *
 *   aufgedeckt: 0–3                      so viele Antworten sind lesbar (fehlt der Wert: alle)
 *   eingeloggt: "A" | "B" | "C" | null   die Antwort bekommt einen Rahmen in Teamfarbe
 *   richtig:    "A" | "B" | "C" | null   erst beim Auflösen gesetzt: die Antwort wird grün,
 *                                        eine falsch eingeloggte Antwort rot
 *
 * Die Lösung steht also erst nach dem Auflösen in den Daten der Grafik.
 */
import { QuizGrafik, ZEIT, einpassen, esc, teamFarbe } from './gemeinsam.mjs'

const BUCHSTABEN = ['A', 'B', 'C']

// Geometrie 1920×1080
const G = {
  x: 160, breite: 1600,
  etikettY: 604, etikettH: 52,
  frageY: 668, frageH: 128,
  antwortY: 820, antwortH: 112, abstand: 28
}

export default class QuizAntworten extends QuizGrafik {
  _css () {
    const aw = (G.breite - 2 * G.abstand) / 3
    return `
      .etikett { position:absolute; left:${G.x}px; top:${G.etikettY}px; height:${G.etikettH}px; max-width:${G.breite}px;
                 display:flex; align-items:center; gap:18px; padding:0 22px; box-sizing:border-box;
                 background:var(--feld); border-radius:var(--radius) var(--radius) 0 0; color:var(--feldText);
                 font-size:28px; text-transform:var(--versalien); white-space:nowrap; overflow:hidden; opacity:0; }
      .etikett .punkt { width:18px; height:18px; border-radius:50%; background:var(--teamfarbe); flex:none; }
      .etikett .kat { opacity:0.75; }
      .frage { position:absolute; left:${G.x}px; top:${G.frageY}px; width:${G.breite}px; height:${G.frageH}px;
               background:var(--frage); border-radius:0 var(--radius) var(--radius) var(--radius); opacity:0; }
      .frage .text { position:absolute; left:40px; right:40px; top:12px; bottom:12px; display:flex; align-items:center;
                     justify-content:center; text-align:center; color:var(--frageText); line-height:1.12;
                     overflow:hidden; hyphens:manual; }
      .antwort { position:absolute; top:${G.antwortY}px; width:${aw}px; height:${G.antwortH}px; opacity:0; }
      .antwort .flaeche, .antwort .gruen, .antwort .rot { position:absolute; inset:0; border-radius:var(--radius); }
      .antwort .rot { background:var(--falsch); opacity:0; }
      .antwort.ist-falsch .text { color:var(--falschText); }
      .antwort .flaeche { background:var(--feld); box-shadow:inset 0 0 0 3px var(--feldRand); }
      .antwort .gruen { background:var(--richtig); opacity:0; }
      .antwort .buchstabe { position:absolute; left:16px; top:50%; width:64px; height:64px; margin-top:-32px;
                            border-radius:50%; background:var(--akzent); color:var(--akzentText);
                            display:flex; align-items:center; justify-content:center; font-size:38px; }
      .antwort .text { position:absolute; left:96px; right:20px; top:8px; bottom:8px; display:flex; align-items:center;
                       line-height:1.08; overflow:hidden; hyphens:manual; color:var(--feldText); }
      .antwort.ist-richtig .text { color:var(--richtigText); }
      .antwort .rahmen { position:absolute; inset:calc(-1 * var(--rahmenBreite)); border-radius:calc(var(--radius) + var(--rahmenBreite));
                         box-shadow:inset 0 0 0 var(--rahmenBreite) var(--teamfarbe); opacity:0; }
    `
  }

  _aufbauen () {
    const aw = (G.breite - 2 * G.abstand) / 3
    this._alles.innerHTML = `
      <div class="etikett"><span class="punkt"></span><span class="team"></span><span class="kat"></span></div>
      <div class="frage"><div class="text"></div></div>
      ${BUCHSTABEN.map((b, i) => `<div class="antwort" data-b="${b}" style="left:${G.x + i * (aw + G.abstand)}px">
          <div class="flaeche"></div><div class="gruen"></div><div class="rot"></div><div class="buchstabe">${b}</div>
          <div class="text"></div><div class="rahmen"></div></div>`).join('')}`
    const q = s => this._alles.querySelector(s)
    this._etikett = q('.etikett')
    this._team = q('.etikett .team')
    this._kat = q('.etikett .kat')
    this._frage = q('.frage')
    this._frageText = q('.frage .text')
    this._antworten = Object.fromEntries([...this._alles.querySelectorAll('.antwort')].map(el => [el.dataset.b, {
      el, text: el.querySelector('.text'), gruen: el.querySelector('.gruen'), rot: el.querySelector('.rot'), rahmen: el.querySelector('.rahmen')
    }]))
  }

  /** Ist Antwort b lesbar? (Die Antworten werden der Reihe nach aufgedeckt.) */
  _offen (b, d = this._data) {
    const n = Number.isInteger(d.aufgedeckt) ? d.aufgedeckt : BUCHSTABEN.length
    return BUCHSTABEN.indexOf(b) < n
  }

  /** War die eingeloggte Antwort b falsch? (erst nach dem Auflösen) */
  _rot (b, d = this._data) {
    return !!d.richtig && d.eingeloggt === b && d.richtig !== b
  }

  _texte (d = this._data) {
    const a = d.antworten || {}
    return JSON.stringify([d.kategorie, d.frage, a.A, a.B, a.C, d.team && d.team.name, d.team && d.team.index])
  }

  _setzen () {
    const d = this._data
    const farbe = teamFarbe(this._design, d.team)
    this.style.setProperty('--teamfarbe', farbe)
    this._team.textContent = (d.team && d.team.name) || ''
    this._team.style.display = this._team.textContent ? '' : 'none'
    this._kat.textContent = d.kategorie || ''
    this._frageText.innerHTML = esc(d.frage || '')
    einpassen(this._frageText, 50, 28)
    for (const b of BUCHSTABEN) {
      const x = this._antworten[b]
      x.text.textContent = (d.antworten || {})[b] || ''
      einpassen(x.text, 40, 22)
      x.text.style.opacity = this._offen(b) ? '1' : '0'
      x.rahmen.style.opacity = d.eingeloggt === b ? '1' : '0'
      x.rahmen.style.transform = 'none'
      x.gruen.style.opacity = d.richtig === b ? '1' : '0'
      x.el.classList.toggle('ist-richtig', d.richtig === b)
      x.rot.style.opacity = this._rot(b) ? '1' : '0'
      x.el.classList.toggle('ist-falsch', this._rot(b))
    }
  }

  async _ein (skip) {
    this._alles.style.opacity = '1'
    const weich = 'cubic-bezier(.2,.8,.2,1)'
    const a = [
      this._anim(this._etikett, [{ opacity: 0, transform: 'translateY(20px)' }, { opacity: 1, transform: 'none' }],
        { duration: ZEIT.ein, easing: weich }, skip),
      this._anim(this._frage, [{ opacity: 1, clipPath: 'inset(0 100% 0 0)' }, { opacity: 1, clipPath: 'inset(0 0 0 0)' }],
        { duration: ZEIT.ein, delay: 80, easing: 'cubic-bezier(.3,0,.2,1)' }, skip)
    ]
    BUCHSTABEN.forEach((b, i) => {
      a.push(this._anim(this._antworten[b].el, [{ opacity: 0, transform: 'translateY(24px)' }, { opacity: 1, transform: 'none' }],
        { duration: ZEIT.ein, delay: 320 + i * 120, easing: weich }, skip))
    })
    await Promise.all(a)
  }

  async _aus (skip) {
    await this._anim(this._alles, [{ opacity: 1 }, { opacity: 0 }], { duration: ZEIT.aus, easing: 'ease-out' }, skip)
    for (const el of [this._etikett, this._frage, ...BUCHSTABEN.map(b => this._antworten[b].el)]) el.style.opacity = '0'
    this._alles.style.opacity = '1'
  }

  async _wechseln (alt, neu, skip) {
    if (this._texte(alt) !== this._texte(neu) || JSON.stringify(alt.design) !== JSON.stringify(neu.design)) {
      // andere Frage: kurz aus, neu setzen, wieder ein
      await this._aus(skip)
      this._setzen()
      await this._ein(skip)
      return
    }
    const a = []
    for (const b of BUCHSTABEN) {
      const x = this._antworten[b]
      const warEin = alt.eingeloggt === b
      const istEin = neu.eingeloggt === b
      if (istEin && !warEin) {
        a.push(this._anim(x.rahmen, [{ opacity: 0, transform: 'scale(1.08)' }, { opacity: 1, transform: 'scale(1)' }],
          { duration: 240, easing: 'cubic-bezier(.2,.8,.2,1)' }, skip))
      } else if (!istEin && warEin) {
        a.push(this._anim(x.rahmen, [{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: 'linear' }, skip))
      }
      const warGruen = alt.richtig === b
      const istGruen = neu.richtig === b
      x.el.classList.toggle('ist-richtig', istGruen)
      if (istGruen && !warGruen) {
        a.push(this._anim(x.gruen, [{ opacity: 0 }, { opacity: 1 }], { duration: 300, easing: 'linear' }, skip))
        a.push(this._anim(x.el, [{ transform: 'scale(1)' }, { transform: 'scale(1.04)' }, { transform: 'scale(1)' }],
          { duration: 400, easing: 'ease-in-out' }, skip))
      } else if (!istGruen && warGruen) {
        a.push(this._anim(x.gruen, [{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: 'linear' }, skip))
      }
      const warRot = this._rot(b, alt)
      const istRot = this._rot(b, neu)
      x.el.classList.toggle('ist-falsch', istRot)
      if (istRot !== warRot) {
        a.push(this._anim(x.rot, [{ opacity: warRot ? 1 : 0 }, { opacity: istRot ? 1 : 0 }], { duration: 300, easing: 'linear' }, skip))
      }
      const warOffen = this._offen(b, alt)
      const istOffen = this._offen(b, neu)
      if (istOffen && !warOffen) {
        a.push(this._anim(x.text, [{ opacity: 0, transform: 'translateX(-24px)' }, { opacity: 1, transform: 'none' }],
          { duration: 320, easing: 'cubic-bezier(.2,.8,.2,1)' }, skip))
      } else if (!istOffen && warOffen) {
        a.push(this._anim(x.text, [{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: 'linear' }, skip))
      }
    }
    await Promise.all(a)
  }

  _customDaten (id, payload) {
    const b = String(payload.antwort || payload.richtig || '').toUpperCase()
    if (id === 'einloggen') return BUCHSTABEN.includes(b) ? { eingeloggt: b } : null
    if (id === 'aufloesen') return BUCHSTABEN.includes(b) ? { richtig: b } : null
    if (id === 'zuruecksetzen') return { eingeloggt: null, richtig: null }
    if (id === 'aufdecken') {
      const n = Number(payload.anzahl)
      return Number.isInteger(n) && n >= 0 && n <= BUCHSTABEN.length ? { aufgedeckt: n } : null
    }
    return null
  }
}
