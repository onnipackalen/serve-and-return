/* The viewer.  It renders what the API returns and computes nothing --
   every probability, adjustment and band on this page was produced by the
   Python model, and the "raw output" panel under each answer is the literal
   text `tennis.py price` would have printed.  If this file ever appears to
   know something the CLI does not, this file is wrong.  That goes for the
   sentences too: a size or a share the text states (what a qualifier is
   worth, where the gap to the market lies, what a tournament is played on)
   is read through the API from the files the price uses, never typed here.

   How it is meant to be used: type a surname, press Enter, type another,
   press Enter.  Everything else is optional and explains itself. */

const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const fmt = {
  p:  v => (v * 100).toFixed(1) + '%',
  pc: v => Math.round(v * 100) + '%',
  p4: v => v.toFixed(4),
  odds: v => v.toFixed(2),
  n:  v => Math.round(v).toLocaleString(),
  sg: v => (v >= 0 ? '+' : '') + v.toFixed(4),
  pts: v => (v >= 0 ? '+' : '−') + Math.abs(v * 100).toFixed(1),
  abs: v => Math.abs(v * 100).toFixed(1),
};
const esc = s => String(s ?? '').replace(/[&<>"]/g, c =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
// the server's sentences use " -- " where the page sets a dash
const dash = s => String(s ?? '').replace(/ -- /g, ' — ');

const S = { meta: null, roster: [], a: null, b: null, focus: null, next: 'a',
            // the highlighted row, and whether ↑↓ put it there (#31)
            hi: 0, arrowed: false,
            // the tournament box as last resolved by /api/venue: its text,
            // the event it named (null: none) and the server's answer
            venue: { text: null, key: null, ans: null },
            // which of surface and format a tournament set, rather than a hand
            auto: { surface: false, best_of: false },
            // the event the round was set for: a key, null (no event), or
            // PENDING (set while a new name was on its way: tied at commit)
            roundKey: null };
const PENDING = Symbol('pending');
const narrow = () => window.matchMedia('(max-width:760px)').matches;
// the public copy answers /api from Python in the browser (static-api.js):
// there is no command line behind it to tell anyone to run
const STATIC = !!document.querySelector('script[src="static-api.js"]');
// the per-run token app.py serves the page with: its two writes, POST
// /api/news and POST /api/record, must carry it (app.py, TOKEN)
const TOKEN = document.querySelector('meta[name="tennis-token"]')?.content || '';
// features.ENTRY, by index: how the archive says a player got into the draw
const ENTRY_NAMES = ['main draw', 'qualifier', 'wild card', 'lucky loser', 'protected ranking', 'special exempt', 'other'];
const entryName = v => (v === null || v === undefined) ? null : (ENTRY_NAMES[v] ?? String(v));
// a round code as the round control names it
const roundName = v => v ? ([...$('#round').options].find(o => o.value === v)?.textContent || v) : '';

async function api(path, params = {}) {
  const q = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ''));
  const r = await fetch(path + (q.toString() ? '?' + q : ''));
  const j = await r.json();
  if (j.error) throw new Error(j.error);
  return j;
}

/* What a screen reader hears: one polite live region (index.html #live),
   emptied first so the same sentence twice is read twice. */
function announce(text) {
  const el = $('#live');
  if (!el) return;
  el.textContent = '';
  setTimeout(() => { el.textContent = text; }, 40);
}

/* A word in place, on the line under the search box, and read out. */
function say(text) {
  $('#roster-count').textContent = text;
  announce(text);
}

/* ------------------------------------------------------------- header */

async function loadMeta() {
  const m = S.meta = await api('/api/meta');
  const bits = [
    `as of ${m.asof}`,
    `${fmt.n(m.rated)} rated of ${fmt.n(m.players)}`,
    `${fmt.n(m.matches)} matches`,
    `tour serve ${m.tour_avg.toFixed(4)}`,
  ];
  let html = bits.join('  ·  ');
  if (m.stale_days > 21)
    html += `  ·  <span class="warn">data ends ${m.data_end}, ${m.stale_days}d behind</span>`;
  if (m.supplement_stale)
    html += `  ·  <span class="warn">${m.supplement_stale.end
      ? `qual/Challenger results end ${m.supplement_stale.end}, ${m.supplement_stale.days}d behind`
      : 'no qual/Challenger results'}</span>`;
  if (m.ratings_age_days)
    html += `  ·  <span class="warn">ratings ${m.ratings_age_days} days old</span>`;
  if (!m.calibration || Math.abs(m.calibration - 1) < 1e-9)
    html += '  ·  calibration off';
  $('#meta').innerHTML = html;
  $('#venues').innerHTML = m.venues.map(v => `<option value="${esc(v)}">`).join('');
  // the odds the server reads (price.ODDS_HELP) and the curves it fitted,
  // where a pointer or a screen reader asks
  if (m.odds_help)
    for (const s of ['#odds-a', '#odds-b'])
      $(s).title = `${m.odds_help} — compared with the call, never used in it`;
  $('#curves').closest('label').title = (m.curves || []).length
    ? `the ${m.curves.length} fitted residual curves (${m.curves.join(', ')}); untick to price from the ratings alone`
    : 'no residual curves are fitted';
}

/* ------------------------------------------------------------- roster */

let rosterTimer = null;
function rosterSoon() {
  clearTimeout(rosterTimer);
  // new text: an arrow pressed on the old list no longer means a row
  S.arrowed = false;
  rosterTimer = setTimeout(loadRoster, 140);
}

async function loadRoster() {
  // null, not just cleared: pick() reads "a keystroke is still pending" off
  // this, and a stale handle made every Enter reload the list, which reset
  // the highlight -- so ↑/↓ then Enter never worked, and a second
  // "Cerundolo ↵" landed on the brother already in A and did nothing
  clearTimeout(rosterTimer);
  rosterTimer = null;
  const q = $('#q').value.trim();
  const r = await api('/api/players', {
    q,
    surface: $('#surface-filter').value,
    min_pts: $('#min-pts').value,
    sort: $('#sort').value,
    limit: 400,
  });
  S.roster = r.rows;
  S.rosterQ = q;
  // when the best match is already in a slot, highlight the next one that is
  // as good a match and not in a slot -- typing a shared surname twice gives
  // the second brother.  Only as good: a fuzzier hit is somebody else
  // ("Sinner" must not move on to "Steiner"), and a duplicate archive id
  // under the same name is the same player, so Enter then does nothing
  const taken = row => row.id === S.a?.id || row.id === S.b?.id
                    || row.name === S.a?.name || row.name === S.b?.name;
  S.hi = 0;
  S.arrowed = false;
  if (q && r.rows.length && taken(r.rows[0])) {
    const j = r.rows.findIndex(row => row.why === r.rows[0].why && !taken(row));
    if (j > 0) S.hi = j;
  }
  const sort = $('#sort').value;
  const val = row => ({
    p_vs_avg: fmt.p(row.p_vs_avg),
    serve: row.serve.toFixed(4),
    ret: row.ret.toFixed(4),
    pts: fmt.n(row.pts),
    matches: row.matches + ' m',
    form_sd: row.form_sd.toFixed(4),
    name: fmt.p(row.p_vs_avg),
  }[sort] ?? fmt.p(row.p_vs_avg));

  $('#roster-count').textContent = q
    ? (r.n ? `${r.n} match${r.n === 1 ? '' : 'es'} — ↵ picks the highlighted one as ${S.next.toUpperCase()}, ↑↓ to choose another`
           : 'nothing matched — try fewer letters')
    : `${r.n} player${r.n === 1 ? '' : 's'}` + (r.n > r.rows.length ? `, showing ${r.rows.length}` : '')
      + ' — type a name, or ↑↓ then ↵';
  $('#roster-list').innerHTML = r.rows.map((row, i) => `
    <li data-id="${esc(row.id)}" id="ro-${i}" role="option" class="${row.id === S.a?.id ? 'sel-a' : ''}${row.id === S.b?.id ? 'sel-b' : ''}">
      <span class="rk">${row.rank ?? '–'}</span>
      <span class="nm">${esc(row.name)}${row.why && row.why !== 'exact' ? ` <span class="why">${esc(row.why)}</span>` : ''}${row.thin ? ' <span class="why">thin data</span>' : ''}</span>
      <span class="val">${val(row)}</span>
    </li>`).join('') || '<li class="why" role="presentation" style="padding:14px 12px">nothing matched</li>';
  paintHi();
}

/* The highlight is drawn for typed text, or once ↑↓ has moved it; the
   search box points a screen reader at it (a combobox over a listbox). */
function paintHi() {
  const lis = $$('#roster-list li[data-id]');
  const on = !!S.rosterQ || S.arrowed;
  lis.forEach((li, i) => {
    const h = on && i === S.hi;
    li.classList.toggle('hi', h);
    li.setAttribute('aria-selected', h ? 'true' : 'false');
  });
  const q = $('#q');
  if (on && lis[S.hi]) q.setAttribute('aria-activedescendant', lis[S.hi].id);
  else q.removeAttribute('aria-activedescendant');
}

function moveHi(d) {
  const lis = $$('#roster-list li[data-id]');
  if (!lis.length) return;
  // on an empty box nothing is highlighted yet: the first arrow shows where
  // the highlight stands, the next ones move it
  const shown = !!S.rosterQ || S.arrowed;
  S.hi = Math.max(0, Math.min(lis.length - 1, shown ? S.hi + d : S.hi));
  S.arrowed = true;
  paintHi();
  lis[S.hi].scrollIntoView({ block: 'nearest' });
}

/* -------------------------------------------------------- the two slots */

