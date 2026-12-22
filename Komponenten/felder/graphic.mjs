/**
 * Quiz – Felder (Wand und Sendebild)
 *
 * 12 Felder 4×3 mit den Kategorien. Dieselbe Grafik läuft auf beiden Ausgängen, das Layout
 * folgt data.ausgang:
 *   wand     1600×1200, mit Hintergrundfläche (die Wand ist ein eigenes Bild, kein Key)
 *   sendung  1920×1080, nur die Felder, dazwischen transparent (Fill/Key)
 *
 * data.gross = Index des gewählten Feldes: das Feld leuchtet kurz auf und wächst zur grossen
 *              Kategorie (Wand: ganze Fläche, Sendebild: Bereich der Felder), -1 = Übersicht.
 * data.hervor = Index eines Feldes, das aufleuchtet (Vorstellen der Kategorien), -1 = keins.
 * data.logo   = true: Ruhebild (Logo bzw. Titel aus dem Design) statt der Felder (nur Wand).
 *              Von dort zu den Feldern läuft der Aufbau: leeres Raster, dann die Kategorien
 *              in zufälliger Reihenfolge. Auf der Wand läuft dieser Aufbau auch beim Einblenden.
 * Zustand je Feld: offen | richtig (Foto des Prominenten, Rahmen in Teamfarbe, Punkte in der Ecke)
 *                  | falsch (ausgegraut, diagonaler Strich) | leer (kein Feld)
 * Ändert sich der Zustand auf Sendung, läuft die Ergebnis-Animation im Feld.
 */
import { QuizGrafik, ZEIT, einpassen, esc, teamFarbe } from './gemeinsam.mjs'

const SPALTEN = 4
const ZEILEN = 3
const ANZAHL = SPALTEN * ZEILEN

const LAYOUT = {
  wand: { randX: 40, randY: 40, abstand: 24, hintergrund: true },
  sendung: { randX: 160, randY: 100, abstand: 20, hintergrund: false }
}

const px = r => ({ left: `${r.x}px`, top: `${r.y}px`, width: `${r.w}px`, height: `${r.h}px` })

export default class QuizFelder extends QuizGrafik {
  _css () {
    return `
      .hg { position:absolute; inset:0; background:var(--hintergrund); opacity:0; }
      .feld { position:absolute; opacity:0; }
      .flaeche { position:absolute; inset:0; background:var(--feld); border-radius:var(--radius);
                 box-shadow:inset 0 0 0 3px var(--feldRand); }
      .hell { position:absolute; inset:0; background:var(--hervor); border-radius:var(--radius); opacity:0; }
      .feld.ist-hell .text { color:var(--hervorText); }
      .text { position:absolute; left:8%; right:8%; top:10%; bottom:10%; display:flex; align-items:center;
              justify-content:center; text-align:center; line-height:1.05; overflow:hidden;
              hyphens:manual; text-transform:var(--versalien); color:var(--feldText); }
      .foto { position:absolute; inset:0; border-radius:var(--radius); overflow:hidden; opacity:0;
              background:var(--feld); }
      .foto img { width:100%; height:100%; object-fit:cover; }
      .foto .punkte { position:absolute; left:calc(var(--rahmenBreite) + 6px); top:calc(var(--rahmenBreite) + 2px);
                      z-index:1; color:var(--feldText); text-shadow:0 2px 6px rgba(0,0,0,.7); line-height:1; }
      .foto::after { content:''; position:absolute; inset:0; border-radius:var(--radius);
                     box-shadow:inset 0 0 0 var(--rahmenBreite) var(--teamfarbe, var(--akzent)); }
      .strich { position:absolute; left:0; top:0; overflow:visible; }
      .strich line { stroke:var(--strich); stroke-width:var(--strichBreite); stroke-linecap:round; }
      .gross { position:absolute; opacity:0; }
      .logo { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; opacity:0; }
      .logo img { max-width:70%; max-height:70%; object-fit:contain; }
      .logo .titel { color:var(--feldText); font-size:160px; text-align:center; line-height:1; text-transform:var(--versalien); }
      .gross .flaeche { background:var(--hervor); box-shadow:inset 0 0 0 6px var(--akzent); }
      .gross .text { left:8%; right:8%; top:12%; bottom:12%; line-height:1.0; color:var(--hervorText); }
    `
  }

