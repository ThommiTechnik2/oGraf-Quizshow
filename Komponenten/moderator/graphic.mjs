/**
 * Quiz – Moderationsmonitor (1920×1080, deckend, kein Key)
 *
 * Nur für den Moderationsmonitor im Studio, NIE auf den Sendeweg: zeigt die Lösung schon vor dem Auflösen.
 *
 *   oben      beide Teams mit Punkten, das Team am Zug in Teamfarbe
 *   Übersicht (keine Kategorie gewählt): «Team X wählt», darunter die 12 Felder mit Zustand
 *   Frage     Kategorie, Fragetext, A/B/C untereinander; die richtige Antwort ist immer markiert,
 *             die eingeloggte bekommt einen Rahmen in Teamfarbe, nach dem Auflösen ein Ergebnisbanner
 */
import { QuizGrafik, ZEIT, esc, einpassen, teamFarbe } from './gemeinsam.mjs'

const BUCHSTABEN = ['A', 'B', 'C']

export default class QuizModerator extends QuizGrafik {
  _css () {
    return `
      .alles { background:#0b0b10; opacity:0; text-transform:none; }
      .kopf { position:absolute; left:0; right:0; top:0; height:130px; display:flex; background:#16161f; }
      .team { flex:1; min-width:0; display:flex; align-items:center; gap:28px; padding:0 40px; color:#9a9aa8; }
      .team .namen { flex:1; min-width:0; display:flex; flex-direction:column; }
      .team.rechts .namen { text-align:right; }
      .team .name { font-size:44px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
      .team .prom { font-size:26px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; opacity:.8; }
      .team.rechts { flex-direction:row-reverse; }
      .team .punkte { font-size:72px; color:#fff; font-variant-numeric:tabular-nums; }
      .team.dran { background:var(--tf); color:#fff; }
      .team .zug { font-size:24px; white-space:nowrap; padding:6px 14px; border-radius:8px; background:rgba(0,0,0,.35); display:none; }
      .team.dran .zug { display:block; }
      .mitte { width:360px; display:flex; align-items:center; justify-content:center; font-size:30px; color:#9a9aa8; text-align:center; }

      .uebersicht, .frageteil { position:absolute; left:0; right:0; top:130px; bottom:0; }
      .waehlt { position:absolute; left:60px; right:60px; top:40px; height:110px; display:flex; align-items:center;
                justify-content:center; font-size:64px; color:#fff; }
      .raster { position:absolute; left:60px; right:60px; top:180px; bottom:50px; display:grid;
                grid-template-columns:repeat(4, 1fr); grid-template-rows:repeat(3, 1fr); gap:20px; }
      .zelle { position:relative; background:#24243a; border-radius:12px; display:flex; align-items:center;
               justify-content:center; text-align:center; padding:12px 18px; font-size:40px; color:#fff; overflow:hidden; }
      .zelle .nr { position:absolute; left:12px; top:8px; font-size:22px; color:#9a9aa8; }
      .zelle.richtig { background:var(--tf); }
      .zelle.falsch { opacity:.3; text-decoration:line-through; }
      .zelle.leer { visibility:hidden; }

      .kat { position:absolute; left:60px; right:60px; top:28px; height:56px; font-size:40px; color:var(--akzent);
             text-transform:var(--versalien); white-space:nowrap; overflow:hidden; }
      .fragetext { position:absolute; left:60px; right:60px; top:96px; height:210px; display:flex; align-items:center;
                   font-size:62px; line-height:1.12; color:#fff; overflow:hidden; }
      .antwort { position:absolute; left:60px; right:60px; height:150px; border-radius:14px; background:#24243a;
                 display:flex; align-items:center; box-sizing:border-box; padding:0 30px 0 24px; gap:28px; }
      .antwort .b { width:96px; height:96px; flex:none; border-radius:50%; background:#3a3a55; color:#fff;
                    display:flex; align-items:center; justify-content:center; font-size:56px; }
      .antwort .t { flex:1; height:130px; display:flex; align-items:center; font-size:56px; line-height:1.08;
                    color:#fff; overflow:hidden; }
      .antwort .marke { flex:none; font-size:34px; padding:10px 18px; border-radius:10px; display:none; }
      .antwort.richtig { box-shadow:inset 0 0 0 6px var(--richtig); }
      .antwort.richtig .b { background:var(--richtig); }
      .antwort.richtig .marke.ok { display:block; background:var(--richtig); color:#fff; }
      .antwort.eingeloggt { outline:10px solid var(--tf); outline-offset:6px; }
      .antwort.eingeloggt .marke.ein { display:block; background:var(--tf); color:#fff; }
      .ergebnis { position:absolute; left:60px; right:60px; bottom:24px; height:84px; border-radius:14px;
                  display:none; align-items:center; justify-content:center; font-size:46px; color:#fff; }
      .ergebnis.zeigen { display:flex; }
      .ergebnis.richtig { background:var(--richtig); }
      .ergebnis.falsch { background:#a33; }
    `
  }