function paintSlots() {
  for (const k of ['a', 'b']) {
    const el = $('#slot-' + k), who = S[k], K = k.toUpperCase();
    el.classList.toggle('filled', !!who);
    el.classList.toggle('next', S.next === k && (!who || (S.a && S.b)));
    $('.who', el).textContent = who ? who.name : `player ${K} — type a name`;
    // what pressing it does, for a pointer and for a screen reader
    const does = who ? `player ${K}: ${who.name} — press to take them out`
                     : `player ${K}: nobody yet — press, then type a name`;
    el.title = does;
    el.setAttribute('aria-label', does);
  }
  $$('#roster-list li').forEach(li => {
    li.classList.toggle('sel-a', li.dataset.id === S.a?.id);
    li.classList.toggle('sel-b', li.dataset.id === S.b?.id);
  });
  // on a phone the index folds away once both players are in, so the call has the screen
  const both = S.a && S.b;
  $('#roster').classList.toggle('tucked', !!(both && narrow()));
  $('#untuck').hidden = !(both && narrow());
  paintCard();
}

/* The Player tab's two buttons say what a press does with the slots as
   they now stand: "is A", "set as B", or "swap to B" for the player already
   on the other side. */
function paintCard() {
  const hd = $('#tab-player .who-hd');
  if (!hd) return;
  const id = hd.dataset.id, name = hd.dataset.name;
  for (const btn of $$('[data-pick]', hd)) {
    const k = btn.dataset.pick, K = k.toUpperCase(), o = k === 'a' ? 'b' : 'a';
    const here = S[k]?.id === id, there = S[o]?.id === id;
    btn.textContent = here ? `is ${K}` : there ? `${S[k] ? 'swap' : 'move'} to ${K}` : `set as ${K}`;
    btn.disabled = here;
    btn.title = here ? '' : there
      ? (S[k] ? `${name} is ${o.toUpperCase()}: the two players change sides, and their entry codes and odds go with them`
              : `${name} is ${o.toUpperCase()}: they move to ${K}, with their entry code and odds`)
      : `put ${name} in as ${K} — that side's entry code and both odds start blank`;
  }
}

/* A slot's entry code and both odds describe the match that was in it.
   Kept for a new player, a stale "Q" moved the next price 3-4 points and the
   market panel compared it with the previous match's odds (2026-12-10). */
function resetSide(k) {
  $('#entry-' + k).value = '';
  $('#odds-a').value = $('#odds-b').value = '';
  oddsNote(null);
}

/* The one way a player goes into a slot: the search box, a click in the
   index, the Player tab's buttons, a link, the example.  The slot starts
   without the last match's entry code and odds, and a player already on the
   other side is refused -- "set as A" on the Player tab skipped both, so the
   next pair was priced with the last one's Q, and on B's own card it made
   A = B (#29, #61).  Returns 'set', 'same' (already there) or 'other' (on the
   other side: nothing done). */
function setSide(k, row) {
  const o = k === 'a' ? 'b' : 'a';
  if (S[k]?.id === row.id) return 'same';
  if (S[o]?.id === row.id) return 'other';
  resetSide(k);
  S[k] = row;
  if (!S.roster.some(r => r.id === row.id)) S.roster.push(row);
  return 'set';
}

/* The players change sides; the entry codes and the odds belong to the
   players, so they change sides too. */
function swapSides() {
  [S.a, S.b] = [S.b, S.a];
  for (const [x, y] of [['#entry-a', '#entry-b'], ['#odds-a', '#odds-b']]) {
    const ex = $(x), ey = $(y);
    [ex.value, ey.value] = [ey.value, ex.value];
  }
}

function choose(id) {
  const row = S.roster.find(r => r.id === id);
  if (!row) return;
  S.focus = row;
  if (S.a?.id === id) { S.a = null; S.next = 'a'; resetSide('a'); }
  else if (S.b?.id === id) { S.b = null; S.next = 'b'; resetSide('b'); }
  else {
    const k = S.next;
    setSide(k, row);
    S.next = !S.a ? 'a' : !S.b ? 'b' : (k === 'a' ? 'b' : 'a');
  }
  paintSlots();
  refresh();
  loadPlayer(id);
}

/* ------------------------------------------------------------ the price */

function conditions() {
  return {
    a: S.a?.id, b: S.b?.id,
    surface: $('#surface').value,
    best_of: $('#best-of').value,
    at: $('#at').value.trim(),
    round: $('#round').value,
    curves: $('#curves').checked ? 1 : 0,
    entry_a: $('#entry-a').value,
    entry_b: $('#entry-b').value,
    odds_a: $('#odds-a').value.trim(),
    odds_b: $('#odds-b').value.trim(),
  };
}

/* the address bar carries the match, so a reload -- or a pasted link -- comes back to it */
function pushState() {
  const c = conditions();
  const keep = Object.entries(c).filter(([k, v]) =>
    k === 'curves' ? v === 0 : (v !== '' && v !== null && v !== undefined));
  const h = new URLSearchParams(keep).toString();
  history.replaceState(null, '', location.pathname + (h ? '#' + h : ''));
}

async function restore() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (!h.toString()) return false;
  // the players first, through setSide like every other way in: it blanks a
  // slot's entry code and the odds, so the link's own are set after it, and
  // it will not put one player on both sides
  S.a = S.b = null;
  let twice = null;
  for (const k of ['a', 'b']) {
    if (!h.get(k)) continue;
    try {
      const p = await api('/api/player', { id: h.get(k) });
      if (p.id && setSide(k, { id: p.id, name: p.name, rank: p.rank, p_vs_avg: p.p_vs_avg,
                               serve: p.serve, ret: p.ret, pts: p.pts, form_sd: p.form_sd,
                               matches: p.matches }) === 'other') twice = p.name;
    } catch { /* an id that no longer rates: leave the slot empty */ }
  }
  const map = { surface: '#surface', best_of: '#best-of', at: '#at', round: '#round',
                entry_a: '#entry-a', entry_b: '#entry-b', odds_a: '#odds-a', odds_b: '#odds-b' };
  // a link is the whole match: what it leaves out is the default, not what
  // the previous match had -- a pasted link used to keep a stale Q, the old
  // odds and the old tournament, and price the new pair with them.  A side
  // left empty (refused, or no longer rated) takes no entry code, and the
  // odds need both players: they described a match that is not on the page
  const kept = { entry_a: !!S.a, entry_b: !!S.b, odds_a: !!(S.a && S.b), odds_b: !!(S.a && S.b) };
  for (const [k, sel] of Object.entries(map))
    $(sel).value = (kept[k] ?? true) ? h.get(k) ?? (k === 'best_of' ? '3' : '') : '';
  $('#curves').checked = h.get('curves') !== '0';
  S.next = !S.a ? 'a' : !S.b ? 'b' : 'a';
  // the tournament it names: a link with neither surface nor format takes
  // both from the archive, and its own round stands either way
  S.venue = { text: null, key: null, ans: null };
  S.auto = { surface: false, best_of: false };
  await resolveVenue({ setControls: !h.has('surface') && !h.has('best_of'),
                       fromLink: true, reprice: false });
  S.focus = S.a;
  paintSlots();
  if (S.a) loadPlayer(S.a.id);
  refresh();
  if (twice) say(`the link names ${twice} on both sides — a player cannot play themselves, so B is empty`);
  return true;
}

/* ------------------------------------------------------ the tournament */
/* What the typed tournament is, asked of the server (/api/venue): the same
   matcher the price uses (features.event_key), so the surface and format
   set here are those of the event the call is priced at.  The page used to
   look the text up in its own table and missed "Rome", "Madrid", "Queen's"
   or "Monte-Carlo" while the server priced them as those events, keeping
   the last tournament's surface and format: after Wimbledon, "Rome" priced
   Michelsen v Navone on grass, best of 5 (#27).  Asked as the text is typed
   (after a pause), and at once on ↵, on leaving the box and on a change. */

const CONTROL = { surface: ['#surface', ''], best_of: ['#best-of', '3'] };   // control, default
const DEFAULT_TEXT = { surface: 'all surfaces', best_of: 'best of 3' };
let venueTimer = null, venueSeq = 0, venueAsk = null;

function venueSoon() {
  clearTimeout(venueTimer);
  venueTimer = setTimeout(() => resolveVenue({ typing: true }), 400);
}

/* Resolve the box's text unless it already is; apply the answer and, unless
   told not to, price again.  One question per text in flight.  A lookup
   while typing ({typing: true}) is not a commit; ↵, leaving the box, a
   price and a link are, and only a commit ties a round to the event. */
function resolveVenue(opts = {}) {
  clearTimeout(venueTimer);
  venueTimer = null;
  const at = $('#at').value.trim();
  const commit = !opts.typing;
  if (at === S.venue.text) { if (commit) tieRound(); return Promise.resolve(false); }
  if (venueAsk && venueAsk.text === at)
    return commit ? venueAsk.promise.then(r => { tieRound(); return r; }) : venueAsk.promise;
  const mine = ++venueSeq;
  const promise = (async () => {
    let v = { ok: false, query: at, why: '' };
    if (at) {
      try { v = await api('/api/venue', { at }); }
      catch (e) { v = { ok: false, query: at, why: `could not look "${at}" up: ${e.message}` }; }
    }
    if (mine !== venueSeq) return false;            // a newer question decides
    venueAsk = null;
    applyVenue(at, v, opts);
    if (commit) tieRound();
    if (opts.reprice !== false) { refresh(); if (S.focus) loadPlayer(S.focus.id); }
    return true;
  })();
  venueAsk = { text: at, promise };
  return promise;
}