  get _layout () {
    const basis = LAYOUT[this._data.ausgang] || (this.W / this.H < 1.5 ? LAYOUT.wand : LAYOUT.sendung)
    return { ...basis, ...((this._data.layout) || {}) }
  }

  _rect (i) {
    const L = this._layout
    const w = (this.W - 2 * L.randX - (SPALTEN - 1) * L.abstand) / SPALTEN
    const h = (this.H - 2 * L.randY - (ZEILEN - 1) * L.abstand) / ZEILEN
    return { x: L.randX + (i % SPALTEN) * (w + L.abstand), y: L.randY + Math.floor(i / SPALTEN) * (h + L.abstand), w, h }
  }

  _grossRect () {
    const L = this._layout
    return { x: L.randX, y: L.randY, w: this.W - 2 * L.randX, h: this.H - 2 * L.randY }
  }

  _aufbauen () {
    const felder = Array.from({ length: ANZAHL }, (_, i) => {
      const r = this._rect(i)
      const p = Math.min(r.w, r.h) * 0.1
      return `<div class="feld" style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px">
          <div class="flaeche"></div><div class="hell"></div><div class="text"></div>
          <div class="foto"><img alt=""><div class="punkte"></div></div>
          <svg class="strich" width="${r.w}" height="${r.h}"><line x1="${p}" y1="${p}" x2="${r.w - p}" y2="${r.h - p}"/></svg>
        </div>`
    }).join('')
    this._alles.innerHTML = `<div class="hg"></div><div class="logo"></div>${felder}
      <div class="gross"><div class="flaeche"></div><div class="text"></div></div>`
    const q = s => this._alles.querySelector(s)
    this._hg = q('.hg')
    this._logo = q('.logo')
    this._felder = [...this._alles.querySelectorAll('.feld')].map((el, i) => {
      const line = el.querySelector('line')
      const r = this._rect(i)
      const p = Math.min(r.w, r.h) * 0.1
      const laenge = Math.hypot(r.w - 2 * p, r.h - 2 * p)
      // Muster: Strich, dann eine lange Lücke. «Versteckt» liegt der Anfang in der Lücke,
      // so bleibt auch die runde Kappe unsichtbar.
      line.style.strokeDasharray = `${laenge}px ${laenge * 2}px`
      line.style.strokeDashoffset = `${laenge + 40}px`
      return { el, r, laenge, line, flaeche: el.querySelector('.flaeche'), hell: el.querySelector('.hell'), text: el.querySelector('.text'),
        foto: el.querySelector('.foto'), img: el.querySelector('img'), punkte: el.querySelector('.punkte'), zustand: null }
    })
    this._gross = { el: q('.gross'), text: q('.gross .text') }
  }

  /** Index des grossen Feldes oder null (in den Daten: -1 = Übersicht). */
  _grossIndex (daten = this._data) {
    const g = daten.gross
    return Number.isInteger(g) && g >= 0 && g < ANZAHL ? g : null
  }

  /** Index des hervorgehobenen Feldes oder null (leere Felder leuchten nicht). */
  _hervor (daten = this._data) {
    const h = daten.hervor
    if (!Number.isInteger(h) || h < 0 || h >= ANZAHL) return null
    const f = (daten.felder || [])[h]
    return f && f.kategorie ? h : null
  }

  _hellSetzen (i, an) {
    const f = this._felder[i]
    f.hell.style.opacity = an ? '1' : '0'
    f.el.classList.toggle('ist-hell', an)
  }