  _aufbauen () {
    this._alles.innerHTML = `
      <div class="kopf">
        <div class="team links" data-i="0"><div class="namen"><span class="name"></span><span class="prom"></span></div><span class="punkte"></span><span class="zug">am Zug</span></div>
        <div class="mitte"></div>
        <div class="team rechts" data-i="1"><div class="namen"><span class="name"></span><span class="prom"></span></div><span class="punkte"></span><span class="zug">am Zug</span></div>
      </div>
      <div class="uebersicht"><div class="waehlt"></div><div class="raster">
        ${Array.from({ length: 12 }, (_, i) => `<div class="zelle"><span class="nr">${i + 1}</span><span class="k"></span></div>`).join('')}
      </div></div>
      <div class="frageteil">
        <div class="kat"></div><div class="fragetext"></div>
        ${BUCHSTABEN.map((b, i) => `<div class="antwort" data-b="${b}" style="top:${330 + i * 174}px">
          <div class="b">${b}</div><div class="t"></div>
          <div class="marke ein">eingeloggt</div><div class="marke ok">✓ richtig</div></div>`).join('')}
        <div class="ergebnis"></div>
      </div>`
  }

  _setzen () {
    const d = this._data
    const q = s => this._alles.querySelector(s)
    const teams = d.teams || []
    this._alles.querySelectorAll('.team').forEach(el => {
      const t = teams[Number(el.dataset.i)] || {}
      el.style.setProperty('--tf', teamFarbe(this._design, t))
      el.querySelector('.name').textContent = t.name || ''
      el.querySelector('.prom').textContent = t.prominent || ''
      el.querySelector('.punkte').textContent = t.punkte ?? 0
      el.classList.toggle('dran', !!t.dran)
    })
    const dran = teams.find(t => t.dran) || {}
    const tf = teamFarbe(this._design, dran)
    const frage = !!d.frage
    q('.mitte').textContent = frage ? `Feld ${d.feld}` : `${d.offen ?? 0} Felder offen`
    q('.uebersicht').style.display = frage ? 'none' : ''
    q('.frageteil').style.display = frage ? '' : 'none'

    q('.waehlt').textContent = dran.name ? `${dran.name} wählt eine Kategorie` : ''
    const zellen = this._alles.querySelectorAll('.zelle')
    ;(d.felder || []).forEach((f, i) => {
      const z = zellen[i]
      if (!z) return
      z.querySelector('.k').textContent = f.kategorie || ''
      z.className = `zelle ${f.kategorie ? (f.status || 'offen') : 'leer'}`
      z.style.setProperty('--tf', f.status === 'richtig' ? teamFarbe(this._design, f.team) : '')
    })
    zellen.forEach(z => einpassen(z.querySelector('.k'), 40, 22))

    if (frage) {
      this._alles.style.setProperty('--tf', tf)
      q('.kat').textContent = d.kategorie || ''
      q('.fragetext').innerHTML = esc(d.frage)
      einpassen(q('.fragetext'), 62, 34)
      for (const b of BUCHSTABEN) {
        const el = q(`.antwort[data-b="${b}"]`)
        el.querySelector('.t').textContent = (d.antworten || {})[b] || ''
        einpassen(el.querySelector('.t'), 56, 30)
        el.classList.toggle('richtig', d.richtig === b)
        el.classList.toggle('eingeloggt', d.eingeloggt === b)
      }
      const e = q('.ergebnis')
      e.className = `ergebnis${d.ergebnis ? ' zeigen ' + d.ergebnis : ''}`
      e.textContent = d.ergebnis === 'richtig' ? `Richtig – ${dran.name || ''} bekommt ${d.punkteRichtig} Punkte`
        : d.ergebnis === 'falsch' ? `Falsch – richtig ist ${d.richtig}` : ''
    }
  }

  async _ein (skip) {
    await this._anim(this._alles, [{ opacity: 0 }, { opacity: 1 }], { duration: ZEIT.ein, easing: 'linear' }, skip)
  }

  async _aus (skip) {
    await this._anim(this._alles, [{ opacity: 1 }, { opacity: 0 }], { duration: ZEIT.aus, easing: 'linear' }, skip)
  }

  // Monitor für die Moderation: Änderungen sofort, ohne Show-Animation
  async _wechseln () { this._setzen() }
}