/* A resolved edition sets surface and format.  When nothing resolves, what
   the LAST tournament set goes back to the default -- never stays on for
   this one -- and a value set by hand is left alone; the note says which.
   The round belongs to the event it was set for: a "group" left from the
   Tour Finals switched off the in-event update at the next knockout event,
   so naming another event puts it back to auto (#63).  A change of player
   does not, nor does a link, whose round is its own.  A round set with no
   event named, or while a new name was on its way, is tied to the event
   committed next (tieRound) -- not to a half-typed name: typing "Rome"
   resolves "Ro" to Rotterdam on the way. */
function applyVenue(at, v, { setControls = true, fromLink = false } = {}) {
  const key = v.ok ? v.key : null;
  S.venue = { text: at, key, ans: v };
  const reset = [];
  for (const [k, [sel, dflt]] of Object.entries(CONTROL)) {
    const el = $(sel);
    const want = v.ok && v[k] !== null && v[k] !== undefined ? String(v[k]) : null;
    const can = want !== null && [...el.options].some(o => o.value === want);
    if (!setControls) { S.auto[k] = can && el.value === want; continue; }
    if (can) { el.value = want; S.auto[k] = true; }
    else if (S.auto[k]) {
      if (el.value !== dflt) reset.push(k);
      el.value = dflt;
      S.auto[k] = false;
    }
  }
  let round = false;
  if (!$('#round').value) S.roundKey = null;
  else if (fromLink) S.roundKey = key;
  else if (S.roundKey !== null && S.roundKey !== PENDING && key !== S.roundKey) {
    $('#round').value = '';
    S.roundKey = null;
    round = true;
  }
  venueNote(at, v, reset, round, setControls);
}

/* A round not yet tied to an event takes the one now in the box, once the
   box's text is the one resolved */
function tieRound() {
  if ($('#round').value && (S.roundKey === null || S.roundKey === PENDING)
      && $('#at').value.trim() === S.venue.text)
    S.roundKey = S.venue.key;
}

let lastNote = null;
function venueNote(at, v, reset, round, setControls) {
  lastNote = [at, v, reset, round, setControls];
  const el = $('#venue-note');
  const back = [];
  if (reset.length)
    back.push(`the ${reset.map(k => k === 'best_of' ? 'format' : k).join(' and ')} the last tournament set `
              + `${reset.length > 1 ? 'are' : 'is'} back to ${reset.map(k => DEFAULT_TEXT[k]).join(', ')}`);
  if (round) back.push('the round is back to auto, as it was set for the last event');
  let s = '';
  if (!at) s = back.length ? 'no tournament named' : '';
  else {
    s = dash(v.why);
    if (v.ok && v.best_of)
      s += setControls ? ' — surface and format set from it; change them above if this edition differs'
         : (S.auto.surface && S.auto.best_of ? '' : ' — the link’s own surface and format kept');
  }
  if (back.length) s += (s ? '; ' : '') + back.join('; ');
  el.textContent = s;
  el.classList.toggle('bad', !!at && !v.ok);
}

/* Beside the odds boxes: why the server could not use the odds typed (#30),
   or, with one side typed and the other still blank, a hint to type it --
   not an error.  A box is marked invalid only when its own text is not a
   price (the server's market_bad: both when the two imply an impossible
   margin), so the valid half of a pair being typed is never flagged. */
function oddsNote(r) {
  const el = $('#odds-note');
  el.textContent = dash(r?.market_error || r?.market_hint || '');
  el.classList.toggle('bad', !!r?.market_error);
  const bad = r?.market_bad || [];
  for (const [s, k] of [['#odds-a', 'A'], ['#odds-b', 'B']])
    $(s).setAttribute('aria-invalid', bad.includes(k) ? 'true' : 'false');
}

function guideHTML() {
  return `
    <div class="guide">
      <ol>
        <li><b>Type a surname</b> in the box on the left and press <kbd>↵</kbd>. That is player A.</li>
        <li><b>Type another</b> and press <kbd>↵</kbd>. That is player B. Clicking a name works too.</li>
        <li><b>Read the call.</b> Name the tournament above: it sets the surface and format from
            the archive's last edition, and brings in the weather, home advantage and the matches
            already played there. Type the bookmaker's odds to see where the model disagrees.</li>
      </ol>
      <button class="primary" id="example">show me an example</button>
      <span class="small" style="margin-left:12px">the two highest-rated players on file, best of three</span>
    </div>`;
}

async function example() {
  const top = (await api('/api/players', { min_pts: 1500, limit: 2 })).rows;
  if (top.length < 2) return;
  S.a = S.b = null;
  setSide('a', top[0]);
  setSide('b', top[1]);
  S.next = 'a';
  S.focus = S.a;
  paintSlots(); refresh(); loadPlayer(S.a.id);
}

/* a bucket of the closing-line check, by how far the two differed */
const bucketName = b => b.hi === null || b.hi === undefined ? `${b.lo}+ points`
  : b.lo === 0 ? `under ${b.hi} points` : `${b.lo}–${b.hi} points`;

/* What data/market_check.json says, as /api/meta serves it: price.
   market_record works out each bucket's share of the season's gap.  The
   page used to say "all of that gap lives where the two disagree by more
   than 10 points"; the file puts 60% (2025) and 71% (2024) there (#36, #71,
   #97). */
function marketNote() {
  const mk = S.meta?.headline?.market;
  const yrs = mk ? Object.keys(mk).sort().reverse() : [];
  const take = 'A large difference is a reason to look at the player pages, not a price to take.';
  if (!yrs.length) return take;
  const gaps = yrs.map(y => `${Math.abs(mk[y].gap).toFixed(3)} nats ${mk[y].gap > 0 ? 'behind' : 'ahead'} in ${esc(y)} (${fmt.n(mk[y].n)} matches)`);
  const parts = (mk[yrs[0]].buckets || []).map(b0 => {
    const per = yrs.map(y => (mk[y].buckets || []).find(b => b.name === b0.name));
    return `${bucketName(b0)}, ${per.map(b => b && b.share !== null ? fmt.pc(b.share) : '—').join(' and ')}`;
  });
  return `Against Pinnacle's closing line the walk-forward model, before the residual curves, `
    + `was ${gaps.join(' and ')}. Where that gap was, by how far the two differed${yrs.length > 1 ? ` (${yrs.map(esc).join(' and ')})` : ''}: `
    + `${parts.join('; ')}. ${take}`;
}

/* The one-line reading.  Its word is the server's (confidence.tightness,
   the CLI's own "… matchup"): a threshold table here called a match "a
   lean" while the confidence lines said "coin-flip" (#38). */
function reading(r) {
  const favA = r.p_a >= 0.5;
  const fav = favA ? r.a : r.b, other = favA ? r.b : r.a;
  const c = r.confidence;
  return { fav, other, pf: favA ? r.p_a : r.p_b, fair: favA ? r.fair_a : r.fair_b,
           how: c ? `a ${c.tightness} matchup` : '', band: c ? c.band : null };
}

function spoken(r) {
  const x = reading(r);
  return `${x.fav.name} ${fmt.p(x.pf)} against ${x.other.name}${x.how ? ', ' + x.how : ''}, fair odds ${fmt.odds(x.fair)}`
    + (x.band ? `; confidence ${x.band}` : '')
    + (r.market_error ? '; the odds typed were not compared' : '');
}