  _punkteSetzen (f, d) {
    const n = d.status === 'richtig' && Number.isFinite(d.punkte) ? d.punkte : null
    const einheit = this._design.punkteEinheit ? `\u2009${this._design.punkteEinheit}` : ''
    f.punkte.textContent = n === null ? '' : `${n}${einheit}`
    f.punkte.style.fontSize = `${Math.round(Math.min(f.r.w, f.r.h) * 0.13)}px`
  }

  _logoSetzen () {
    const d = this._design
    const inhalt = d.logo ? `<img alt="" src="${esc(d.logo)}">` : `<div class="titel">${esc(d.titel || '')}</div>`
    if (this._logo.dataset.inhalt !== inhalt) { this._logo.innerHTML = inhalt; this._logo.dataset.inhalt = inhalt }
  }

  /** Wand-Aufbau: alle Felder leer zugleich, dann die Kategorien in zufälliger Reihenfolge. */
  async _aufbau (skip) {
    const da = this._felder.map((f, i) => i).filter(i => this._feldDaten(i).status !== 'leer')
    da.forEach(i => { this._felder[i].text.style.opacity = '0' })
    await Promise.all(da.map(i => this._anim(this._felder[i].el, [{ opacity: 0, transform: 'scale(0.92)' }, { opacity: 1, transform: 'scale(1)' }],
      { duration: ZEIT.ein, easing: 'cubic-bezier(.2,.8,.2,1)' }, skip)))
    const reihe = da.slice()
    for (let k = reihe.length - 1; k > 0; k--) {        // mischen
      const j = Math.floor(Math.random() * (k + 1));
      [reihe[k], reihe[j]] = [reihe[j], reihe[k]]
    }
    await Promise.all(reihe.map((i, k) => {
      const f = this._felder[i]
      const ziel = this._zustandsStil(this._feldDaten(i).status, f).text
      return this._anim(f.text, [{ opacity: 0, transform: 'scale(0.4)' }, { opacity: ziel, transform: 'scale(1)' }],
        { duration: ZEIT.ein, delay: k * ZEIT.aufbau, easing: 'cubic-bezier(.2,.8,.2,1)' }, skip)
    }))
  }

  _feldDaten (i) {
    const f = (this._data.felder || [])[i]
    return f && f.kategorie ? f : { status: 'leer', kategorie: '' }
  }

  // ---------- ohne Animation ----------

  _setzen () {
    this._hg.style.display = this._layout.hintergrund ? '' : 'none'
    this._logoSetzen()
    this._felder.forEach((f, i) => this._feldSetzen(i, this._feldDaten(i)))
    const h = this._hervor()
    this._felder.forEach((f, i) => this._hellSetzen(i, i === h))
    const g = this._grossIndex()
    if (g !== null && this._feldDaten(g).status !== 'leer') this._grossSetzen(g)
    else this._gross.el.style.opacity = '0'
  }

  _feldSetzen (i, d) {
    const f = this._felder[i]
    f.el.style.visibility = d.status === 'leer' ? 'hidden' : ''
    if (f.text.textContent !== d.kategorie) {
      f.text.textContent = d.kategorie
      einpassen(f.text, f.r.h * 0.2, f.r.h * 0.08)
    }
    f.el.style.setProperty('--teamfarbe', d.status === 'richtig' ? teamFarbe(this._design, d.team) : '')
    if (d.foto && f.img.getAttribute('src') !== d.foto) f.img.setAttribute('src', d.foto)
    this._punkteSetzen(f, d)
    const st = this._zustandsStil(d.status, f)
    f.foto.style.opacity = st.foto
    f.foto.style.transform = 'none'
    f.text.style.opacity = st.text
    f.flaeche.style.opacity = st.flaeche
    f.line.style.strokeDashoffset = st.strich
    f.zustand = d.status
  }

  _zustandsStil (status, f) {
    const dim = String(this._design.falschDeckkraft)
    if (status === 'richtig') return { foto: '1', text: '0', flaeche: '1', strich: `${f.laenge + 40}px` }
    if (status === 'falsch') return { foto: '0', text: dim, flaeche: dim, strich: '0px' }
    return { foto: '0', text: '1', flaeche: '1', strich: `${f.laenge + 40}px` }
  }

  _grossSetzen (i) {
    const g = this._gross
    const z = this._grossRect()
    Object.assign(g.el.style, px(z))
    g.text.textContent = this._feldDaten(i).kategorie
    einpassen(g.text, z.h * 0.18, z.h * 0.06)
    g.text.style.opacity = '1'
    g.el.style.opacity = this._sichtbar ? '1' : '0'
  }

  // ---------- mit Animation ----------

  async _ein (skip) {
    this._alles.style.opacity = '1'
    const a = []
    if (this._layout.hintergrund) {
      a.push(this._anim(this._hg, [{ opacity: 0 }, { opacity: 1 }], { duration: ZEIT.ein, easing: 'linear' }, skip))
    }
    if (this._data.logo) {
      a.push(this._anim(this._logo, [{ opacity: 0 }, { opacity: 1 }], { duration: ZEIT.ein, easing: 'linear' }, skip))
      await Promise.all(a)
      return
    }
    if (this._data.ausgang === 'wand') {
      await Promise.all([...a, this._aufbau(skip)])
      return
    }
    let n = 0
    this._felder.forEach((f, i) => {
      if (this._feldDaten(i).status === 'leer') return
      a.push(this._anim(f.el, [{ opacity: 0, transform: 'scale(0.92)' }, { opacity: 1, transform: 'scale(1)' }],
        { duration: ZEIT.ein, delay: (n++) * ZEIT.versatz, easing: 'cubic-bezier(.2,.8,.2,1)' }, skip))
    })
    const g = this._grossIndex()
    if (g !== null && this._feldDaten(g).status !== 'leer') {
      this._grossSetzen(g)
      a.push(this._anim(this._gross.el, [{ opacity: 0 }, { opacity: 1 }], { duration: ZEIT.ein, easing: 'linear' }, skip))
    }
    await Promise.all(a)
  }

  async _aus (skip) {
    await this._anim(this._alles, [{ opacity: 1 }, { opacity: 0 }], { duration: ZEIT.aus, easing: 'ease-out' }, skip)
    this._hg.style.opacity = '0'
    this._logo.style.opacity = '0'
    this._felder.forEach(f => { f.el.style.opacity = '0' })
    this._gross.el.style.opacity = '0'
    this._alles.style.opacity = '1'
  }