function priceHTML(r) {
  const surfBit = s => s.surf_w
    ? `surface ${fmt.p(s.surf_w)} on ${fmt.n(s.surf_n)} pts`
    : (r.surface ? 'no surface split' : 'all surfaces');
  const facts = s => [
    `serve ${s.serve.toFixed(4)}`,
    `return ${s.ret.toFixed(4)}`,
    `form_sd ${s.form_sd.toFixed(4)}`,
    `${fmt.n(s.pts)} service pts`,
    surfBit(s),
  ];
  // each player's facts under their name, A's then B's: a wide screen sets
  // the two side by side (style.css, a dense grid), a phone one under the
  // other.  Interleaved, a phone showed ten unlabelled lines (#45)
  const bits = () => ['a', 'b'].map(k =>
    `<div class="${k} hd">${esc(r[k].name)}</div>`
    + facts(r[k]).map(x => `<div class="${k}">${x}</div>`).join('')).join('');

  const rows = [];
  const row = (k, v, note = '') => rows.push(
    `<tr><td>${k}</td><td class="num">${v}</td><td class="note">${note}</td></tr>`);

  row('tour average serve here', r.tour_avg.toFixed(4),
      r.surface ? `on ${r.surface}` : 'all surfaces');
  row('point win on serve', `${r.pa_serve.toFixed(4)} / ${r.pb_serve.toFixed(4)}`,
      'A / B, opponent-adjusted');
  if (r.dens_why) row('conditions', r.dens ? fmt.sg(r.dens) : '—', esc(dash(r.dens_why)));
  if (r.dens_shift) row('air density', fmt.sg(-r.dens_shift),
                        'both serves, symmetric — barely moves a moneyline');
  if (r.curves_on)
    row('residual curves', r.curve_dp ? fmt.sg(r.curve_dp) : '0.0000',
        r.curve_adj
          ? `log-odds ${fmt.sg(r.curve_logit)}, antisymmetric — fitted shapes, not weights`
          : r.curve_detail ? 'the two players’ curve terms are equal, so they cancel'
                           : 'no residual curves are fitted');
  if (r.stage_serve)
    row('three-stage serve', `${r.stage_serve[0].toFixed(4)} / ${r.stage_serve[1].toFixed(4)}`,
        'serve in, won on the first, won on the second — each adjusted for the opponent separately');
  if (r.event_base)
    row('in-event ratings', `as of ${r.event_base}`,
        r.event_update ? 'before this event, plus its matches so far'
                       : 'before this event — every match here is priced from there, as in the walk-forward');
  if (r.event_why === 'group stage')
    row('in-event update', 'off', 'group stage: a round-robin match is priced without its group\'s other results, as the walk-forward does (it cannot tell their order) — for a knockout match set the round (semi-final, say; knockout when unsure)');
  else if (r.event_why === 'no serve stats')
    row('in-event update', 'off', 'the matches here carry no serve stats, so there is nothing to bank');
  (r.event_update || []).forEach(e =>
    row(`in-event · ${esc(e.name)}`, `${fmt.sg(e.d_serve)} / ${fmt.sg(e.d_ret)}`,
        `${e.matches} match${e.matches === 1 ? '' : 'es'} here, ${Math.round(e.pts)} service points — serve / return`));
  (r.news || []).forEach(n =>
    row(`news · ${esc(n.name)}`, `${fmt.sg(n.d_serve)} / ${fmt.sg(n.d_ret)}`
        + (n.var_x > 1 ? ` · sd ×${n.var_x.toFixed(2)}` : '')
        + (n.retire ? ` · retire ${(100 * n.retire).toFixed(0)}%` : ''),
        `severity ${n.severity}${n.issue ? ', ' + esc(n.issue) : ''} · ${esc(n.area)} · ${esc(n.sourcing)} · ${n.age_days}d old, decay ${n.decay.toFixed(2)}${n.played_since ? `, ${n.played_since} matches since` : ''}`));
  if (r.calibration) row('calibration', `${r.p_raw.toFixed(4)} → ${r.p_a.toFixed(4)}`,
                         `slope ${r.calibration.toFixed(3)}`);

  const c = r.confidence;
  const conf = c ? `
    <h3>how far to trust this one</h3>
    <div class="rows">
      <div class="r"><div class="k">band</div>
        <div class="v"><span class="band ${c.band}">${c.band}</span></div>
        <div class="s">${c.realised && c.realised.surprise !== null && c.realised.surprise !== undefined
          ? `on ${fmt.n(c.realised.n)} held-out matches this band came out ${fmt.sg(c.realised.surprise)} nats worse than the model's own confidence implied — re-derived with the model`
          : 'no measurement on file for this band'}</div></div>
      <div class="r"><div class="k">thinner side</div>
        <div class="v">${fmt.n(c.min_pts)}</div>
        <div class="s">service points behind the weaker-measured rating. Above 1,500 this
          stopped sorting the error when the band was re-derived, so it no longer moves the
          band; below 1,500 the harness never scores a match, so the band assumes the worst</div></div>
      <div class="r"><div class="k">recent matches</div>
        <div class="v">${c.matches_28d ?? '—'}</div>
        <div class="s">${c.matches_28d === null ? 'name a tournament to establish this' : 'in 28 days, thinner side'}</div></div>
      <div class="r"><div class="k">matchup</div>
        <div class="v">${c.tightness}</div>
        <div class="s">kept out of the band on purpose — a coin flip is uncertain, not untrustworthy</div></div>
      ${c.comeback ? `<div class="r"><div class="k">layoff</div>
        <div class="v mark">${c.comeback === 2 ? 'both' : 'one player'}</div>
        <div class="s">60+ days out and no match here yet — the heaviest term in the band</div></div>` : ''}
      <div class="r"><div class="k">vs the market</div>
        <div class="v">${fmt.sg(c.deficit)}</div>
        <div class="s">this band's measured deficit against Pinnacle closing, on the
          odds-joined matches. It is the independent check on the band rather than what
          the band was fitted to. LOW comes out clearly worse on it, but GOOD and FAIR come
          out level, so the step between those two rests on the band's own measurement above</div></div>
      ${(r.news || []).length ? `<div class="r"><div class="k">news on file</div>
        <div class="v mark">severity ${Math.max(...r.news.map(n => n.severity))}</div>
        <div class="s">reported beside the band, not inside it: the band was measured before this input existed</div></div>` : ''}
    </div>` : '';

  // each player's curve inputs -- the six fitted curves' own, nothing the
  // dropped event curves read (games won and sets lost at the event, #106)
  const curveRows = (r.curve_detail || []).map(d => {
    const bits = [];
    if (d.age !== null && d.age !== undefined) bits.push(`age ${d.age.toFixed(1)}`);
    bits.push(`${d.matches_28d} in 28d`);
    if (d.form_spw !== null && d.form_spw !== undefined)
      bits.push(`serve ${fmt.sg(d.form_spw)} vs their own year`);
    bits.push(entryName(d.entry) ? `entered as ${esc(entryName(d.entry))}` : 'entry unknown');
    if (d.resid_prior !== null && d.resid_prior !== undefined)
      bits.push(`beats the point model by ${fmt.pts(d.resid_prior)} pts historically`);
    if (d.home === 1) bits.push(`<b style="color:var(--mark)">at home (${esc(d.ioc)})</b>`);
    else if (d.home === 0) bits.push(`away (${esc(d.ioc)})`);
    return `
    <tr><td>${esc(d.name)}</td>
        <td class="num">${fmt.sg(d.adj)}</td>
        <td class="note">${bits.join(' · ')}</td></tr>`;
  }).join('');

  const flags = [];
  if (r.stale) flags.push(STATIC
    ? `<div class="flag">The newest match in this copy's data is ${r.stale.end}, ${r.stale.days} days before its ratings: those days' results are not in this price.</div>`
    : `<div class="flag">The newest match in the data is ${r.stale.end} — ${r.stale.days} days of results are missing. Run <code>python3 update.py</code>.</div>`);
  // the static copy has no update.py to run: it says what the price lacks
  if (r.supplement_stale) flags.push(`<div class="flag">${r.supplement_stale.end
    ? `Qualifying and Challenger results end ${r.supplement_stale.end}, ${r.supplement_stale.days} days before the rest of the data: a player who plays mostly below the main tour is rated without his recent matches.`
    : 'No qualifying or Challenger results are on disk: a player who plays mostly below the main tour is rated on his main-draw matches alone.'}${STATIC ? '' : ' Run <code>python3 update.py</code>.'}</div>`);
  if (r.ratings_age) flags.push(STATIC
    ? `<div class="flag">This copy's ratings were built on ${r.ratings_age.asof}, ${r.ratings_age.days} days ago: matches played since are not in this price.</div>`
    : `<div class="flag">The ratings are as of ${r.ratings_age.asof}, ${r.ratings_age.days} days ago: matches played since are not in this price. The weekly refresh is overdue (<code>python3 update.py</code>, then <code>sh tools/refit_chain.sh</code>).</div>`);
  if (!r.calibration) flags.push(`<div class="flag">Calibration is off by measurement${
    r.calibration_measured ? ` (slope ${r.calibration_measured.toFixed(3)} was measured; applying it made test loss worse)` : ''}.</div>`);
  if (!r.tournament)
    flags.push(`<div class="flag quiet">No tournament named, so no weather, no home advantage, no in-event update and no entry code from the archive's rows there — name one above for the full call.</div>`);

  // the one-line reading, and the market check if odds were typed
  const x = reading(r);
  const rnd = roundName(r.round);
  const summary = `${r.a.name} v ${r.b.name}${r.surface ? ', ' + r.surface : ''}, best of ${r.best_of}${r.tournament ? ', ' + r.tournament : ''}${rnd ? ', round: ' + rnd : ''}: `
    + `${r.a.name} ${fmt.p(r.p_a)} (fair ${fmt.odds(r.fair_a)}), ${r.b.name} ${fmt.p(r.p_b)} (fair ${fmt.odds(r.fair_b)})`
    + (c ? `; confidence ${c.band}` : '') + `; as of ${r.asof}`;
  const verdict = `
    <p class="verdict"><span><b>${esc(x.fav.name)}</b> ${fmt.p(x.pf)}${x.how ? ', ' + x.how : ''} — fair odds ${fmt.odds(x.fair)}${
      c ? `; confidence <span class="band ${c.band}">${c.band}</span>` : ''}${
      rnd ? `; round <b>${esc(rnd)}</b>, as set above` : ''}.</span>
      <button class="ghost copy" data-copy="${esc(summary)}">copy the call</button><span class="copied" role="status"></span></p>`;

  const mk = r.market;
  const market = mk ? (() => {
    const big = Math.abs(mk.edge_a);
    const who = mk.edge_a > 0 ? r.a.name : r.b.name;
    const said = big < 0.02
      ? 'under two points apart: the model and the market agree'
      : `the model likes <b>${esc(who)}</b> ${fmt.pts(big).slice(1)} points more than the market does`;
    return `
    <h3>against the odds you typed</h3>
    <div class="rows market">
      <div class="r"><div class="k">market says</div>
        <div class="v">${fmt.p(mk.implied_a)} / ${fmt.p(mk.implied_b)}</div>
        <div class="s">A / B, after removing the ${fmt.p(mk.overround)} margin from ${mk.odds_a.toFixed(2)} / ${mk.odds_b.toFixed(2)} (decimal)</div></div>
      <div class="r"><div class="k">model says</div>
        <div class="v">${fmt.p(r.p_a)} / ${fmt.p(r.p_b)}</div>
        <div class="s">the call above</div></div>
      <div class="r"><div class="k">difference</div>
        <div class="v ${big < 0.02 ? 'agree' : big >= 0.05 ? 'mark' : ''}">${fmt.pts(mk.edge_a)} / ${fmt.pts(mk.edge_b)}</div>
        <div class="s">${said}</div></div>
    </div>
    <div class="flag quiet">${marketNote()}</div>`;
  })() : '';

  // a call the news moved goes into the news log only when asked: showing
  // it writes nothing, since the page asks again on every change of a
  // control (#41, #73).  The public copy stores nothing
  const record = (r.news || []).length && !STATIC ? `
    <div class="flag quiet record">
      <button class="ghost" id="record">record this price</button><span class="recorded" role="status"></span>
      The news on file moved this call. Recording it keeps the call, the call without the news and the
      conditions set above in <code>data/news_applied.jsonl</code>, the archive the news weight is to be
      fitted from; nothing is kept otherwise. Once per match, conditions and day: recording again replaces it.
    </div>` : '';

  return `
    <div class="call">
      <div class="side a${r.p_a >= 0.5 ? ' fav' : ''}">
        <div class="nm">${esc(r.a.name)}</div>
        <div class="p">${fmt.p(r.p_a)}</div>
        <div class="fair">${fmt.odds(r.fair_a)}</div>
      </div>
      <div class="mid">FAIR<br>ODDS</div>
      <div class="side b${r.p_b > 0.5 ? ' fav' : ''}">
        <div class="nm">${esc(r.b.name)}</div>
        <div class="p">${fmt.p(r.p_b)}</div>
        <div class="fair">${fmt.odds(r.fair_b)}</div>
      </div>
    </div>
    <div class="bar"><i class="ba" style="width:${r.p_a * 100}%"></i><i class="bb" style="width:${r.p_b * 100}%"></i></div>
    ${verdict}
    <div class="bits">${bits()}</div>
    ${flags.join('')}
    ${market}
    <h3>what moved the number</h3>
    <table class="kv">${rows.join('')}</table>
    ${record}
    ${curveRows ? `<h3>the curves, player by player</h3><table class="kv">${curveRows}</table>` : ''}
    ${conf}
    <details class="raw"><summary>raw output — exactly what <code>tennis.py price</code> prints</summary><pre>${esc(r.text.trim())}</pre></details>`;
}