  async _wechseln (alt, neu, skip) {
    const ag = this._grossIndex(alt)
    const ng = this._grossIndex(neu)
    if (alt.ausgang !== neu.ausgang || JSON.stringify(alt.layout) !== JSON.stringify(neu.layout)) {
      // anderes Layout: neu aufbauen, ohne Animation
      this._aufbauen(); this._setzen()
      this._felder.forEach((f, i) => { if (this._feldDaten(i).status !== 'leer' && !neu.logo) f.el.style.opacity = '1' })
      if (this._layout.hintergrund) this._hg.style.opacity = '1'
      this._logo.style.opacity = neu.logo ? '1' : '0'
      return
    }
    if (!!alt.logo !== !!neu.logo) {
      this._logoSetzen()
      if (neu.logo) {          // Felder → Ruhebild
        await Promise.all(this._felder.map(f => this._anim(f.el, [{ opacity: getComputedStyle(f.el).opacity }, { opacity: 0 }],
          { duration: ZEIT.aus, easing: 'ease-out' }, skip)))
        this._gross.el.style.opacity = '0'
        await this._anim(this._logo, [{ opacity: 0 }, { opacity: 1 }], { duration: ZEIT.ein, easing: 'linear' }, skip)
      } else {                 // Ruhebild → Felder: der Aufbau
        const h = this._hervor()
        this._felder.forEach((f, i) => { this._feldSetzen(i, this._feldDaten(i)); this._hellSetzen(i, i === h) })
        await this._anim(this._logo, [{ opacity: 1 }, { opacity: 0 }], { duration: ZEIT.aus, easing: 'ease-out' }, skip)
        await this._aufbau(skip)
        const g = ng
        if (g !== null && this._feldDaten(g).status !== 'leer') await this._grossEin(g, skip)
      }
      return
    }
    if (neu.logo) { this._logoSetzen(); return }   // im Ruhebild ändert sich an den Feldern nichts Sichtbares
    // 0. Hervorhebung wechseln (läuft nebenher, damit sie dem Moderator ohne Verzögerung folgt)
    const ah = this._hervor(alt)
    const nh = this._hervor(neu)
    const neuGross = ng !== null && ng !== ag && this._feldDaten(ng).status !== 'leer'
    const hell = ah === nh ? null : Promise.all([
      // leuchtet das gewählte Feld schon, bleibt es an, bis die grosse Kategorie es verdeckt
      ah !== null && !(neuGross && ah === ng) ? this._hell(ah, false, skip) : null,
      nh !== null ? this._hell(nh, true, skip) : null
    ])
    // 1. grosse Kategorie schliessen
    if (ag !== null && ag !== ng) await this._grossAus(ag, skip)
    // 2. Felder, die sich geändert haben
    const altFelder = alt.felder || []
    await Promise.all(this._felder.map((f, i) => {
      const a = altFelder[i] && altFelder[i].kategorie ? altFelder[i] : { status: 'leer', kategorie: '' }
      const n = this._feldDaten(i)
      if (JSON.stringify(a) === JSON.stringify(n)) return null
      // neuer Text (andere Sendung) oder Feld kommt/geht: einfach setzen
      if (a.kategorie !== n.kategorie || a.status === 'leer' || n.status === 'leer') {
        this._feldSetzen(i, n)
        f.el.style.opacity = n.status === 'leer' ? '0' : '1'
        return null
      }
      return this._ergebnis(i, n, skip)
    }))
    // 3. grosse Kategorie öffnen
    if (neuGross) {
      // wie bei der Wahl im Studio: Feld leuchtet kurz auf, dann wächst es
      const f = this._felder[ng]
      if (!f.el.classList.contains('ist-hell')) await this._hell(ng, true, skip)
      await this._anim(f.hell, [{ opacity: 1 }, { opacity: 1 }], { duration: ZEIT.aufleuchten }, skip)
      await this._grossEin(ng, skip)
      this._hellSetzen(ng, false)            // liegt jetzt unter der grossen Kategorie
    }
    else if (ng !== null && ng === ag) this._grossSetzen(ng)   // gleiche Kategorie, Text evtl. neu
    await hell
  }

  /** Feld leuchtet auf bzw. geht aus. */
  async _hell (i, an, skip) {
    const f = this._felder[i]
    const von = getComputedStyle(f.hell).opacity
    f.el.classList.toggle('ist-hell', an)
    await this._anim(f.hell, [{ opacity: von }, { opacity: an ? 1 : 0 }], { duration: ZEIT.hervor, easing: 'linear' }, skip)
  }

  /** Ergebnis-Animation im Feld: Foto bei richtig, Ausgrauen und Strich bei falsch. */
  async _ergebnis (i, d, skip) {
    const f = this._felder[i]
    const vorher = f.zustand
    f.el.style.setProperty('--teamfarbe', d.status === 'richtig' ? teamFarbe(this._design, d.team) : '')
    if (d.foto && f.img.getAttribute('src') !== d.foto) f.img.setAttribute('src', d.foto)
    this._punkteSetzen(f, d)
    const ziel = this._zustandsStil(d.status, f)
    const jetzt = this._zustandsStil(vorher, f)
    const t = ZEIT.ergebnis
    const a = []
    if (d.status === 'richtig') {
      a.push(this._anim(f.foto, [{ opacity: 0, transform: 'scale(1.15)' }, { opacity: 1, transform: 'scale(1)' }],
        { duration: t, easing: 'cubic-bezier(.2,.8,.2,1)' }, skip))
      a.push(this._anim(f.text, [{ opacity: jetzt.text }, { opacity: 0 }], { duration: t / 2, easing: 'linear' }, skip))
      a.push(this._anim(f.line, [{ strokeDashoffset: jetzt.strich }, { strokeDashoffset: ziel.strich }], { duration: 0 }, true))
      a.push(this._anim(f.flaeche, [{ opacity: jetzt.flaeche }, { opacity: 1 }], { duration: t / 2 }, skip))
    } else if (d.status === 'falsch') {
      a.push(this._anim(f.foto, [{ opacity: jetzt.foto }, { opacity: 0 }], { duration: t / 2 }, skip))
      a.push(this._anim(f.text, [{ opacity: jetzt.text }, { opacity: ziel.text }], { duration: t / 2, easing: 'linear' }, skip))
      a.push(this._anim(f.flaeche, [{ opacity: jetzt.flaeche }, { opacity: ziel.flaeche }], { duration: t / 2, easing: 'linear' }, skip))
      a.push(this._anim(f.line, [{ strokeDashoffset: `${f.laenge + 40}px` }, { strokeDashoffset: '0px' }],
        { duration: t * 2 / 3, delay: t / 3, easing: 'cubic-bezier(.4,0,.2,1)' }, skip))
    } else {   // zurück auf offen (Korrektur)
      a.push(this._anim(f.foto, [{ opacity: jetzt.foto }, { opacity: 0 }], { duration: ZEIT.wechsel }, skip))
      a.push(this._anim(f.text, [{ opacity: jetzt.text }, { opacity: 1 }], { duration: ZEIT.wechsel }, skip))
      a.push(this._anim(f.flaeche, [{ opacity: jetzt.flaeche }, { opacity: 1 }], { duration: ZEIT.wechsel }, skip))
      a.push(this._anim(f.line, [{ strokeDashoffset: jetzt.strich }, { strokeDashoffset: `${f.laenge + 40}px` }], { duration: ZEIT.wechsel }, skip))
    }
    await Promise.all(a)
    f.zustand = d.status
  }

  /** Das Feld wächst zur grossen Kategorie. */
  async _grossEin (i, skip) {
    const g = this._gross
    const z = this._grossRect()
    this._grossSetzen(i)                      // Text auf Endgrösse einpassen
    g.text.style.opacity = '0'
    g.el.style.opacity = '1'
    await this._anim(g.el, [px(this._rect(i)), px(z)], { duration: ZEIT.gross, easing: 'cubic-bezier(.3,0,.2,1)' }, skip)
    await this._anim(g.text, [{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: 'linear' }, skip)
  }

  /** Die grosse Kategorie schrumpft zurück in ihr Feld. */
  async _grossAus (i, skip) {
    const g = this._gross
    await this._anim(g.text, [{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: 'linear' }, skip)
    await this._anim(g.el, [px(this._grossRect()), px(this._rect(i))], { duration: ZEIT.gross, easing: 'cubic-bezier(.3,0,.2,1)' }, skip)
    g.el.style.opacity = '0'
  }

  _customDaten (id, payload) {
    if (id === 'kategorie') {
      const n = Number(payload.feld)
      return Number.isInteger(n) && n >= 1 && n <= ANZAHL ? { gross: n - 1 } : null
    }
    if (id === 'uebersicht') return { gross: -1 }
    if (id === 'hervor') {
      const n = Number(payload.feld)
      return Number.isInteger(n) && n >= 1 && n <= ANZAHL ? { hervor: n - 1 } : { hervor: -1 }
    }
    return null
  }
}