/* ------------------------------------------------------------- totals */

function totalsHTML(r) {
  const max = Math.max(...r.dist.map(d => d.p));
  const bars = r.dist.map(d => `
    <div class="col ${Math.abs(d.games - r.corrected_mean) < 1 ? 'mid' : ''}"
         style="height:${(d.p / max) * 100}%" title="${d.games} games — ${fmt.p(d.p)}"></div>`).join('');
  const axis = r.dist.map(d => `<span>${d.games % 5 === 0 ? d.games : ''}</span>`).join('');

  const ladder = r.ladder.map(l => `
    <tr><td>${l.line.toFixed(1)}</td>
        <td>${fmt.p(l.over)}</td>
        <td>${fmt.p(1 - l.over)}</td>
        <td>${fmt.odds(1 / Math.max(l.over, 1e-9))}</td>
        <td>${fmt.odds(1 / Math.max(1 - l.over, 1e-9))}</td>
        <td class="loss">${fmt.p(l.over_sim)}</td></tr>`).join('');

  const sets = r.scorelines.map(s => `
    <tr><td>${s.a}–${s.b}</td><td>${fmt.p(s.p)}</td><td class="loss">${esc(s.who)}</td></tr>`).join('');

  return `
    <div class="rows">
      <div class="r"><div class="k">expected games</div>
        <div class="v mark">${r.corrected_mean.toFixed(2)}</div>
        <div class="s">after the fitted bias correction of ${(-r.bias).toFixed(2)} games</div></div>
      <div class="r"><div class="k">raw simulation</div>
        <div class="v">${r.mean_games.toFixed(2)}</div>
        <div class="s">independent points finish matches later than real ones do — this is the number the correction fixes</div></div>
      <div class="r"><div class="k">mean sets</div>
        <div class="v">${r.mean_sets.toFixed(2)}</div>
        <div class="s">${fmt.n(r.mean_points)} points over ${fmt.n(r.n)} simulations</div></div>
      <div class="r"><div class="k">P(${esc(r.a)})</div>
        <div class="v">${fmt.p(r.p_a)}</div>
        <div class="s">simulated; the exact recursion says ${r.p_exact.toFixed(4)}</div></div>
    </div>

    <h3>total games, corrected</h3>
    <div class="hist">${bars}</div>
    <div class="axis">${axis}</div>

    <h3>lines</h3>
    <div class="tw"><table class="data">
      <tr><th>line</th><th>over</th><th>under</th><th>fair over</th><th>fair under</th><th>sim over, uncorrected</th></tr>
      ${ladder}
    </table></div>

    <h3>set scores</h3>
    <table class="data"><tr><th>sets</th><th>p</th><th>winner</th></tr>${sets}</table>

    ${r.curves_note ? `<div class="flag">The residual curves are <b>not</b> in these numbers. They adjust P(win) directly and there is no principled way to push a match-level shift into per-point serve probabilities. Price and Totals differ by that amount.</div>` : ''}
    <div class="flag">There are no totals odds on file, so nothing here has been scored against a market. Discrimination was validated against realised scores; the level correction was fitted and validated out of sample.</div>

    <details class="raw"><summary>raw output — exactly what <code>tennis.py sim</code> prints</summary><pre>${esc(r.text.trim())}</pre></details>`;
}

/* ------------------------------------------------------------- player */

/* What the fitted curves say, as sentences: their sizes come from
   fitted_curves.json through /api/meta (price.curve_effects -- a bucket's
   shift in win probability at evens), not from text typed here, which had
   qualifiers beating their price by "about two points" against a fitted
   3.5 and lucky losers missing by two against 0.9 (#36, #97). */
const beat = (who, v) => `${who} ${v >= 0 ? 'beat' : 'miss'} their price by ${fmt.abs(v)} points`;
function curveSays(name) {
  const ce = S.meta?.curve_effects?.[name];
  if (!ce) return '';
  const bk = ce.buckets || [];
  if (name === 'entry' && ce.by_code)
    return `${beat('qualifiers', ce.by_code.Q)} at evens, ${beat('lucky losers', ce.by_code.LL)} (the fitted entry curve)`;
  if (name === 'home') {
    const home = bk.find(b => b.lo === 1), away = bk.find(b => b.lo === 0);
    return home && away ? `${beat('players at home', home.points)} at evens, ${beat('away players', away.points)}` : '';
  }
  if (name === 'age' && bk.length > 1) {
    const n = Object.keys(S.meta.curve_effects).length;
    return `from ${fmt.pts(bk[0].points)} points under ${bk[0].hi} to ${fmt.pts(bk.at(-1).points)} at ${bk.at(-1).lo} and over, at evens`
      + (ce.rank === 1 ? ` — the widest of the ${n} fitted curves` : '');
  }
  return '';
}

let cardSeq = 0;
async function loadPlayer(id) {
  const el = $('#tab-player');
  // the same player again (a control changed): keep the card up until the new one is in
  if ($('.who-hd', el)?.dataset.id !== id) el.innerHTML = '<div class="spinner">reading the card…</div>';
  const mine = ++cardSeq;
  // the call's own inputs for this player: the round, the surface and the
  // entry code of the side they are on, so the card's curve terms are the
  // call's (#39)
  const k = S.a?.id === id ? 'a' : S.b?.id === id ? 'b' : null;
  const asked = { round: $('#round').value, surface: $('#surface').value,
                  entry: k ? $('#entry-' + k).value : '' };
  let p;
  try { p = await api('/api/player', { id, at: $('#at').value.trim(), ...asked }); }
  catch (e) { if (mine === cardSeq) el.innerHTML = `<div class="flag bad">${esc(e.message)}</div>`; return; }
  if (mine !== cardSeq) return;

  const w = p.workload;
  const splits = p.surface_splits.map(s => `
    <tr><td>${esc(s.surface)}</td>
        <td>${fmt.n(s.n)}</td>
        <td>${s.serve.toFixed(4)}</td>
        <td>${fmt.sg(s.d_serve)}</td>
        <td>${fmt.p(s.w_serve)}</td>
        <td>${s.ret.toFixed(4)}</td>
        <td>${fmt.sg(s.d_ret)}</td>
        <td>${fmt.p(s.w_ret)}</td>
        <td>${fmt.p(s.p_vs_avg)}</td></tr>`).join('');

  const recent = p.recent ? p.recent.map(m => `
    <tr><td>${m.date.slice(0, 4)}-${m.date.slice(4, 6)}-${m.date.slice(6)}</td>
        <td>${esc(m.event)}</td><td>${esc(m.round)}</td>
        <td class="${m.won ? 'win' : 'loss'}">${m.won ? 'won' : 'lost'}</td>
        <td>${esc(m.opponent)}</td>
        <td>${esc(m.score)}${m.retired ? ' <b>ret</b>' : ''}${m.walkover ? ' <b>w/o</b>' : ''}</td>
        <td>${m.serve_pct === null ? '—' : fmt.p(m.serve_pct)}</td>
        <td>${m.days_rest ?? '—'}</td>
        <td>${m.matches_28d ?? '—'}</td></tr>`).join('')
    : `<tr><td colspan="9" class="loss">${p.recent_ready ? 'no matches' : 'deriving the workload table (about nine seconds after start-up) — reopen this tab'}</td></tr>`;

  const volatile = p.form_sd > S.meta.tour_form_sd;
  const side = k ? k.toUpperCase() : null;
  const entryNote = asked.entry
    ? `as set above for ${side} — the call reads the same code`
    : entryName(w.entry)
      ? 'from the archive’s rows at this event — the results feed carries the draw prefix since 2026-09-14'
      : `unknown until they have played here, or until you set it above${side ? ` (${side} entered as)` : ''} — ${curveSays('entry')}`;
  el.innerHTML = `
    <div class="who-hd" data-id="${esc(p.id)}" data-name="${esc(p.name)}">
      <h2>${esc(p.name)}</h2>
      <span class="rk">#${p.rank} by model rating</span>
      <button data-pick="a"></button>
      <button data-pick="b"></button>
    </div>

    <div class="rows">
      <div class="r"><div class="k">against a tour average</div>
        <div class="v mark">${fmt.p(p.p_vs_avg)}</div>
        <div class="s">the model at a fixed reference, best of three — not a new quantity</div></div>
      <div class="r"><div class="k">serve / return</div>
        <div class="v">${p.serve.toFixed(4)}</div>
        <div class="s">return ${p.ret.toFixed(4)} · the tour serves ${S.meta.tour_avg.toFixed(4)}</div></div>
      <div class="r"><div class="k">form volatility</div>
        <div class="v">${p.form_sd.toFixed(4)}</div>
        <div class="s">${volatile ? 'more volatile' : 'steadier'} than the tour (${S.meta.tour_form_sd.toFixed(3)})${p.raw_sd ? `, own estimate ${p.raw_sd.toFixed(4)}` : ''}</div></div>
      <div class="r"><div class="k">data behind it</div>
        <div class="v">${fmt.n(p.pts)}</div>
        <div class="s">recency-weighted service points, over ${p.matches} matches</div></div>
    </div>

    <h3>right now</h3>
    <table class="kv">
      <tr><td>matches in the last 28 days</td><td class="num">${w.matches_28d}</td>
          <td class="note">the curves read this as rust, not fatigue — cold players underperform</td></tr>
      <tr><td>at ${p.tournament ? esc(p.tournament) : 'this event'}</td>
          <td class="num">${p.tournament ? w.event_matches : '—'}</td>
          <td class="note">${p.tournament
            ? `matches here so far${w.event_matches ? `: ${w.event_gwp === null ? 'no games' : fmt.p(w.event_gwp) + ' of games won'}, ${w.event_sets_lost ?? 0} sets lost, ${w.event_minutes} min` : ''}`
            : 'name a tournament above to see their matches there'}</td></tr>
      ${p.round ? `<tr><td>round</td><td class="num">${esc(roundName(p.round))}</td>
          <td class="note">as set above — the call uses the same; a group match leaves out the group's other results</td></tr>` : ''}
      <tr><td>age</td>
          <td class="num">${w.age ? w.age.toFixed(1) : '—'}</td>
          <td class="note">${curveSays('age') ? curveSays('age') + ': ' : ''}a decaying rating lags a
            rising player and over-states a falling one</td></tr>
      <tr><td>recent serve level</td>
          <td class="num">${w.form_spw === null || w.form_spw === undefined ? '—' : fmt.sg(w.form_spw)}</td>
          <td class="note">${w.form_spw === null || w.form_spw === undefined
            ? 'needs 150 service points in 28 days and 800 in a year'
            : 'last 28 days against their own last 365 — margin, not match count'}</td></tr>
      <tr><td>beats the point model by</td>
          <td class="num">${w.resid_prior === null || w.resid_prior === undefined ? '—' : fmt.pts(w.resid_prior) + ' pts'}</td>
          <td class="note">${w.resid_prior === null || w.resid_prior === undefined
            ? 'needs 15 priced matches on record'
            : 'their own history against the model, shrunk — what the serve and return numbers miss about this player'}</td></tr>
      <tr><td>entered as</td>
          <td class="num">${entryName(w.entry) ? esc(entryName(w.entry)) : '—'}</td>
          <td class="note">${entryNote}</td></tr>
      <tr><td>country</td>
          <td class="num">${w.ioc ?? '—'}</td>
          <td class="note">${w.home === 1
            ? `<b style="color:var(--mark)">playing at home</b> — ${curveSays('home')}`
            : w.home === 0
              ? `away${w.home_km ? ` — ${fmt.n(w.home_km)} km from home` : ''}`
              : 'name a tournament above to see whether this is home'}</td></tr>
      <tr><td>days since their last event</td>
          <td class="num">${w.days_rest ?? '—'}</td>
          <td class="note">${w.comeback
            ? '<b style="color:var(--mark)">returning from a layoff</b> — 60+ days out and no match here yet'
            : w.event_matches ? 'already playing at this event' : 'measured from when that event started'}</td></tr>
      <tr><td>curve adjustment</td><td class="num">${fmt.sg(w.curve_adj)}</td>
          <td class="note">this player's own term, from the call's tournament, round, surface and entry code — the call takes it minus the opponent's</td></tr>
    </table>

    <h3>surface splits</h3>
    ${splits ? `<div class="tw"><table class="data">
      <tr><th>surface</th><th>n_eff</th><th>serve</th><th>Δ</th><th>weight</th><th>return</th><th>Δ</th><th>weight</th><th>vs avg</th></tr>
      ${splits}</table></div>
      <div class="sub" style="color:var(--faint);font:11px var(--mono);margin-top:6px">
        Δ is the shift from the overall rating; weight is how much of it survives shrinkage — empirical Bayes, not a chosen constant.</div>`
      : '<div class="empty">no surface split — not enough on any one surface</div>'}

    <h3>recent matches</h3>
    <div class="tw"><table class="data">
      <tr><th>date</th><th>event</th><th>rd</th><th></th><th>opponent</th><th>score</th><th>serve won</th><th>rest</th><th>28d</th></tr>
      ${recent}
    </table></div>

    <h3>injury and player news</h3>
    <div class="newsbox" id="newsbox"><div class="msg">loading…</div></div>`;

  paintCard();
  renderNews(p.id, p.name);

  $$('#tab-player [data-pick]').forEach(btn => btn.onclick = () => {
    const k = btn.dataset.pick;
    const row = S.roster.find(r => r.id === p.id)
      || { id: p.id, name: p.name, p_vs_avg: p.p_vs_avg, serve: p.serve, ret: p.ret,
           pts: p.pts, form_sd: p.form_sd, matches: p.matches, rank: p.rank };
    const done = setSide(k, row);
    if (done === 'same') return;
    // the player is on the other side: the button said "swap to", and the two change places
    if (done === 'other') swapSides();
    S.focus = row;
    S.next = !S.a ? 'a' : !S.b ? 'b' : (k === 'a' ? 'b' : 'a');
    paintSlots(); refresh();
    if (S.a && S.b) showTab('price');
  });
}


/* ---------------------------------------------------------------- news */
/* The one input to the model that is not derived from the archive. It is
   validated on the way in and logged on the way out, and the panel says
   plainly that the weights are a prior rather than a measurement. */

/* The app's two writes, POST /api/news and POST /api/record: JSON, with
   this run's token (app.py, TOKEN). */
async function post(path, body) {
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Tennis-Token': TOKEN },
    body: JSON.stringify(body),
  });
  const j = await res.json();
  if (j.error) throw new Error(j.error);
  return j;
}
const postNews = body => post('/api/news', body);

async function renderNews(id, name) {
  const box = $('#newsbox');
  if (!box) return;
  let d;
  try { d = await api('/api/news', { id }); }
  catch (e) { box.innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; return; }
  // picking the next player re-renders the page while this was loading;
  // this box is gone, and wiring its buttons would throw
  if (!box.isConnected) return;

  const r = d.report, eff = d.effect;
  const current = r ? `
    <div class="msg">on file: severity <b>${r.fitness.severity}</b>
      · ${esc(r.fitness.area || 'other')} · ${esc(r.fitness.sourcing || 'reported')}
      · as of ${esc(r.as_of)}${r.fitness.issue ? ' · ' + esc(r.fitness.issue) : ''}
      ${eff ? `<br>applies serve ${fmt.sg(eff.d_serve)}, return ${fmt.sg(eff.d_ret)}
        (decay ${eff.decay.toFixed(2)} after ${eff.age_days}d${eff.played_since ? `, ${eff.played_since} matches since` : ''})` : ''}
      ${r.available === false ? '<br><b>marked unavailable — the model will refuse to price them</b>' : ''}
    </div>` : '<div class="msg">nothing on file. An absence of news is itself a reading.</div>';

  // a copy that cannot store anything shows what is on file, not a form
  // that could only end in an error after it was filled in
  if (d.read_only) {
    box.innerHTML = `${current}<div class="flag quiet" style="margin-top:12px">${esc(d.read_only_why || 'read-only')}</div>`;
    return;
  }

  box.innerHTML = `
    <h4>step 1 · give this prompt to an assistant with a browser</h4>
    <pre id="news-prompt">${esc(d.prompt)}</pre>
    <div class="act">
      <button class="ghost" id="news-copy">copy prompt</button>
      <span class="msg" id="news-copied" role="status"></span>
    </div>
    <h4 style="margin-top:16px">step 2 · paste what it returns</h4>
    <textarea id="news-json" aria-label="the report the assistant returned, as JSON" placeholder='{"player": "${esc(name)}", "as_of": "…", "available": true, "fitness": {…}, "sources": […]}'></textarea>
    <div class="act">
      <button id="news-save">store report</button>
      ${r ? '<button class="ghost" id="news-clear">clear</button>' : ''}
      <span class="msg" id="news-msg" role="status"></span>
    </div>
    ${current}
    <div class="flag quiet" style="margin-top:12px">These weights are a <b>prior, not a fit</b>.
      Every other number in the model was measured on walk-forward residuals; this one cannot
      be, because no archive exists of what the news said on the morning of each past match.
      Severity 1 / 2 / 3 move a reference match 2, 6 and 13 points. A price a report moved is
      kept, so this can be measured later, when you record it (the button under the call) or
      price the match at the command line.</div>`;

  $('#news-copy').onclick = async () => {
    try { await navigator.clipboard.writeText(d.prompt); $('#news-copied').textContent = 'copied'; }
    catch { $('#news-copied').textContent = 'select the text above and copy'; }
    setTimeout(() => { const el = $('#news-copied'); if (el) el.textContent = ''; }, 2500);
  };
  $('#news-save').onclick = async () => {
    const msg = $('#news-msg');
    msg.className = 'msg'; msg.textContent = 'storing…';
    try {
      await postNews({ id, report: $('#news-json').value });
      msg.textContent = 'stored';
      renderNews(id, name); refresh();
    } catch (e) { msg.className = 'msg bad'; msg.textContent = e.message; }
  };
  const cl = $('#news-clear');
  if (cl) cl.onclick = async () => {
    const msg = $('#news-msg');
    try {
      await postNews({ id, clear: true });
      renderNews(id, name); refresh();
    } catch (e) { msg.className = 'msg bad'; msg.textContent = e.message; }
  };
}

/* --------------------------------------------------------------- model */

async function loadAbout() {
  const v = await api('/api/variables');
  const m = S.meta, h = m.headline || {};
  // the status is price.VARIABLES' own: every other one used to print as
  // "recorded", so h2h (IGNORED) read as kept for later use
  const rows = v.rows.map(r => `
    <tr><td>${esc(r.name)}</td>
        <td class="num">${r.status === 'LIVE' ? '<b style="color:var(--mark)">LIVE</b>' : `<span class="note">${esc(String(r.status).toLowerCase())}</span>`}</td>
        <td class="note">${esc(dash(r.note))}</td></tr>`).join('');

  const f5 = x => (x === null || x === undefined) ? '—' : Number(x).toFixed(5);
  const num = x => x !== null && x !== undefined;
  // the model's margin over a baseline (its log loss minus the model's), which can go either way
  const ahead = (mg, t, tw) => !num(mg) ? '' :
    `${mg >= 0 ? 'the model beats it' : 'it beats the model'} by ${Math.abs(mg).toFixed(4)} nats` +
    (num(t) ? ` (paired t ${Math.abs(t).toFixed(1)}${num(tw) ? `, ${Math.abs(tw).toFixed(1)} clustered by week` : ''})` : '');
  // the same after the residual curves, applied out of sample (tools/curves.py elo)
  const ac = h.elo_after_curves || {};
  const curved = k => ac[k] && num(ac[k].margin) ?
    `; with the residual curves, the price that ships ${ac[k].margin >= 0 ? 'beats it' : 'trails it'} by ${Math.abs(ac[k].margin).toFixed(4)} nats (t ${Math.abs(ac[k].t).toFixed(1)}, ${Math.abs(ac[k].t_week).toFixed(1)} by week)` : '';
  // the joined matches the market check leaves out, and why
  // (tools/odds/m4.py); the count is price.market_record's left_out
  const why = { under_min_pts: k => `with a player under ${fmt.n(k.min_pts ?? 1500)} service points`,
                walkover: () => 'walkovers', no_stats: () => 'without usable serve stats',
                no_price: () => 'without a closing price',
                duplicate_join: () => 'joined by two odds rows, so their own closing price is unknown' };
  const dropped = k => {
    const parts = Object.entries(k.dropped || {}).filter(([, c]) => c)
      .map(([r, c]) => `${fmt.n(c)} ${why[r] ? why[r](k) : esc(r)}`);
    return num(k.joined) && num(k.left_out) && parts.length ? `; of ${fmt.n(k.joined)} joined, ${fmt.n(k.left_out)} are left out: ${parts.join(', ')}` : '';
  };
  // price.market_record: each season's gap and, per disagreement bucket,
  // that bucket's share of it -- worked out in Python, printed here
  const market = Object.entries(h.market || {}).sort((a, b) => b[0].localeCompare(a[0])).map(([yr, k]) => `
      <tr><td>${esc(yr)}: model, walk-forward</td><td class="num">${f5(k.model)}</td>
          <td class="note">log loss on ${fmt.n(k.n)} matches joined to Pinnacle closing odds (${esc(k.note || 'before the residual curves')})${dropped(k)}</td></tr>
      <tr><td>${esc(yr)}: Pinnacle closing, devigged</td><td class="num">${f5(k.closing)}</td>
          <td class="note">the model is ${Math.abs(k.gap).toFixed(3)} nats ${k.gap > 0 ? 'behind' : 'ahead'}; by how far the two differ, the share of that gap: ${
            (k.buckets || []).map(b => `${bucketName(b)} ${b.share === null ? '—' : fmt.pc(b.share)} (n ${fmt.n(b.n)})`).join(', ')}</td></tr>`).join('');

  $('#tab-about').innerHTML = `
    <h3>fitted state</h3>
    <table class="kv">
      <tr><td>as of</td><td class="num">${m.asof}</td><td class="note">ratings decay to this day; nothing after it is used</td></tr>
      <tr><td>newest match in the data</td><td class="num">${m.data_end ?? '—'}</td>
          <td class="note">${m.stale_days > 21
            ? `<b style="color:var(--mark)">${m.stale_days} days behind</b>${STATIC ? ' when this copy was built' : ' — run update.py'}`
            : 'current'}</td></tr>
      <tr><td>tour average serve</td><td class="num">${m.tour_avg.toFixed(5)}</td><td class="note"></td></tr>
      <tr><td>tour-wide form_sd</td><td class="num">${m.tour_form_sd.toFixed(4)}</td><td class="note">per-player values shrink toward this</td></tr>
      <tr><td>form_scale</td><td class="num">${m.form_scale ?? '—'}${m.form_scale_bo5 != null ? ` / ${m.form_scale_bo5}` : ''}</td><td class="note">fitted by backtest.py${m.form_scale_bo5 != null ? '; the second is best of five, between two players with their own volatility estimate' : ''}</td></tr>
      ${m.unrated_dc ? `<tr><td>unrated at a Davis Cup tie</td><td class="num">−${m.unrated_dc}</td><td class="note">a player with no rating at all, on serve and on return, below the pool centre</td></tr>` : ''}
      <tr><td>refit cadence</td><td class="num">${h.refit_days ? h.refit_days + ' days' : '—'}</td><td class="note">how often the harness refits the ratings — a model parameter, measured</td></tr>
      <tr><td>surface carry cap</td><td class="num">${h.carry_cap ?? '—'}</td><td class="note">recent form carried onto the surface rating, at most this much</td></tr>
      <tr><td>density weight</td><td class="num">${m.dens_w ?? '—'}</td><td class="note">real, and nearly worthless for a moneyline — it is symmetric</td></tr>
      <tr><td>calibration</td><td class="num">${!m.calibration || Math.abs(m.calibration - 1) < 1e-9 ? 'OFF' : m.calibration.toFixed(3)}</td>
          <td class="note">${m.calibration_measured ? `slope ${m.calibration_measured.toFixed(3)} measured` : ''}</td></tr>
      <tr><td>residual curves</td><td class="num">${m.curves.length}</td><td class="note">${esc(m.curves.join(', ')) || 'none fitted'}</td></tr>
    </table>

    <h3>measured</h3>
    <table class="kv">
      <tr><td>model, held-out test</td><td class="num">${f5(h.test_log_loss)}</td>
          <td class="note">log loss on ${h.test_matches ? fmt.n(h.test_matches) + ' test matches' : 'the test half'}, the shipped path before the residual curves and news (${h.fitted_on ? esc(h.fitted_on) : 'walk-forward'})</td></tr>
      ${h.elo_surface_log_loss ? `<tr><td>Elo, surface-blended${num(h.elo_surface_k) ? ` (K ${h.elo_surface_k}/(n+5)<sup>${h.elo_surface_shape}</sup>, ${Math.round(100 * h.elo_surface_blend)}% surface)` : ''}</td><td class="num">${f5(h.elo_surface_log_loss)}</td>
          <td class="note">${ahead(h.elo_surface_margin, h.elo_surface_margin_t, h.elo_surface_margin_t_week)}${curved('surface')}; every player has an overall rating and one per surface, learning from the same results the ratings do, and the K schedule and the blend are tuned on the training half — the fair baseline</td></tr>` : ''}
      <tr><td>Elo, same matches${h.elo_k ? ` (K ${h.elo_k})` : ''}</td><td class="num">${f5(h.elo_log_loss)}</td>
          <td class="note">${h.elo_log_loss && h.test_log_loss ? ahead(h.elo_log_loss - h.test_log_loss, h.elo_margin_t, h.elo_margin_t_week) : ''}${curved('plain')}; one rating per player, blind to surface: Elo learns from the same results the ratings do (main tour, qualifying, Challengers) and its K is tuned on the training half</td></tr>
      ${h.elo_main_log_loss ? `<tr><td>Elo, main-tour results only${h.elo_k_main ? ` (K ${h.elo_k_main})` : ''}</td><td class="num">${f5(h.elo_main_log_loss)}</td>
          <td class="note">the usual published baseline, which never sees a qualifying or Challenger match</td></tr>` : ''}
      ${market || `<tr><td>against the market</td><td class="num">—</td><td class="note">${STATIC ? 'no closing-line check in this copy' : 'run <code>python3 tools/odds/m4.py 2025</code> to score against Pinnacle closing'}</td></tr>`}
    </table>
    <div class="flag"><b>Recalibration will not close the gap</b> to the market: an optimal rescaling of the model's log-odds closes almost none of it. Most of the loss sits where the two disagree most, as it would for any noisy copy of the market. Read a big disagreement as a question, not an edge.</div>

    <h3>every input the model accepts</h3>
    <table class="kv">${rows}</table>`;
}

/* -------------------------------------------------------------- wiring */

function showTab(name) {
  $$('#tabs [role=tab]').forEach(x => {
    const on = x.dataset.tab === name;
    x.classList.toggle('on', on);
    x.setAttribute('aria-selected', on ? 'true' : 'false');
    x.tabIndex = on ? 0 : -1;
  });
  $$('.panel').forEach(p => p.classList.toggle('on', p.id === 'tab-' + name));
  if (name === 'about') loadAbout();
}

let seq = 0;
async function refresh() {
  // a price is asked with the surface and format of the event the box names
  if ($('#at').value.trim() !== S.venue.text) await resolveVenue({ reprice: false });
  pushState();
  const both = S.a && S.b;
  const tabs = { price: $('#tab-price'), totals: $('#tab-totals') };
  if (!both) {
    tabs.price.innerHTML = guideHTML();
    $('#example').onclick = example;
    tabs.totals.innerHTML = '<div class="empty">Two players, from the index on the left.</div>';
    oddsNote(null);
    return;
  }
  const mine = ++seq;
  for (const el of Object.values(tabs)) el.innerHTML = '<div class="spinner">working it out…</div>';

  const asked = conditions();
  try {
    const r = await api('/api/price', asked);
    if (mine !== seq) return;
    tabs.price.innerHTML = priceHTML(r);
    oddsNote(r);
    announce(spoken(r));
    // the price on screen, with the conditions it was asked with -- not
    // whatever the controls say by the time the button is pressed
    const rec = $('#record', tabs.price);
    if (rec) rec.onclick = async () => {
      const out = $('.record .recorded', tabs.price);
      out.textContent = 'recording…';
      try {
        const j = await post('/api/record', asked);
        out.textContent = j.p_a === r.p_a ? 'recorded'
          : `recorded at ${fmt.p(j.p_a)}: the data changed since this was shown`;
      } catch (e) { out.textContent = e.message; }
    };
    const cp = $('.verdict .copy', tabs.price);
    if (cp) cp.onclick = async () => {
      const out = $('.verdict .copied', tabs.price);
      try { await navigator.clipboard.writeText(cp.dataset.copy); out.textContent = 'copied'; }
      catch { out.textContent = cp.dataset.copy; }
      setTimeout(() => { if (out) out.textContent = ''; }, 2500);
    };
  } catch (e) {
    if (mine === seq) {
      tabs.price.innerHTML = `<div class="flag bad">${esc(e.message)}</div>`;
      oddsNote(null);
      announce(e.message);
    }
  }

  // the simulation costs about half a second, so it runs after the price is on screen
  try {
    const s = await api('/api/sim', conditions());
    if (mine !== seq) return;
    tabs.totals.innerHTML = totalsHTML(s);
  } catch (e) {
    if (mine === seq) tabs.totals.innerHTML = `<div class="flag bad">${esc(e.message)}</div>`;
  }
}

function wire() {
  $('#roster-list').addEventListener('click', e => {
    const li = e.target.closest('li[data-id]');
    if (li) { choose(li.dataset.id); if (S.a && S.b) showTab('price'); }
  });
  const q = $('#q');
  q.addEventListener('input', rosterSoon);
  const pick = async () => {
    const typed = q.value;                        // what this Enter is picking
    // a keystroke still pending, or a list built for other text
    const stale = !!rosterTimer || S.rosterQ !== typed.trim();
    // ↑↓ pressed on that list: its rows are gone, so this Enter picks
    // nothing -- the new list and its highlight are on screen for the next
    const arrowedOld = stale && S.arrowed;
    if (stale) await loadRoster();
    if (arrowedOld) return;
    // an empty box picks nothing unless ↑↓ chose a row: a second Enter used
    // to put the top of the list in the next slot -- "Alcaraz ↵ ↵" priced
    // Alcaraz v Sinner (#31)
    if (!typed.trim() && !S.arrowed) {
      say(`type a name first — or ↑↓ to choose from the list, then ↵ puts them in as ${S.next.toUpperCase()}`);
      return;
    }
    const lis = $$('#roster-list li[data-id]');
    const li = lis[S.hi] || lis[0];
    if (!li) return;
    const id = li.dataset.id;
    if (S.a?.id === id || S.b?.id === id) {     // already in — nothing to do
      say(`${(S.a?.id === id ? S.a : S.b).name} is already ${S.a?.id === id ? 'A' : 'B'} — type the other player's name`);
      return;
    }
    choose(id);
    // clear only the name just picked: a fast typist may already be on the
    // next one, and wiping the box ate those keystrokes
    q.value = q.value.startsWith(typed) ? q.value.slice(typed.length) : '';
    await loadRoster();
    if (S.a && S.b) showTab('price');
  };
  // one Enter at a time: a second Enter pressed while the first is still
  // loading the list waits for it, then picks from the box as it stands
  let picking = Promise.resolve();
  q.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') { e.preventDefault(); moveHi(1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); moveHi(-1); }
    else if (e.key === 'Escape') { q.value = ''; loadRoster(); }
    else if (e.key === 'Enter' || e.key === 'Return' || e.keyCode === 13) {
      e.preventDefault();
      picking = picking.then(pick, pick);
    }
  });
  ['#surface-filter', '#min-pts', '#sort'].forEach(s => $(s).addEventListener('change', loadRoster));
  // set by hand: a tournament that resolves to nothing leaves it alone
  $('#surface').addEventListener('change', () => { S.auto.surface = false; });
  $('#best-of').addEventListener('change', () => { S.auto.best_of = false; });
  // a round chosen now belongs to the event in the box: tied at once, or
  // at the commit if a new name is still on its way (never the last one's)
  $('#round').addEventListener('change', () => {
    S.roundKey = $('#round').value ? PENDING : null;
    tieRound();
    // "the round is back to auto" no longer holds once one is chosen
    if (lastNote && lastNote[3]) venueNote(...lastNote.slice(0, 3), false, lastNote[4]);
  });
  ['#surface', '#best-of', '#round', '#curves', '#entry-a', '#entry-b'].forEach(s => $(s).addEventListener('change', () => {
    refresh();
    // the Player tab reads the round, the surface and its player's entry
    // code as the call does (#39), so it is read again when they change
    const f = S.focus?.id;
    if (f && (s === '#round' || s === '#surface'
              || (s === '#entry-a' && S.a?.id === f) || (s === '#entry-b' && S.b?.id === f)))
      loadPlayer(f);
  }));
  ['#odds-a', '#odds-b'].forEach(s => {
    let t = null;
    $(s).addEventListener('input', () => { clearTimeout(t); t = setTimeout(refresh, 350); });
  });
  // the tournament box: resolved after a pause in typing, and at once on ↵,
  // on leaving it and on a change (a pick from its list)
  const at = $('#at');
  at.addEventListener('input', venueSoon);
  at.addEventListener('change', () => resolveVenue());
  at.addEventListener('blur', () => resolveVenue());
  at.addEventListener('keydown', e => { if (e.key === 'Enter') resolveVenue(); });

  $('#swap').onclick = () => { swapSides(); paintSlots(); refresh(); };
  $('#clear').onclick = () => {
    S.a = S.b = null; S.next = 'a';
    resetSide('a'); resetSide('b');
    paintSlots(); refresh(); $('#q').focus();
  };
  $$('.slot').forEach(el => el.onclick = () => {
    const k = el.dataset.slot;
    if (S[k]) { S[k] = null; S.next = k; resetSide(k); paintSlots(); refresh(); }
    else { S.next = k; paintSlots(); loadRoster(); }
    $('#q').focus();
  });
  $('#untuck').onclick = () => { $('#roster').classList.remove('tucked'); $('#untuck').hidden = true; $('#q').focus(); };
  window.addEventListener('resize', paintSlots);
  // a link pasted into an open tab changes only the hash: pick the match up from it
  window.addEventListener('hashchange', () => { if (location.hash.length > 1) restore(); });

  // the tabs: a click, or ← → (Home, End) between them, as a tab list works
  const tabs = $$('#tabs [role=tab]');
  tabs.forEach(b => b.onclick = () => showTab(b.dataset.tab));
  $('#tabs').addEventListener('keydown', e => {
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    const j = { ArrowRight: (i + 1) % tabs.length, ArrowLeft: (i - 1 + tabs.length) % tabs.length,
                Home: 0, End: tabs.length - 1 }[e.key];
    if (j === undefined) return;
    e.preventDefault();
    showTab(tabs[j].dataset.tab);
    tabs[j].focus();
  });
}

(async function start() {
  wire();
  try {
    await loadMeta();
  } catch (e) {
    const msg = STATIC
      ? `<div class="flag">The model could not start in this browser (${esc(e.message)}). Reload the page, or try a desktop browser.</div>`
      : `<div class="flag">Cannot reach the model server (${esc(e.message)}). Start it with <code>python3 tennis.py app</code> and reload.</div>`;
    $('#meta').innerHTML = `<span class="warn">${STATIC ? 'the model did not start' : 'server not reachable'}</span>`;
    $('#tab-price').innerHTML = msg;
    return;
  }
  await loadRoster();
  const restored = await restore();
  if (!restored) refresh();
  $('#q').focus();
})();
