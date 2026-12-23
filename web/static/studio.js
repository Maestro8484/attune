/* Attune Studio — core client: state, views, table, facets, selection, context menu,
   export. Playback lives in player.js (Player), preferences/tag-editor in prefs.js
   (Prefs), boot order in boot.js. Plain scripts sharing globals, loaded in that order. */
'use strict';

const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = n => Number(n).toLocaleString();
const hms = s => {                       // 3:07 · 51:40 · 2:03:02
  s = Math.max(0, Math.round(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, sec = s % 60;
  const p = n => String(n).padStart(2, '0');
  return h ? `${h}:${p(m)}:${p(sec)}` : `${m}:${p(sec)}`;
};
/* persisted UI state (per-browser; server settings live in settings.json) */
/* The installed program opens its window on a new address and a clean profile every start,
   so what the browser keeps is gone by the next one. The layout named in KEPT is therefore
   also held in the settings file: /api/window-layout hands it over before this script runs
   (window.ATTUNE_LAYOUT), a read prefers it, and a write sends the lot back a moment
   later.
   Everything else `store` holds (the queue, the song and second it was on, the open view
   and mix, the player's switches) is the window's place at the last close. It goes to a
   file of its own beside the settings file (web/lastsession.py): handed over the same way
   (window.ATTUNE_SESSION), read when the browser has no copy, and sent back as it changes. */
const KEPT = ['cols', 'colsTrackOff', 'colW', 'secH', 'secFold', 'mixFilter'];
/* On another computer on the home network (TODO.md row 86) /api/window-layout says so.
   There the browser's own storage lasts, so the layout stays in it and is never sent to
   the PC, whose window keeps its own. The class hides what only the PC can do. */
const REMOTE = !!(typeof window !== 'undefined' && window.ATTUNE_REMOTE);
if (REMOTE && typeof document !== 'undefined') document.documentElement.classList.add('remote');
const kept = (typeof window !== 'undefined' && window.ATTUNE_LAYOUT &&
              typeof window.ATTUNE_LAYOUT === 'object') ? window.ATTUNE_LAYOUT : {};
const sess = (typeof window !== 'undefined' && window.ATTUNE_SESSION &&
              typeof window.ATTUNE_SESSION === 'object') ? window.ATTUNE_SESSION : {};
// which library the page's song numbers belong to; the PC leaves out song items sent
// under an older one (the library was reloaded under this page)
const sessLib = (typeof window !== 'undefined' && typeof window.ATTUNE_SESSION_LIB === 'string')
  ? window.ATTUNE_SESSION_LIB : null;
let sessPending = {}, sessTimer = 0;
function sendSession() {
  if (sessTimer) { clearTimeout(sessTimer); sessTimer = 0; }
  const keys = Object.keys(sessPending);
  if (!keys.length) return;
  // undefined cannot travel as JSON; null is the server's word for "take it away"
  for (const k of keys) if (sessPending[k] === undefined) sessPending[k] = null;
  const going = sessPending;
  const body = JSON.stringify(sessLib === null ? { set: going } : { set: going, lib: sessLib });
  sessPending = {};
  // A send the PC never answered, or answered with a fault of its own, goes again with
  // the next change. One it refused (a 400) would be refused again, so it is let go.
  const again = () => { for (const k of Object.keys(going)) if (!(k in sessPending)) sessPending[k] = going[k]; };
  try {
    // keepalive lets a send that starts as the window closes finish, but a browser only
    // allows it for a small body; a long queue goes the ordinary way
    fetch('/api/session', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                            body, keepalive: body.length < 60000 })
      .then(r => { if (r && r.status >= 500) again(); }, again);
  } catch { again(); }
}
let keptTimer = 0;
function sendKept() {
  keptTimer = 0;
  try {
    fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                             body: JSON.stringify({ window_layout: kept }), keepalive: true })
      .catch(() => {});
  } catch {}
}
const store = {
  get(k, dflt) {
    // The browser's own copy first: a browser on another computer keeps its own layout,
    // and the installed window never has one at start, so it takes the settings file's.
    let v = null;
    try { v = localStorage.getItem('attune.' + k); } catch {}
    if (v !== null) { try { return JSON.parse(v); } catch { return dflt; } }
    if (KEPT.includes(k)) return Object.prototype.hasOwnProperty.call(kept, k) ? kept[k] : dflt;
    if (Object.prototype.hasOwnProperty.call(sess, k) && sess[k] !== null) return sess[k];
    return dflt;
  },
  set(k, v) {
    try { localStorage.setItem('attune.' + k, JSON.stringify(v)); } catch {}
    if (KEPT.includes(k) && !REMOTE) {
      kept[k] = v;
      if (typeof fetch === 'function') {
        if (keptTimer) clearTimeout(keptTimer);
        keptTimer = setTimeout(sendKept, 300);
      }
    } else if (!REMOTE) {
      sess[k] = v;
      sessPending[k] = v;
      if (typeof fetch === 'function' && !sessTimer) sessTimer = setTimeout(sendSession, 300);
    }
  },
  // forget an item everywhere it is kept: the browser, this page and the PC's file
  del(k) {
    try { localStorage.removeItem('attune.' + k); } catch {}
    if (KEPT.includes(k) || REMOTE) return;
    delete sess[k];
    sessPending[k] = null;
    if (typeof fetch === 'function' && !sessTimer) sessTimer = setTimeout(sendSession, 300);
  },
  // send what is waiting now: the window is about to go
  flush() { if (!REMOTE && typeof fetch === 'function') sendSession(); },
};
if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('pagehide', () => store.flush());
}

const S = {
  stats: null,
  view: 'library',
  describe: false,     // the search box takes a description of a sound, not words to match
  rows: [],            // rows currently displayed
  total: 0,
  offset: 0,
  limit: 200,
  loading: false,      // infinite-scroll fetch in flight
  sort: 'artist',
  desc: false,
  sel: new Set(),      // selected pool indices
  anchor: null,
  seed: null,          // seed of the current mix (the first of S.seeds)
  seeds: [],           // every song the mix was built FROM, in order: head of the list
  seedTail: [],        // an Adventure's destination: always the last song
  kind: 'mix',         // what the open list is: mix | blend | adventure; steering keeps it
  advSize: 25,         // an Adventure's length, so steering rebuilds the same walk
  mix: [],
  ban: [],             // pool indices thrown out of the mix (live, undoable)
  banLabel: {},        // pool index -> label, captured at removal time (see dropTracks)
  banArtists: [],      // artist names thrown out of the mix (as displayed)
  likedArtists: [],    // artist-level "more like this"
  dislikedArtists: [],
  playlist: null,
  liked: [],
  disliked: [],
  facets: { genre: new Set(), artist: new Set(), album: new Set() },
  q: '',
  smart: '',           // active Smart View id ('' = normal library)
  viewMode: store.get('viewMode', 'list'),   // list | grid (album cards)
  folder: null,        // active folder-tree path ('' none)
};

/* ------------------------------------------------------------------ net */
/* The Track column is off unless someone turns it on, and its number is the one thing in a
   row the server does not hold: it reads it out of each song file's tags, 200 files a page.
   So a request for rows says when the column is not shown (tn=0) and the server skips the
   read. Turning the column on fetches the numbers for the rows on screen (fillTrackNos). */
const ROW_ROUTES = ['/api/lib/tracks', '/api/lib/rows', '/api/lib/folders', '/api/collection/open',
                    '/api/smartlist/open', '/api/playlist', '/api/plex/list'];
function rowsUrl(url, trackShown) {
  const path = url.split('?')[0];
  if (trackShown || !ROW_ROUTES.includes(path) || /[?&]tn=/.test(url)) return url;
  return url + (url.includes('?') ? '&' : '?') + 'tn=0';
}
function trackShown() {
  try { return visCols.has('track'); } catch (e) { return true; }   // before the columns are read
}
async function fillTrackNos(rows) {
  const need = (rows || []).filter(r => r && Number.isInteger(r.i) && r.i >= 0 && !r.track);
  for (let k = 0; k < need.length; k += 400) {
    const part = need.slice(k, k + 400);
    const j = await jget('/api/lib/rows?' + part.map(r => `i=${r.i}`).join('&'));
    const by = new Map((j.rows || []).map(r => [r.i, r.track]));
    for (const r of part) if (by.get(r.i)) r.track = by.get(r.i);
  }
}
async function jget(url) {
  const r = await fetch(rowsUrl(url, trackShown()));
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}
async function jpost(url, body) {
  const r = await fetch(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok || j.ok === false) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}
function toast(msg, err) {
  const t = $('toast');
  t.textContent = msg; t.className = 'toast' + (err ? ' err' : ''); t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => t.hidden = true, 3200);
}
/* A notice that carries links, in the ordinary colour. Joe 2026-12-23: no red "not enough
   songs to do that" messages; a notice gives a link that resolves the matter and, or, a
   link that skips what was missing and shows the result even if it is sparse. `links` is a
   list of { label, title, run }. It stays until a link or its x is pressed, or 20 seconds. */
function offer(msg, links) {
  const t = $('toast');
  t.textContent = msg; t.className = 'toast ask'; t.hidden = false;
  const add = (label, title, cls, run) => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = cls; b.textContent = label;
    if (title) b.title = title;
    b.onclick = () => { t.hidden = true; if (run) run(); };
    t.appendChild(b);
  };
  for (const l of links || []) add(l.label, l.title || '', 'tlink', l.run);
  add('x', 'Put this notice away', 'tclose', null);
  clearTimeout(toast._t); toast._t = setTimeout(() => t.hidden = true, 20000);
}

/* ------------------------------------------------------------------ hot pool reload
   scanjob's own docstring used to end with "tracks this job adds only become mixable
   after an app restart" -- POST /api/lib/reload (libreload.py) removes that restart.
   prefs.js calls offerReload(n) when a scan finishes with new tracks; this owns the
   banner/button/poll because it needs S/loadLibrary, which live here. */
let reloadTimer = 0;

/* navigator.clipboard exists only on a secure page: 127.0.0.1 counts, the PC's address
   typed on a laptop does not. There the old copy command still works. */
function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(() => toast('Copied'), () => toast('Could not copy', true));
    return;
  }
  const ta = document.createElement('textarea');
  ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch {}
  ta.remove();
  toast(ok ? 'Copied' : 'Could not copy', !ok);
}

function offerReload(newCount, what) {
  // Loading new music into the library is done at the PC; a laptop is not offered it.
  if (REMOTE) return;
  // `what` replaces the default wording for a job that found no new tracks (the
  // fingerprint job in prefs.js re-does songs the library already holds).
  $('reloadMsg').textContent = what ||
    `${fmt(newCount)} new track${newCount === 1 ? '' : 's'} — ready to load`;
  $('reloadBar').hidden = true;
  const btn = $('reloadNow');
  btn.textContent = 'Load now'; btn.disabled = false; btn.onclick = startReload;
  $('reloadBanner').hidden = false;
}

async function startReload() {
  const btn = $('reloadNow');
  btn.disabled = true;
  $('reloadMsg').textContent = 'Reloading library…';
  $('reloadBar').hidden = false;
  $('reloadFill').style.width = '25%';
  try {
    await jpost('/api/lib/reload', {});
  } catch (e) {
    // fallback: reload itself couldn't even start -- the old restart path still works
    $('reloadMsg').textContent = `Reload failed: ${e.message} — restart Attune to load them.`;
    btn.textContent = 'Retry'; btn.disabled = false;
    if (typeof onLibraryReloaded === 'function') onLibraryReloaded({ error: e.message });
    return;
  }
  clearInterval(reloadTimer);
  reloadTimer = setInterval(pollReload, 800);
}

async function pollReload() {
  let st;
  try { st = await jget('/api/lib/reload/status'); }
  catch { return; }        // server briefly busy — keep polling, same as pollScan()
  if (st.running) { $('reloadFill').style.width = '70%'; return; }
  clearInterval(reloadTimer); reloadTimer = 0;
  if (st.error) {
    $('reloadMsg').textContent = `Reload failed: ${st.error} — restart Attune to load them.`;
    const btn = $('reloadNow');
    btn.textContent = 'Retry'; btn.disabled = false;
    if (typeof onLibraryReloaded === 'function') onLibraryReloaded(st);
    return;
  }
  $('reloadFill').style.width = '100%';
  const added = Math.max(0, (st.new_count || 0) - (st.old_count || 0));
  $('reloadMsg').textContent = `Loaded — ${fmt(st.new_count)} tracks in the mixable pool.`;
  toast(added ? `Library reloaded — ${fmt(added)} new track${added === 1 ? '' : 's'} now mixable`
              : 'Library reloaded');
  // refresh everything the reload just changed underneath us
  try {
    const was = S.stats && S.stats.profile;
    S.stats = await jget('/api/lib/stats');
    paintStats(S.stats);
    addEarfeelCols(S.stats.earfeel); renderHead();
    paintFilter();
    // A library brought across to the trained fingerprints comes back under the sound
    // profile: the dials move to its numbers (a recipe's own numbers stay), the name says so.
    if (S.stats.profile !== was) {
      paintEngineName(S.stats);
      captureEngineDefaults();
      if (curRecipe) selectRecipe(curRecipe, { persist: false }); else applyEngineDefaults();
      applyFitDefaults(true);
    }
  } catch (e) { console.error('[reload] stats refresh', e); }
  try {
    if (S.view === 'library') await loadLibrary(false);
  } catch (e) { console.error('[reload] library refresh', e); }
  // The first-run wizard, if it is still on screen, has been waiting for exactly this:
  // the pool is live and the number is known. Same cross-file global-function pattern as
  // offerReload() above, in the other direction. Nothing else listens.
  if (typeof onLibraryReloaded === 'function') onLibraryReloaded(st);
  setTimeout(() => { $('reloadBanner').hidden = true; }, 2500);
}

/* ---------------------------------------------------------------- header counts
   ONE writer for the header/status-bar numbers -- boot and the post-reload repaint used
   to keep their own copy of the same four lines.

   `songs` is the MIXABLE POOL, and always was. When the library holds MORE than that, the
   difference is tracks analysis never got through, and both numbers get said out loud:
   reporting only the pool is what made a library with 217 unusable tracks read as
   "21,236 songs, 21,236 analyzed", i.e. perfect. */
function paintStats(s) {
  const failed = s.failed || 0;
  $('sLib').textContent = `Songs: ${fmt(s.songs)} (${fmt(s.analyzed)} analyzed)` +
    (failed ? ` · ${fmt(failed)} not mixable` : '');
  $('sLib').title = failed
    ? `Your library holds ${fmt(s.db_tracks)} tracks. ${fmt(s.songs)} of them can go in a `
      + `mix; ${fmt(failed)} could not be analyzed — see "Not Mixable" in the sidebar.`
    : 'Every track in your library can go in a mix.';
  // The status line, cut to what he asked for on 2026-09-22: songs, albums, artists, and
  // the running time as hours:minutes and as days. It used to say the song count three
  // ways ("21,215 songs ... library holds 21,255"), which read as songs gone missing.
  // One number now: what the library holds. The gap is the Not Mixable tracks, and the
  // hover says so. The duration is the mixable pool's, the only one the server totals.
  const secs = s.seconds != null ? s.seconds : Math.round((s.hours || 0) * 3600);
  const hh = Math.floor(secs / 3600), mm = Math.floor(secs / 60) % 60;
  const held = s.db_tracks || s.songs;
  $('sTot').textContent = `${fmt(held)} songs · ${fmt(s.albums)} albums · ` +
    `${fmt(s.artists)} artists · ${fmt(hh)}:${String(mm).padStart(2, '0')} · ` +
    `${(secs / 86400).toFixed(2)} days`;
  $('sTot').title = failed
    ? `${fmt(s.songs)} of these ${fmt(held)} songs can go in a mix; ${fmt(failed)} could `
      + 'not be analyzed (see Not Mixable in Smart Views). Running time counts the '
      + `${fmt(s.songs)}. ${s.gb} GB on disk.`
    : `Every song can go in a mix. ${s.gb} GB on disk.`;
  $('missingN').textContent = fmt(s.missing || 0);
  $('failedN').textContent = fmt(failed);
  // nothing to show, no sidebar entry -- it appears the moment a scan leaves something behind
  const li = document.querySelector('#tree li[data-view="failures"]');
  if (li) li.hidden = !failed;
}

/* ------------------------------------------------------------------ params */
function mixParams() {
  const p = new URLSearchParams();
  // Mix length is 20–150 tracks (the server clamps to the same range); keep the box honest.
  // (Minutes mode overrides this in doMix.)
  p.set('size', Math.min(Math.max(+$('mixSize').value || 100, 20), 150));
  if ($('dedupOn').checked) p.set('dedup', $('dedupField').value);
  if (S.stats && S.stats.engine === 'musicip') {
    p.set('style', $('style').value);
    p.set('variety', $('variety').value);
  } else {
    for (const k of ['clap', 'lib', 'genre', 'bpm', 'era']) p.set(k, $(k).value);
    if ($('mmr').checked) p.set('variety', '1');
    if ($('flow').checked) p.set('flow', '1');
  }
  // live mix filters. ban_artist is repeated, never comma-joined: artist names
  // contain commas ("Earth, Wind & Fire") and the server splits `ban` on commas.
  for (const i of S.ban) p.append('ban', i);
  for (const a of S.banArtists) p.append('ban_artist', a);
  // The collection the mix may draw from, and the fit line (2026-09-30). `max` on
  // means the count is a maximum; absent, the server keeps its old quota behaviour,
  // which is what the regression gate sends.
  for (const [k, v] of Object.entries(fitParams())) p.set(k, v);
  return p;
}

/* Collection + fit-line request fields, shared by every mix kind (Create Mix, Blend,
   Adventure, steering, Radio). clapOnly picks the sound-alike line for the CLAP-only
   kinds. Returns a plain object so both a querystring and a JSON body can carry it. */
function fitParams(clapOnly) {
  const out = {};
  if (curCollection) out.collection = curCollection;
  // the mix filter, as the rule set the server evaluates (JSON text: a query string and a
  // JSON body both carry it as is)
  const rules = filterRules(curFilter);
  if (rules) out.rules = JSON.stringify(rules);
  if ($('fitMax').checked) {
    out.max = '1';
    const raw = clapOnly ? $('clapLine').value : $('fitLine').value;
    const v = parseFloat(raw);
    if (!Number.isNaN(v)) out.min_fit = String(Math.min(1, Math.max(0, v)));
    // the floor under the line: the share of the count a list keeps even past the
    // line, so it is never empty (2026-10-02). Sent as 0..1; the box shows a percent.
    const fe = $('fitFloor');
    const f = fe ? parseFloat(fe.value) : NaN;
    if (!Number.isNaN(f)) out.floor = String(Math.min(1, Math.max(0, f / 100)));
  }
  return out;
}
function facetQS() {
  const p = new URLSearchParams();
  for (const g of S.facets.genre) p.append('genre', g);
  for (const a of S.facets.artist) p.append('artist', a);
  for (const b of S.facets.album) p.append('album', b);
  if (S.q) p.set(describing() ? 'describe' : 'q', S.q);
  return p;
}

/* ------------------------------------------------------------------ describe it
   The Describe switch in the search box (2026-12-22): the text is a description of a
   sound ("calm instrumental piano"), and the list becomes the songs that sound most like
   it, best match first. The server does the matching (/api/lib/tracks?describe=, with the
   model's text half, src/describe.py); the three panes and a side-column list still
   narrow what it looks among. Whether it can be used here, and the sentence that says
   why not, come with /api/lib/stats (describe.ok, describe.why). */
function describing() { return !!(S.describe && S.q); }
function describeCan() { return !!(S.stats && S.stats.describe && S.stats.describe.ok); }
function paintDescribe() {
  const b = $('btnDescribe');
  if (!b) return;
  b.classList.toggle('on', !!S.describe);
  b.setAttribute('aria-pressed', S.describe ? 'true' : 'false');
  // short enough to read in the box at its narrowest; the examples are in the hover text
  $('q').placeholder = S.describe ? 'Describe a sound' : 'Search all  ( / )';
  $('q').title = S.describe ? 'Type what you want to hear, for example: calm piano, driving rock, sad and slow' : '';
  delete $('q').dataset.tip;            // tips.js keeps a hovered title there; without this the examples stay on the plain search box
}
function setDescribe(on) {
  if (on && !describeCan()) {
    const d = S.stats && S.stats.describe;
    toast((d && d.why) || 'Songs cannot be found by description in this copy of Attune.', true);
    on = false;
  }
  if (!!on === !!S.describe) { paintDescribe(); return; }
  S.describe = !!on;
  paintDescribe();
  if (S.q) { S._userSorted = false; loadLibrary(true); }
  else $('q').focus();
}

/* ------------------------------------------------------------------ recipes
   A recipe is a named preset for the mix dials -- the five weight sliders, MMR
   variety, flow ordering, dedup, and mix size -- stored server-side (recipes.py).
   Choosing one WRITES its params into the existing dial UI; mixParams() then keeps
   reading the DOM exactly as it always has, so a recipe is a shortcut for setting
   sliders by hand, never a second request-building path. */
let RECIPES = [];             // [{id,name,params,builtin}], server order (builtins first)
let RECIPE_DEFAULT = '';      // name of the server-configured default recipe, '' = none
let curRecipe = '';           // name of the currently applied recipe, '' = Dials (manual)
let ENGINE_DEFAULTS = null;   // {clap,lib,genre,bpm,era}: the engine's own numbers for
                               // the library loaded, from /api/lib/stats `weights`. The
                               // HTML's slider value= attributes mirror hybrid.py's
                               // DEFAULT_WEIGHTS (the V2 recipe) and are the fallback when
                               // the server does not say. Never hardcoded here.

function captureEngineDefaults() {
  ENGINE_DEFAULTS = {};
  const w = (S.stats && S.stats.weights) || {};
  for (const k of ['clap', 'lib', 'genre', 'bpm', 'era'])
    ENGINE_DEFAULTS[k] = (w[k] != null) ? String(w[k]) : $(k).getAttribute('value');
}

/* Put the engine's numbers on the dials. The window sends the dials with every mix and
   the server applies what it is sent, so dials left at the page's V2 numbers on a library
   the engine mixes by the sound profile replaced its weights on every mix (2026-10-02).
   Writes only a dial whose number differs: on a V2 library nothing is written and every
   request stays exactly as it was. */
function applyEngineDefaults() {
  for (const k of ['clap', 'lib', 'genre', 'bpm', 'era']) {
    if (+$(k).value === +ENGINE_DEFAULTS[k]) continue;
    $(k).value = ENGINE_DEFAULTS[k];
    $(k).dispatchEvent(new Event('input'));
  }
}

/* The engine's name and the preset chips say which recipe the library is mixed by. The
   V2 chips set V2's numbers, which on a sound-profile library would not give V2 (the
   scale and the trained head stay), so there they give way to the profile's own. The
   MusicIP-taught profile (2026-10-06) is never the default: it is on only
   when the app was started with it, so the window names it in the top bar as well, where
   a list that sounds different from yesterday's has its reason in sight. */
function paintEngineName(s) {
  const PROFILE_NAME = { sound: 'Attune sound profile', musicip: 'Attune MusicIP-taught profile' };
  const own = PROFILE_NAME[s.profile] ? s.profile : null;
  $('engineName').textContent = s.engine === 'musicip' ? 'MusicIP Mixer (live)'
    : own ? PROFILE_NAME[own] : 'Attune V2';
  for (const b of document.querySelectorAll('.chip[data-preset]'))
    b.hidden = own ? b.dataset.preset !== own : !!PROFILE_NAME[b.dataset.preset];
  const pill = $('profilePill');
  if (pill) pill.hidden = !(s.engine !== 'musicip' && own === 'musicip');
  // The engine decides at load whether the timbre descriptor takes part (hybrid.py
  // use_lib); under either profile it does not, so the dial would move and change
  // nothing. Say so instead of offering it.
  $('lib').disabled = !!own;
  $('lib').title = own ? `Timbre takes no part under the ${own === 'sound' ? 'sound' : 'MusicIP-taught'} profile.` : '';
}

function findRecipe(name) {
  return RECIPES.find(r => r.name === name) || null;
}

/* Full current dial state, in the shape /api/recipe/save expects. Deliberately NOT
   mixParams() (that builds a GET querystring shaped for /api/mix and branches on
   the musicip engine); this is its own small reader so mixParams() stays untouched. */
function currentDialParams() {
  const p = {};
  for (const k of ['clap', 'lib', 'genre', 'bpm', 'era']) p[k] = +$(k).value;
  p.variety = $('mmr').checked ? 1 : 0;
  p.flow = $('flow').checked ? 1 : 0;
  if ($('dedupOn').checked) p.dedup = $('dedupField').value;
  p.size = Math.min(Math.max(+$('mixSize').value || 100, 20), 150);
  return p;
}

/* Write `params` (or nothing, for "Dials (manual)") into the dial UI.
   - weights: written if present, else reset to ENGINE_DEFAULTS (never left stale
     from whatever recipe was applied before).
   - variety/flow: written if present, else OFF -- there is no "leave alone" state
     for a checkbox the way there is for size/dedup below.
   - size/dedup: written ONLY when params actually specifies them; omitted means
     "no opinion", so whatever the user last set stays put. This is the one place
     this function does NOT reset to a default. */
function applyRecipe(params) {
  const p = params || {};
  for (const k of ['clap', 'lib', 'genre', 'bpm', 'era']) {
    $(k).value = (p[k] != null) ? p[k] : ENGINE_DEFAULTS[k];
    $(k).dispatchEvent(new Event('input'));
  }
  $('mmr').checked = !!p.variety;
  $('flow').checked = !!p.flow;
  if (p.size != null) $('mixSize').value = p.size;
  if (p.dedup != null) { $('dedupOn').checked = true; $('dedupField').value = p.dedup; }
}

function paintRecipeActions() {
  $('recipeActions').hidden = !curRecipe;
}

function paintRecipeOptions() {
  const sel = $('recipeSel');
  const cur = sel.value;
  sel.innerHTML = '<option value="">Dials (manual)</option>' + RECIPES.map(r =>
    `<option value="${esc(r.name)}">${r.name === RECIPE_DEFAULT ? '★ ' : ''}${esc(r.name)}</option>`
  ).join('');
  sel.value = RECIPES.some(r => r.name === cur) ? cur : '';
}

async function loadRecipes() {
  try {
    const j = await jget('/api/recipe/list');
    RECIPES = j.recipes || [];
    RECIPE_DEFAULT = j.default || '';
  } catch (e) { RECIPES = []; RECIPE_DEFAULT = ''; }
  paintRecipeOptions();
}

function selectRecipe(name, { persist = true } = {}) {
  curRecipe = name || '';
  applyRecipe(curRecipe ? (findRecipe(curRecipe) || {}).params : null);
  $('recipeSel').value = curRecipe;
  if (persist) store.set('recipe', curRecipe);
  paintRecipeActions();
}

async function saveAsRecipe() {
  const name = (prompt('Save current dials as a new recipe:', '') || '').trim();
  if (!name) return;
  try {
    await jpost('/api/recipe/save', { name, params: currentDialParams() });
    await loadRecipes();
    selectRecipe(name);
    toast(`Saved recipe "${name}"`);
  } catch (e) { toast(e.message, true); }
}

async function updateRecipe() {
  const rec = findRecipe(curRecipe); if (!rec) return;
  try {
    await jpost('/api/recipe/save', { id: rec.id, name: rec.name, params: currentDialParams() });
    await loadRecipes();
    selectRecipe(rec.name);
    toast(`Updated "${rec.name}"`);
  } catch (e) { toast(e.message, true); }
}

async function renameRecipe() {
  const rec = findRecipe(curRecipe); if (!rec) return;
  const name = (prompt('Rename recipe:', rec.name) || '').trim();
  if (!name || name === rec.name) return;
  try {
    await jpost('/api/recipe/save', { id: rec.id, name, params: rec.params });
    await loadRecipes();
    selectRecipe(name);
    toast(`Renamed to "${name}"`);
  } catch (e) { toast(e.message, true); }
}

async function deleteRecipe() {
  const rec = findRecipe(curRecipe); if (!rec) return;
  if (!confirm(`Delete recipe "${rec.name}"? This cannot be undone.`)) return;
  try {
    await jpost('/api/recipe/delete', { id: rec.id });
    await loadRecipes();
    selectRecipe('');           // Dials (manual) -- restores engine-default weights
    toast(`Deleted "${rec.name}"`);
  } catch (e) { toast(e.message, true); }
}

async function setDefaultRecipe() {
  const rec = findRecipe(curRecipe); if (!rec) return;
  try {
    await jpost('/api/settings', { default_recipe: rec.name });
    RECIPE_DEFAULT = rec.name;
    paintRecipeOptions();
    toast(`"${rec.name}" set as default`);
  } catch (e) { toast(e.message, true); }
}

function bindRecipeEvents() {
  $('recipeSel').addEventListener('change', () => selectRecipe($('recipeSel').value));
  $('btnRecipeSave').onclick = saveAsRecipe;
  $('btnRecipeUpdate').onclick = updateRecipe;
  $('btnRecipeRename').onclick = renameRecipe;
  $('btnRecipeDelete').onclick = deleteRecipe;
  $('btnRecipeSetDefault').onclick = setDefaultRecipe;
}

/* ------------------------------------------------------------------ the mix filter
   "Only songs where" (2026-12-19): a rule every pick must pass, checked by the server
   before any picking, so a starting song far from the rule still gets a full list. It is
   remembered in this browser like the collection is and sent with every mix request by
   fitParams(); the server holds no "current filter". The pill on the mix bar says it is
   on. The fields and an auto-playlist's rules are either-or: choosing an
   auto-playlist greys the fields.
   The starting song is never tested: when it does not pass, the server names it
   (collection.filter.outside), its row is marked, and sendIds() leaves it out of what is
   saved, exported or sent. */
const FILTER_NONE = { yf: '', yt: '', rating: '', genres: [], feel: {}, redisc: false, smart: '', smartName: '', smartRules: null };
/* An Earfeel unit in the filter is a third of the library, not a number to type: "low" is
   the lowest third (0 to 33 of 100), "high" the highest (67 to 100). The auto-playlist
   editor takes the number itself. */
const FEEL_LOW = 33, FEEL_HIGH = 67;
function feelUnits() {
  return (S.stats && Array.isArray(S.stats.earfeel)) ? S.stats.earfeel : [];
}
let curFilter = normFilter(store.get('mixFilter', null));
let FILTER_GENRES = [];        // the library's own genre names, loaded when the field is first used
let FILTER_LISTS = [];         // saved auto-playlists [{id,name,rules}]

function normFilter(f) {
  const o = Object.assign({}, FILTER_NONE, (f && typeof f === 'object') ? f : {});
  o.genres = Array.isArray(o.genres) ? o.genres.map(String) : [];
  const feel = {};
  if (o.feel && typeof o.feel === 'object' && !Array.isArray(o.feel)) {
    for (const k of Object.keys(o.feel)) if (o.feel[k] === 'low' || o.feel[k] === 'high') feel[k] = o.feel[k];
  }
  o.feel = feel;
  o.redisc = !!o.redisc;
  o.smart = o.smart == null ? '' : String(o.smart);
  if (!o.smart) { o.smartName = ''; o.smartRules = null; }
  return o;
}
/* The rule set a filter stands for, in the shape auto-playlists use, or null for none. */
function filterRules(f) {
  if (!f) return null;
  if (f.smart) {
    const r = f.smartRules;
    return (r && Array.isArray(r.conditions) && r.conditions.length) ? r : null;
  }
  const c = [];
  const yf = parseInt(f.yf, 10) || 0, yt = parseInt(f.yt, 10) || 0;
  if (yf > 0 && yt > 0) c.push({ field: 'year', op: 'between', value: [Math.min(yf, yt), Math.max(yf, yt)] });
  else if (yf > 0) c.push({ field: 'year', op: 'gte', value: yf });
  // from 1, not from 0: a song with no year is stored as 0 and is not "before" anything
  else if (yt > 0) c.push({ field: 'year', op: 'between', value: [1, yt] });
  const r = parseInt(f.rating, 10) || 0;
  if (r > 0) c.push({ field: 'rating', op: 'gte', value: Math.min(r, 5) });
  if (f.genres && f.genres.length) c.push({ field: 'genre', op: 'is', value: f.genres.slice() });
  for (const u of feelUnits()) {
    const v = f.feel && f.feel[u.id];
    if (v === 'low') c.push({ field: 'earfeel:' + u.id, op: 'lte', value: FEEL_LOW });
    else if (v === 'high') c.push({ field: 'earfeel:' + u.id, op: 'gte', value: FEEL_HIGH });
  }
  if (f.redisc) c.push({ field: 'rediscover', op: 'is', value: true });
  return c.length ? { match: 'all', conditions: c } : null;
}
/* The same filter in a few words, for the pill. '' when there is none. */
function filterWords(f) {
  if (!filterRules(f)) return '';
  if (f.smart) return 'the rules of ' + (f.smartName || 'an auto-playlist');
  const w = [];
  const yf = parseInt(f.yf, 10) || 0, yt = parseInt(f.yt, 10) || 0;
  if (yf > 0 && yt > 0) w.push(Math.min(yf, yt) === Math.max(yf, yt) ? String(yf) : Math.min(yf, yt) + ' to ' + Math.max(yf, yt));
  else if (yf > 0) w.push(yf + ' or later');
  else if (yt > 0) w.push(yt + ' or earlier');
  const r = parseInt(f.rating, 10) || 0;
  if (r > 0) w.push(r >= 5 ? '5 stars' : r + ' stars or more');
  if (f.genres && f.genres.length) w.push(f.genres.join(' or '));
  for (const u of feelUnits()) {
    const v = f.feel && f.feel[u.id];
    if (v === 'low' || v === 'high') w.push(u.label + ' ' + (v === 'low' ? (u.low || 'low') : (u.high || 'high')));
  }
  if (f.redisc) w.push('favorites not played in a year');
  return w.join(', ');
}
/* What a save, an export or a send takes from a list: everything but the starting songs
   the filter did not pass. */
function keepIds(ids, outside) {
  return (outside && outside.length) ? ids.filter(i => !outside.includes(i)) : ids;
}
function sendIds() {
  const ids = listIds();
  return S.view === 'mix' ? keepIds(ids, S.outside) : ids;
}
/* Which seed songs the answer says do not pass the filter the list was made under. */
function noteFilter(j) {
  const f = j && j.collection && j.collection.filter;
  S.outside = (f && Array.isArray(f.outside)) ? f.outside.slice() : [];
}

function setFilter(f) {
  const was = JSON.stringify(filterRules(curFilter));
  curFilter = normFilter(f);
  store.set('mixFilter', curFilter);
  // votes belong to the pool they were cast in, as with a collection (selectCollection)
  if (JSON.stringify(filterRules(curFilter)) !== was) { S.liked = []; S.disliked = []; S.likedArtists = []; S.dislikedArtists = []; }
  paintFilter();
  refreshLeaves();
}
/* The Earfeel fields of the filter, one small select a unit, made from what the library
   has (stats.earfeel); none, and the row stays hidden, for a library without the scores. */
function buildFeelFields() {
  const box = $('mfFeel');
  if (!box) return;
  const units = feelUnits();
  const key = units.map(u => u.id).join(',');
  if (box.dataset.units === key) return;
  box.dataset.units = key;
  box.hidden = !units.length;
  box.innerHTML = units.map(u => `<label class="mf"><span class="k">${esc(u.label)}</span>
    <select data-feel="${esc(u.id)}" title="Only songs whose ${esc(u.label)} sits in the lowest third of your library (${esc(u.low || 'low')}) or the highest third (${esc(u.high || 'high')})">
      <option value="">any</option><option value="low">${esc(u.low || 'low')}</option><option value="high">${esc(u.high || 'high')}</option>
    </select></label>`).join('');
}
function paintFilter() {
  const f = curFilter;
  $('mfYearFrom').value = f.yf; $('mfYearTo').value = f.yt; $('mfRating').value = f.rating;
  buildFeelFields();
  document.querySelectorAll('#mfFeel select[data-feel]').forEach(s => { s.value = f.feel[s.dataset.feel] || ''; });
  if ($('mfRediscover')) $('mfRediscover').checked = !!f.redisc;
  paintRediscoverChip();
  buildFeelMix(); paintFeelMix();
  $('mfGenreChips').innerHTML = f.genres.map((g, k) =>
    `<span class="gchip" data-k="${k}" title="Remove ${esc(g)}">${esc(g)} <b>&#10005;</b></span>`).join('');
  const sel = $('mfSmart');
  sel.innerHTML = '<option value="">none</option>' + FILTER_LISTS.map(l =>
    `<option value="${esc(String(l.id))}">${esc(l.name)}</option>`).join('');
  if (f.smart && !FILTER_LISTS.some(l => String(l.id) === f.smart)) {
    sel.insertAdjacentHTML('beforeend', `<option value="${esc(f.smart)}">${esc(f.smartName || 'auto-playlist')}</option>`);
  }
  sel.value = f.smart;
  $('mixFilter').classList.toggle('bylist', !!f.smart);
  const words = filterWords(f);
  $('filterPill').hidden = !words;
  $('filterPillText').textContent = words ? 'only: ' + words : '';
  // said whole on hover: the pill is cut short with "..." when the top bar is tight
  $('filterPill').title = words ? `Mixes pick only: ${words}. Click to change it; the x lets any song in again.` : '';
  $('mfClear').hidden = !words;
}
/* "leaves 2,204 of 21,183 songs", asked of the server as the fields change. */
let leavesTimer = 0, leavesAsk = 0;
function refreshLeaves() {
  clearTimeout(leavesTimer);
  leavesTimer = setTimeout(async () => {
    const el = $('mfLeaves');
    const rules = filterRules(curFilter);
    if (!rules) { el.className = 'hint'; el.textContent = 'No filter: any song may be picked.'; return; }
    const ask = ++leavesAsk;
    const p = new URLSearchParams();
    if (curCollection) p.set('collection', curCollection);
    p.set('rules', JSON.stringify(rules));
    try {
      const j = await jget('/api/mix/leaves?' + p);
      if (ask !== leavesAsk) return;                 // a newer answer is on its way
      el.textContent = leavesSentence(j, Math.min(Math.max(+$('mixSize').value || 100, 20), 150),
                                      $('sizeType').value === 'tracks', S.stats && S.stats.engine === 'musicip');
      el.className = 'hint on' + (j.leaves < 20 ? ' few' : '');
    } catch (e) { if (ask === leavesAsk) { el.className = 'hint few'; el.textContent = e.message; } }
  }, 250);
}
function leavesSentence(j, asked, byCount, musicip) {
  const n = x => Number(x).toLocaleString('en-US');
  let t = j.leaves ? `Leaves ${n(j.leaves)} of ${n(j.of)} songs.` : `Leaves none of ${n(j.of)} songs: nothing can be picked.`;
  if (j.leaves && byCount && j.leaves < asked) t += ` That is fewer than the ${asked} asked for, so a list will be that short.`;
  const off = (j.silenced || []).map(k => k === 'era' ? 'year' : k);
  if (off.length) t += ` The filter decides ${off.join(' and ')}, so the ${off.join(' and ')} ingredient${off.length > 1 ? 's sit' : ' sits'} out of these mixes.`;
  if (musicip) t += ' MusicIP picks first and the filter is applied after, so a list can come back short.';
  return t;
}
async function loadFilterLists() {
  try { FILTER_LISTS = (await jget('/api/smartlist/list')).smartlists || []; } catch { return; }
  if (curFilter.smart) {
    const l = FILTER_LISTS.find(x => String(x.id) === curFilter.smart);
    // the auto-playlist was deleted or its rules edited since: follow it, or let go
    if (!l) { toast('The auto-playlist the mix filter used is gone, so the filter is off', true); return setFilter(FILTER_NONE); }
    if (JSON.stringify(l.rules) !== JSON.stringify(curFilter.smartRules) || l.name !== curFilter.smartName) {
      return setFilter({ ...curFilter, smartName: l.name, smartRules: l.rules });
    }
  }
  paintFilter();
}
async function loadFilterGenres() {
  if (FILTER_GENRES.length) return;
  try {
    FILTER_GENRES = ((await jget('/api/lib/facets')).genres || []).map(g => g.name);
    $('mfGenreList').innerHTML = FILTER_GENRES.map(g => `<option value="${esc(g)}"></option>`).join('');
  } catch { /* the field still takes a typed name */ }
}
function addFilterGenre(typed) {
  const t = String(typed || '').trim();
  if (!t) return;
  const g = FILTER_GENRES.find(x => x.toLowerCase() === t.toLowerCase());
  if (!g && FILTER_GENRES.length) return toast(`No genre called "${t}" in your library`, true);
  const name = g || t;
  $('mfGenre').value = '';
  if (curFilter.genres.some(x => x.toLowerCase() === name.toLowerCase())) return;
  setFilter({ ...curFilter, smart: '', genres: [...curFilter.genres, name] });
}
function initMixFilter() {
  const typed = () => setFilter({ ...curFilter, smart: '', yf: $('mfYearFrom').value.trim(), yt: $('mfYearTo').value.trim(), rating: $('mfRating').value });
  for (const id of ['mfYearFrom', 'mfYearTo', 'mfRating']) $(id).addEventListener('change', typed);
  const ge = $('mfGenre');
  ge.addEventListener('focus', loadFilterGenres);
  // picking from the list fires `input` with the whole name; typing waits for Enter
  ge.addEventListener('input', () => { if (FILTER_GENRES.includes(ge.value)) addFilterGenre(ge.value); });
  ge.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addFilterGenre(ge.value); } });
  $('mfGenreChips').addEventListener('click', e => {
    const c = e.target.closest('.gchip'); if (!c) return;
    e.preventDefault();
    setFilter({ ...curFilter, genres: curFilter.genres.filter((_, k) => k !== +c.dataset.k) });
  });
  $('mfFeel').addEventListener('change', e => {
    const s = e.target.closest('select[data-feel]');
    if (!s) return;
    const feel = { ...curFilter.feel };
    if (s.value) feel[s.dataset.feel] = s.value; else delete feel[s.dataset.feel];
    setFilter({ ...curFilter, smart: '', feel });
  });
  $('mfRediscover').addEventListener('change', () =>
    setFilter({ ...curFilter, smart: '', redisc: $('mfRediscover').checked }));
  $('mfSmart').addEventListener('focus', loadFilterLists);
  $('mfSmart').addEventListener('change', () => {
    const l = FILTER_LISTS.find(x => String(x.id) === $('mfSmart').value);
    setFilter(l ? { ...curFilter, smart: String(l.id), smartName: l.name, smartRules: l.rules } : { ...curFilter, smart: '' });
  });
  $('mfClear').onclick = () => { setFilter(FILTER_NONE); toast('Filter cleared: any song may be picked'); };
  $('filterPillX').onclick = e => { e.stopPropagation(); setFilter(FILTER_NONE); toast('Filter cleared: any song may be picked'); };
  $('filterPill').onclick = () => $('btnOptions').click();
  $('mixSize').addEventListener('change', refreshLeaves);
  paintFilter();
  refreshLeaves();
  loadFilterLists();
}

/* ------------------------------------------------------------------ collections
   A collection is a saved subset of the library the next mix may draw from
   (web/collections.py: one JSON file per collection in the app's settings folder,
   never a table in the library). The chosen collection is remembered in this browser
   like the recipe is, and sent with every mix request by fitParams(); the server
   holds no "current collection". The pill in the top bar always says which one feeds
   the next mix, so nobody has to remember. */
let COLLECTIONS = [];          // [{id,name,size,missing}] from /api/collection/list
let curCollection = store.get('collection', '') || '';   // '' = the full library
const COLLECTION_MAX = 5000;   // what "save what's on screen" takes at most: the server's own limit (MAX_SONGS in web/collection.py)
const COLLECTION_PAGE = 500;   // the most rows the song-list route answers in one request

async function loadCollections() {
  let listed = true;
  try {
    const j = await jget('/api/collection/list');
    COLLECTIONS = j.collections || [];
  } catch (e) { COLLECTIONS = []; listed = false; }
  // A collection that is gone (deleted from another window) is forgotten. A list that
  // could not be READ is not the same thing: the chosen collection is kept, so a
  // passing failure never widens the next mix to the full library on its own; a mix
  // then fails loudly with "no collection called ..." if it really is gone (found in
  // review).
  if (listed && curCollection && !COLLECTIONS.some(c => c.id === curCollection)) curCollection = '';
  if (!listed && curCollection) COLLECTIONS = [{ id: curCollection, name: curCollection + ' (list unavailable)', size: 0, missing: 0 }];
  paintCollections();
}

function findCollection(id) { return COLLECTIONS.find(c => c.id === id); }

function paintCollections() {
  const sel = $('collSel');
  sel.innerHTML = '<option value="">Full library</option>' + COLLECTIONS.map(c =>
    `<option value="${esc(c.id)}">${esc(c.name)} (${fmt(c.size)})</option>`).join('');
  sel.value = curCollection;
  $('btnCollDelete').hidden = !curCollection;
  $('collList').innerHTML = COLLECTIONS.map(c =>
    `<li data-cid="${esc(c.id)}" class="${c.id === curCollection ? 'src' : ''}" title="${esc(c.name)}: ${fmt(c.size)} songs${c.missing ? ', ' + c.missing + ' no longer in the library' : ''}">
       <span class="ti">▣</span>${esc(c.name)} <b>${fmt(c.size)}</b>
       <span class="cuse" data-cid="${esc(c.id)}" title="Draw the next mix from this collection">✦</span></li>`).join('')
    || '<li class="empty-tree hint">No collections yet</li>';
  paintFromPill();
}

function paintFromPill() {
  const c = curCollection ? findCollection(curCollection) : null;
  const pool = c ? c.size : ((S.stats && S.stats.songs) || 0);
  const name = c ? c.name : 'Full library';
  const el = $('fromPill');
  el.textContent = `from: ${name} (${fmt(pool)})`;
  el.classList.toggle('coll', !!c);
}

function selectCollection(id, { persist = true } = {}) {
  const was = curCollection;
  curCollection = id && findCollection(id) ? id : '';
  // Steering votes belong to the pool they were cast in: a liked song is pinned into
  // the list by refine(), so a vote from one collection carried into another could
  // put a song from outside it on screen (found in review, 2026-09-30). The server
  // refuses such a vote too; clearing here keeps the window honest before it asks.
  if (curCollection !== was) { S.liked = []; S.disliked = []; S.likedArtists = []; S.dislikedArtists = []; }
  $('collSel').value = curCollection;
  if (persist) store.set('collection', curCollection);
  $('btnCollDelete').hidden = !curCollection;
  document.querySelectorAll('#collList li[data-cid]').forEach(l =>
    l.classList.toggle('src', l.dataset.cid === curCollection));
  paintFromPill();
  refreshLeaves();
  const c = findCollection(curCollection);
  toast(c ? `Next mix draws from ${c.name} (${fmt(c.size)} songs)` : 'Next mix draws from the full library');
}

/* The songs "on screen", as pool indices: the selection if there is one, else the
   whole list of the current view. The library and smart views are paged, so those
   are re-fetched at the collection cap with the same filters the page was built with;
   a filter with more songs than the cap keeps the first COLLECTION_MAX and says so
   (collectionTake). */
async function currentScreenIds() {
  const sel = selectedIds();
  if (sel.length) return { ids: sel, total: sel.length, what: `${sel.length} selected songs` };
  if (S.view === 'mix') return { ids: S.mix.slice(), total: S.mix.length, what: 'this mix' };
  if (S.view === 'nowplaying') {
    const q = Player.q.filter(i => i >= 0);
    return { ids: q, total: q.length, what: 'the queue' };
  }
  if (S.view === 'smartlist' && S._slIds) return { ids: S._slIds.slice(), total: S._slIds.length, what: 'this auto-playlist' };
  if (S.view === 'collection' && S._collIds) return { ids: S._collIds.slice(), total: S._collIds.length, what: 'this collection' };
  if (S.view === 'playlist' || S.view === 'folder' || S.view === 'failures') {
    const ids = S.rows.filter(r => r.i >= 0).map(r => r.i);
    return { ids, total: ids.length, what: 'this list' };
  }
  // library / smart view: the same request loadLibrary makes, at the cap
  const p = facetQS();
  if (S.smart) p.set('smart', S.smart);
  applySortParams(p);
  // Asked a page at a time, because the route answers at most COLLECTION_PAGE rows, and without
  // track numbers (tn=0): a collection keeps which songs, and nothing here shows a number.
  p.set('tn', '0'); p.set('limit', COLLECTION_PAGE);
  const ids = []; let total = 0;
  for (let off = 0; off < COLLECTION_MAX; off += COLLECTION_PAGE) {
    p.set('offset', off);
    const j = await jget('/api/lib/tracks?' + p);
    const rows = j.rows || [];
    total = j.total || 0;
    for (const r of rows) if (r.i >= 0) ids.push(r.i);
    if (rows.length < COLLECTION_PAGE || off + rows.length >= total) break;
  }
  return { ids, total, what: S.smart ? SMART_LABELS[S.smart] : 'the library as filtered' };
}

/* What a collection takes of the songs on screen: each song once, at most `max`, and the words
   that say so when there were more. `total` is how many the screen holds when only the first
   `max` were fetched. */
function collectionTake(ids, total, max) {
  const all = [...new Set(ids)];
  const taken = all.slice(0, max);
  const of = all.length + Math.max(0, (total || 0) - ids.length);   // plus the songs on screen that were never fetched
  const note = of > taken.length
    ? ` (the first ${taken.length.toLocaleString('en-US')} of ${of.toLocaleString('en-US')}: a collection holds at most ${max.toLocaleString('en-US')} songs; for more, use Only songs where in Mix options)` : '';
  return { ids: taken, note };
}

async function saveCollectionFromScreen() {
  let got;
  try { got = await currentScreenIds(); } catch (e) { return toast(e.message, true); }
  const { ids, note } = collectionTake(got.ids, got.total, COLLECTION_MAX);
  if (!ids.length) return toast('Nothing on screen to save', true);
  const name = prompt(`Name for this collection: ${ids.length} songs from ${got.what}${note}`, '');
  if (name == null || !name.trim()) return;
  try {
    const j = await jpost('/api/collection/save', { name: name.trim(), ids });
    await loadCollections();
    selectCollection(j.id);
  } catch (e) { toast(e.message, true); }
}

/* Delete a collection: the one feeding the next mix (the button in Mix options), or the
   one named (the side column's right-click menu). */
async function deleteCollection(id) {
  const c = findCollection(typeof id === 'string' ? id : curCollection);
  if (!c) return;
  if (!confirm(`Delete the collection "${c.name}"? The songs stay in your library.`)) return;
  try {
    await jpost('/api/collection/delete', { id: c.id });
    const was = c.id === curCollection;
    if (was) { curCollection = ''; store.set('collection', ''); }
    await loadCollections();
    if (S.view === 'collection' && S._collId === c.id) loadLibrary(true);
    toast(was ? `Deleted ${c.name}. Next mix draws from the full library` : `Deleted ${c.name}`);
  } catch (e) { toast(e.message, true); }
}

/* Open a collection as a list, the way an auto-playlist opens. */
async function openCollection(id) {
  S.view = 'collection'; S._collId = id; S.smart = ''; S.folder = null;
  document.querySelectorAll('#tree li, #plList li, #folderTree li, #slList li').forEach(l => l.classList.remove('on'));
  document.querySelectorAll('#collList li').forEach(l => l.classList.toggle('on', l.dataset.cid === id));
  $('btnBackLib').hidden = false; $('pager').innerHTML = ''; $('queueTools').hidden = true;
  try {
    const j = await jget('/api/collection/open?id=' + encodeURIComponent(id));
    S._collIds = j.ids || [];
    renderRows(j.rows);
    $('viewLabel').textContent = j.name;
    $('viewSub').textContent = `${fmt(j.total)} songs in this collection` +
      (j.missing ? ` · ${j.missing} no longer in the library` : '') +
      (j.total > j.rows.length ? ` · showing first ${j.rows.length}` : '') +
      (curCollection === id ? ' · feeding the next mix' : '');
  } catch (e) { toast(e.message, true); }
}

/* The two fit lines start where the engine draws them for the library loaded, unless the
   person typed their own. The boxes are sent with every mix, so a box left at the page's
   V2 starting value overrode the engine's line for a library on another scale. A typed
   line is kept with the recipe it was typed under (fitLineProfile) and dropped when the
   library comes up under another one, whether that happens on a reload (`reset`) or while
   the window was closed: a line typed for one scale means something else on the other. */
function applyFitDefaults(reset) {
  const s = S.stats || {};
  const typedFor = store.get('fitLineProfile', 'v2');
  if (reset || (s.profile && typedFor !== s.profile)) {
    store.del('fitLine'); store.del('clapLine');
  }
  const fl = store.get('fitLine', null), cl = store.get('clapLine', null);
  if (fl != null) $('fitLine').value = fl;
  else if (s.fit_line != null) $('fitLine').value = (+s.fit_line).toFixed(2);
  if (cl != null) $('clapLine').value = cl;
  else if (s.clap_line != null) $('clapLine').value = (+s.clap_line).toFixed(3);
}

async function initCollections() {
  const isMip = S.stats && S.stats.engine === 'musicip';
  // the fit line needs a score; the MusicIP engine exposes none, so the switch is
  // hidden there and only the collection choice stays
  $('fitMax').checked = store.get('fitMax', true) !== false;
  applyFitDefaults(false);
  for (const id of ['fitMax', 'fitLine', 'clapLine', 'fitFloor']) {
    $(id).closest('label').hidden = !!isMip;
  }
  const ff = store.get('fitFloor', null);
  if (ff != null) $('fitFloor').value = ff;
  await loadCollections();
  initMixFilter();
  $('collSel').addEventListener('change', () => selectCollection($('collSel').value));
  $('btnCollSave').onclick = saveCollectionFromScreen;
  $('btnCollDelete').onclick = deleteCollection;
  $('fitMax').addEventListener('change', () => store.set('fitMax', $('fitMax').checked));
  const typed = id => () => {
    store.set(id, $(id).value);
    store.set('fitLineProfile', (S.stats && S.stats.profile) || 'v2');
  };
  $('fitLine').addEventListener('change', typed('fitLine'));
  $('clapLine').addEventListener('change', typed('clapLine'));
  $('fitFloor').addEventListener('change', () => store.set('fitFloor', $('fitFloor').value));
  $('fromPill').onclick = () => $('btnOptions').click();
  if ($('profilePill')) $('profilePill').onclick = () => $('btnOptions').click();
  $('collList').addEventListener('click', e => {
    const use = e.target.closest('.cuse');
    if (use) { e.stopPropagation(); selectCollection(use.dataset.cid); return; }
    const li = e.target.closest('li[data-cid]');
    if (li) openCollection(li.dataset.cid);
  });
}

/* Boot-time recipe setup. Order per spec: a stored selection wins, then the
   server's configured default, then "Dials (manual)" untouched -- with NO stored
   selection and NO server default, this function must not write a single slider
   value, so a fresh boot's /api/mix and /api/export/m3u requests stay byte-identical
   to pre-recipe behaviour. Must run AFTER S.stats is loaded (engine check), and
   captures ENGINE_DEFAULTS from the DOM before any of that. */
async function initRecipes() {
  captureEngineDefaults();
  const isMip = S.stats && S.stats.engine === 'musicip';
  $('recipeSel').hidden = isMip;
  $('recipeControls').hidden = isMip;
  $('btnGenius').hidden = isMip;         // genius applies recipes, which are v2-param shaped
  if (isMip) return;           // recipes are v2-param shaped; nothing to do under musicip
  await loadRecipes();
  // three distinct stored states: null = never chose (fall back to the server default),
  // '' = explicitly chose Dials (manual) (respect it, do NOT reapply the default),
  // a name = reapply it if it still exists, else forget it and treat as "never chose"
  // (the recipe was deleted, possibly from another browser).
  let stored = store.get('recipe', null);
  if (stored && !RECIPES.some(r => r.name === stored)) {
    store.del('recipe');
    stored = null;
  }
  if (stored) {
    selectRecipe(stored, { persist: false });
  } else if (stored === null && RECIPE_DEFAULT && RECIPES.some(r => r.name === RECIPE_DEFAULT)) {
    selectRecipe(RECIPE_DEFAULT, { persist: false });
  } else {
    curRecipe = '';
    $('recipeSel').value = '';
    paintRecipeActions();
    applyEngineDefaults();     // writes nothing on a V2 library: dials stay as authored
  }
}

/* ------------------------------------------------------------------ columns */
const COLS = [
  // '#': the song's place in the list on screen -- 1, 2, 3 in the order it will play and
  // save. Shown automatically in every list that IS a playlist (see ORDERED_VIEWS) and
  // never offered in the column chooser, because it is not a fact about the song.
  { id: 'pos',    label: '#',      cls: 'c-pos'    },
  // Fit: how close the song sits to a perfect twin under the recipe in force, from the
  // engine's trace (trace.js). Mix view only, and only when the engine sent a trace.
  { id: 'fit',    label: 'Fit',    cls: 'c-fit'    },
  { id: 'track',  label: 'Track',  cls: 'c-track'  },
  { id: 'title',  label: 'Title',  cls: 'c-title'  },
  { id: 'length', label: 'Length', cls: 'c-len'    },
  { id: 'artist', label: 'Artist', cls: 'c-artist' },
  { id: 'album',  label: 'Album',  cls: 'c-album'  },
  { id: 'genre',  label: 'Genre',  cls: 'c-genre'  },
  { id: 'year',   label: 'Year',   cls: 'c-year'   },
  { id: 'rating', label: 'Rating', cls: 'c-rating' },
  { id: 'plays',  label: 'Plays',  cls: 'c-plays'  },
  { id: 'status', label: 'Status', cls: 'c-status' },
  // File + encoding detail. Off by default so nobody's existing layout changes;
  // turn them on from the right-click menu on the column headers.
  { id: 'bpm',      label: 'BPM',       cls: 'c-bpm'    },
  { id: 'bitrate',  label: 'Bitrate',   cls: 'c-bitr'   },
  { id: 'format',   label: 'Format',    cls: 'c-fmt'    },
  { id: 'size',     label: 'Size',      cls: 'c-size'   },
  { id: 'filedate', label: 'File date', cls: 'c-fdate'  },
  { id: 'added',    label: 'Added',     cls: 'c-added'  },
  { id: 'path',     label: 'File path', cls: 'c-path'   },
];
let visCols = new Set(store.get('cols',
  ['title', 'length', 'artist', 'album', 'year', 'rating', 'plays', 'status']));
// The album's own track number was on by default and read as the song's place in the
// playlist, which it is not ("that's confusing", 2026-09-22). Take it off ONCE for a
// layout saved before then; anyone who turns it back on from the header menu keeps it.
if (!store.get('colsTrackOff', false)) {
  visCols.delete('track'); store.set('cols', [...visCols]); store.set('colsTrackOff', true);
}
/* Views whose rows ARE a playlist, in play order: they get the '#' column, drag to
   re-order, and the Play / Save / Copy bar. The library and its smart views are a
   catalogue sorted by a column, so they get none of it. */
const ORDERED_VIEWS = new Set(['mix', 'nowplaying', 'playlist', 'smartlist']);
const DRAG_VIEWS = new Set(['mix', 'nowplaying', 'playlist']);
function shownCols() {
  return COLS.filter(c => c.id === 'pos' ? ORDERED_VIEWS.has(S.view)
                        : c.id === 'fit' ? (S.view === 'mix' && !!S.trace)
                        : visCols.has(c.id));
}
/* The Earfeel scores (Pulse, Glow, Heat, Voice, Grain) as optional columns, 0 to 100 = where the song
   sits in this library. Offered only when the engine has an Earfeel file (stats.earfeel is
   empty otherwise), off until turned on from the header menu like BPM. */
function addEarfeelCols(earfeel) {
  // rebuilt from scratch each time stats arrive, so a library reload that adds, drops or
  // reorders the scores never leaves a column pointing at the wrong score
  for (let i = COLS.length - 1; i >= 0; i--) if (COLS[i].earfeel !== undefined) COLS.splice(i, 1);
  (earfeel || []).forEach((f, k) =>
    COLS.push({ id: 'earfeel:' + f.id, label: f.label, cls: 'c-earfeel', earfeel: k }));
}

function starsHtml(r, cls = 'stars') {
  let h = `<span class="${cls}" data-i="${r.i}">`;
  for (let n = 1; n <= 5; n++)
    h += `<i data-s="${n}" class="${n <= (r.rating || 0) ? 'on' : ''}">${n <= (r.rating || 0) ? '★' : '☆'}</i>`;
  return h + '</span>';
}

function cellHtml(c, r, k) {
  switch (c.id) {
    case 'pos':    return k + 1;
    case 'fit':    return (typeof Trace !== 'undefined') ? Trace.fitCell(r.i) : '';
    case 'track':  return r.track || '';
    case 'title':  return esc(r.title);
    case 'length': return r.length;
    case 'artist': return esc(r.artist);
    case 'album':  return esc(r.album);
    case 'genre':  return esc(r.genre || '');
    case 'year':   return r.year || '';
    case 'rating': return starsHtml(r);
    case 'plays':  return r.plays || '';
    case 'status': {                // in a mix: what the song is to this list (trace.js)
      const w = S.view === 'mix' && typeof Trace !== 'undefined' && Trace.mixStatus ? Trace.mixStatus(r.i) : '';
      return w ? `<span class="mixst${w === 'filled in' ? ' past' : ''}">${esc(w)}</span>` : esc(r.status);
    }
    case 'bpm':    return r.bpm || '';
    // Real bitrate off the file header (audioinfo.py), not size/duration arithmetic.
    // Blank while the fill pass is still working through the library — never "0".
    // The CBR/VBR suffix only appears when the file actually declares one; plenty of
    // older mp3s carry no Xing/LAME header and inventing a mode would be a lie.
    case 'bitrate': return r.bitrate ? `${r.bitrate}${r.brmode ? ' ' + esc(r.brmode) : ''}` : '';
    case 'format':  return esc(r.format || '');
    case 'size':    return r.bytes ? mb(r.bytes) : '';
    case 'filedate':return r.mtime ? ymd(r.mtime) : '';
    case 'added':   return r.added ? ymd(r.added) : '';
    case 'path':    return esc(r.path || '');
  }
  if (c.earfeel !== undefined) return r.earfeel ? r.earfeel[c.earfeel] : '';
  return '';
}

function mb(b) {
  return b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.round(b / 1024) + ' KB';
}
function ymd(unix) {
  const d = new Date(unix * 1000);
  if (isNaN(d)) return '';
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-` +
         `${String(d.getDate()).padStart(2, '0')}`;
}

/* Column widths he set by dragging a header's right edge ("the columns need to be able to
   resized", 2026-09-22). Pixels by column id, kept across restarts; a column with no entry
   keeps its stylesheet width, and Title/Artist/Album share whatever is left. */
let colW = store.get('colW', {});
function renderHead() {
  $('thead-row').innerHTML = shownCols().map(c =>
    `<th data-sort="${c.id}" class="${c.cls}"${colW[c.id] ? ` style="width:${colW[c.id]}px"` : ''}>` +
    `${c.label}<span class="colgrip" data-col="${c.id}"></span></th>`).join('');
  setHeaderSort();
}
// Drag a grip to resize; double-click it to put the column back to its default width.
// The click that ends a drag must not also sort, so a drag sets S._colDragged and the
// sort handler below skips that one click.
function initColResize() {
  const head = $('thead-row');
  head.addEventListener('pointerdown', e => {
    const g = e.target.closest('.colgrip'); if (!g || e.button !== 0) return;
    e.preventDefault(); e.stopPropagation();
    const th = g.parentElement, id = g.dataset.col;
    const x0 = e.clientX, w0 = th.getBoundingClientRect().width;
    let moved = false;
    g.setPointerCapture(e.pointerId);
    document.body.classList.add('colresizing');
    const move = ev => {
      const w = Math.max(36, Math.round(w0 + ev.clientX - x0));
      if (Math.abs(ev.clientX - x0) > 2) moved = true;
      th.style.width = w + 'px';
    };
    const up = () => {
      g.removeEventListener('pointermove', move);
      g.removeEventListener('pointerup', up);
      g.removeEventListener('pointercancel', up);
      document.body.classList.remove('colresizing');
      if (moved) {
        colW[id] = Math.round(th.getBoundingClientRect().width);
        store.set('colW', colW);
        S._colDragged = true; setTimeout(() => { S._colDragged = false; }, 0);
      }
    };
    g.addEventListener('pointermove', move);
    g.addEventListener('pointerup', up);
    g.addEventListener('pointercancel', up);
  });
  head.addEventListener('dblclick', e => {
    const g = e.target.closest('.colgrip'); if (!g) return;
    delete colW[g.dataset.col]; store.set('colW', colW);
    g.parentElement.style.width = '';
  });
}

/* Heights of the lists in the side column (Folders, Auto-Playlists, Collections, Playlists,
   On Plex), set by dragging the edge under each one ("resizable vertically as they are
   currently horizontally resizable", 2026-12-19). Pixels by list id, kept across restarts;
   a list with no entry keeps the height the stylesheet shares out. A set height is held
   exactly: a first try let it give way (0 1 basis) and a list asked to be 104 high came out
   78, squeezed by the list below it. If the window later gets too short for the heights
   set, the column scrolls (studio.css, .treepane) so nothing is out of reach. */
let secH = store.get('secH', {});
// How tall the list becomes with the pointer at y: never under about a row and a half, and
// never over `room`, the most it can take before the lists around it are at their smallest.
function sectionHeight(y, top, room) {
  return Math.round(Math.min(Math.max(y - top, 40), Math.max(40, room)));
}
function sizeSection(ul, h) {
  ul.style.flex = h ? `0 0 ${h}px` : '';
  ul.style.maxHeight = h ? 'none' : '';
  ul.style.minHeight = h ? '40px' : '';
}
// The most this list may grow to: the column's own height, less a little so the list's
// heading stays in view with it. It used to be "what the other lists can give up", and in
// a short window they had nothing to give: every list sat at its floor and a drag could
// not make one taller at all (Joe, 2026-12-20). The column scrolls for what no longer fits.
function sectionRoom(ul) {
  return Math.max(40, ul.parentElement.clientHeight - 80);
}
/* Each list in the side column folds shut on a click of its heading, the way Smart Views and
   Folders do, so the ones in use get the height ("more visually readable yet also compact",
   2026-12-20). Which are shut is kept with the rest of the layout. The stylesheet does the
   hiding, off a class on the body (fold-<list id>); this only keeps the class and the arrow. */
let secFold = store.get('secFold', []);
if (!Array.isArray(secFold)) secFold = [];
function foldedAfter(list, id) {
  return list.includes(id) ? list.filter(x => x !== id) : list.concat([id]);
}
function paintFolds() {
  document.querySelectorAll('.foldhead[data-fold]').forEach(h => {
    const shut = secFold.includes(h.dataset.fold);
    document.body.classList.toggle('fold-' + h.dataset.fold, shut);
    const a = h.querySelector('.fold'); if (a) a.textContent = shut ? '▸' : '▾';
  });
}
function initSecFold() {
  document.querySelectorAll('.foldhead[data-fold]').forEach(h => {
    h.addEventListener('click', e => {
      if (e.target.closest('.addbtn')) return;        // the + on Auto-Playlists is its own button
      const ul = $(h.dataset.fold);
      // nothing in it, nothing to fold: shut unseen, the first thing added would not show
      if (ul && ul.querySelector('.empty-tree') && !secFold.includes(h.dataset.fold)) return;
      secFold = foldedAfter(secFold, h.dataset.fold);
      store.set('secFold', secFold);
      paintFolds();
    });
  });
  paintFolds();
}
// Drag an edge to set the height; double-click it to hand the height back to the window.
function initSecResize() {
  document.querySelectorAll('.secsplit').forEach(bar => {
    const ul = $(bar.dataset.for); if (!ul) return;
    sizeSection(ul, secH[ul.id]);
    bar.addEventListener('pointerdown', e => {
      if (e.button !== 0) return;
      e.preventDefault();
      // Measured from where the drag began, not from the list's top as it is now: growing
      // the last list pushes its own top up, and a height read off the moving top ran away.
      const y0 = e.clientY, room = sectionRoom(ul);
      const top0 = y0 - ul.getBoundingClientRect().height;
      let want = 0;
      bar.setPointerCapture(e.pointerId);
      bar.classList.add('drag');
      const move = ev => {
        if (!want && Math.abs(ev.clientY - y0) <= 2) return;
        want = sectionHeight(ev.clientY, top0, room);
        sizeSection(ul, want);
      };
      const up = () => {
        bar.removeEventListener('pointermove', move);
        bar.removeEventListener('pointerup', up);
        bar.removeEventListener('pointercancel', up);
        bar.classList.remove('drag');
        if (want) { secH[ul.id] = want; store.set('secH', secH); }
      };
      bar.addEventListener('pointermove', move);
      bar.addEventListener('pointerup', up);
      bar.addEventListener('pointercancel', up);
    });
    bar.addEventListener('dblclick', () => {
      delete secH[ul.id]; store.set('secH', secH);
      sizeSection(ul, 0);
    });
  });
}

/* ------------------------------------------------------------------ table */
/* Every table-row view (library/mix/now-playing/playlist/smart auto-playlist -- the last
   one lives in smartlist.js, which calls this directly) funnels through here. That makes
   it the one choke point that can restore the ordinary table chrome: leaving the album
   grid or the Diagnostics panel (setTableMode()/showDiagnostics(), below) self-heals
   through ANY of those paths, without every caller needing to know grid/Diagnostics exist. */
function renderRows(rows, opts = {}) {
  // the "why it stopped" sentence belongs to the mix view only
  if (S.view !== 'mix') { const st = $('mixStop'); if (st) st.hidden = true; }
  if (typeof Trace !== 'undefined') Trace.onView();
  document.querySelector('#tbl').hidden = false;
  $('albumGrid').hidden = true;
  $('tableWrap').classList.remove('gridmode');
  // the field and the arc (trace.js) leave with any repaint; Trace.paint() brings the
  // chosen one back for the mix view right after
  const fv = $('fieldView'); if (fv) fv.hidden = true;
  const av = $('arcView'); if (av) av.hidden = true;
  const mv = $('magicView'); if (mv) mv.hidden = true;
  $('diagView').hidden = true;
  $('diagUnavailable').hidden = true;
  $('azBar').hidden = !(S.view === 'library' && !S.folder && !describing());
  // Missing Files owns two pieces of chrome: its "Check files now" button, and a body class
  // that stops the "Hide missing files" toggle from emptying the one view whose entire job
  // is listing missing files (see studio.css). Both live here, at the same choke point the
  // A-Z bar and the Diagnostics panel use, so every view transition clears them for free.
  const inMissing = S.view === 'library' && S.smart === 'missing' && !S.folder;
  $('verifyTools').hidden = !inMissing;
  document.body.classList.toggle('inMissingView', inMissing);
  // The '#' column comes and goes with the view, so the header is rebuilt here too.
  renderHead();
  S.rows = rows;
  // after S.rows: the SEND TO bar's readout sums the rows on screen, and with the old
  // order it summed the previous view's rows (a fresh mix read "10:19" for 7:22:32).
  paintListChrome();
  // every view that lists rows comes through here, so this is where the window's place
  // is written down for the next start (noteView)
  noteView();
  // mix view shows the inline More/Less Like This (tune) buttons; every other view hides them
  document.querySelector('#tbl').classList.toggle('mixview', S.view === 'mix');
  const tb = $('tbody');
  tb.innerHTML = rowsHtml(rows, opts);
  $('empty').hidden = rows.length > 0;
  // "Nothing here." covers two states that look identical and are fixed by completely
  // different things: a filter that matched nothing, and a library with no music in it
  // at all. The second one is what a stranger meets, and it needs to name the buttons.
  if (!rows.length) {
    const dbT = (S.stats && S.stats.db_tracks) || 0;
    const pool = (S.stats && S.stats.songs) || 0;
    $('empty').textContent =
      !dbT
        // Names the ☰ Preferences button, NOT the gear. The gear is ⚙ Options, which
        // opens the mix sliders, and sending a stranger there was the first thing they
        // were told to do (2026-09-21). The button now carries the word "Preferences"
        // so this sentence has something on screen to point at.
        ? 'No music yet. Open Preferences (the ☰ Preferences button at the top right), '
          + 'choose Library, add the folder your music is in, then press Rescan library.'
        // Files are in the library but none of them reached the mixable pool. Different
        // problem, different fix, and it has its own view. (Found in review, 2026-09-20.)
        : !pool
          ? 'Attune has your files but none of them is ready to mix yet. Choose Not '
            + 'Mixable in the sidebar to see the reason for each one.'
          : 'Nothing here.';
  }
  updateSelStatus();
}

/* inline thumbs for a mix row — same S.liked/S.disliked + refine() path as the
   context menu's More/Less Like This, just visible on the row itself */
function tuneHtml(i) {
  const lk = S.liked.includes(i), dk = S.disliked.includes(i);
  return `<span class="tune${lk || dk ? ' voted' : ''}" data-i="${i}">` +
    `<button class="tb more${lk ? ' on' : ''}" title="More Like This">+</button>` +
    `<button class="tb less${dk ? ' on' : ''}" title="Less Like This">−</button></span>`;
}
function rowsHtml(rows, opts = {}) {
  const seed = opts.seed ?? (S.view === 'mix' ? S.seed : null);
  const playing = (typeof Player !== 'undefined') ? Player.currentPool() : -1;
  const cols = shownCols();
  const draggable = DRAG_VIEWS.has(S.view) || S.plexLists.length > 0;
  const base = opts.base || 0;              // appendRows() continues the numbering
  return rows.map((r, k0) => {
    const k = base + k0;
    const cls = [];
    if (S.sel.has(r.i)) cls.push('sel');
    if (r.i === playing && r.i >= 0) cls.push('playing');
    // every seed song of a mix is marked, not just the first (a Blend's, an Adventure's ends)
    const seedRow = (seed !== null && r.i === seed) || (S.view === 'mix' && isSeed(r.i));
    if (seedRow) cls.push('seed');
    const outsideRow = S.view === 'mix' && !!S.outside && S.outside.includes(r.i);
    // "More Like This" anchors: pinned under the seed with the green edge + badge
    if (S.view === 'mix' && !seedRow && S.liked.includes(r.i)) cls.push('pinned');
    if (r.missing) cls.push('missing');
    if (r.unmixable) cls.push('unmixable');
    // songs the walk took past the fit line to keep the mix from being empty
    if (S.view === 'mix' && S.stop && S.stop.past_line && S.stop.past_line.some(p => p.i === r.i)) cls.push('pastline');
    const tune = S.view === 'mix' && S.stats.engine === 'v2' &&
                 r.i >= 0 && !seedRow;
    const tds = cols.map(c => {
      // Three states, two of them worth colouring: Pending is amber (wait) and
      // Unanalyzable is red (this one needs you). Analyzed stays the ordinary muted
      // grey. The 'no' class is the one that has always existed and it still means
      // exactly what it meant -- not analyzed -- so nothing that styled it breaks.
      let extra = '';
      if (c.id === 'status' && r.status !== 'Analyzed') {
        extra = (r.status === 'Unanalyzable') ? ' no bad' : ' no';
      }
      const cell = cellHtml(c, r, k) + (tune && c.id === 'title' ? tuneHtml(r.i) : '')
        + (c.id === 'title' && outsideRow ? '<span class="outtag" title="This song set the sound, but it does not pass the filter the list was made under, so it is left out of what you save, export or send.">starting song, outside the filter</span>' : '');
      // A path is wider than any sane column, so the cell truncates and hover shows
      // the whole thing rather than forcing the table to scroll to read one row.
      // The Status cell borrows the SAME per-cell mechanism for the reason a track
      // cannot be used: the row tooltip already means "the file path" in the Not
      // Mixable view, and one thing should not mean two.
      let ct = '';
      if (c.id === 'path' && r.path) ct = ` title="${esc(r.path)}"`;
      else if (c.id === 'status' && r.why) ct = ` title="${esc(r.why)}"`;
      return `<td class="${c.cls}${extra}"${ct}>${cell}</td>`;
    }).join('');
    // r.tip: hover text for the whole row. Set by the Not Mixable view, which has to be
    // able to answer "which file is this?" — those tracks appear in no other view, so the
    // path is the only handle on them.
    const tip = r.tip ? ` title="${esc(r.tip)}"` : '';
    return `<tr data-i="${r.i}"${tip} ${draggable && (r.i >= 0 || DRAG_VIEWS.has(S.view)) ? 'draggable="true"' : ''} class="${cls.join(' ')}">${tds}</tr>`;
  }).join('');
}
function appendRows(rows) {
  const opts = { base: S.rows.length };
  $('tbody').insertAdjacentHTML('beforeend', rowsHtml(rows, opts));
  S.rows = S.rows.concat(rows);
  updateSelStatus();
}
/* re-paint only row classes (selection/playing) without rebuilding cells */
function repaintRowState() {
  const playing = (typeof Player !== 'undefined') ? Player.currentPool() : -1;
  const seed = S.view === 'mix' ? S.seed : null;
  $('tbody').querySelectorAll('tr').forEach(tr => {
    const i = +tr.dataset.i;
    tr.classList.toggle('sel', S.sel.has(i));
    tr.classList.toggle('playing', i === playing && i >= 0);
    tr.classList.toggle('seed', seed !== null && i === seed);
  });
  if (typeof Trace !== 'undefined' && Trace.markPlaying) Trace.markPlaying();   // the song playing, on the thread
  updateSelStatus();
}

function setHeaderSort() {
  // a fresh mix is in play order: the arrow left over from the Library would say otherwise
  // (and a described list is in best-match order until a column header is clicked)
  const live = (S.view !== 'mix' || S._mixSorted)
    && !(S.view === 'library' && describing() && !S._userSorted);
  document.querySelectorAll('thead th').forEach(th => {
    th.classList.toggle('sorted', live && th.dataset.sort === S.sort);
    th.classList.toggle('asc', live && th.dataset.sort === S.sort && !S.desc);
  });
}

/* ------------------------------------------------------ the list as a playlist
   Asked for 2026-09-22: the song list should be "a WYSIWYG representation
   of what it will actually become". So every list that is a playlist carries one bar of
   next steps, and every one of them acts on exactly the rows on screen, in the order on
   screen: Play, Save as new, Save (an opened playlist only), Copy to USB, Export. */
S.plDirty = false;                     // an opened playlist has been re-ordered or edited
S.facetsOpen = store.get('facetsOpen', false);

function paintListChrome() {
  const ordered = ORDERED_VIEWS.has(S.view);
  $('listTools').hidden = !ordered;
  paintSendBar(ordered);
  const onPlex = S.view === 'playlist' && !!S.plex;
  // A folder playlist saves itself as it is edited; its Save button is only for a column
  // sort, which rewrites the whole order. Same for a Plex playlist, where it says Plex.
  $('lSave').hidden = S.view !== 'playlist' || !S.plDirty || (onPlex && S.plex.smart);
  $('lSave').classList.toggle('dirty', S.view === 'playlist' && S.plDirty);
  $('lSave').textContent = onPlex ? 'Save this order to Plex' : 'Save this order';
  $('lPlxRename').hidden = !onPlex || S.plex.smart;
  $('lPlxDelete').hidden = !onPlex || S.plex.smart;
  if (!onPlex) $('plxSaved').hidden = true;
  if (!ordered) $('saveNewBox').hidden = true;
  // The genre / artist / album boxes describe the whole library, so they belong to the
  // Library view alone, and even there stay folded until asked for.
  // A choice already made in them (an album card click picks its album) keeps them open,
  // so a filtered list always shows what is filtering it.
  const lib = S.view === 'library';
  document.body.classList.toggle('inLibrary', lib);
  const picked = S.facets.genre.size + S.facets.artist.size + S.facets.album.size > 0;
  const open = S.facetsOpen || picked;
  $('btnFacets').hidden = !lib;
  $('btnFacets').classList.toggle('on', open);
  $('btnFacets').textContent = 'Browse by genre · artist · album ' + (open ? '▴' : '▾');
  document.body.classList.toggle('facetsShut', !(lib && open));
}

function setFacetsOpen(open) {
  S.facetsOpen = open; store.set('facetsOpen', open);
  // Folding the boxes away must not leave the list silently filtered by a choice the
  // person can no longer see, so closing clears what was picked in them.
  const had = S.facets.genre.size + S.facets.artist.size + S.facets.album.size;
  if (!open && had) {
    S.facets = { genre: new Set(), artist: new Set(), album: new Set() };
    loadLibrary(true);
  } else {
    paintListChrome();
    if (open) loadFacets();
  }
}

/* Every row of the list, in screen order -- never just the selected ones, because the
   bar's buttons mean "this list". (The export panel keeps its own rule, currentExportIds,
   where a selection narrows what is sent, in a mix as in a playlist.) */
function listIds() {
  if (S.view === 'mix' && S.mix.length) return S.mix.slice();
  if (S.view === 'smartlist' && S._slIds && S._slIds.length) return S._slIds.slice();
  return S.rows.filter(r => r.i >= 0).map(r => r.i);
}

function listPlay() {
  const ids = listIds();
  if (!ids.length) return toast('Nothing to play', true);
  Player.playList(ids, 0);
}

/* ------------------------------------------------------------------ SEND TO bar
   The payoff of a playlist, at the foot of the list where a Winamp playlist window
   keeps its bottom row of buttons. Asked for 2026-09-28: after a mix is tuned, export
   took "a minute or two of clicking to find", because Export was one small grey button
   among four and the word never said Plex or USB. Both destinations are now named on
   their own button, each one click, and the result is reported in the same bar.
   No new pipeline: Plex goes through the same /api/export/plex call as the export
   panel's button (plexCreate), the copy through the same startCopy() job. */
function sendSay(cls, text) {
  const m = $('sendMsg');
  m.className = 'msg' + (cls ? ' ' + cls : '');
  m.textContent = text;
  m.title = text; delete m.dataset.tip;   // the line clips in a narrow window; hover reads it whole
}
function paintSendBar(ordered) {
  $('sendBar').hidden = !ordered;
  if (!ordered) return;
  const ids = sendIds();
  const secsOf = new Map(S.rows.map(r => [r.i, r.seconds || 0]));
  const secs = ids.reduce((a, i) => a + (secsOf.get(i) || 0), 0);
  $('sendReadout').textContent = `${ids.length} TRACK${ids.length === 1 ? '' : 'S'}`
    + (secs ? `  ${hms(secs)}` : '');
  const plexOk = !!(S.stats && S.stats.plex);
  const b = $('sendPlex');
  b.classList.toggle('off', !plexOk);
  // tips.js moves a title into data-tip on first hover; clear it so a changed title shows
  b.title = plexOk
    ? 'Make this list, in this order, a playlist on your Plex server. One click, nothing else to fill in.'
    : 'Plex is not set up yet. Click to open Preferences, Plex, and connect it.';
  delete b.dataset.tip;
}
async function plexCreate(ids, seed, title) {
  const p = new URLSearchParams(); p.set('i', seed);
  const body = { ids };
  if (title) body.title = title;
  return jpost('/api/export/plex?' + p, body);
}
async function sendPlexNow() {
  if (!(S.stats && S.stats.plex)) {
    sendSay('warn', 'Plex is not set up yet. Connect it under Preferences, Plex.');
    Prefs.open();
    const tab = document.querySelector('#prefNav button[data-tab="plex"]');
    if (tab) tab.click();
    return;
  }
  const ids = sendIds();
  if (!ids.length) return sendSay('err', 'Nothing to send');
  const isMix = S.view === 'mix' && S.seed != null;
  // A mix keeps its "like <song>" title; anything else is named for itself (as exportPlex).
  const title = isMix ? '' : $('viewLabel').textContent.replace(/\.m3u8?$/i, '');
  $('sendPlex').disabled = true;
  sendSay('', `Creating the Plex playlist, ${ids.length} songs…`);
  try {
    const j = await plexCreate(ids, isMix ? S.seed : ids[0], title);
    const missed = j.missed && j.missed.length ? `, ${j.missed.length} not found on Plex` : '';
    sendSay('ok', `On Plex now: "${j.title || 'Attune'}" · ${j.matched ?? '?'} of ${ids.length} songs${missed}`);
  } catch (e) { sendSay('err', e.message); }
  finally { $('sendPlex').disabled = false; }
}
async function sendUsbNow() {
  const ids = sendIds();
  if (!ids.length) return sendSay('err', 'Nothing to send');
  const picked = await Prefs.pickFolder(copyDest || '');
  if (!picked) return;
  copyDest = picked; $('copyDest').value = picked; store.set('copyDest', picked);
  sendSay('', `Copying ${ids.length} songs to ${picked}…`);
  await startCopy(ids);
}

function openSaveNew() {
  const box = $('saveNewBox');
  if (!box.hidden) { box.hidden = true; return; }
  if (!sendIds().length) return toast('Nothing to save', true);
  $('saveNewMsg').textContent = ''; $('saveNewMsg').className = 'msg';
  const sr = S.view === 'mix' ? S.rows.find(r => r.i === S.seed) : null;
  $('saveNewName').value = S.view === 'playlist' && S.plex ? S.plex.title + ' (copy)'
    : S.view === 'playlist' && S.playlist
    ? S.playlist.split('/').pop().replace(/\.m3u8?$/i, '') + ' (copy)'
    : S.view === 'mix' && sr ? `like ${sr.title}`
    : S.view === 'nowplaying' ? 'Queue ' + new Date().toISOString().slice(0, 10)
    : $('viewLabel').textContent;
  box.hidden = false;
  $('saveNewName').focus(); $('saveNewName').select();
}

async function saveNew() {
  const ids = sendIds();
  const name = $('saveNewName').value.trim();
  const msg = $('saveNewMsg');
  if (!name) { msg.className = 'msg err'; msg.textContent = 'Type a name first'; return; }
  const body = { ids, name, new: true, flavor: $('flavor').value };
  if (S.view === 'mix' && S.seed != null) body.seed = S.seed;
  msg.className = 'msg'; msg.textContent = 'Saving…';
  try {
    const j = await jpost('/api/export/m3u_dir', body);
    $('saveNewBox').hidden = true;
    toast(`Saved "${j.name}" · ${j.count} songs`);
    await loadPlaylists();
    // Open what was just saved, so the list on screen IS that playlist from now on and
    // the next change goes back into it with Save.
    S.plDirty = false;
    await showPlaylist(j.rel || j.name);
  } catch (e) { msg.className = 'msg err'; msg.textContent = e.message; }
}

async function saveInPlace(quiet) {
  if (S.view === 'playlist' && S.plex) return plexSaveOrder();
  if (S.view !== 'playlist' || !S.playlist) return;
  // Songs this playlist names that are not in the library have no id to send, so writing
  // back would quietly delete them from the file. Refuse and say what to do instead.
  const lost = S.rows.filter(r => r.i < 0).length;
  if (lost) {
    return toast(`${lost} song${lost === 1 ? ' in this playlist is' : 's in this playlist are'} `
      + 'not in your library, and saving would drop them from the file. Use Save as new.', true);
  }
  try {
    const j = await jpost('/api/export/m3u_dir',
      { ids: listIds(), replace: S.playlist, flavor: $('flavor').value });
    S.plDirty = false; paintListChrome();
    // The first save of the day into a playlist file keeps the file as it stood.
    const kept = j.kept ? `. The file as it was is kept in ${j.kept}` : '';
    if (quiet === true) toast(`Saved to "${j.name}"${kept}`);
    else toast(`Saved "${j.name}" · ${j.count} songs${kept}`);
  } catch (e) { toast(e.message, true); }
}

/* A drag in an opened folder playlist writes the file straight away (asked for 2026-12-18:
   changes made in the window "autosave to whateve rplaylist edited"). Held for a moment
   so a run of drags is one write, not ten. */
let plAutoTimer = 0;
function folderAutosave() {
  clearTimeout(plAutoTimer);
  const name = S.playlist;
  plAutoTimer = setTimeout(() => {
    if (S.view === 'playlist' && !S.plex && S.playlist === name) saveInPlace(true);
  }, 700);
}

/* Move one row to where another sits, for every list that is a playlist. The queue has
   its own owner (Player.q); a mix keeps S.mix in step because every export reads it; an
   opened playlist only changes on screen until Save. */
function moveRow(from, to) {
  if (from === to || from < 0 || to < 0) return;
  if (S.view === 'nowplaying') {
    return queueStep('Move a song in the queue', () => { Player.moveInQueue(from, to); showNowPlaying(); });
  }
  if (S.view === 'mix') return mixStep('Move a song in the mix', () => moveRowNow(from, to));
  if (S.view === 'playlist' && S.plex) return plexMove(from, to);
  moveRowNow(from, to);
  if (S.view === 'playlist' && S.playlist) folderAutosave();
}
function moveRowNow(from, to) {
  const rows = S.rows.slice();
  const [r] = rows.splice(from, 1);
  rows.splice(to, 0, r);
  if (S.view === 'mix') S.mix = rows.filter(x => x.i >= 0).map(x => x.i);
  if (S.view === 'playlist') S.plDirty = true;
  renderRows(rows, { seed: S.seed });
}

/* ------------------------------------------------------------------ views */
const SMART_LABELS = { rediscover: 'Rediscover', loved: 'Loved', toprated: 'Top Rated', recent: 'Recently Added',
  mostplayed: 'Most Played', neverplayed: 'Never Played', missing: 'Missing Files' };

/* The chip in the Rediscover list's header: one click keeps every mix to these songs (the
   mix filter's own box, Mix options, Only songs where), one more lets any song in again. */
function paintRediscoverChip() {
  const b = $('rediscoverOnly');
  if (!b) return;
  const on = !!curFilter.redisc && !curFilter.smart;
  b.classList.toggle('on', on);
  b.textContent = on ? 'Mixes pick only these: on' : 'Make mixes pick only these';
}

function setTableMode(grid) {
  $('tableWrap').classList.toggle('gridmode', grid);
  document.querySelector('#tbl').hidden = grid;
  $('albumGrid').hidden = !grid;
  // Entering grid is the one table-row-view transition that does NOT go through
  // renderRows() (loadAlbums paints #albumGrid directly) -- so the A-Z bar/Diagnostics
  // panel/lastMix flag need their own explicit clear here. Leaving grid (grid=false) is
  // always immediately followed by a renderRows() call from the caller, which handles it.
  if (grid) {
    $('azBar').hidden = true; $('diagView').hidden = true; $('diagUnavailable').hidden = true;
    $('verifyTools').hidden = true; document.body.classList.remove('inMissingView');
    noteView();                      // the album grid is a place too
    paintListChrome();
  }
  $('btnViewList').classList.toggle('on', !grid);
  $('btnViewGrid').classList.toggle('on', grid);
}

// Shared by loadLibrary and maybeLoadMore so a smart view's natural sort (until the
// user clicks a header) stays consistent across every page — paging past row 200
// must not re-sort mid-scroll just because one call site forgot the guard.
function applySortParams(p) {
  if (!((S.smart || describing()) && !S._userSorted)) { p.set('sort', S.sort); if (S.desc) p.set('desc', '1'); }
}

async function loadLibrary(resetOffset) {
  if (resetOffset) S.offset = 0;
  S.view = 'library';
  // loadLibrary is never the folder-view renderer (openFolder does its own fetch), so
  // reaching here means we've navigated away from any folder — clear the stale marker.
  S.folder = null;
  document.querySelectorAll('#folderTree li.on, #slList li.on').forEach(l => l.classList.remove('on'));
  // album-grid mode is a library-only presentation; delegate and stop.
  // (a description is a ranked list of songs, so it is shown as the list even in grid mode)
  if (S.viewMode === 'grid' && !describing()) { setTableMode(true); return loadAlbums(); }
  setTableMode(false);
  const smartName = S.smart ? SMART_LABELS[S.smart] : 'Library';
  $('viewLabel').textContent = describing() ? `Sounds like "${S.q}"` : smartName;
  $('btnBackLib').hidden = true;
  $('queueTools').hidden = true;
  markTree(S.smart ? null : 'library');
  const p = facetQS();
  if (S.smart) p.set('smart', S.smart);
  // let smart views apply their own natural sort unless the user has clicked a header
  applySortParams(p);
  p.set('offset', S.offset); p.set('limit', S.limit);
  let j;
  try { j = await jget('/api/lib/tracks?' + p); }
  catch (e) {
    if (!describing()) throw e;
    // a description that could not be searched for says why where the count would be
    S.total = 0; renderRows([]); $('viewSub').textContent = e.message; renderPager();
    return;
  }
  S.total = j.total;
  renderRows(j.rows);
  $('tableWrap').scrollTop = 0;
  setHeaderSort();
  const hrs = (j.seconds / 3600).toFixed(1);
  $('viewSub').textContent = `${fmt(j.total)} songs · ${hrs} h`;
  if (describing()) {
    const among = S.smart ? ` in ${smartName}` : '';
    const narrowed = ['genre', 'artist', 'album'].some(k => S.facets[k].size) ? ' among what the panes above select' : '';
    const said = `The ${fmt(j.total)} songs${among} that sound most like it${narrowed}, ${S._userSorted ? 'sorted by the column you clicked' : 'best match first'} · ${hrs} h`;
    // the button comes first: the line is cut short on a narrow window, from its end
    if (j.total) $('viewSub').innerHTML = '<button class="chip primary" id="describeMix" title="One press: a mix of these words. It opens with the few songs that sound most like them, one an artist, carries on between them, and starts playing. Save it or send it like any other mix">&#9654; Play a mix of this</button> ' + esc(said);
    else $('viewSub').textContent = `No song${among}${narrowed} to compare with that description.`;
  } else if (S.smart === 'rediscover') {
    $('viewSub').innerHTML = j.total
      ? `${fmt(j.total)} songs you rated 4 stars or more, or loved, and have not played here in the last year · ${hrs} h `
        + '<button class="chip" id="rediscoverOnly" title="On: every mix you make picks only from these songs, whatever song it starts from. The same switch is in Mix options, under Only songs where"></button>'
      : 'Nothing here yet. Songs you rate 4 stars or more, or love, show here once you have not played them in Attune for a year (never played counts).';
    paintRediscoverChip();
  }
  // Missing Files: an empty table there means one of two completely different things --
  // "every file is where it should be" or "nobody has ever looked" -- and it used to show
  // the same blank either way, because nothing in the window could start the check.
  // (The button + the CSS guard are handled centrally in renderRows().)
  if (S.smart === 'missing') {
    const checked = (S.stats && S.stats.verified) || 0;
    $('viewSub').textContent = !checked
      ? 'Nothing has been checked yet, so this list is empty for that reason and no other. '
        + 'Press "Check files now".'
      : (!j.total
          ? `All ${fmt(checked)} checked tracks were found on disk.`
          : `${fmt(j.total)} of ${fmt(checked)} checked tracks are gone from disk. They stay `
            + `in the library and can still turn up in a mix — right-click a row to relink `
            + `it to its new home, or remove it.`);
  }
  renderPager();
  loadFacets();
}

function loadSmart(view) {
  S.smart = view;
  S.folder = null;
  S._userSorted = false;
  document.querySelectorAll('#tree li[data-smart]').forEach(l =>
    l.classList.toggle('on', l.dataset.smart === view));
  document.querySelectorAll('#tree li[data-view]').forEach(l => l.classList.remove('on'));
  document.querySelectorAll('#folderTree li').forEach(l => l.classList.remove('on'));
  document.querySelectorAll('#plList li').forEach(l => l.classList.remove('on'));
  loadLibrary(true);
}

/* -------- album grid -------- */
async function loadAlbums() {
  $('viewLabel').textContent = S.smart ? SMART_LABELS[S.smart] : 'Albums';
  $('btnBackLib').hidden = true; $('queueTools').hidden = true; $('pager').innerHTML = '';
  markTree(S.smart ? null : 'library');
  // the same marking the song list does: without it a smart list stayed lit after leaving it
  document.querySelectorAll('#tree li[data-smart]').forEach(l =>
    l.classList.toggle('on', l.dataset.smart === S.smart));
  const p = facetQS();
  if (S.smart) p.set('smart', S.smart);
  const j = await jget('/api/lib/albums?' + p);
  const g = $('albumGrid');
  g.innerHTML = j.albums.map((a, k) => `
    <div class="acard" data-k="${k}">
      <div class="cover">
        <img loading="lazy" src="/api/art?i=${a.seed}" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'noart',textContent:'♪'}))">
        <button class="play" title="Play album" data-play="${k}">▶</button>
      </div>
      <div class="meta">
        <div class="al" title="${esc(a.album)}">${esc(a.album)}</div>
        <div class="ar" title="${esc(a.artist)}">${esc(a.artist)}</div>
        <div class="sub">${a.n} tracks · ${a.length}${a.year ? ' · ' + a.year : ''}</div>
      </div>
    </div>`).join('');
  $('empty').hidden = j.albums.length > 0;
  $('viewSub').textContent = `${fmt(j.total)} albums`;
  S._albums = j.albums;
  g.scrollTop = 0;
}

/* -------- folder tree (lazy) -------- */
async function toggleFolderChildren(li) {
  const path = li.dataset.path;
  const kids = li._kids;
  if (kids) {                                   // already expanded — collapse
    kids.forEach(k => k.remove());
    li._kids = null;
    li.querySelector('.tw').textContent = '▸';
    return;
  }
  const j = await jget('/api/lib/folders?path=' + encodeURIComponent(path));
  li.querySelector('.tw').textContent = '▾';
  const depth = (+li.dataset.depth || 0) + 1;
  const frag = j.folders.map(f => folderLi(f, depth));
  li._kids = frag;
  let anchor = li;
  for (const k of frag) { anchor.after(k); anchor = k; }
}
function folderLi(f, depth) {
  const li = document.createElement('li');
  li.dataset.path = f.path; li.dataset.depth = depth;
  li.style.paddingLeft = (6 + depth * 12) + 'px';
  li.innerHTML = `<span class="tw">▸</span><span class="fname">${esc(f.name)}</span>` +
    `<span class="fn">${fmt(f.n)}</span>`;
  return li;
}
async function loadFolderRoots() {
  const j = await jget('/api/lib/folders?path=');
  const ft = $('folderTree');
  ft.innerHTML = '';
  j.folders.forEach(f => ft.appendChild(folderLi(f, 0)));
}
async function openFolder(path) {
  S.folder = path; S.smart = '';
  S.facets = { genre: new Set(), artist: new Set(), album: new Set() };
  document.querySelectorAll('#folderTree li').forEach(l =>
    l.classList.toggle('on', l.dataset.path === path));
  document.querySelectorAll('#tree li[data-view],#tree li[data-smart]').forEach(l => l.classList.remove('on'));
  S.view = 'library';
  if (S.viewMode === 'grid') { S.viewMode = 'list'; store.set('viewMode', 'list'); setTableMode(false); }
  $('viewLabel').textContent = path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || path;
  $('btnBackLib').hidden = false; $('queueTools').hidden = true; $('pager').innerHTML = '';
  try {
    const j = await jget('/api/lib/folders?path=' + encodeURIComponent(path));
    renderRows(j.rows);
    $('tableWrap').scrollTop = 0;
    const secs = j.rows.reduce((a, r) => a + r.seconds, 0);
    $('viewSub').textContent = `${j.rows.length} tracks · ${hms(secs)}` +
      (j.folders.length ? ` · ${j.folders.length} subfolders` : '');
  } catch (e) { toast(e.message, true); }
}

/* infinite scroll: pull the next page when the scroller nears the bottom */
async function maybeLoadMore() {
  if (S.view !== 'library' || S.viewMode === 'grid' || S.folder || S.loading) return;
  if (S.rows.length >= S.total) return;
  const w = $('tableWrap');
  if (w.scrollTop + w.clientHeight < w.scrollHeight - 600) return;
  S.loading = true;
  try {
    S.offset += S.limit;
    const p = facetQS();
    if (S.smart) p.set('smart', S.smart);
    applySortParams(p);
    p.set('offset', S.offset); p.set('limit', S.limit);
    const j = await jget('/api/lib/tracks?' + p);
    appendRows(j.rows);
    renderPager();
  } catch (e) { toast(e.message, true); }
  finally { S.loading = false; }
}

function renderPager() {
  const pg = $('pager');
  if (S.view !== 'library' || S.total <= S.limit) { pg.innerHTML = ''; return; }
  pg.innerHTML = `<span>showing ${fmt(Math.min(S.rows.length, S.total))} of ${fmt(S.total)}</span>
    <span class="hint">— scroll for more</span>`;
}

/* ------------------------------------------------------------------ A-Z jump bar
   Beside the Library list (see #azBar's hidden toggle in renderRows()/setTableMode() --
   list only, never grid, never a folder, never a smart view's own natural order). Jumping
   needs an exact ROW OFFSET into the server's sorted list, and there is no "give me the
   offset for letter X" endpoint -- this stream owns studio.js only, not studio.py. So this
   binary-searches the offset space instead, against the SAME /api/lib/tracks endpoint the
   table already pages through (limit=1 probes, ~log2(21000) ≈ 15 round trips for the
   current library), then loads the real page at the offset it converges on -- the target
   row is genuinely fetched, never a jump to nothing. */
const AZ_LETTERS = ['#', ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'];

function azBucket(name) {
  const c = String(name || '').normalize('NFKD').replace(/\p{M}/gu, '')
    .trim().toUpperCase()[0] || '';
  return (c >= 'A' && c <= 'Z') ? c : '#';
}

function renderAzBar() {
  const bar = $('azBar');
  if (!bar || bar.children.length) return;      // build once
  bar.innerHTML = AZ_LETTERS.map(l => `<button type="button" data-l="${l}">${l}</button>`).join('');
}

async function jumpToLetter(letter) {
  if (S.view !== 'library' || S.viewMode === 'grid' || S.folder) return;
  const bar = $('azBar');
  bar.classList.add('busy');
  try {
    // A jump only makes sense against an artist-sorted, ascending list -- force it, the
    // same as clicking the Artist column header would. S._userSorted stops a smart
    // view's natural sort (applySortParams()) from clobbering it back on the next page.
    S.sort = 'artist'; S.desc = false; S._userSorted = true;
    setHeaderSort();
    const p = facetQS();
    if (S.smart) p.set('smart', S.smart);
    p.set('sort', 'artist');
    let lo = 0, hi = S.total;
    if (letter !== '#') {
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        const q = new URLSearchParams(p); q.set('offset', mid); q.set('limit', 1);
        const j = await jget('/api/lib/tracks?' + q);
        const bucket = j.rows[0] ? azBucket(j.rows[0].artist) : letter;
        if (bucket < letter) lo = mid + 1; else hi = mid;
      }
    }
    S.offset = lo;
    const q = new URLSearchParams(p); q.set('offset', S.offset); q.set('limit', S.limit);
    const j = await jget('/api/lib/tracks?' + q);
    S.total = j.total;
    renderRows(j.rows);
    $('tableWrap').scrollTop = 0;
    renderPager();
    bar.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.l === letter));
    // A letter no artist starts with converges on the offset where it WOULD be and loads
    // whatever sits there -- or nothing at all, past the end of the list. Either way the
    // letter is a lie, so say so instead of leaving a table that looks broken.
    const landed = j.rows.length ? azBucket(j.rows[0].artist) : '';
    if (letter !== '#' && landed !== letter) {
      $('viewSub').textContent = landed
        ? `No artist starts with "${letter}" — showing "${landed}" instead.`
        : `No artist starts with "${letter}".`;
      $('empty').textContent = `No artist starts with "${letter}".`;
    } else {
      // put the ordinary count line back: a previous jump may have left a "no artist
      // starts with X" message sitting there, and this jump did land.
      $('viewSub').textContent = `${fmt(j.total)} songs · ${(j.seconds / 3600).toFixed(1)} h`;
      $('empty').textContent = 'Nothing here.';
    }
  } catch (e) { toast(e.message, true); }
  finally { bar.classList.remove('busy'); }
}

async function loadFacets() {
  if (document.body.classList.contains('facetsShut')) return;   // folded away: no fetch
  const j = await jget('/api/lib/facets?' + facetQS());
  const paint = (elId, list, kind, countId) => {
    $(countId).textContent = fmt(list.length);
    $(elId).innerHTML = list.map(x =>
      `<li data-v="${esc(x.name)}" class="${S.facets[kind].has(x.name) ? 'on' : ''}">
         <span class="nm">${esc(x.name)}</span><span class="n">${fmt(x.n)}</span></li>`).join('');
  };
  paint('fGenre', j.genres, 'genre', 'gN');
  paint('fArtist', j.artists, 'artist', 'aN');
  paint('fAlbum', j.albums, 'album', 'bN');
}

/* ------------------------------------------------------------------ seed songs
   The songs a mix was built from stay in it whatever refining follows: More or Less
   Like This, Remove, Block This Artist, a chip undone, a re-mix (asked for 2026-10-01). They
   head the list in the order they were given; an Adventure's destination ends it. Before
   this only the first seed was held, so steering a Blend dropped every other seed and
   steering an Adventure dropped its destination. */
function seedSet() { return new Set([...S.seeds, ...S.seedTail]); }
function isSeed(i) { return S.seeds.includes(i) || S.seedTail.includes(i); }
function pinSeeds(ids) {
  const s = seedSet();
  return [...S.seeds, ...ids.filter(i => !s.has(i)), ...S.seedTail];
}

/* ------------------------------------------------------------------ undo for the mix
   Every step that changes the mix goes through mixStep(), which records the mix before
   and after it (history.js). Undo puts the recorded list back exactly; it never asks the
   engine to pick again. */
function mixSnap() {
  return JSON.parse(JSON.stringify({
    seed: S.seed, seeds: S.seeds, seedTail: S.seedTail, kind: S.kind, advSize: S.advSize,
    mix: S.mix, stop: S.stop || null, outside: S.outside || [],
    ban: S.ban, banLabel: S.banLabel, banArtists: S.banArtists,
    likedArtists: S.likedArtists, dislikedArtists: S.dislikedArtists,
    liked: S.liked, disliked: S.disliked,
  }));
}
async function mixRestore(snap) {
  const c = JSON.parse(JSON.stringify(snap));
  Object.assign(S, c);
  $('mixN').textContent = S.mix.length;
  // Back to no mix at all: the mix view would be an empty page, so go to the library.
  if (!S.mix.length && S.seed == null) {
    renderFilterBar();
    if (S.view === 'mix') await loadLibrary(false);
    return true;
  }
  await showMix({ animate: S.view === 'mix' });
  renderFilterBar();
  return true;
}
function mixStep(label, fn) {
  if (typeof Trace !== 'undefined') Trace.noteStep(typeof label === 'string' ? label : '');
  return History.snapStep(label, mixSnap, mixRestore, fn);
}

/* The play queue: Play Next, Add to Queue, Remove, Clear, Shuffle, a drag in Now Playing.
   Undo keeps the song that is playing now playing; see Player.restoreQueue. */
function queueSnap() { return { q: Player.q.slice(), pos: Player.pos }; }
function queueRestore(snap) {
  const ok = Player.restoreQueue(snap.q, snap.pos);
  if (S.view === 'nowplaying') showNowPlaying();
  if (!ok) toast('The song playing now is not in that queue, so it was left as it is', true);
  return ok;
}
function queueStep(label, fn) { return History.snapStep(label, queueSnap, queueRestore, fn); }

/* What the list is showing: the genre/artist/album choice, search, smart view, folder,
   which view. Select Artist / Album / Genre in the right-click menu change it. */
function viewSnap() {
  return { view: S.view, playlist: S.playlist, plex: S.plex && S.plex.key, smart: S.smart, folder: S.folder, q: S.q,
           describe: !!S.describe,
           facets: { genre: [...S.facets.genre], artist: [...S.facets.artist], album: [...S.facets.album] } };
}
async function viewRestore(v) {
  S.smart = v.smart; S.folder = v.folder; S.q = v.q; $('q').value = v.q || '';
  if (v.describe && !describeCan()) { S.q = ''; $('q').value = ''; }
  S.describe = !!v.describe && describeCan(); paintDescribe();
  for (const k of ['genre', 'artist', 'album']) S.facets[k] = new Set(v.facets[k]);
  if (v.view === 'mix') await showMix();
  else if (v.view === 'nowplaying') await showNowPlaying();
  else if (v.view === 'playlist' && v.plex) await showPlexList(v.plex);
  else if (v.view === 'playlist' && v.playlist) await showPlaylist(v.playlist);
  else await loadLibrary(true);
  return true;
}
function viewStep(label, fn) { return History.snapStep(label, viewSnap, viewRestore, fn); }

/* A row as the window knows it, from the list on screen or the player's own cache. */
function knownRow(i) {
  return S.rows.find(r => r.i === i) || (typeof Player !== 'undefined' && Player.cachedRow(i)) || null;
}
function songLabel(i, row) {
  const r = row || S.rows.find(x => x.i === i) || (typeof Player !== 'undefined' && Player.cachedRow(i));
  return r ? (r.artist ? `${r.artist} - ${r.title}` : r.title) : 'that song';
}

function doMix(seedI, opts) {
  const what = opts && opts.keepFilters ? 'Re-mix' : `New mix from ${songLabel(seedI)}`;
  return mixStep(what, () => mixFrom(seedI, opts));
}

async function mixFrom(seedI, opts) {
  // Nothing to mix FROM and nothing to mix WITH are different problems. "Select a track
  // first" is true either way and useless on an empty library, where there is no track
  // to select and the fix is somewhere else entirely.
  if (S.stats && !(S.stats.songs || 0)) {
    return toast('No music to mix yet — add your music folder in Preferences, then press '
                 + 'Rescan library.', true);
  }
  if (seedI == null) return toast('Select a track first', true);
  const held = (opts && opts.unlessEmpty) ? { ban: S.ban, banArtists: S.banArtists,
    likedArtists: S.likedArtists, dislikedArtists: S.dislikedArtists, banLabel: S.banLabel } : null;
  // A brand-new mix starts clean; a filter-driven re-mix keeps the filters.
  if (!(opts && opts.keepFilters)) {
    S.ban = []; S.banArtists = []; S.likedArtists = []; S.dislikedArtists = [];
    S.banLabel = {};
  }
  const byMinutes = $('sizeType').value === 'minutes';
  const want = Math.max(1, +$('mixSize').value || 100);
  const p = mixParams();
  p.set('i', seedI);
  // /api/mix speaks track counts (20–150). For a minutes-length mix, ask for the max and
  // trim by cumulative duration below.
  if (byMinutes) p.set('size', 150);
  $('btnMix').disabled = true;
  try {
    const j = await jget('/api/mix?' + p);
    // A one-press mix (ruleMix) that would come out empty changes nothing at all: the
    // caller says why, and the mix on screen, its votes and its undo history stay put.
    if (held && !(j.tracks || []).some(x => x.i !== seedI)) { Object.assign(S, held); opts.empty = true; return; }
    // A re-mix keeps the seed songs it was built from (a Blend's, an Adventure's ends);
    // a new mix has just the one.
    if (!(opts && opts.keepFilters) || !isSeed(seedI)) { S.seeds = [seedI]; S.seedTail = []; S.kind = 'mix'; }
    const seeds = seedSet();
    let ids = (j.tracks || []).map(x => x.i).filter(i => !seeds.has(i));
    S.seed = seedI;
    S.liked = []; S.disliked = [];
    S.stop = j.stop || null;                 // why it stopped where it did (one sentence)
    noteFilter(j);                           // which seed songs the mix filter did not pass
    S.trace = j.trace || null;               // and the engine's own account of the walk (trace.js)
    S.revealNext = !(opts && opts.keepFilters);   // a fresh mix gets the reveal; a re-mix updates the card in place
    S._mixSorted = false;                           // and starts in play order
    // A fresh mix starts with nothing selected. The seed picked in the library would
    // otherwise stay selected, and the export panel, which takes the selected songs,
    // would offer that one song instead of the mix (2026-12-21).
    if (!(opts && opts.keepFilters)) S.sel.clear();
    noteStop(j.stop);
    if (byMinutes) {
      const rows = await jget('/api/lib/rows?' + [seedI, ...ids].map(i => `i=${i}`).join('&'));
      const sec = new Map(rows.rows.map(r => [r.i, r.seconds]));
      const budget = want * 60;
      let total = sec.get(seedI) || 0;
      const kept = [];
      for (const i of ids) {
        const d = sec.get(i) || 0;
        if (total + d > budget && kept.length) break;
        kept.push(i); total += d;
      }
      ids = kept;
      if (!ids.length) toast('No tracks fit that time budget', true);
    }
    // Nothing fit a NEW mix: an EMPTY playlist and the reason (shown by showMix), not the
    // seed alone dressed up as a one-song mix. A re-mix of an existing one keeps its
    // seed songs even then.
    S.mix = (ids.length || (opts && opts.keepFilters)) ? pinSeeds(ids) : [];
    $('mixN').textContent = S.mix.length;
    await showMix();
  } catch (e) { toast(e.message, true); }
  finally { $('btnMix').disabled = false; }
}

/* Say it once, out loud, when a list came back shorter than asked for or empty. The
   full sentence stays on the mix header (#mixStop) for as long as the mix is open. */
function noteStop(stop) {
  if (!stop || !stop.sentence || S.quiet) return;   // S.quiet: a knob in the fold is re-mixing as it moves
  if (['fit', 'floor', 'none_fit', 'empty', 'exhausted', 'trimmed'].includes(stop.reason)) {
    // the reveal (trace.js) says it for a fresh list; the toast is for a step, and it
    // speaks in the verdict's words when the trace carries them
    if (S.revealNext && typeof Trace !== 'undefined' && Trace.willReveal(S.trace)) return;
    const v = S.trace && S.trace.verdict;
    toast(v && v.headline ? v.headline : stop.sentence, stop.reason === 'none_fit' || stop.reason === 'empty');
  }
}

/* Blend: 2+ selected rows -> a mix that sounds like ALL of them (an
   acoustic blend against the seeds' shared center). The server reports `cohesion`
   (how alike the seeds themselves are); a low number is surfaced instead of
   silently serving a stretch (threshold provisional, pending a listening test). */
/* Ceiling on how many tracks can seed one blend. This is not tidiness: the blend ranks
   against the seeds' shared centre, and the centre of a very large set converges on the
   library average, which is the "everything sounds the same" failure LAW 1 exists to
   stop. Cohesion over that many seeds carries no information either. 25 is provisional
   pending the ear sitting, exactly like the 0.5 cohesion threshold below, and when it
   bites the toast SAYS so rather than quietly dropping tracks. */
const MAX_BLEND_SEEDS = 25;

function doBlend(seedIds, sourceLabel, opts) {
  const what = opts && opts.words ? `Mix of "${opts.words}"` : `Blend of ${(seedIds || []).length} songs`;
  return mixStep(what, () => blendFrom(seedIds, sourceLabel, opts));
}
async function blendFrom(seedIds, sourceLabel, opts) {
  if (!seedIds || seedIds.length < 2) return toast('Pick two or more tracks first', true);
  let dropped = 0;
  if (seedIds.length > MAX_BLEND_SEEDS) {
    dropped = seedIds.length - MAX_BLEND_SEEDS;
    seedIds = seedIds.slice(0, MAX_BLEND_SEEDS);
  }
  S.ban = []; S.banArtists = []; S.likedArtists = []; S.dislikedArtists = [];
  S.banLabel = {};
  const p = new URLSearchParams();
  seedIds.forEach(i => p.append('i', i));
  p.set('size', Math.max(20, Math.min(150, +$('mixSize').value || 100)));
  for (const [k, v] of Object.entries(fitParams(true))) p.set(k, v);
  try {
    const j = await jget('/api/mix/blend?' + p);
    S.seed = seedIds[0];
    S.seeds = seedIds.slice(); S.seedTail = []; S.kind = 'blend';
    S.liked = []; S.disliked = [];
    S.stop = j.stop || null;
    noteFilter(j);
    S.trace = j.trace || null;
    S.revealNext = true;                 // a fresh list: the reveal plays (trace.js)
    S._mixSorted = false;
    S.sel.clear();                       // starts with nothing selected, as mixFrom says why
    const ids = (j.tracks || []).map(x => x.i).filter(i => !seedIds.includes(i));
    S.mix = ids.length ? pinSeeds(ids) : [];
    $('mixN').textContent = S.mix.length;
    noteStop(j.stop);
    const c = j.cohesion;
    const from = sourceLabel ? ` from the ${sourceLabel}` : '';
    const cut = dropped ? ` · used the first ${seedIds.length}, ignored ${dropped}` : '';
    if (opts && opts.words) {
      // a mix made from a description says so in the description's own words
      toast(c != null && c < 0.5
        ? `The songs here that sound most like "${opts.words}" are not much alike, so this mix may wander`
        : `A mix of "${opts.words}": it opens with the ${seedIds.length} songs that sound most like it`,
        c != null && c < 0.5);
    } else if (c != null && c < 0.5) {
      toast(`These ${seedIds.length} tracks don't blend well (cohesion ${c.toFixed(2)}) — ` +
            `expect a stretch${cut}`, true);
    } else if (c != null) {
      toast(`Playlist from ${seedIds.length} tracks${from} · cohesion ${c.toFixed(2)}${cut}`);
    }
    await showMix();
  } catch (e) { toast(e.message, true); }
}

/* The queue as a seed set. Selection wins when there is one -- the operator asked for
   "the selected files in the queue" in as many words -- and with nothing selected it
   falls back to everything still TO COME (q from the current position), not the whole
   queue, because blending tracks already played reruns the evening.
   The result opens as a mix and never overwrites the queue: a playlist here is a
   capture in time, so nothing destructive happens behind the operator. */
function blendFromQueue() {
  const sel = selectedIds();
  const useSel = sel.length >= 2;
  const ids = [...new Set(useSel ? sel : Player.q.slice(Player.pos).filter(i => i >= 0))];
  if (ids.length < 2) {
    return toast(useSel ? 'Pick two or more tracks first'
                        : 'Not enough tracks left in the queue to build from', true);
  }
  doBlend(ids, useSel ? 'tracks you picked' : 'queue');
}

/* Adventure: exactly two selected rows -> an ordered walk FROM the first TO the
   last (row order), endpoints included (the Sonic Adventure shape on
   our own vectors). */
function doAdventure(seedIds) {
  return mixStep('Adventure', () => adventureFrom(seedIds));
}
async function adventureFrom(seedIds) {
  if (!seedIds || seedIds.length !== 2) return toast('Select exactly two tracks (start and destination)', true);
  S.ban = []; S.banArtists = []; S.likedArtists = []; S.dislikedArtists = [];
  S.banLabel = {};
  const p = new URLSearchParams({ a: seedIds[0], b: seedIds[1],
    size: Math.max(3, Math.min(100, +$('mixSize').value || 25)) });
  for (const [k, v] of Object.entries(fitParams(true))) p.set(k, v);
  try {
    const j = await jget('/api/mix/adventure?' + p);
    S.seed = seedIds[0];
    S.seeds = [seedIds[0]]; S.seedTail = [seedIds[1]]; S.kind = 'adventure';
    S.advSize = +p.get('size');
    S.liked = []; S.disliked = [];
    S.stop = j.stop || null;
    noteFilter(j);
    S.trace = j.trace || null;
    S.revealNext = true;                 // a fresh list: the reveal plays (trace.js)
    S._mixSorted = false;
    S.sel.clear();                       // starts with nothing selected, as mixFrom says why
    S.mix = pinSeeds((j.tracks || []).map(x => x.i));
    $('mixN').textContent = S.mix.length;
    toast(`Adventure: ${j.a.label} → ${j.b.label}`);
    noteStop(j.stop);
    await showMix();
  } catch (e) { toast(e.message, true); }
}

/* FLIP: capture where each row sits, re-render, then slide survivors from their old
   position to the new one and fade newcomers in. This is what makes a re-rank read as
   "the mix responded to me" instead of a flicker. Web Animations API — no class juggling. */
function captureRowTops() {
  const m = new Map();
  document.querySelectorAll('#tbody tr[data-i]').forEach(tr =>
    m.set(tr.dataset.i, tr.getBoundingClientRect().top));
  return m;
}
function animateReorder(before) {
  document.querySelectorAll('#tbody tr[data-i]').forEach(tr => {
    const old = before.get(tr.dataset.i);
    const now = tr.getBoundingClientRect().top;
    if (old === undefined) {
      tr.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 240, easing: 'ease-out' });
    } else if (Math.abs(old - now) > 1) {
      tr.animate([{ transform: `translateY(${old - now}px)` }, { transform: 'translateY(0)' }],
                 { duration: 280, easing: 'cubic-bezier(.2,.7,.3,1)' });
    }
  });
}

/* ------------------------------------------------------------------ one press to music
   (2026-12-23, TODO.md row 106.) Three ways from an idea to a playing mix in one press.
   Each takes a road that was already here; none is a new kind of mix and none changes what
   Create Mix or Genius picks:
     words          Blend, aimed between the few songs that sound most like the description
     Rediscover     the mix filter's own "favorites not played in a year" box, then Genius's
                    road (a starting song picked for you, Create Mix, play), held to it
     an Earfeel end the mix filter's own field for that unit, then the same road
   The second and third set the mix filter, as the fields in Mix options do, so the words
   in the top bar ("only: Heat fiery") say what the mix on screen was held to and every
   re-mix, vote, save and send of it stays held the same way; the x beside them lets any
   song in again. */
const WORDS_SEEDS = 5;         // how many best matches a description's mix is aimed between
const WORDS_LOOK = 25;         // how far down the described list to look for that many artists
let onePressBusy = false;

/* The first n songs by different artists, best match first. One artist's three best
   matches would aim the mix at that artist; five artists aim it at the sound. A song with
   no artist counts as its own. */
function bestFew(rows, n) {
  const seen = new Set(), out = [];
  for (const r of rows || []) {
    const a = String(r.artist || '').trim().toLowerCase() || ('#' + r.i);
    if (seen.has(a)) continue;
    seen.add(a); out.push(r.i);
    if (out.length >= n) break;
  }
  return out;
}

/* Words to a mix: the description in the search box becomes a mix that starts playing. */
async function describeMix() {
  const said = $('q').value.trim();
  if (!S.describe || !said) return offer('Type what you want to hear in the search box first, with Describe on.', [{ label: 'Turn Describe on', run: () => { setDescribe(true); $('q').focus(); } }]);
  if (onePressBusy) return toast('Still making the last mix: press again when it is on screen');
  onePressBusy = true;
  try {
    // pressed before the list caught up with the typing: the box is what is meant
    if (S.q !== said) { S.q = said; S._userSorted = false; }
    const p = facetQS();
    if (S.smart) p.set('smart', S.smart);
    p.set('limit', WORDS_LOOK);
    let j;
    try { j = await jget('/api/lib/tracks?' + p); } catch (e) { return toast(e.message, true); }
    const seeds = bestFew(j.rows, WORDS_SEEDS);
    if (!seeds.length) return offer('No song here to compare with that description, so there is nothing to make a mix from.');
    const before = S.mix;
    // one artist only, or an engine that cannot aim between songs: a mix from the best match
    if (seeds.length < 2 || (S.stats && S.stats.engine === 'musicip')) await doMix(seeds[0]);
    else await doBlend(seeds, null, { words: said });
    if (S.mix !== before && S.mix.length) Player.playList(S.mix, 0);
  } finally { onePressBusy = false; }
}

/* A mix held to one rule, from a starting song picked among the songs that pass it. The
   rule becomes the mix filter (and replaces whatever filter was set: the mix is what the
   button said, nothing more). When no song passes, `none` says why and what to do, and
   the filter is left as it was. `startRules`, when given, is a narrower rule the starting
   song is looked for among first (the far end of a sensation), falling back to the
   filter's own rule when nothing passes the narrower one. `none` may be a function that
   answers with the sentence. `few` is said when songs pass but too few to make a mix:
   the mix that was on screen is put back, never left replaced by an empty list. */
async function ruleMix(filter, none, startRules, few) {
  if (S.stats && !(S.stats.songs || 0)) {
    return offer('No music to mix yet. Add your music folder in Preferences, then press '
                 + 'Rescan library.', [{ label: 'Open Preferences', run: () => Prefs.open() }]);
  }
  if (onePressBusy) return toast('Still making the last mix: press again when it is on screen');
  onePressBusy = true;
  const was = curFilter;
  try {
    const f = normFilter({ ...FILTER_NONE, ...filter });
    const rules = filterRules(f);
    if (!rules) return;
    const p = new URLSearchParams();
    if (curCollection) p.set('collection', curCollection);
    p.set('rules', JSON.stringify(rules));
    let j = null;
    try {
      if (startRules) {
        const q = new URLSearchParams(p);
        q.set('rules', JSON.stringify(startRules));
        j = await jget('/api/recipe/genius_seed?' + q);
      }
      if (!j || j.i == null) j = await jget('/api/recipe/genius_seed?' + p);
    } catch (e) { return toast(e.message, true); }
    if (j.i == null) {
      const say = typeof none === 'function' ? await none() : none;
      if (say && typeof say === 'object') return offer(say.msg, say.links);
      return offer(say || 'No song passes that, so there is nothing to make a mix from.');
    }
    setFilter(f);
    const before = S.mix;
    // unlessEmpty: when nothing would be picked, the mix on screen is left exactly as it
    // is. With one favorite waiting the press used to leave "0 tracks" where a 55-song
    // mix had been (seen 2026-12-23).
    const o = { unlessEmpty: true };
    await doMix(j.i, o);
    if (S.mix !== before && S.mix.length && S.mix[0] === j.i) {
      Player.playList(S.mix, 0);
      toast(`Mixes now pick only: ${filterWords(f)}. The x beside those words in the top bar lets any song in again`);
    } else {
      setFilter(was);                // no mix came of it: the filter goes back to what it was
      if (o.empty) {
        const words = filterWords(f);
        const say = few ? few(j.i) : {
          msg: `Too few songs pass "${words}" to fill a mix, so nothing was changed.`,
          links: [{ label: 'Mix from the nearest song anyway',
            title: 'One mix that starts from the song nearest to it and picks from all your songs',
            run: () => mixAnyway(j.i, `A mix from the song nearest to "${words}", picked from all your songs`) }] };
        offer(say.msg, say.links);
      }
    }
  } finally { onePressBusy = false; }
}
/* The "anyway" link of a notice: one mix from that song, not held to the rule that came up
   short, so there is something to hear even when it is not what was asked for. When only
   the one song comes of it, that song plays by itself. */
async function mixAnyway(i, said) {
  if (onePressBusy) return toast('Still making the last mix: press again when it is on screen');
  onePressBusy = true;
  try {
    const before = S.mix;
    const o = { unlessEmpty: true };
    await doMix(i, o);
    if (S.mix !== before && S.mix.length) { Player.playList(S.mix, 0); toast(said); }
    else if (o.empty) { Player.playList([i], 0); toast('Only this one song came of it, so it is playing by itself'); }
  } finally { onePressBusy = false; }
}
/* The same, from a starting song picked among the songs that pass `rules`. */
async function mixAnywayFrom(rules, said, nothing) {
  const p = new URLSearchParams();
  if (curCollection) p.set('collection', curCollection);
  p.set('rules', JSON.stringify(rules));
  let j;
  try { j = await jget('/api/recipe/genius_seed?' + p); } catch (e) { return toast(e.message, true); }
  if (j.i == null) return offer(nothing);
  return mixAnyway(j.i, said);
}
const FAVORITES = { match: 'any', conditions: [
  { field: 'rating', op: 'gte', value: 4 }, { field: 'loved', op: 'is', value: true }] };
const UNPLAYED_A_YEAR = { match: 'all', conditions: [
  { field: 'last_played', op: 'not_in_last_days', value: 365 }] };
function rediscoverMix() {
  return ruleMix({ redisc: true }, rediscoverNone, null, i => ({
    msg: 'Too few of your favorites are waiting to be rediscovered to fill a mix, so nothing was changed.',
    links: [{ label: 'Mix from one of them anyway',
      title: 'One mix that starts from a favorite you have not played in a year and picks from all your songs',
      run: () => mixAnyway(i, 'A mix from a favorite you have not played in a year, picked from all your songs') }] }));
}
/* Why Rediscover has nothing: no favorites at all, or favorites that were all played in
   the last year. A newcomer who loves songs while listening is in the second case, and
   "go and love some songs" was the wrong thing to tell them (seen 2026-12-23). */
async function rediscoverNone() {
  let n = 0;
  try {
    const p = new URLSearchParams();
    if (curCollection) p.set('collection', curCollection);
    p.set('rules', JSON.stringify(FAVORITES));
    n = (await jget('/api/mix/leaves?' + p)).leaves || 0;
  } catch (e) { /* the plain sentence below still holds */ }
  if (n) {
    return {
      msg: `Nothing to rediscover yet. Your ${n} favorite${n === 1 ? ' was' : 's were all'} played `
        + 'here in the last year, and a favorite comes up once it has gone a year unplayed.',
      links: [{ label: n === 1 ? 'Mix from it anyway' : 'Mix from a favorite anyway',
        title: 'One mix that starts from a favorite, played lately or not, and picks from all your songs',
        run: () => mixAnywayFrom(FAVORITES, 'A mix from one of your favorites, played lately or not',
          'No favorite could be started from.') }] };
  }
  return {
    msg: 'Nothing to rediscover yet. Rate a few songs 4 stars or more, or mark them loved: the '
      + 'ones you have not played here in the last year are what this mixes from.',
    links: [
      { label: 'Rate songs in Library', title: 'Opens your Library: click the stars in the Rating column, or right-click a song and choose Love',
        run: () => { const l = document.querySelector('#tree li[data-view="library"]'); if (l) l.click(); } },
      { label: 'Mix from songs not played in a year anyway',
        title: 'One mix that starts from a song you have not played here in a year, rated or not, and picks from all your songs',
        run: () => mixAnywayFrom(UNPLAYED_A_YEAR, 'A mix from a song you have not played here in a year, rated or not',
          'Every song here was played in the last year.') }] };
}
/* The mix is held to the third of the library at that end, the same third the choice in
   Options keeps to. The starting song comes from the far tenth of it, so the song the mix
   opens with is one the word on the button is true of: read on the real library
   2026-12-23, a starting song from anywhere in the "wordless" third was often a sung one
   (Voice 13 to 32), and from the far tenth it was an orchestra or an instrumental. */
const FEEL_FAR_LOW = 10, FEEL_FAR_HIGH = 90;
function feelMix(unit, end) {
  if (end !== 'low' && end !== 'high') return;
  const far = { match: 'all', conditions: [end === 'low'
    ? { field: 'earfeel:' + unit, op: 'lte', value: FEEL_FAR_LOW }
    : { field: 'earfeel:' + unit, op: 'gte', value: FEEL_FAR_HIGH }] };
  return ruleMix({ feel: { [unit]: end } }, null, far);
}

/* The Earfeel rows of the side column: each unit with its two ends as buttons, made from
   what the library has (stats.earfeel); no rows, and no heading, for a library without
   the scores. */
function buildFeelMix() {
  const head = $('feelHead');
  if (!head) return;
  const units = feelUnits();
  const key = units.map(u => u.id).join(',');
  if (head.dataset.units === key) return;
  head.dataset.units = key;
  head.hidden = !units.length;
  document.querySelectorAll('#tree li.feelRow').forEach(l => l.remove());
  const end = (u, e) => {
    const word = e === 'low' ? (u.low || 'low') : (u.high || 'high');
    return `<button type="button" class="chip feelend" data-feel="${esc(u.id)}" data-end="${e}" `
      + `title="One press: a mix of songs from the ${esc(word)} third of your library by ${esc(u.label)}, `
      + `started from one of them, and it starts playing">${esc(word)}</button>`;
  };
  head.insertAdjacentHTML('afterend', units.map(u =>
    `<li class="feelRow"><span class="fk">${esc(u.label)}</span>${end(u, 'low')}${end(u, 'high')}</li>`).join(''));
  paintFeelMix();
}
/* Which end the mix filter holds mixes to right now, lit. */
function paintFeelMix() {
  document.querySelectorAll('#tree .feelend').forEach(b =>
    b.classList.toggle('on', !curFilter.smart && curFilter.feel[b.dataset.feel] === b.dataset.end));
}

/* Genius: one click, zero dialogs, from app-open to music playing.
   1. apply a recipe to the dials (default recipe wins; otherwise leave whatever's
      already selected; otherwise fall back to "Classic Journey" if it exists)
   2. ask the server for a seed (tiered: loved+rested -> rating>=4 -> any analyzed)
   3. run it through the exact same doMix() path a manual "Create Mix" click takes
   4. hand the resulting S.mix straight to the player, starting at the seed --
      the same Player.playList() call the dblclick-to-play and album-play-button
      paths already use, so this never reimplements queueing.
   S.seed === i (only set by doMix on success) guards against playing a stale
   leftover mix if the mix request itself failed. */
async function geniusMix() {
  if (RECIPE_DEFAULT && findRecipe(RECIPE_DEFAULT)) {
    selectRecipe(RECIPE_DEFAULT, { persist: false });
  } else if (!curRecipe && findRecipe('Classic Journey')) {
    selectRecipe('Classic Journey', { persist: false });
  }
  $('btnGenius').disabled = true;
  try {
    const { i } = await jget('/api/recipe/genius_seed');
    // doMix swallows its own errors; on success it assigns a NEW S.mix array. Comparing
    // array identity (not just seed) distinguishes a fresh mix from a stale one left by
    // an earlier run of the SAME seed (small loved/rated pools repeat seeds often).
    const before = S.mix;
    await doMix(i);
    if (S.mix !== before && S.mix.length && S.mix[0] === i) Player.playList(S.mix, 0);
  } catch (e) { toast(e.message, true); }
  finally { $('btnGenius').disabled = false; }
}

async function showMix(opts = {}) {
  S.view = 'mix'; markTree('mix');
  $('viewLabel').textContent = 'Mix';
  $('btnBackLib').hidden = false;
  $('queueTools').hidden = true;
  $('pager').innerHTML = '';
  // recipe name badge next to the mix header, when a saved recipe (not manual dials) is active
  const recipeTag = $('mixRecipeTag');
  if (curRecipe) { recipeTag.textContent = '✦ ' + curRecipe; recipeTag.hidden = false; }
  else recipeTag.hidden = true;
  // Why the list stopped where it did, in the server's one sentence. Shown on every
  // mix, so a full list says "all 50" and a short one says which song sat below the
  // line; an empty one is the whole view.
  const stopEl = $('mixStop');
  // The count asked for is the songs picked around the seed; the seed itself (and a
  // blend's seeds) sit at the top of the list, so the list on screen is longer by
  // that many. Say so, or "12 of 50" beside "13 tracks" reads as a contradiction.
  const extra = S.stop && S.mix.length ? S.mix.length - (S.stop.returned || 0) : 0;
  // a knob in the open fold is being dragged: the fold stays under the pointer and
  // Trace.paint() below brings it the new numbers in place
  if (!(typeof Trace !== 'undefined' && Trace.holding())) {
    stopEl.textContent = (S.stop && S.stop.sentence)
      ? S.stop.sentence + (extra > 0 && S.stop.reason !== 'quota' ? ` Plus the ${extra === 1 ? 'seed' : extra + ' seeds'}, ${S.mix.length} on screen.` : '')
      : '';
    const out = (S.outside || []).filter(i => S.mix.includes(i)).length;
    if (out) stopEl.textContent += (stopEl.textContent ? ' ' : '') + (out === 1
      ? 'The starting song is outside the filter: it heads the list and is left out of what you save or send.'
      : `${out} starting songs are outside the filter: they stay in the list and are left out of what you save or send.`);
    stopEl.hidden = !stopEl.textContent;
  }
  stopEl.classList.toggle('short', !!(S.stop && ['fit', 'floor', 'none_fit', 'empty', 'exhausted'].includes(S.stop.reason)));
  if (!S.mix.length) {
    renderRows([]);
    $('viewSub').textContent = '0 tracks';      // the sentence is on #mixStop beside it
    if (typeof Trace !== 'undefined') Trace.paint();
    return;
  }
  const j = await jget('/api/lib/rows?' + S.mix.map(i => `i=${i}`).join('&'));
  const byI = new Map(j.rows.map(r => [r.i, r]));
  const rows = S.mix.map(i => byI.get(i)).filter(Boolean);
  // capture AFTER the fetch, immediately before the DOM swap (rects go stale if the
  // user scrolls during the await). Only animate mix->mix re-ranks: on a fresh mix the
  // old rows are library rows that may share pool ids, and FLIPping those looks chaotic.
  const before = opts.animate ? captureRowTops() : null;
  renderRows(rows, { seed: S.seed });
  if (before) animateReorder(before);
  const secs = rows.reduce((a, r) => a + r.seconds, 0);
  const sr = byI.get(S.seed);
  const votes = S.liked.length + S.disliked.length;
  const nSeeds = rows.filter(r => isSeed(r.i)).length;
  const count = nSeeds ? `${rows.length - nSeeds} songs + ${nSeeds === 1 ? 'the seed' : nSeeds + ' seeds'}` : `${rows.length} tracks`;
  $('viewSub').innerHTML =
    `${count} · ${hms(secs)} · seed: ${esc(sr ? sr.artist + ' — ' + sr.title : '?')}` +
    (votes ? ` · <span class="steer">steering +${S.liked.length} −${S.disliked.length}</span>` +
             ` <button class="chip" id="steerReset" title="Clear all steering and re-mix from the seed">reset</button>`
           : '');
  if (typeof Trace !== 'undefined') Trace.paint();
}

/* The window's place, written down as it changes: the mix that is loaded (on screen or
   not, with its votes and removals) and which view is open. `store` sends both to the PC's
   session file, so the next start of Attune opens on the same thing (restorePlace, below).
   Nothing is written while the window is still starting: the first paint of the library
   would otherwise replace the very record the start is about to read. */
let _noted = {};
function noteView() {
  if (S.booting) return;
  const put = (k, v) => {
    const j = JSON.stringify(v);
    if (_noted[k] === j) return;          // unchanged: a re-sort or a repaint sends nothing
    _noted[k] = j; store.set(k, v);
  };
  // a kept mix that could not be read back at this start stays kept until a new one is made
  if (S.seed != null) S.keepMixRecord = false;
  if (!S.keepMixRecord) put('lastMix', (S.seed != null && S.mix.length) ?
    { seed: S.seed, seeds: S.seeds, seedTail: S.seedTail, kind: S.kind, advSize: S.advSize,
      mix: S.mix, outside: S.outside || [],
      // the engine's account of that run and its stop sentence travel with the list, so
      // the strip and the Fit column come back with it; nothing is recomputed
      trace: S.trace || null, stop: S.stop || null,
      ban: S.ban, banLabel: S.banLabel, banArtists: S.banArtists,
      likedArtists: S.likedArtists, dislikedArtists: S.dislikedArtists,
      liked: S.liked, disliked: S.disliked } : null);
  put('lastView', { ...viewSnap(),
    coll: S.view === 'collection' ? (S._collId || null) : null,
    sl: S.view === 'smartlist' ? (S._slId ?? null) : null,
    grid: S.view === 'library' && S.viewMode === 'grid',
    sort: S.sort, desc: !!S.desc, userSorted: !!S._userSorted });
}

/* Put the kept mix back into the window. Rows are read with /api/lib/rows, the same GET
   showMix() makes to paint, never /api/mix: reopening never asks the engine to pick again
   (LAW 1: a restart must not quietly swap the list for whatever the engine would choose
   today). A song gone from the library since just drops out of the list; with fewer than
   two left there is no mix to bring back. `show` false loads it without opening it, for a
   window that was closed on some other view with a mix still behind it. */
async function restoreLastMix(saved, { show = true } = {}) {
  if (!saved || saved.seed == null || !Array.isArray(saved.mix) || saved.mix.length < 2) return true;
  try {
    // 500 to a request, the route's own ceiling
    const byI = new Map();
    for (let k = 0; k < saved.mix.length; k += 400) {
      const j = await jget('/api/lib/rows?' + saved.mix.slice(k, k + 400).map(i => `i=${i}`).join('&'));
      for (const r of j.rows) byI.set(r.i, r);
    }
    const survived = saved.mix.filter(i => byI.has(i));
    if (!byI.has(saved.seed) || survived.length < 2) return true;   // it is gone for good
    S.seed = saved.seed;
    // a mix saved before 2026-10-01 carries only its first seed
    S.seeds = (Array.isArray(saved.seeds) ? saved.seeds : [saved.seed]).filter(i => byI.has(i));
    S.seedTail = (Array.isArray(saved.seedTail) ? saved.seedTail : []).filter(i => byI.has(i));
    S.kind = saved.kind || 'mix';
    S.advSize = saved.advSize || 25;
    // a Blend or Adventure that lost a seed song since cannot be steered as one any more
    if ((S.kind === 'blend' && S.seeds.length < 2) || (S.kind === 'adventure' && !S.seedTail.length)) S.kind = 'mix';
    S.mix = survived;
    S.outside = (Array.isArray(saved.outside) ? saved.outside : []).filter(i => byI.has(i));
    // the trace is a record of the run that made this list; if a song dropped out
    // since, the record is of the list as it was, so it is kept only when all survived
    S.trace = (survived.length === saved.mix.length && saved.trace) ? saved.trace : null;
    S.stop = S.trace ? (saved.stop || null) : null;
    // the votes and removals that shaped it, so steering carries on from the same place
    const ints = a => (Array.isArray(a) ? a.filter(Number.isInteger) : []);
    const names = a => (Array.isArray(a) ? a.filter(x => typeof x === 'string') : []);
    S.ban = ints(saved.ban); S.liked = ints(saved.liked); S.disliked = ints(saved.disliked);
    S.banLabel = (saved.banLabel && typeof saved.banLabel === 'object') ? saved.banLabel : {};
    S.banArtists = names(saved.banArtists);
    S.likedArtists = names(saved.likedArtists); S.dislikedArtists = names(saved.dislikedArtists);
    $('mixN').textContent = S.mix.length;
    if (show) await showMix();
    if (typeof renderFilterBar === 'function') renderFilterBar();
    return true;
  } catch (e) {
    console.error('[core] restoreLastMix', e);    // stays on the library view
    return false;                                 // could not be read this time: keep the record
  }
}

/* Open the view the window was closed on. Anything that is no longer there (a playlist
   deleted since, a collection removed) leaves the library on screen. */
async function reopenView(v) {
  if (!v || typeof v !== 'object') return;
  if (typeof v.sort === 'string' && v.sort) { S.sort = v.sort; S.desc = !!v.desc; }
  // The search and the genre, artist and album choice stay behind whatever view is open
  // (Back to Library returns to them), so they come back whichever view this is.
  const f = (v.facets && typeof v.facets === 'object') ? v.facets : {};
  const picked = ['genre', 'artist', 'album'].some(k => Array.isArray(f[k]) && f[k].length);
  S.q = typeof v.q === 'string' ? v.q : ''; $('q').value = S.q;
  if (v.describe && !describeCan()) { S.q = ''; $('q').value = ''; }
  S.describe = !!v.describe && describeCan(); paintDescribe();
  for (const k of ['genre', 'artist', 'album']) S.facets[k] = new Set(Array.isArray(f[k]) ? f[k] : []);
  const view = v.view;
  if (view === 'mix' || view === 'magic') {
    if (S.seed == null || !S.mix.length) return;            // the mix did not come back
    return view === 'magic' ? showMagic() : showMix();
  }
  if (view === 'nowplaying') return showNowPlaying();
  if (view === 'playlist' && v.plex) return (S.stats && S.stats.plex) ? showPlexList(v.plex) : undefined;
  if (view === 'playlist') {
    const there = [...document.querySelectorAll('#plList li')].some(l => l.dataset.name === v.playlist);
    return there ? showPlaylist(v.playlist) : undefined;
  }
  if (view === 'collection') {
    return COLLECTIONS.some(c => c.id === v.coll) ? openCollection(v.coll) : undefined;
  }
  if (view === 'smartlist') {
    if (v.sl == null || typeof Smart === 'undefined') return;
    const j = await jget('/api/smartlist/list');
    return (j.smartlists || []).some(x => x.id === v.sl) ? Smart.open(v.sl) : undefined;
  }
  if (view === 'failures') return showFailures();
  if (view !== 'library') return;                           // Diagnostics opens as the library
  if (v.folder) return openFolder(v.folder);
  const smart = (v.smart && SMART_LABELS[v.smart]) ? v.smart : '';
  // the library is already on screen as it opens by default; reload only if it was left otherwise
  if (!S.q && !picked && !smart && S.sort === 'artist' && !S.desc) return;
  S.smart = smart; S._userSorted = !!v.userSorted;
  if (smart) {
    document.querySelectorAll('#tree li[data-smart]').forEach(l =>
      l.classList.toggle('on', l.dataset.smart === smart));
  }
  return loadLibrary(true);
}

/* The last step of starting: put the window back where it was closed. Runs after the
   player has its queue back (boot.js), since Now Playing lists that queue. Each part is
   on its own, so one that fails costs that part only. */
let _savedPlace = null;
async function restorePlace() {
  const p = _savedPlace || {};
  _savedPlace = null;
  try {
    // A record from before views were kept has only the mix, and it was only ever kept
    // while the mix was on screen: open it, as that version did.
    let whole = true;      // false when the PC could not be asked: the record is left as it is
    try { if (!(await restoreLastMix(p.mix, { show: !p.view }))) { whole = false; S.keepMixRecord = true; } }
    catch (e) { whole = false; S.keepMixRecord = true; console.error('[core] restoreLastMix wrapper', e); }
    try { await reopenView(p.view); }
    catch (e) { whole = false; console.error('[core] reopenView', e); }
    S._restoredWhole = whole;
    try {
      const top = Number.isFinite(p.scroll) ? p.scroll : 0;
      const w = $('tableWrap');
      if (top > 0) {
        // the library comes 200 rows at a time: bring in enough of it to scroll that far
        for (let n = 0; n < 40 && w.scrollHeight - w.clientHeight < top
                        && S.view === 'library' && S.rows.length < S.total; n++) {
          w.scrollTop = w.scrollHeight;
          await maybeLoadMore();
        }
        w.scrollTop = top;
      }
    } catch (e) { console.error('[core] scroll', e); }
    try { if (typeof Player !== 'undefined') Player.repaintNowPlaying(); }
    catch (e) { console.error('[core] title line', e); }
  } finally {
    S.booting = false;
    // Written down now only if the start went through. After a start that could not
    // reach the PC, what is on screen is a fallback, and the next view the person
    // opens themself is the first thing worth keeping.
    if (S._restoredWhole) noteView();
  }
}

/* ------------------------------------------------------------------ diagnostics
   Read-only viewer for the server's log files -- the "first slice"
   of structured logging, client half. The server contract is fixed and owned by a
   parallel stream (Stream C), not this file:
     GET /api/diag/logs                       -> {dir, files:[{name,size,mtime}, ...]} newest first
     GET /api/diag/logs/tail?name=&lines=      -> {name, lines:[...], truncated}
   Until that stream merges into this tree the endpoints simply 404; jget() already
   turns a non-OK response into a thrown Error (see jget's `if (!r.ok) throw ...`), so
   the plain try/catch below is the whole "degrade honestly" story -- no 404-specific
   branch needed. Read-only: no delete, no edit, no download anywhere in this view. */
let _diagFiles = [];
let _diagActiveFile = null;

function fmtBytes(n) {
  n = +n || 0;
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
  return (n / 1024 / 1024).toFixed(1) + ' MB';
}
// mtime's units aren't nailed down by the contract ("mtime", no unit stated) -- Python's
// os.stat().st_mtime is epoch SECONDS, the common case, but this guards the epoch-ms case
// too rather than assuming and risking every date reading as 1970.
function fmtDiagDate(mtime) {
  if (!mtime) return '';
  const ms = mtime < 1e12 ? mtime * 1000 : mtime;
  try { return new Date(ms).toLocaleString(); } catch { return ''; }
}

async function showDiagnostics() {
  S.view = 'diagnostics'; markTree('diagnostics');
  document.querySelectorAll('#folderTree li.on, #slList li.on').forEach(l => l.classList.remove('on'));
  $('viewLabel').textContent = 'Diagnostics';
  $('viewSub').textContent = '';
  $('btnBackLib').hidden = false;
  $('queueTools').hidden = true;
  $('pager').innerHTML = '';
  $('filterBar').hidden = true;
  paintListChrome();               // no Play / Save bar, no genre boxes, here
  // Diagnostics doesn't render table rows, so it never passes through renderRows()'s
  // chrome-restore choke point -- hide the table-view pieces explicitly on entry, the
  // same way setTableMode(true) does for the album grid.
  document.querySelector('#tbl').hidden = true;
  $('albumGrid').hidden = true;
  $('tableWrap').classList.remove('gridmode');
  $('azBar').hidden = true;
  noteView();
  await loadDiagLogs();
}

async function loadDiagLogs() {
  try {
    const j = await jget('/api/diag/logs');
    _diagFiles = j.files || [];
    $('diagUnavailable').hidden = true;
    $('diagView').hidden = false;
    $('diagDir').textContent = j.dir ? 'Folder: ' + j.dir : '';
    renderDiagFileList();
    if (_diagFiles.length) {
      const keep = _diagActiveFile && _diagFiles.some(f => f.name === _diagActiveFile);
      await loadDiagTail(keep ? _diagActiveFile : _diagFiles[0].name);
    } else {
      _diagActiveFile = null;
      $('diagTailName').textContent = '—';
      $('diagTailBody').textContent = '';
      $('diagTailTruncated').hidden = true;
    }
  } catch (e) {
    // Covers both "Stream C hasn't merged yet" (404 -> jget throws "HTTP 404") and any
    // other transient failure -- same honest, non-throwing degrade either way.
    _diagFiles = []; _diagActiveFile = null;
    $('diagView').hidden = true;
    $('diagUnavailable').hidden = false;
    $('diagUnavailable').textContent = 'Diagnostics endpoint not available.';
  }
}

function renderDiagFileList() {
  const list = $('diagFileList');
  $('diagFilesEmpty').hidden = _diagFiles.length > 0;
  list.innerHTML = _diagFiles.map(f => `
    <li data-name="${esc(f.name)}" class="${f.name === _diagActiveFile ? 'on' : ''}">
      <span class="dn">${esc(f.name)}</span>
      <span class="dm">${fmtBytes(f.size)} · ${fmtDiagDate(f.mtime)}</span>
    </li>`).join('');
}

async function loadDiagTail(name) {
  _diagActiveFile = name;
  renderDiagFileList();
  $('diagTailName').textContent = name;
  $('diagTailBody').textContent = 'Loading…';
  $('diagTailTruncated').hidden = true;
  const lines = +$('diagLines').value || 200;
  try {
    const j = await jget(`/api/diag/logs/tail?name=${encodeURIComponent(name)}&lines=${lines}`);
    $('diagTailBody').textContent = (j.lines || []).join('\n');
    if (j.truncated) {
      $('diagTailN').textContent = fmt((j.lines || []).length);
      $('diagTailTruncated').hidden = false;
    }
    // newest lines are what you came here for -- land at the bottom, not the top
    $('diagTailBody').scrollTop = $('diagTailBody').scrollHeight;
  } catch (e) {
    $('diagTailBody').textContent = 'Could not read this file: ' + e.message;
  }
}

async function showNowPlaying() {
  S.view = 'nowplaying'; markTree('nowplaying');
  $('viewLabel').textContent = 'Now Playing';
  $('btnBackLib').hidden = false; $('pager').innerHTML = '';
  $('queueTools').hidden = false;
  const q = Player.q;
  if (!q.length) { renderRows([]); $('viewSub').textContent = 'queue is empty'; if (typeof Trace !== 'undefined') Trace.paint(); return; }
  const j = await jget('/api/lib/rows?' + q.map(i => `i=${i}`).join('&'));
  const byI = new Map(j.rows.map(r => [r.i, r]));
  renderRows(q.map(i => byI.get(i)).filter(Boolean));
  const secs = S.rows.reduce((a, r) => a + r.seconds, 0);
  $('viewSub').textContent = `${q.length} queued · ${hms(secs)}`;
  // Radio on: the strip over the queue says how the last batch was picked (trace.js)
  if (typeof Trace !== 'undefined') Trace.paint();
}

/* Show the magic (2026-10-05): the account of the mix on screen as a
   page of its own, under Mix in the side list. That is its name in the window; the code calls the
   account the trace. Everything that sat in the drawer under the list lives here now:
   the verdict in words over the sieve, the hill of every song looked at, what the score
   is made of, the field, the arc, the runs compared, and why a song is not here. The
   list itself is untouched: S.mix, S.trace and S.stop are read, never written. */
async function showMagic() {
  S.view = 'magic'; markTree('magic');
  $('viewLabel').textContent = 'Show the magic';
  $('btnBackLib').hidden = false; $('pager').innerHTML = '';
  $('queueTools').hidden = true;
  $('magicNew').hidden = true;
  const st = $('mixStop'); if (st) st.hidden = true;
  // the page needs the rows of the list for titles, years and Earfeel (the arc, the field)
  if (S.mix.length && !(S.rows || []).length) {
    try {
      const j = await jget('/api/lib/rows?' + S.mix.map(i => `i=${i}`).join('&'));
      const byI = new Map(j.rows.map(r => [r.i, r]));
      S.rows = S.mix.map(i => byI.get(i)).filter(Boolean);
    } catch (e) { console.error('[magic] rows', e); }
  }
  renderRows(S.rows || []);
  document.querySelector('#tbl').hidden = true;
  $('empty').hidden = true;
  $('viewSub').textContent = S.trace ? `how the mix of ${S.mix.length} was made` : '';
  if (typeof Trace !== 'undefined') Trace.paint();
}

/* ---------------------------------------------------- right rail: Up Next + Info
   The queue has ONE owner: Player.q. #upNext is a second VIEW of it, never a second
   copy — it re-reads Player.q/Player.pos on every paint, and every queue mutation
   already funnels through paintTransport() (plus moveInQueue/shuffleQueue), which
   calls queueChanged() here. showNowPlaying() (the main-view queue) is untouched.  */
let _upNextT = 0, _upNextSeq = 0;

function queueChanged() {                      // called from player.js on any q change
  clearTimeout(_upNextT);
  _upNextT = setTimeout(renderUpNext, 60);     // coalesce bursts (queueAdd of 20 ids)
}

function railIsShowingQueue() {
  return !document.body.classList.contains('norail') && !$('railQueue').hidden;
}

async function renderUpNext() {
  const list = $('upNext');
  if (!list || typeof Player === 'undefined') return;
  const q = Player.q, pos = Player.pos;
  $('railQN').textContent = q.length;
  // Two or more still to come is exactly the condition the blend needs, so the button
  // appears only when pressing it could actually work.
  const qt = $('railQTools');
  if (qt) qt.hidden = q.slice(pos).filter(i => i >= 0).length < 2;
  if (!railIsShowingQueue()) return;            // collapsed or on the Info tab: no fetch
  if (!q.length) { list.innerHTML = ''; $('upNextEmpty').hidden = false; return; }
  $('upNextEmpty').hidden = true;
  const seq = ++_upNextSeq;
  let byI;
  try {
    const j = await jget('/api/lib/rows?' + [...new Set(q)].map(i => `i=${i}`).join('&'));
    byI = new Map(j.rows.map(r => [r.i, r]));
  } catch { return; }                           // transient — the next change repaints
  if (seq !== _upNextSeq) return;               // a newer render already won
  list.innerHTML = q.map((i, k) => {
    const r = byI.get(i);
    if (!r) return '';
    const cls = k === pos ? 'playing' : (k < pos ? 'done' : '');
    return `<li data-k="${k}" class="${cls}">` +
      `<span class="n">${k === pos ? '▶' : k + 1}</span>` +
      `<span class="qm"><span class="qt">${esc(r.title)}</span>` +
      `<span class="qa">${esc(r.artist)}</span></span>` +
      `<button class="qx" title="Remove from queue">✕</button></li>`;
  }).join('');
}

function setRailTab(id) {
  store.set('railTab', id);
  $('railTabs').querySelectorAll('button').forEach(b =>
    b.classList.toggle('on', b.dataset.rail === id));
  $('railQueue').hidden = id !== 'queue';
  $('railInfo').hidden = id !== 'info';
  if (id === 'queue') renderUpNext();           // the tab was not rendering while hidden
}

async function showPlaylist(name) {
  S.view = 'playlist'; S.playlist = name; S.plDirty = false; S.plex = null;
  document.querySelectorAll('#tree li, #plxList li').forEach(l => l.classList.remove('on'));
  document.querySelectorAll('#plList li').forEach(l =>
    l.classList.toggle('on', l.dataset.name === name));
  $('viewLabel').textContent = name;
  $('btnBackLib').hidden = false; $('pager').innerHTML = '';
  $('queueTools').hidden = true;
  try {
    const j = await jget('/api/playlist?name=' + encodeURIComponent(name));
    const rows = j.rows.slice();
    for (const m of j.missing) rows.push({ i: -1, track: 0, title: m, length: '—',
      artist: '(not in library)', album: '', year: '', status: '—', seconds: 0, missing: true });
    renderRows(rows);
    const secs = j.rows.reduce((a, r) => a + r.seconds, 0);
    $('viewSub').textContent = `${j.rows.length} tracks · ${hms(secs)}` +
      (j.missing.length ? ` · ${j.missing.length} not found` : '');
  } catch (e) { toast(e.message, true); }
}

/* The tracks your library holds that analysis never got through. They are in no mix, no
   facet, no folder and no other view -- before this there was no screen anywhere that
   admitted they existed. Rows come back with i = -1
   because they have no pool index: nothing to play, nothing to mix from, nothing to
   select, which every row handler already understands from the playlist view's
   not-found rows. The reason sits in the Status column, the full path in the row tooltip. */
async function showFailures() {
  S.view = 'failures'; S.smart = ''; S.folder = null;
  document.querySelectorAll('#tree li[data-smart],#folderTree li,#plList li,#slList li')
    .forEach(l => l.classList.remove('on'));
  markTree('failures');
  $('viewLabel').textContent = 'Not Mixable';
  $('btnBackLib').hidden = false; $('pager').innerHTML = '';
  $('queueTools').hidden = true;
  try {
    const j = await jget('/api/lib/failures');
    // The Status column used to hold the whole reason sentence, in 96 pixels. It now
    // holds the WORD -- Pending or Unanalyzable -- and the sentence is the tooltip on
    // that same cell, which is how it becomes readable rather than clipped.
    renderRows(j.rows.map(r => ({
      i: -1, track: 0, title: r.title, length: r.length, artist: r.artist,
      album: r.album, genre: r.genre, year: r.year, rating: 0, plays: 0,
      seconds: r.seconds, status: r.state, why: r.why, unmixable: true, tip: r.path })));
    const parts = [];
    // a library from Attune 0.1: the waiting songs are read already, and wait for the library
    // to be brought across, which a rescan does not do
    if (j.pending) parts.push(j.earlier
      ? `${fmt(j.pending)} waiting for this library's sound fingerprints to be brought across (Preferences, Library, Sound fingerprints)`
      : `${fmt(j.pending)} still waiting to be analyzed`);
    if (j.unanalyzable) parts.push(`${fmt(j.unanalyzable)} Attune cannot use`);
    $('viewSub').textContent = `${fmt(j.total)} of ${fmt(j.db_tracks)} tracks are in no mix`
      + (parts.length ? `: ${parts.join(', ')}. ` : '. ')
      + `${fmt(j.pool)} tracks are mixable. `
      + `Hover the Status of a row for the reason, or the row itself for its file path.`;
  } catch (e) { toast(e.message, true); }
}

async function loadPlaylists() {
  const j = await jget('/api/playlists');
  $('plN').textContent = j.playlists.length;
  // Playlists at the top of the folder come first, one line each. Every subfolder is a
  // folded group under them, closed until clicked ("relegate those to somewhere else",
  // 2026-09-22: 218 of 280 were the ABTest listening-test papers). The files stay where
  // they are; the regression gate reads its baseline out of ABTest.
  const open = new Set(store.get('plOpen', []));
  const top = [], groups = new Map();
  for (const p of j.playlists) {
    const cut = p.name.indexOf('/');
    if (cut < 0) { top.push(p); continue; }
    const f = p.name.slice(0, cut);
    if (!groups.has(f)) groups.set(f, []);
    groups.get(f).push(p);
  }
  const item = (p, child) => {
    const shown = child ? p.name.slice(p.name.indexOf('/') + 1) : p.name;
    return `<li data-name="${esc(p.name)}"${child ? ` data-folder="${esc(p.name.slice(0, p.name.indexOf('/')))}" class="plChild"` : ''}`
      + ` title="Open the playlist ${esc(p.name)}. Double-click a song to play from it."`
      + `${child && !open.has(p.name.slice(0, p.name.indexOf('/'))) ? ' hidden' : ''}>`
      + `<span class="ti">≡</span>${esc(shown.replace(/\.m3u8?$/i, ''))}</li>`;
  };
  let html = top.map(p => item(p, false)).join('');
  for (const [f, list] of [...groups].sort((a, b) => a[0].localeCompare(b[0]))) {
    const isOpen = open.has(f);
    html += `<li class="plFolder" data-pf="${esc(f)}" title="Folder ${esc(f)}: ${list.length} `
      + `playlist${list.length === 1 ? '' : 's'}. Click to show or hide them.">`
      + `<span class="ti">${isOpen ? '▾' : '▸'}</span>${esc(f)} <b>${list.length}</b></li>`
      + list.map(p => item(p, true)).join('');
  }
  $('plList').innerHTML = html;
  if (S.view === 'playlist' && !S.plex) {              // keep the one on screen marked
    $('plList').querySelectorAll('li').forEach(l => l.classList.toggle('on', l.dataset.name === S.playlist));
  }
  $('exportDir').textContent = j.dir ? 'Folder: ' + j.dir : 'No playlist folder configured';
  $('btnSaveDir').disabled = !j.dir;
  $('lSaveNew').disabled = !j.dir;
  $('lSaveNew').title = j.dir ? 'Save this list, in this order, as a new playlist'
    : 'Set a playlist folder in Preferences, Playlists and export, first';
  $('plFilter').dispatchEvent(new Event('input'));     // keep a typed filter applied
}

/* ------------------------------------------------------------------ playlists on Plex
   Built 2026-12-18. Every audio playlist on the Plex server can be edited here, and a
   change made in this window saves itself to that playlist. So a Plex playlist has no
   Save step:
   every drag, removal, addition, rename and delete is one call to web/plexlists.py, which
   changes the playlist on the server at once and answers with the playlist read back off
   it. The window never keeps its own copy, and asks every 30 seconds whether any playlist
   changed on Plex (Plexamp, Plex Web), so those edits show here too.
   The one change that waits for a button is a column sort, because it rewrites the whole
   list in one go: the list shows sorted, and "Save this order to Plex" makes it so. */
S.plex = null;          // the Plex playlist on screen: {key, title, smart, updated}
S.plexLast = null;      // the last plain Plex playlist opened: where "Add to" puts songs
S.plexLists = [];
let plexChain = Promise.resolve();   // edits go to Plex one at a time, in the order made

function plexSaid(text, cls) {
  const el = $('plxSaved');
  el.hidden = !text; el.textContent = text || '';
  el.className = 'hint' + (cls ? ' ' + cls : '');
}

async function loadPlexLists() {
  let j;
  try { j = await jget('/api/plex/lists'); }
  catch (e) {
    // Not set up, or the server is off: the group stays out of the way.
    $('treePlex').hidden = true; $('plxList').hidden = true; S.plexLists = [];
    return;
  }
  S.plexLists = j.lists;
  $('treePlex').hidden = false; $('plxList').hidden = false;
  $('plxN').textContent = j.lists.length;
  $('plxList').innerHTML = j.lists.map(p => {
    const tip = p.smart
      ? `${p.title}: Plex builds this playlist from a rule, so it opens read-only. ${p.count} songs.`
      : `Open ${p.title} (${p.count} songs). Changes go to Plex as you make them. Drop songs here to add them.`;
    return `<li data-plex="${esc(p.key)}" data-name="${esc(p.title)}"${p.smart ? ' class="plxSmart"' : ''}`
      + ` title="${esc(tip)}"><span class="ti">${p.smart ? '🔒' : '≡'}</span>${esc(p.title)}`
      + ` <b>${p.count}</b></li>`;
  }).join('');
  markPlexOn();
  $('plFilter').dispatchEvent(new Event('input'));
  // The playlist on screen was changed somewhere else (Plexamp, Plex Web): read it again.
  if (S.view === 'playlist' && S.plex) {
    const now = j.lists.find(p => p.key === S.plex.key);
    if (!now) {
      toast(`"${S.plex.title}" was deleted on Plex`, true);
      S.plex = null; loadLibrary(true);
    } else if (now.updated !== S.plex.updated && !S.plDirty) {
      await showPlexList(now.key, { quiet: true });
      plexSaid('Changed on Plex, shown as it is now');
    }
  }
}

function markPlexOn() {
  document.querySelectorAll('#plxList li').forEach(l =>
    l.classList.toggle('on', S.view === 'playlist' && !!S.plex && l.dataset.plex === S.plex.key));
}

/* Rows the server sent, onto the screen. A song Plex has and Attune's library does not
   comes back with i = -1 and shows greyed, with the reason on its Status cell. */
function paintPlexList(j) {
  S.plex = { key: j.key, title: j.title, smart: j.smart, updated: j.updated };
  if (!j.smart) S.plexLast = { key: j.key, title: j.title };
  S.plDirty = false;
  $('viewLabel').textContent = j.title;
  renderRows(j.rows.map(r => r.outside ? { ...r, unmixable: true } : r));
  const secs = j.rows.reduce((a, r) => a + (r.seconds || 0), 0);
  $('viewSub').textContent = `On Plex · ${j.rows.length} songs · ${hms(secs)}`
    + (j.outside ? ` · ${j.outside} not in Attune's library` : '')
    + (j.smart ? ' · Plex builds this one from a rule, so it is read-only here'
               : ' · every change goes to Plex as you make it');
  markPlexOn();
}

async function showPlexList(key, { quiet = false } = {}) {
  S.view = 'playlist'; S.playlist = null; S.plDirty = false;
  document.querySelectorAll('#tree li, #plList li').forEach(l => l.classList.remove('on'));
  const known = S.plexLists.find(p => p.key === key);
  if (!quiet) {
    $('viewLabel').textContent = known ? known.title : 'Plex playlist';
    $('viewSub').textContent = 'Reading it from Plex…';
    plexSaid('');
  }
  $('btnBackLib').hidden = false; $('pager').innerHTML = '';
  $('queueTools').hidden = true;
  try { paintPlexList(await jget('/api/plex/list?key=' + encodeURIComponent(key))); }
  catch (e) { toast(e.message, true); }
}

/* One edit to the open Plex playlist. Queued behind any edit still on its way, so two
   quick drags reach Plex in the order they were made. On a refusal the list is read
   again, so the screen never shows something Plex does not hold. */
function plexEdit(path, body, said) {
  const key = S.plex && S.plex.key;
  if (!key) return Promise.resolve();
  plexSaid('Saving to Plex…');
  plexChain = plexChain.then(async () => {
    try {
      const j = await jpost(path, { key, ...body });
      if (j.deleted) return j;
      if (S.view === 'playlist' && S.plex && S.plex.key === key) paintPlexList(j);
      plexSaid(said(j) + ' · saved to Plex ' + new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }));
      loadPlexLists();               // the count and name beside it in the sidebar
      return j;
    } catch (e) {
      plexSaid('Not saved: ' + e.message, 'err');
      toast(e.message, true);
      if (S.view === 'playlist' && S.plex && S.plex.key === key) await showPlexList(key, { quiet: true });
      return null;
    }
  });
  return plexChain;
}

function plexWritable() {
  if (!(S.view === 'playlist' && S.plex)) return false;
  if (S.plex.smart) { toast('Plex builds this playlist from a rule, so it cannot be edited here.', true); return false; }
  return true;
}

function plexMove(from, to) {
  if (!plexWritable()) return;
  const rows = S.rows.slice();
  const [r] = rows.splice(from, 1);
  rows.splice(to, 0, r);
  renderRows(rows);                       // shown at once; Plex's answer repaints it
  const after = to > 0 ? rows[to - 1].pid : null;
  plexEdit('/api/plex/list/move', { pid: r.pid, after }, () => `Moved "${r.title}"`);
}

function plexRemoveSelected() {
  if (!plexWritable()) return;
  const pids = S.rows.filter(r => r.i >= 0 && S.sel.has(r.i) && r.pid != null).map(r => r.pid);
  if (!pids.length) return toast('Pick the songs to remove first', true);
  S.sel.clear();
  plexEdit('/api/plex/list/remove', { pids }, j => {
    // More than one song at once: the list as it was is saved to a file first.
    if (j.backup) toast(`Removed ${j.removed} songs. A copy of the list as it was is saved in ${j.backup}`);
    return `Removed ${j.removed} song${j.removed === 1 ? '' : 's'}`;
  });
}

/* Songs from anywhere in the window into a Plex playlist: the open one's "Add to", or a
   drop on a name under On Plex. Not the open list? Open it, so the result is on screen. */
async function plexAdd(key, ids) {
  if (!ids.length) return;
  const p = S.plexLists.find(x => x.key === key);
  if (p && p.smart) return toast(`Plex builds "${p.title}" from a rule, so songs cannot be added to it.`, true);
  if (!(S.view === 'playlist' && S.plex && S.plex.key === key)) await showPlexList(key);
  const n = ids.length;
  plexEdit('/api/plex/list/add', { ids }, j => {
    const bits = [`Added ${j.added} song${j.added === 1 ? '' : 's'}`];
    if (j.already) bits.push(`${j.already} already there`);
    if (j.missed && j.missed.length) bits.push(`${j.missed.length} not in Plex's library`);
    return bits.join(', ');
  });
  toast(`Adding ${n} song${n === 1 ? '' : 's'} to "${p ? p.title : 'the playlist'}"`);
}

async function plexRename() {
  if (!plexWritable()) return;
  const name = (prompt('New name for this Plex playlist:', S.plex.title) || '').trim();
  if (!name || name === S.plex.title) return;
  await plexEdit('/api/plex/list/rename', { title: name }, j => `Renamed to "${j.renamed}"`);
}

async function plexDelete() {
  if (!plexWritable()) return;
  const n = S.rows.length;
  if (!confirm(`Delete the playlist "${S.plex.title}" (${n} songs) from Plex?\n\n`
    + 'It goes from Plex and every app that reads it. The songs themselves stay. '
    + 'Attune saves the list to a file first, so it can be made again.')) return;
  const j = await plexEdit('/api/plex/list/delete', {}, () => 'Deleted');
  if (j && j.deleted) {
    toast(`Deleted "${j.title}" from Plex. A copy of the list is saved in ${j.backup}`);
    S.plex = null; plexSaid('');
    await loadPlexLists();
    loadLibrary(true);
  }
}

/* A column sort is the whole running order changing at once, so it waits for the
   button rather than rewriting a list of thousands on one header click. */
async function plexSaveOrder() {
  if (!plexWritable()) return;
  const rks = S.rows.map(r => r.rk);
  await plexEdit('/api/plex/list/order', { rks }, () => 'New order');
}

function markTree(v) {
  document.querySelectorAll('#tree li[data-view]').forEach(l =>
    l.classList.toggle('on', l.dataset.view === v));
  document.querySelectorAll('#plList li, #plxList li').forEach(l => l.classList.remove('on'));
  // a smart row (Rediscover, Recently added...) is lit only while its list is the one
  // on screen: it used to stay lit beside Library, Mix and Now Playing (seen 2026-12-23)
  document.querySelectorAll('#tree li[data-smart]').forEach(l =>
    l.classList.toggle('on', !v && !!S.smart && l.dataset.smart === S.smart));
  if (S._paintSmartFold) S._paintSmartFold();
}

function setViewMode(mode) {
  if (mode === 'grid' && S.view === 'library' && describing()) {
    toast('A description lists songs. Clear it to see album covers.'); return;
  }
  if (S.viewMode === mode) return;
  S.viewMode = mode; store.set('viewMode', mode);
  // grid is a library-only presentation; snap to Library if we're elsewhere
  if (mode === 'grid' && !['library'].includes(S.view)) { S.smart = ''; S.folder = null; }
  loadLibrary(true);
}

let _folderPaneLoaded = false;
async function toggleFolderPane() {
  const ft = $('folderTree');
  const open = ft.hidden;
  ft.hidden = !open;
  $('foldersTog').textContent = open ? '▾' : '▸';
  if (open && !_folderPaneLoaded) { _folderPaneLoaded = true; await loadFolderRoots(); }
}

function refreshView() {
  if (S.view === 'library') loadLibrary(false);
  else if (S.view === 'mix') showMix();
  else if (S.view === 'nowplaying') showNowPlaying();
  else if (S.view === 'playlist' && S.plex) showPlexList(S.plex.key);
  else if (S.view === 'playlist' && S.playlist) showPlaylist(S.playlist);
  else if (S.view === 'failures') showFailures();
}

/* ------------------------------------------------------------------ selection */
function updateSelStatus() {
  const sel = S.rows.filter(r => S.sel.has(r.i));
  if (!sel.length) { $('sSel').textContent = 'No selection'; }
  else {
    const secs = sel.reduce((a, r) => a + r.seconds, 0);
    $('sSel').textContent = `${sel.length} selected · ${hms(secs)}`;
  }
  $('exportCount').textContent = `${currentExportIds().length} tracks`;
}
/* What the export panel acts on, the same rule in every list: the selected songs when
   some are selected, otherwise the whole list. A mix used to take the whole mix even
   with songs selected, unlike a playlist (found 2026-12-21; Joe: "Build 1 and 2"). In a
   mix the starting songs the filter did not pass stay out either way, so selecting all
   with Ctrl+A sends what the unselected list would. */
function currentExportIds() {
  if (S.view === 'mix' && S.mix.length) {
    const sel = selectedIds();
    return keepIds(sel.length ? sel : S.mix, S.outside);
  }
  if (S.sel.size) return S.rows.filter(r => S.sel.has(r.i)).map(r => r.i);
  // A smart/auto-playlist can match more than the 500 rows the table renders; export the
  // FULL id list (S._slIds) so saving a >500-track auto-playlist isn't silently truncated.
  if (S.view === 'smartlist' && S._slIds && S._slIds.length) return S._slIds;
  return S.rows.filter(r => r.i >= 0).map(r => r.i);
}
function selectAllRows() {
  S.rows.forEach(r => { if (r.i >= 0) S.sel.add(r.i); });
  repaintRowState();
}
/* What Del does to the selected songs, by the list on screen: out of the queue, out of
   the mix (undoable via the chips), or out of the Plex playlist that is open. Nothing in
   any other list. Returns the words for it, or '' where Del does nothing. */
function removeHereWords() {
  if (S.view === 'nowplaying') return 'Remove from the queue';
  if (S.view === 'playlist' && S.plex) return S.plex.smart ? '' : 'Remove from this Plex playlist';
  if (S.view === 'mix') return 'Remove from the mix';
  return '';
}
function removeSelectedHere() {
  const ids = selectedIds();
  if (S.view === 'nowplaying') {
    if (ids.length) queueStep(ids.length > 1 ? `Remove ${ids.length} songs from the queue` : `Remove ${songLabel(ids[0])} from the queue`,
      () => { Player.removeFromQueue(ids); showNowPlaying(); });
  }
  else if (S.view === 'playlist' && S.plex) plexRemoveSelected();
  else if (S.view === 'mix') { if (ids.length) dropTracks(ids); }
}
function firstSelected() {
  for (const r of S.rows) if (S.sel.has(r.i) && r.i >= 0) return r.i;
  return null;
}
function selectedIds() {
  return S.rows.filter(r => S.sel.has(r.i) && r.i >= 0).map(r => r.i);
}

/* ------------------------------------------------------------------ ratings */
/* Rating and love are undoable: the step writes the old value back through the same call. */
function rateTrack(i, rating) {
  const old = (knownRow(i) || {}).rating || 0;
  if (old === rating) return;
  return History.act(rating ? `Rate ${songLabel(i)} ${rating} stars` : `Clear the rating of ${songLabel(i)}`,
    async () => (await setRating(i, rating))
      ? { undo: () => setRating(i, old), redo: () => setRating(i, rating) } : null);
}
function loveTrack(i, loved) {
  return History.act(`${loved ? 'Love' : 'Un-love'} ${songLabel(i)}`,
    async () => (await setLoved(i, loved))
      ? { undo: () => setLoved(i, !loved), redo: () => setLoved(i, loved) } : null);
}
async function setRating(i, rating) {
  try {
    await jpost('/api/track/rate', { i, rating });
    for (const r of S.rows) if (r.i === i) r.rating = rating;
    // repaint the one row's stars everywhere it appears
    $('tbody').querySelectorAll(`tr[data-i="${i}"] .stars`).forEach(el => {
      el.outerHTML = starsHtml({ i, rating });
    });
    if (Player.currentPool() === i) Player.paintNowPlayingMeta({ rating });
    const c = Player.cachedRow(i); if (c) c.rating = rating;
    return true;
  } catch (e) { toast(e.message, true); return false; }
}
async function setLoved(i, loved) {
  try {
    await jpost('/api/track/loved', { i, loved });
    for (const r of S.rows) if (r.i === i) r.loved = loved;
    if (Player.currentPool() === i) Player.paintNowPlayingMeta({ loved });
    const c = Player.cachedRow(i); if (c) c.loved = loved;
    toast(loved ? '♥ Loved' : 'Un-loved');
    return true;
  } catch (e) { toast(e.message, true); return false; }
}

/* -- the file check behind the Missing Files view.
   libverify.py has run this pass since S13, but nothing in the window ever started it, so
   `filestate` stayed empty on the operator's real library: the view sat at 0, which reads
   as "all your files are there" and was actually "nobody looked" -- while 22 tracks in the
   live pool pointed at audio that is gone. Decided
   2026-07-29: surface it here, and do NOT change what the pool contains (mix semantics,
   LAW 1). Reads only: os.stat per track, nothing moved, deleted or re-tagged. */
let verifyTimer = 0;
function verifyMsg(text, cls = 'hint') { const el = $('verifyMsg'); el.className = cls; el.textContent = text; }

async function startVerify() {
  $('btnVerify').disabled = true;
  try {
    await jpost('/api/lib/verify', {});
  } catch (e) { $('btnVerify').disabled = false; return verifyMsg(e.message, 'hint err'); }
  $('btnVerifyCancel').hidden = false;
  clearInterval(verifyTimer);
  verifyTimer = setInterval(pollVerify, 800);
  pollVerify();
}

async function pollVerify() {
  let st;
  try { st = await jget('/api/lib/verify/status'); }
  catch (e) { clearInterval(verifyTimer); $('btnVerify').disabled = false; return; }
  if (st.running) {
    const pct = st.total ? Math.round(100 * st.checked / st.total) : 0;
    return verifyMsg(`Checking… ${fmt(st.checked)} of ${fmt(st.total)} (${pct}%) · `
      + `${fmt(st.missing)} missing so far`);
  }
  clearInterval(verifyTimer);
  verifyTimer = 0;
  $('btnVerify').disabled = false;
  $('btnVerifyCancel').hidden = true;
  if (st.error) return verifyMsg('Check failed: ' + st.error, 'hint err');
  if (!st.total && !st.checked) return;            // nothing has run in this session
  verifyMsg(st.cancelled
    ? `Stopped after ${fmt(st.checked)} of ${fmt(st.total)} · ${fmt(st.missing)} missing`
    : `Checked ${fmt(st.checked)} tracks · ${fmt(st.missing)} missing`);
  // the pass writes lib.missing in place, so the smart view and the counts are already
  // live -- just re-read them
  try { S.stats = await jget('/api/lib/stats'); paintStats(S.stats); } catch {}
  if (S.view === 'library' && S.smart === 'missing') loadLibrary(true);
}

/* ------------------------------------------------------------------ missing files */
// "Locate file…" — reuses the SAME server-side folder browser the Library-folder
// picker uses (Prefs.pickFolder), in file-picking mode (Prefs.pickFile): browse to
// the folder, click the actual audio file, POST /api/track/relink.
async function locateFile(i) {
  const picked = await Prefs.pickFile('');
  if (!picked) return;
  try {
    const j = await jpost('/api/track/relink', { i, new_path: picked });
    for (const r of S.rows) if (r.i === i) Object.assign(r, j.row, { missing: false });
    renderRows(S.rows, { seed: S.seed });
    toast(`Relinked — ${j.row.title || 'file'}`);
  } catch (e) { toast(e.message, true); }
}

// "Remove from library…" — a real confirm (count + names), Cancel is the native
// default action. Only touches Attune's own bookkeeping (tracks/features/clap/
// usermeta/filestate); the audio file on disk is never touched. The in-RAM pool
// still lists the track(s) until the next hot reload -- offer one right after.
async function deleteTracks(ids) {
  if (!ids.length) return;
  const names = ids.map(i => {
    const r = S.rows.find(x => x.i === i);
    return r ? `${r.artist || '?'} - ${r.title || '?'}` : `#${i}`;
  });
  const preview = names.slice(0, 8).join('\n') + (names.length > 8 ? `\n… and ${names.length - 8} more` : '');
  const ok = confirm(
    `Remove ${ids.length} track${ids.length === 1 ? '' : 's'} from the Attune library?\n\n` +
    `${preview}\n\nThe audio file(s) on disk are NOT touched. This cannot be undone.`);
  if (!ok) return;
  let removed = 0;
  for (const i of ids) {
    try { await jpost('/api/track/delete', { i }); removed++; }
    catch (e) { toast(`Failed on one track: ${e.message}`, true); }
  }
  if (!removed) return;
  toast(`Removed ${removed} track${removed === 1 ? '' : 's'} from the library.`);
  S.sel.clear();
  if (confirm(`Reload the library now so ${removed === 1 ? 'it drops' : 'they drop'} out of mixes and search?`)) {
    startReload();
  }
}

/* ------------------------------------------------------------------ export */
/* One sentence for "some or all of these paths could not be rewritten", used by BOTH export
   buttons. The server hands back local paths rather than refusing the whole export or
   inventing a root -- so the export succeeding is not the
   whole story, and this is the part the operator has to see. */
function fallbackNote(rep) {
  if (!rep || !rep.fallback) return '';
  const all = rep.fallback_count >= rep.total;
  return (all ? `All ${rep.total} paths stayed local`
              : `${rep.fallback_count} of ${rep.total} paths stayed local`)
    + ` instead of ${rep.requested === 'unc' ? 'network' : rep.requested} form`
    + (rep.reason ? `: ${rep.reason}` : '.');
}

async function exportSaveDir() {
  const ids = currentExportIds();
  if (!ids.length) return toast('Nothing to export', true);
  // Contract G: send the typed name, or nothing when blank -- never the old 'Attune
  // mix' stand-in, which silently overrode whatever pattern was set in Preferences.
  // A blank name lets the server expand the stored playlist_name_template instead.
  const name = $('plName').value.trim();
  const body = { ids, flavor: $('flavor').value };
  if (name) body.name = name;
  // The rows are always sent as ids, even when they ARE a mix, so the server cannot
  // tell the two apart on its own. This says which track the mix grew from, for the
  // NAME only: without it the name pattern in Preferences would govern the Download
  // button and nothing else.
  if (S.view === 'mix' && S.seed != null) body.seed = S.seed;
  try {
    const j = await jpost('/api/export/m3u_dir', body);
    const note = fallbackNote(j.fallback);
    $('exportMsg').className = note ? 'msg warn' : 'msg ok';
    // A playlist of that name was already there: say where the old one went.
    const kept = j.kept ? `. The playlist that had this name is kept in ${j.kept}` : '';
    $('exportMsg').textContent = `Wrote ${j.count} tracks → ${j.name}${kept}` + (note ? `. ${note}` : '');
    await loadPlaylists();
    // Open what was just saved, as Save as new does (saveNew), so both save buttons end
    // in the same place: the list on screen IS that playlist from now on. Before
    // 2026-12-21 this one left you in the mix (Codex pass; Joe: "proceed go go").
    S.plDirty = false;
    await showPlaylist(j.rel || j.name);
  } catch (e) { $('exportMsg').className = 'msg err'; $('exportMsg').textContent = e.message; }
}

/* Fetched, not navigated to. A plain `window.location = url` download cannot read a
   response header, so the server's X-Attune-Export-Fallback* report was invisible here and
   this button quietly handed over local paths while the Save-to-folder button beside it
   said what happened. Same fetch-then-blob shape app.py's own /mix
   page already uses. */
async function exportDownload() {
  // The rows on screen, in screen order (a selection narrows them, as for every button in
  // this panel). The seed only names the file. Before 2026-09-22 this re-ran the mix on
  // the server, so a re-ordered or edited mix downloaded as the original.
  const ids = currentExportIds();
  if (!ids.length) return toast('Nothing to export', true);
  const seed = (S.view === 'mix' && S.seed != null) ? S.seed : ids[0];
  const p = new URLSearchParams(); p.set('i', seed); p.set('flavor', $('flavor').value);
  ids.forEach(i => p.append('ids', i));
  $('exportMsg').className = 'msg'; $('exportMsg').textContent = 'Building playlist…';
  try {
    const r = await fetch('/api/export/m3u?' + p);
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      $('exportMsg').className = 'msg err';
      $('exportMsg').textContent = d.error || `export failed (HTTP ${r.status})`;
      return;
    }
    const blob = await r.blob();
    const m = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = m ? m[1] : 'Attune-mix.m3u8';
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(a.href);
    const note = fallbackNote({
      fallback: r.headers.get('X-Attune-Export-Fallback') === '1',
      fallback_count: +r.headers.get('X-Attune-Export-Fallback-Count') || 0,
      total: +r.headers.get('X-Attune-Export-Total') || 0,
      requested: r.headers.get('X-Attune-Export-Flavor-Requested') || '',
      reason: r.headers.get('X-Attune-Export-Fallback-Reason') || '',
    });
    $('exportMsg').className = note ? 'msg warn' : 'msg ok';
    $('exportMsg').textContent = note || `Downloaded ${a.download}`;
  } catch (e) {
    $('exportMsg').className = 'msg err'; $('exportMsg').textContent = e.message;
  }
}
async function exportPlex() {
  // Same rule as exportDownload: the list as shown, in order.
  const ids = currentExportIds();
  if (!ids.length) return toast('Nothing to export', true);
  const isMix = S.view === 'mix' && S.seed != null;
  // A mix keeps its "like <song>" title; anything else is named for itself.
  const title = isMix ? '' : ($('plName').value.trim() || $('viewLabel').textContent.replace(/\.m3u8?$/i, ''));
  $('exportMsg').className = 'msg'; $('exportMsg').textContent = 'Creating Plex playlist…';
  try {
    const j = await plexCreate(ids, isMix ? S.seed : ids[0], title);
    $('exportMsg').className = 'msg ok';
    $('exportMsg').textContent = `Plex: ${j.matched ?? j.count ?? '?'} added` +
      (j.missed && j.missed.length ? `, ${j.missed.length} missed` : '');
  } catch (e) { $('exportMsg').className = 'msg err'; $('exportMsg').textContent = e.message; }
}

/* -- Take It With You: copy the actual audio files (+ relative m3u8) to a folder/USB.
   Reuses the server-side folder picker (Prefs.pickFolder) and the same on-screen track
   list every other export uses (currentExportIds). Backend job = exportjob.py. */
let copyDest = '';
let copyTimer = 0;
// The path_flavor value currently on disk. initCore() sets it from GET /api/settings and
// the #flavor change handler compares against it, so the synthetic change event fired at
// boot does not POST the value straight back (contract F1).
let savedFlavor = '';
function copyErr(m) {
  $('copyMsg').className = 'msg err'; $('copyMsg').textContent = m;
  if (!$('sendBar').hidden) sendSay('err', m);
}
async function copyBrowse() {
  const picked = await Prefs.pickFolder(copyDest || '');
  if (picked) { copyDest = picked; $('copyDest').value = picked; }
}
// `overrideIds`, when a real array, wins over the on-screen currentExportIds() — this
// is how the context-menu "Send to Folder" entries (below) target exactly the clicked
// selection or the whole mix regardless of what happens to be selected on screen,
// without a second copy pipeline: same /api/export/copy job, same status polling.
// Guarded with Array.isArray because the export panel binds this straight to
// btnCopy.onclick, which calls it with a MouseEvent as the first argument — a bare
// `overrideIds || currentExportIds()` would treat that event object as the id list.
async function startCopy(overrideIds) {
  const ids = Array.isArray(overrideIds) ? overrideIds : currentExportIds();
  if (!ids.length) return copyErr('Nothing to export');
  if (!copyDest) return copyErr('Pick a destination folder first');
  // Same contract-G change as exportSaveDir() above: send the typed name, or nothing
  // when blank, never the old 'Attune mix' stand-in -- the server expands the template.
  const folder = $('plName').value.trim();
  const layout = $('copyLayout').value;
  const body = { ids, dest: copyDest, layout };
  if (folder) body.folder = folder;
  $('copyMsg').className = 'msg'; $('copyMsg').textContent = 'Starting…';
  try {
    await jpost('/api/export/copy', body);
    startCopyPoll();
  } catch (e) { copyErr(e.message); }
}
async function cancelCopy() { try { await jpost('/api/export/copy/cancel'); } catch (e) { copyErr(e.message); } }
function paintCopy(st) {
  const pct = st.total ? Math.round(st.copied / st.total * 100) : 0;
  $('copyBar').hidden = !(st.running || st.copied);
  $('copyFill').style.width = pct + '%';
  $('btnCopy').hidden = st.running;
  $('btnCopyCancel').hidden = !st.running;
  // the SEND TO bar shows the same job: thin progress bar while it runs, then the result
  $('sendProg').hidden = !st.running;
  $('sendFill').style.width = pct + '%';
  if (st.running) {
    $('copyMsg').className = 'msg';
    $('copyMsg').textContent = `Copying ${st.copied}/${st.total}… ${st.current || ''}`.trim();
    sendSay('', `Copying ${st.copied} of ${st.total}… ${st.current || ''}`.trim());
  } else if (copyTimer && st.done) {
    stopCopyPoll();
    if (st.error) return copyErr(st.error);
    const skip = st.skipped && st.skipped.length ? `, ${st.skipped.length} skipped` : '';
    if (st.cancelled) {
      $('copyMsg').className = 'msg';
      $('copyMsg').textContent = `Cancelled — ${st.copied} copied${skip}`;
      sendSay('', `Cancelled, ${st.copied} copied${skip}`);
    } else {
      $('copyMsg').className = 'msg ok';
      $('copyMsg').textContent = `Copied ${st.copied} track${st.copied === 1 ? '' : 's'}${skip} → ${st.dest}`;
      sendSay('ok', `On the drive now: ${st.copied} song${st.copied === 1 ? '' : 's'}${skip} in ${st.dest}`);
    }
  }
}
async function pollCopy() {
  try { paintCopy(await jget('/api/export/copy/status')); } catch { /* transient */ }
}
function startCopyPoll() { if (copyTimer) return; copyTimer = setInterval(pollCopy, 800); pollCopy(); }
function stopCopyPoll() { clearInterval(copyTimer); copyTimer = 0; }

/* -- Mirror a folder onto a Plex playlist (backend: web/plexsyncjob.py).
   TWO buttons on purpose. "Check the folder" reads and reports and writes nothing;
   "Update Plex" then writes EXACTLY the list the check just showed, which is why the
   Update button only appears after a check and disappears again the moment the folder
   or playlist name is edited. One button would let the folder change between looking
   and writing, and you would be approving a list nobody had read. */
let psTimer = 0;
function psErr(m) { $('psMsg').className = 'msg err'; $('psMsg').textContent = m; }
function psShowApply(on) { $('btnPsApply').hidden = !on; }

async function psBrowse() {
  const picked = await Prefs.pickFolder($('psFolder').value || '');
  if (picked) { $('psFolder').value = picked; psShowApply(false); $('psReport').hidden = true; }
}
// The name is a template. Mirror the server's expansion here so the resolved name is on
// screen BEFORE anything is written -- the template decides whether this updates one
// playlist forever or makes a new one today, and that should be visible, not inferred.
// Kept in step with plexmatch.TITLE_TOKENS by hand; the server's expansion is the one
// that counts, and the panel shows the server's answer once the check comes back.
function psResolveName(tpl) {
  const d = new Date(), p2 = n => String(n).padStart(2, '0');
  const months = ['January','February','March','April','May','June','July','August',
                  'September','October','November','December'];
  return (tpl || '').replace(/\{(\w+)\}/g, (m, k) => ({
    date: p2(d.getFullYear() % 100) + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()),
    ymd: d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()),
    year: String(d.getFullYear()),
    month: months[d.getMonth()],
  }[k] ?? m));
}
function psPaintName() {
  const tpl = $('psTitle').value.trim();
  const out = psResolveName(tpl);
  $('psNameHint').textContent = !tpl ? ''
    : (out === tpl ? `Will be called “${out}” — the same playlist, updated every time.`
                   : `Will be called “${out}” — a new playlist whenever that part of the name changes.`);
}
async function psCheck() {
  const folder = $('psFolder').value.trim(), title = $('psTitle').value.trim();
  const order = $('psOrder').value;
  if (!folder) return psErr('Pick the folder to mirror first');
  if (!title) return psErr('Give the playlist a name');
  $('psMsg').className = 'msg'; $('psMsg').textContent = 'Reading your Plex library…';
  psShowApply(false); $('psReport').hidden = true;
  try { await jpost('/api/plexsync/preview', { folder, title, order }); startPsPoll(); }
  catch (e) { psErr(e.message); }
}
async function psApply() {
  const folder = $('psFolder').value.trim(), title = $('psTitle').value.trim();
  const no_prune = $('psPrune').value === 'keep';
  $('psMsg').className = 'msg'; $('psMsg').textContent = 'Updating the playlist…';
  try { await jpost('/api/plexsync/apply', { folder, title, no_prune }); startPsPoll(); }
  catch (e) { psErr(e.message); }
}
async function psCancel() { try { await jpost('/api/plexsync/cancel'); } catch (e) { psErr(e.message); } }
// Plex only knows about files it has scanned, so a track you restored five minutes ago
// is genuinely absent from its index and the check reports it as missing -- honestly,
// and uselessly. This is the fix, and it runs on the server for minutes.
async function psRescan() {
  $('psMsg').className = 'msg'; $('psMsg').textContent = 'Asking Plex to re-read your library…';
  try {
    await jpost('/api/plexsync/rescan', {});
    $('psMsg').className = 'msg';
    $('psMsg').textContent = 'Plex is re-reading your library. It takes a few minutes on a big ' +
      'library — check the folder again once it settles.';
  } catch (e) { psErr(e.message); }
}
// Human confirmation, not ours: this opens the real playlist on the real server in a
// real browser, so the operator sees it rather than taking Attune's count on trust.
// Server-side webbrowser.open, because a plain link inside the pywebview shell can land
// in the embedded view or nowhere.
let psWebUrl = '';
async function psOpen() {
  if (!psWebUrl) return;
  try { await jpost('/api/plexsync/open', { url: psWebUrl }); }
  catch (e) { psErr(e.message + ' — open it yourself at: ' + psWebUrl); }
}
function psSetLink(url) { psWebUrl = url || ''; $('btnPsOpen').hidden = !psWebUrl; }

function psRows(rows, cls) {
  return rows.map(r => {
    const right = r.status === 'missing'
      ? `<span class="psbad">not in your library, or not scanned yet — looked for ${esc(r.looked_for)}</span>`
      : `${esc(r.artist || '?')} — ${esc(r.title || '?')}` +
        (r.drift != null ? ` <span class="psdrift">${r.drift}s different</span>` : '') +
        (r.tied && r.tied.length ? ` <span class="psdrift">two copies in your library</span>` : '');
    return `<div class="psrow ${cls}"><b>${esc(r.file)}</b><span>${right}</span></div>`;
  }).join('');
}
function paintPs(st) {
  const idx = st.index_total ? Math.round(st.indexed / st.index_total * 100) : 0;
  $('psBar').hidden = !st.running;
  $('psFill').style.width = (st.phase === 'reading plex' ? idx : 100) + '%';
  $('btnPsCheck').hidden = st.running;
  // No Cancel during the write: it is a couple of short calls and is never interrupted
  // part-way (a half-written playlist is worse than a finished one), so a Cancel button
  // there would be a button that does nothing.
  $('btnPsCancel').hidden = !st.running || st.phase === 'writing';
  if (st.running) {
    $('psMsg').className = 'msg';
    $('psMsg').textContent = st.phase === 'reading plex'
      ? `Reading your Plex library… ${st.indexed}/${st.index_total || '?'}`
      : (st.lines[st.lines.length - 1] || 'Working…');
    return;
  }
  if (!psTimer || !st.done) return;
  stopPsPoll();
  if (st.error) { psShowApply(false); return psErr(st.error); }
  // An apply that just finished reports what moved; otherwise show the check's answer.
  const a = st.applied, p = st.preview;
  if (a && st.finished && a.when && Math.abs(a.when - st.finished) <= 2) {
    psShowApply(false);
    psSetLink(a.web_url);
    // `a.after` is read back off the server after the write, not a count of what we
    // sent -- so this line is what Plex holds, and the button proves it.
    $('psMsg').className = 'msg ok';
    $('psMsg').textContent = `${a.created ? 'Created' : 'Updated'} “${a.title}” — ` +
      `Plex now holds ${a.after} track${a.after === 1 ? '' : 's'}` +
      (a.added ? `, ${a.added} added` : '') + (a.removed ? `, ${a.removed} removed` : '') +
      (a.ordered ? ', in the order you asked for' : '') +
      (a.ordered === false ? ', but Plex did not keep the running order — try again' : '') +
      (!a.created && !a.added && !a.removed ? ', already up to date' : '') +
      '. Click “See it in Plex” to look at it yourself.';
    return;
  }
  if (!p) return;
  const c = p.counts;
  psSetLink(p.web_url);
  $('psMsg').className = c.residue ? 'msg warn' : 'msg ok';
  $('psMsg').textContent = `${c.resolved} of ${c.source} matched` +
    (c.residue ? `, ${c.residue} not in your library` : '') +
    (c.dupes ? `, ${c.dupes} duplicate` : '') +
    (p.existing == null ? ` — “${p.title}” will be created`
                        : ` — “${p.title}” holds ${p.existing} today`) +
    // A library mid-scan has not finished telling Plex what it owns, so "missing" and
    // "not indexed yet" look identical. Say which it is rather than let it read as loss.
    (p.scanning ? ' — Plex is still scanning, so anything below may just not be indexed yet' : '');
  const bits = [];
  if (p.missing.length) bits.push(`<div class="pshd">Cannot be added</div>${psRows(p.missing, 'bad')}`);
  if (p.flagged.length) bits.push(`<div class="pshd">Matched, but worth a look</div>${psRows(p.flagged, 'warn')}`);
  if (p.dupes.length) bits.push(`<div class="pshd">The same song twice in the folder</div>` +
    p.dupes.map(d => `<div class="psrow"><b>${esc(d.file)}</b><span>same as ${esc(d.same_as)}</span></div>`).join(''));
  $('psReport').innerHTML = bits.join('') ||
    '<div class="pshd">Every file matched cleanly.</div>';
  $('psReport').hidden = false;
  psShowApply(true);
}
async function pollPs() {
  try { paintPs(await jget('/api/plexsync/status')); } catch { /* transient */ }
}
function startPsPoll() { if (psTimer) return; psTimer = setInterval(pollPs, 700); pollPs(); }
function stopPsPoll() { clearInterval(psTimer); psTimer = 0; }

// "Send to Folder" (right-click context menu, both scopes) — opens the SAME export
// panel and runs the SAME copy job as the "Take it with you" button above, just with
// an explicit `ids` list instead of currentExportIds(): scope lives entirely in which
// ids the caller passes in, not in a second pipeline.
async function sendToFolder(ids) {
  if (!ids.length) return toast('Nothing to send', true);
  const picked = await Prefs.pickFolder(copyDest || '');
  if (!picked) return;
  copyDest = picked; $('copyDest').value = picked;
  $('optionsPanel').hidden = true;
  $('exportPanel').hidden = false;
  updateSelStatus();
  await startCopy(ids);
}

/* ------------------------------------------------------------------ why-this-pick */
async function showWhy(i, x, y) {
  // the one-song view of the trace: rank, fit and what made the score, in the words
  // of the recipe; for a Blend how close it sits to each seed; for a steered list how
  // close to the songs voted on. trace.js owns it; this name stays for the menu.
  return Trace.showWhy(i, x, y);
}

/* ---------------------------------------------------------- live mix filters */

/* Everything below re-runs the CURRENT mix through the server with the filters
   applied, so removing a track or an artist backfills from the next-best
   candidates instead of just leaving a shorter list. */

function artistOf(i) {
  const row = S.rows.find(r => r.i === i);
  return (row && row.artist) || '';
}

async function remixWithFilters(msg) {
  if (S.seed == null) return toast('Create a mix first', true);
  // Voting (More/Less) owns the refine path; plain filters re-run the mix path.
  // A Blend and an Adventure always go through refine(), which rebuilds them as what
  // they are; only a plain mix with no votes re-runs the ordinary mix. Steering is V2
  // only, so a Blend or Adventure reopened under another engine is filtered as a plain
  // mix rather than not at all (found in review, 2026-10-01).
  if (S.kind !== 'mix' && S.stats && S.stats.engine !== 'v2') S.kind = 'mix';
  if (S.kind !== 'mix' || S.liked.length || S.disliked.length ||
      S.likedArtists.length || S.dislikedArtists.length) {
    await refine(undefined, msg);
  } else {
    await mixFrom(S.seed, { keepFilters: true, msg });
  }
  renderFilterBar();
}

function dropTracks(ids, row) {
  if (S.seed == null) return toast('Create a mix first', true);
  const seedHit = ids.some(isSeed);
  const add = ids.filter(i => !isSeed(i) && !S.ban.includes(i));
  if (!add.length) return toast(seedHit ? 'Seed songs stay in the mix' : 'Nothing to remove', true);
  const label = add.length === 1 ? `Remove ${songLabel(add[0], row)}` : `Remove ${add.length} songs`;
  return mixStep(label, () => {
    // Remember the label NOW: once the track leaves the mix it is gone from S.rows,
    // and the chip would otherwise read "track 1849" instead of the song name.
    for (const i of add) {
      const r = S.rows.find(x => x.i === i) || (row && row.i === i ? row : null);
      if (r) S.banLabel[i] = r.artist ? `${r.artist} — ${r.title}` : r.title;
    }
    S.ban.push(...add);
    return remixWithFilters(`Removed ${add.length} track${add.length > 1 ? 's' : ''}`
      + (seedHit ? ' (seed songs stay)' : ''));
  });
}

function dropArtists(names) {
  if (S.seed == null) return toast('Create a mix first', true);
  const add = names.filter(a => a && !S.banArtists.includes(a));
  if (!add.length) return;
  return mixStep(`Block ${add.join(', ')}`, () => {
    S.banArtists.push(...add);
    // Blocking the artist of a seed song blocks their other songs; the seed itself stays.
    return remixWithFilters(`Blocked ${add.join(', ')}`);
  });
}

function tuneArtist(names, dir) {
  // accepts one name or a list: the menu items act on the whole selection, same as
  // drop/dropartist. Each name toggles independently; ONE re-mix at the end.
  names = [...new Set((Array.isArray(names) ? names : [names]).filter(Boolean))];
  if (!names.length) return toast('No artist on that track', true);
  if (S.seed == null) return toast('Create a mix first', true);
  const label = names.join(', ');
  return mixStep(dir === 'more' ? `More like ${label}` : `Less like ${label}`, () => {
    const add = dir === 'more' ? S.likedArtists : S.dislikedArtists;
    const other = dir === 'more' ? S.dislikedArtists : S.likedArtists;
    for (const name of names) {
      const at = add.indexOf(name);
      if (at >= 0) { add.splice(at, 1); continue; }
      add.push(name);
      const o = other.indexOf(name);
      if (o >= 0) other.splice(o, 1);
    }
    return remixWithFilters(dir === 'more' ? `More like ${label}` : `Less like ${label}`);
  });
}

function clearFilters() {
  return mixStep('Clear all filters', () => {
    S.ban = []; S.banArtists = []; S.likedArtists = []; S.dislikedArtists = [];
    S.liked = []; S.disliked = []; S.banLabel = {};
    return remixWithFilters('Filters cleared');
  });
}

function renderFilterBar() {
  const bar = $('filterBar'), chips = $('fbChips');
  if (!bar || !chips) return;
  const items = [
    ...S.ban.map(i => ({ kind: 'track', key: String(i),
                         text: S.banLabel[i]
                               || (S.rows.find(r => r.i === i) || {}).title
                               || `track ${i}` })),
    ...S.banArtists.map(a => ({ kind: 'artist', key: a, text: a })),
    ...S.likedArtists.map(a => ({ kind: 'more', key: a, text: '+ ' + a })),
    ...S.dislikedArtists.map(a => ({ kind: 'less', key: a, text: '− ' + a })),
  ];
  bar.hidden = !items.length;
  chips.innerHTML = items.map(it =>
    `<span class="chip chip-${it.kind}" data-kind="${it.kind}" data-key="${esc(it.key)}"
       title="Click to undo">${esc(it.text)} <b>×</b></span>`).join('');
}

function undoFilter(kind, key) {
  const name = { track: 'removal', artist: 'block', more: 'more-like', less: 'less-like' }[kind] || 'filter';
  return mixStep(`Drop the ${name} chip`, () => {
    const drop = (arr, v) => { const at = arr.indexOf(v); if (at >= 0) arr.splice(at, 1); };
    if (kind === 'track') drop(S.ban, +key);
    else if (kind === 'artist') drop(S.banArtists, key);
    else if (kind === 'more') drop(S.likedArtists, key);
    else if (kind === 'less') drop(S.dislikedArtists, key);
    return remixWithFilters('Filter removed');
  });
}

function tuneTrack(i, dir, row) {
  if (S.seed == null) return toast('Create a mix first', true);
  // A seed song is what the mix is built from: voting it down would throw it out.
  if (dir === 'less' && isSeed(i)) return toast('Seed songs stay in the mix', true);
  const on = (dir === 'more' ? S.liked : S.disliked).includes(i);
  const verb = on ? 'Withdraw' : (dir === 'more' ? 'More like' : 'Less like');
  return mixStep(`${verb} ${on ? 'vote on ' : ''}${songLabel(i, row)}`, () => tuneTrackNow(i, dir));
}

async function tuneTrackNow(i, dir) {
  // toggle semantics: clicking the same vote again withdraws it; More and Less
  // are mutually exclusive per track. Then re-rank through the same refine() path.
  const add = dir === 'more' ? S.liked : S.disliked;
  const other = dir === 'more' ? S.disliked : S.liked;
  const at = add.indexOf(i);
  if (at >= 0) add.splice(at, 1);
  else {
    add.push(i);
    const o = other.indexOf(i);
    if (o >= 0) other.splice(o, 1);
  }
  // INSTANT acknowledgement — the button lights and (for a fresh "less" vote) the row
  // starts sliding out NOW, not after the server round-trip. Perceived latency is the
  // click-to-first-pixel gap, and this makes it one frame.
  const tr = document.querySelector(`#tbody tr[data-i="${i}"]`);
  if (tr) {
    tr.querySelectorAll('.tb.more').forEach(b => b.classList.toggle('on', S.liked.includes(i)));
    tr.querySelectorAll('.tb.less').forEach(b => b.classList.toggle('on', S.disliked.includes(i)));
    if (dir === 'less' && S.disliked.includes(i)) {
      tr.classList.add('rowOut');
      await new Promise(r => setTimeout(r, 190));   // let the slide-out land first
    }
  }
  // follow a fresh "more" vote to its pinned position; a withdrawn vote or a removal
  // doesn't need the camera move.
  return refine(dir === 'more' && S.liked.includes(i) ? i : undefined);
}

async function refine(focusI, msg) {
  if (S.seed == null) return toast('Create a mix first', true);
  if (S.stats.engine !== 'v2') return toast('More/Less Like This needs the V2 engine', true);
  try {
    const j = await jpost('/api/refine', {
      i: S.seed, size: Math.min(Math.max(+$('mixSize').value || 100, 20), 150),
      liked: S.liked, disliked: S.disliked,
      // live filters travel with the refine too, so a removed track/artist can't
      // reappear the moment you vote on something else
      ban: S.ban, ban_artist: S.banArtists,
      liked_artists: S.likedArtists, disliked_artists: S.dislikedArtists,
      // the collection and the sound-alike line travel too (steering is CLAP-only)
      ...fitParams(true),
      // a Blend steers from the centre of all its seeds, an Adventure rebuilds its walk
      ...(S.kind === 'blend' ? { seeds: S.seeds } : {}),
      ...(S.kind === 'adventure' && S.seedTail.length
          ? { adventure: { a: S.seeds[0], b: S.seedTail[0], size: S.advSize } } : {}),
    });
    const ids = (j.tracks || []).map(x => x.i);
    S.stop = j.stop || null;
    noteFilter(j);
    S.trace = j.trace || null;
    noteStop(j.stop);
    // Compose: seed, then the liked ANCHORS pinned in the order they were liked, then
    // the server's re-ranked picks. The server excludes liked/disliked from its list
    // (you already have the liked ones — they are pinned, not re-suggested).
    // Every seed song is held (pinSeeds), not just the first: before 2026-10-01 a steered
    // Blend lost all its other seeds here, and a steered Adventure its destination.
    const anchors = S.liked.filter(i => !isSeed(i));
    // An Adventure comes back as the whole walk in order, liked songs already placed
    // along it; pinSeeds only makes sure the two ends are where they belong.
    S.mix = j.kind === 'adventure' ? pinSeeds(ids)
          : pinSeeds([...anchors, ...ids.filter(i => !anchors.includes(i))]);
    $('mixN').textContent = S.mix.length;
    await showMix({ animate: true });
    renderFilterBar();
    // land the eye: pulse the row you just voted, and if it docked off-screen
    // (a "more" vote pins it up under the seed), follow it there.
    if (focusI != null) {
      const tr = document.querySelector(`#tbody tr[data-i="${focusI}"]`);
      if (tr) {
        tr.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        tr.animate([{ filter: 'brightness(1.7)' }, { filter: 'brightness(1)' }],
                   { duration: 650, easing: 'ease-out' });
      }
    }
    const votes = S.liked.length + S.likedArtists.length;
    const against = S.disliked.length + S.dislikedArtists.length;
    if (!S.quiet) toast(msg || `Steering: +${votes} / −${against}`);
  } catch (e) { toast(e.message, true); }
}

/* ------------------------------------------------------- floating-layer placement
   Every fixed-position floater (#ctx, #colMenu, .why) used to be clamped against a
   HARDCODED height budget -- #ctx assumed 430px while the menu had grown to 683px, so
   it hung 253px off the bottom of an 800px viewport with no scroll and no edge flip.
   A budget cannot track content. Measure instead: unhide off-screen, read the real
   box, then place it. Paired with `max-height:calc(100vh - 16px); overflow:auto` in
   the CSS, so a floater taller than the whole window scrolls rather than clipping. */
function placeFloating(el, x, y, pad = 6) {
  el.style.left = '-9999px';
  el.style.top = '0px';
  el.hidden = false;                       // must be laid out before it can be measured
  const w = el.offsetWidth, h = el.offsetHeight;
  el.style.left = Math.max(pad, Math.min(x, innerWidth - w - pad)) + 'px';
  el.style.top = Math.max(pad, Math.min(y, innerHeight - h - pad)) + 'px';
}

/* ------------------------------------------------------------------ column chooser */
/* Show or hide one column. Two always stay. Used by the list the header's right-click
   opens and by View, Columns in the menu bar. */
async function toggleCol(c) {
  if (visCols.has(c)) { if (visCols.size > 2) visCols.delete(c); }
  else visCols.add(c);
  store.set('cols', [...visCols]);
  // rows fetched while Track was off carry no track number: fetch them now
  if (c === 'track' && visCols.has('track')) {
    try { await fillTrackNos(S.rows); } catch (err) { /* the column shows blank */ }
  }
  renderHead();
  renderRows(S.rows, { seed: S.seed });
}
function openColMenu(x, y) {
  const m = $('colMenu');
  m.innerHTML = COLS.filter(c => c.id !== 'pos' && c.id !== 'fit').map(c =>
    `<li data-col="${c.id}"><span class="ck">${visCols.has(c.id) ? '✓' : ''}</span>${c.label}</li>`).join('');
  placeFloating(m, x, y);
}

/* ------------------------------------------------------------------ what a song can have done to it
   One place for every action of the song menu, so the right-click menu and the menu bar
   at the top of the window (menubar.js) do each thing the same way. `on` is what it acts
   on: the song, its row, and the songs a selection-wide item applies to. */
function songAct(act, on, x, y) {
  const { i, row, ids } = on;
  const artistsOf = list => [...new Set(list.map(x => artistOf(x) || (x === i ? row.artist : ''))
    .filter(Boolean))];
  switch (act) {
    case 'undo': History.undo(); break;
    case 'redo': History.redo(); break;
    case 'mix': doMix(i); break;
    case 'blend': doBlend(ids); break;
    case 'adventure': doAdventure(ids); break;
    case 'play': Player.playTrack(i); break;
    case 'playnext': queueStep(ids.length > 1 ? `Play ${ids.length} songs next` : `Play ${songLabel(i, row)} next`, () => {
        Player.queueAdd(ids, { next: true });
        if (S.view === 'nowplaying') showNowPlaying();
        toast('Playing next');
      }); break;
    case 'queue': queueStep(ids.length > 1 ? `Queue ${ids.length} songs` : `Queue ${songLabel(i, row)}`, () => {
        Player.queueAdd(ids);
        if (S.view === 'nowplaying') showNowPlaying();
        toast('Queued');
      }); break;
    case 'love': loveTrack(i, !row.loved); break;
    case 'tags': Prefs.openTagEditor(i); break;
    case 'more': tuneTrack(i, 'more', row); break;
    case 'less': tuneTrack(i, 'less', row); break;
    case 'moreartist':
    case 'lessartist': {
      const names = artistsOf(ids);
      tuneArtist(names.length ? names : [row.artist],
                 act === 'moreartist' ? 'more' : 'less');
      break;
    }
    // filters act on the whole selection when there is one, so you can throw out
    // a block of tracks in one go
    case 'drop': dropTracks(ids, row); break;
    case 'plremove': plexRemoveSelected(); break;
    case 'pladd': if (S.plexLast) plexAdd(S.plexLast.key, ids); break;
    case 'dropartist': dropArtists(artistsOf(ids)); break;
    case 'artist': viewStep(`Show the artist ${row.artist || ''}`, () => {
        S.facets.artist = new Set([row.artist]); return loadLibrary(true);
      }); break;
    case 'album': viewStep(`Show the album ${row.album || ''}`, () => {
        S.facets.album = new Set([row.album]); return loadLibrary(true);
      }); break;
    case 'genre': {
      const g = (row.genre || '').split(/[;,]/)[0].trim();
      viewStep(`Show the genre ${g}`, () => {
        S.facets.genre = new Set([g]); return loadLibrary(true);
      });
      break;
    }
    case 'why': showWhy(i, x, y); break;
    case 'copy': copyText(`${row.artist} — ${row.title}`); break;
    case 'reveal': jpost('/api/reveal', { i }).catch(err => toast(err.message, true)); break;
    case 'locate': locateFile(i); break;
    case 'delete': deleteTracks(ids); break;
    // "Send to Folder", both scopes (P0 operator request #1). Appended here rather
    // than interleaved above so this stays a clean, separately-mergeable addition.
    case 'sendsel': sendToFolder(ids); break;
    case 'sendmix':
      if (!S.mix.length) { toast('Create a mix first', true); break; }
      sendToFolder(S.mix);
      break;
  }
}

/* ------------------------------------------------------------------ wiring */
function bindSliders() {
  const link = (id, dp) => {
    const el = $(id), out = $(id + 'V');
    if (!el || !out) return;
    const upd = () => out.textContent = dp ? Number(el.value).toFixed(dp) : el.value;
    el.addEventListener('input', upd); upd();
  };
  ['style', 'variety', 'radioVariety'].forEach(i => link(i, 0));
  ['clap', 'lib', 'genre', 'bpm', 'era'].forEach(i => link(i, 2));
}

function bindEvents() {
  // table rows: selection, stars, dblclick-to-play
  $('tbody').addEventListener('click', e => {
    const tb = e.target.closest('.tb');
    if (tb) {
      const wrap = tb.closest('.tune');
      tuneTrack(+wrap.dataset.i, tb.classList.contains('more') ? 'more' : 'less');
      return;
    }
    const star = e.target.closest('.stars i');
    if (star) {
      const wrap = star.closest('.stars');
      const i = +wrap.dataset.i;
      const cur = S.rows.find(r => r.i === i)?.rating || 0;
      const n = +star.dataset.s;
      rateTrack(i, n === cur ? 0 : n);       // click the same star again to clear
      return;
    }
    const tr = e.target.closest('tr'); if (!tr) return;
    const i = +tr.dataset.i; if (i < 0) return;
    if (e.shiftKey && S.anchor != null) {
      const ids = S.rows.map(r => r.i);
      const a = ids.indexOf(S.anchor), b = ids.indexOf(i);
      if (a >= 0 && b >= 0) {
        if (!e.ctrlKey) S.sel.clear();
        for (let k = Math.min(a, b); k <= Math.max(a, b); k++) S.sel.add(ids[k]);
      }
    } else if (e.ctrlKey || e.metaKey) {
      S.sel.has(i) ? S.sel.delete(i) : S.sel.add(i); S.anchor = i;
    } else { S.sel.clear(); S.sel.add(i); S.anchor = i; }
    repaintRowState();
  });
  $('tbody').addEventListener('dblclick', e => {
    if (e.target.closest('.stars')) return;
    const tr = e.target.closest('tr'); if (!tr) return;
    const i = +tr.dataset.i; if (i < 0) return;
    if (S.view === 'nowplaying') {
      Player.playAt([...$('tbody').children].indexOf(tr));
    } else {
      // double-click = play this row now, and queue the rest of the view after it
      // (the standard player behaviour), not just a bare one-track queue.
      const rest = S.rows.filter(r => r.i >= 0).map(r => r.i);
      Player.playList(rest, rest.indexOf(i));
    }
  });

  // infinite scroll
  $('tableWrap').addEventListener('scroll', maybeLoadMore);
  // how far down the list was, for the next start (restorePlace)
  let scrollT = 0;
  $('tableWrap').addEventListener('scroll', () => {
    if (S.booting) return;
    clearTimeout(scrollT);
    scrollT = setTimeout(() => store.set('lastScroll', Math.round($('tableWrap').scrollTop)), 400);
  });

  // sorting + column chooser
  initColResize();
  initSecResize();
  initSecFold();
  $('thead-row').addEventListener('click', e => {
    if (S._colDragged || e.target.closest('.colgrip')) return;   // a resize, not a sort
    const th = e.target.closest('th'); if (!th) return;
    const s = th.dataset.sort;
    if (s === 'pos' || s === 'fit') return;   // '#' IS the order; Fit is the order's reason
    if (S.sort === s) S.desc = !S.desc; else { S.sort = s; S.desc = false; }
    if (S.view === 'library') { S._userSorted = true; loadLibrary(true); }
    else {
      const fc = COLS.find(c => c.id === s && c.earfeel !== undefined);
      const keyf = { track: r => r.track, title: r => r.title.toLowerCase(),
        length: r => r.seconds, artist: r => r.artist.toLowerCase(),
        album: r => r.album.toLowerCase(), year: r => r.year || 0,
        genre: r => (r.genre || '').toLowerCase(),
        rating: r => r.rating || 0, plays: r => r.plays || 0,
        // earfeel: highest first like the library's server-side sort; no score sorts last
        status: r => r.status }[s] || (fc ? r => (r.earfeel ? -r.earfeel[fc.earfeel] : Infinity) : null);
      if (!keyf) return;
      const sortNow = () => {
        const rows = S.rows.slice().sort((a, b) =>
          keyf(a) < keyf(b) ? -1 : keyf(a) > keyf(b) ? 1 : 0);
        if (S.desc) rows.reverse();
        // keep S.mix in step with what's on screen -- currentExportIds() reads S.mix in the
        // mix view, so a stale S.mix would export a different order than the user is looking at
        if (S.view === 'mix') { S.mix = rows.map(r => r.i); S._mixSorted = true; }
        if (S.view === 'playlist') S.plDirty = true;   // a re-sort is a re-order to save
        renderRows(rows, { seed: S.seed }); setHeaderSort();
      };
      // a sort of the mix is a change to the mix, so it can be undone like one
      if (S.view === 'mix') mixStep(`Sort the mix by ${th.textContent.trim() || s}`, sortNow);
      else sortNow();
    }
  });
  $('thead-row').addEventListener('contextmenu', e => {
    e.preventDefault();
    openColMenu(e.clientX, e.clientY);
  });
  $('colMenu').addEventListener('click', async e => {
    const li = e.target.closest('li[data-col]'); if (!li) return;
    await toggleCol(li.dataset.col);
    openColMenu(parseInt($('colMenu').style.left), parseInt($('colMenu').style.top));
  });

  // facets
  for (const [elId, kind] of [['fGenre', 'genre'], ['fArtist', 'artist'], ['fAlbum', 'album']]) {
    $(elId).addEventListener('click', e => {
      const li = e.target.closest('li'); if (!li) return;
      const v = li.dataset.v;
      if (!e.ctrlKey && !e.metaKey) {
        const only = S.facets[kind].size === 1 && S.facets[kind].has(v);
        S.facets[kind].clear(); if (!only) S.facets[kind].add(v);
      } else { S.facets[kind].has(v) ? S.facets[kind].delete(v) : S.facets[kind].add(v); }
      loadLibrary(true);
    });
  }

  // tree
  $('tree').addEventListener('click', e => {
    if (e.target.closest('#foldersHead')) { toggleFolderPane(); return; }
    // the one-press mixes (studio.js, "one press to music"): the button, not the row
    if (e.target.closest('#rediscoverMix')) { rediscoverMix(); return; }
    const end = e.target.closest('.feelend');
    if (end) { feelMix(end.dataset.feel, end.dataset.end); return; }
    if (e.target.closest('li.feelRow')) return;
    const smartLi = e.target.closest('li[data-smart]');
    if (smartLi) { loadSmart(smartLi.dataset.smart); return; }
    const li = e.target.closest('li[data-view]'); if (!li) return;
    if (li.dataset.view === 'library') { S.smart = ''; S.folder = null; }
    ({ library: () => loadLibrary(true), mix: showMix, nowplaying: showNowPlaying,
       diagnostics: showDiagnostics, failures: showFailures, magic: showMagic })[li.dataset.view]();
  });

  // A-Z jump bar
  $('azBar').addEventListener('click', e => {
    const b = e.target.closest('button[data-l]'); if (!b) return;
    jumpToLetter(b.dataset.l);
  });

  // Missing Files: run the file check / stop it
  $('btnVerify').onclick = startVerify;
  $('btnVerifyCancel').onclick = async () => {
    try { await jpost('/api/lib/verify/cancel', {}); } catch (e) { verifyMsg(e.message, 'hint err'); }
  };
  // a check started before this page loaded (a refresh mid-pass) -- surface it, same as
  // the library reload and the copy job above
  jget('/api/lib/verify/status').then(st => {
    if (!st.running) return;
    $('btnVerify').disabled = true;
    $('btnVerifyCancel').hidden = false;
    clearInterval(verifyTimer);
    verifyTimer = setInterval(pollVerify, 800);
  }).catch(() => {});

  // diagnostics: file list selection, refresh, line-count change
  $('diagFileList').addEventListener('click', e => {
    const li = e.target.closest('li[data-name]'); if (!li) return;
    loadDiagTail(li.dataset.name);
  });
  $('diagRefresh').onclick = loadDiagLogs;
  $('diagLines').addEventListener('change', () => {
    if (_diagActiveFile) loadDiagTail(_diagActiveFile);
  });

  // folder tree: triangle toggles children, name opens the folder in the table
  $('folderTree').addEventListener('click', e => {
    const li = e.target.closest('li'); if (!li) return;
    if (e.target.closest('.tw')) toggleFolderChildren(li);
    else openFolder(li.dataset.path);
  });

  // view mode toggle (list ↔ album grid)
  $('btnViewList').onclick = () => setViewMode('list');
  $('btnViewGrid').onclick = () => setViewMode('grid');

  // album card: click opens the album in list view; ▶ plays the whole album
  $('albumGrid').addEventListener('click', async e => {
    const card = e.target.closest('.acard'); if (!card) return;
    const a = (S._albums || [])[+card.dataset.k]; if (!a) return;
    if (e.target.closest('[data-play]')) {
      Player.playList(a.ids, 0);
      return;
    }
    // open: filter to this album (facet) in list view
    S.viewMode = 'list'; store.set('viewMode', 'list');
    S.smart = '';
    S.facets.album = new Set([a.album]);
    S.facets.artist = new Set(); S.facets.genre = new Set();
    await loadLibrary(true);
    $('viewLabel').textContent = a.album;      // name the album, not just "Library"
  });
  $('plList').addEventListener('click', e => {
    const li = e.target.closest('li'); if (!li) return;
    if (li.classList.contains('plFolder')) {         // a folder header: fold / unfold
      const f = li.dataset.pf;
      const open = new Set(store.get('plOpen', []));
      const now = !open.has(f);
      if (now) open.add(f); else open.delete(f);
      store.set('plOpen', [...open]);
      li.querySelector('.ti').textContent = now ? '▾' : '▸';
      $('plList').querySelectorAll('li.plChild').forEach(c => {
        if (c.dataset.folder === f) c.hidden = !now;
      });
      return;
    }
    showPlaylist(li.dataset.name);
  });
  $('btnBackLib').onclick = () => loadLibrary(false);

  // right rail: tabs, queue rows, per-row remove
  $('railTabs').addEventListener('click', e => {
    const b = e.target.closest('button[data-rail]'); if (!b) return;
    setRailTab(b.dataset.rail);
  });
  // The side panel shows the playing song's details only (2026-09-22); the queue lives in
  // Now Playing, whose list already shows what played and what is next.
  setRailTab('info');

  // Smart Views fold shut by default and remember the choice. They open by themselves
  // when one of them is the view on screen, so the highlighted entry is never hidden.
  const inSmartFold = () => (!!S.smart && S.smart !== 'rediscover') || S.view === 'failures';
  const paintSmartFold = () => {
    const active = inSmartFold();
    const open = store.get('smartOpen', false) || active;
    document.body.classList.toggle('smartShut', !open);
    $('smartTog').textContent = open ? '▾' : '▸';
  };
  $('smartHead').onclick = () => {
    const open = !document.body.classList.contains('smartShut');
    store.set('smartOpen', !open);
    if (open && inSmartFold()) { S.smart = ''; loadLibrary(true); }
    paintSmartFold();
  };
  paintSmartFold();
  S._paintSmartFold = paintSmartFold;

  // Playlists: a find box, because a column of 280 names cannot be scanned by eye.
  $('plFilter').addEventListener('input', e => {
    // Typing searches inside the folded folders too; clearing the box puts every folder
    // back the way it was left.
    const q = e.target.value.trim().toLowerCase();
    const open = new Set(store.get('plOpen', []));
    const hits = new Set();
    $('plList').querySelectorAll('li[data-name]').forEach(li => {
      const match = !q || li.dataset.name.toLowerCase().includes(q);
      const child = li.classList.contains('plChild');
      li.hidden = q ? !match : (child && !open.has(li.dataset.folder));
      if (q && match && child) hits.add(li.dataset.folder);
    });
    $('plList').querySelectorAll('li.plFolder').forEach(li => {
      li.hidden = !!q && !hits.has(li.dataset.pf);
    });
    $('plxList').querySelectorAll('li[data-plex]').forEach(li => {
      li.hidden = !!q && !li.dataset.name.toLowerCase().includes(q);
    });
  });
  $('plFilter').addEventListener('keydown', e => e.stopPropagation());

  // Diagnostics now opens from Preferences, Advanced.
  $('prefDiagOpen').onclick = () => { $('prefsWrap').hidden = true; showDiagnostics(); };
  $('upNext').addEventListener('click', e => {
    const li = e.target.closest('li[data-k]'); if (!li) return;
    if (e.target.closest('.qx')) {
      const i = Player.q[+li.dataset.k];
      if (i != null) queueStep(`Remove ${songLabel(i)} from the queue`, () => {
        Player.removeFromQueue([i]);
        if (S.view === 'nowplaying') showNowPlaying();
      });
      return;
    }
    $('upNext').querySelectorAll('li.sel').forEach(x => x.classList.remove('sel'));
    li.classList.add('sel');
  });
  $('upNext').addEventListener('dblclick', e => {
    const li = e.target.closest('li[data-k]'); if (!li) return;
    Player.playAt(+li.dataset.k);
  });

  // queue tools
  $('qBlend').onclick = blendFromQueue;
  // The rail has no selection of its own, so it always means "what's still to come".
  // Clearing S.sel first stops a stale library selection from hijacking it.
  $('railBlend').onclick = () => {
    const ids = [...new Set(Player.q.slice(Player.pos).filter(i => i >= 0))];
    if (ids.length < 2) return toast('Not enough tracks left in the queue to build from', true);
    doBlend(ids, 'queue');
  };
  $('qClear').onclick = () => queueStep('Clear the queue', () => { Player.clearQueue(); showNowPlaying(); });
  $('qShuffle').onclick = () => queueStep('Shuffle the queue', () => { Player.shuffleQueue(); showNowPlaying(); });
  $('qSave').onclick = () => {
    if (!Player.q.length) return toast('Queue is empty', true);
    $('exportPanel').hidden = false;
    $('plName').value = 'Queue ' + new Date().toISOString().slice(0, 10);
    updateSelStatus();
  };

  // drag-reorder: the queue, a mix, and an opened playlist (see moveRow)
  let dragFrom = null;
  $('tbody').addEventListener('dragstart', e => {
    const tr = e.target.closest('tr'); if (!tr) return;
    // The songs a drop on a Plex playlist name adds: the selection when the dragged row
    // is in it, else that one row.
    const di = +tr.dataset.i;
    S.dragIds = di < 0 ? [] : (S.sel.has(di) ? selectedIds() : [di]);
    if (!DRAG_VIEWS.has(S.view) || (S.view === 'playlist' && S.plex && S.plex.smart)) {
      dragFrom = null;
      e.dataTransfer.effectAllowed = 'copy';
      try { e.dataTransfer.setData('text/plain', S.dragIds.join(',')); } catch {}
      return;
    }
    dragFrom = [...$('tbody').children].indexOf(tr);
    e.dataTransfer.effectAllowed = 'move';
    try { e.dataTransfer.setData('text/plain', String(dragFrom)); } catch {}
  });
  $('tbody').addEventListener('dragover', e => {
    if (!DRAG_VIEWS.has(S.view) || dragFrom === null) return;
    e.preventDefault();
    const tr = e.target.closest('tr'); if (!tr) return;
    $('tbody').querySelectorAll('tr.dragover').forEach(t => t.classList.remove('dragover'));
    tr.classList.add('dragover');
  });
  $('tbody').addEventListener('drop', e => {
    if (!DRAG_VIEWS.has(S.view) || dragFrom === null) return;
    e.preventDefault();
    const tr = e.target.closest('tr'); if (!tr) return;
    const to = [...$('tbody').children].indexOf(tr);
    const from = dragFrom; dragFrom = null;
    moveRow(from, to);
  });

  // the list's own bar: Play, Save as new, Save, Copy to USB, Export
  $('lPlay').onclick = listPlay;
  $('lSaveNew').onclick = openSaveNew;
  $('saveNewGo').onclick = saveNew;
  $('saveNewCancel').onclick = () => { $('saveNewBox').hidden = true; };
  $('saveNewName').addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); saveNew(); }
    if (e.key === 'Escape') { e.preventDefault(); $('saveNewBox').hidden = true; }
    e.stopPropagation();                 // typing a name must not trigger player keys
  });
  $('lSave').onclick = () => saveInPlace();
  $('lPlxRename').onclick = plexRename;
  $('lPlxDelete').onclick = plexDelete;
  // On Plex: open on click; a drop of songs on a name adds them to that playlist.
  $('plxList').addEventListener('click', e => {
    const li = e.target.closest('li[data-plex]'); if (!li) return;
    showPlexList(li.dataset.plex);
  });
  $('plxList').addEventListener('dragover', e => {
    const li = e.target.closest('li[data-plex]');
    if (!li || li.classList.contains('plxSmart') || !(S.dragIds && S.dragIds.length)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
    $('plxList').querySelectorAll('li.dropTarget').forEach(l => l.classList.remove('dropTarget'));
    li.classList.add('dropTarget');
  });
  $('plxList').addEventListener('dragleave', e => {
    const li = e.target.closest('li[data-plex]'); if (li) li.classList.remove('dropTarget');
  });
  $('plxList').addEventListener('drop', e => {
    const li = e.target.closest('li[data-plex]'); if (!li) return;
    e.preventDefault();
    li.classList.remove('dropTarget');
    const ids = (S.dragIds || []).slice(); S.dragIds = [];
    plexAdd(li.dataset.plex, ids);
  });
  // Ask Plex every 30 seconds whether a playlist changed there (Plexamp, Plex Web), while
  // the window is on screen.
  setInterval(() => { if (!document.hidden && !$('treePlex').hidden) loadPlexLists(); }, 30000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && !$('treePlex').hidden) loadPlexLists();
  });
  $('lUsb').onclick = () => sendToFolder(sendIds());
  $('lExport').onclick = () => {
    $('optionsPanel').hidden = true;
    $('exportPanel').classList.remove('up');
    $('exportPanel').hidden = !$('exportPanel').hidden;
    if (!$('exportPanel').hidden) updateSelStatus();
  };
  // the SEND TO bar at the foot of the list
  $('sendPlex').onclick = sendPlexNow;
  $('sendUsb').onclick = sendUsbNow;
  $('sendMore').onclick = () => {
    $('optionsPanel').hidden = true;
    $('exportPanel').classList.add('up');
    $('exportPanel').hidden = !$('exportPanel').hidden;
    if (!$('exportPanel').hidden) updateSelStatus();
  };
  // the folder last copied to, so the picker opens there next time
  copyDest = store.get('copyDest', '') || '';
  if (copyDest) $('copyDest').value = copyDest;
  $('btnFacets').onclick = () => setFacetsOpen(!S.facetsOpen);
  $('tbody').addEventListener('dragend', () => {
    dragFrom = null;
    $('tbody').querySelectorAll('tr.dragover').forEach(t => t.classList.remove('dragover'));
  });

  // search (debounced)
  // (a description waits a little longer than a word search: each one is worked out by
  // the model, and Enter sends it at once)
  let t;
  const searchNow = v => { S.q = v.trim(); if (S.describe) S._userSorted = false; loadLibrary(true); };
  $('q').addEventListener('input', e => {
    clearTimeout(t); t = setTimeout(() => searchNow(e.target.value), S.describe ? 700 : 220);
  });
  $('q').addEventListener('keydown', e => {
    if (e.key === 'Enter' && S.describe) { clearTimeout(t); searchNow(e.target.value); }
  });
  $('btnDescribe').addEventListener('click', e => { e.preventDefault(); setDescribe(!S.describe); });

  // steering reset (delegated — viewSub is re-rendered on every showMix)
  $('viewSub').addEventListener('click', e => {
    // reset rebuilds the list as the kind it is, from its own seed songs
    if (e.target.id === 'describeMix') { describeMix(); return; }
    if (e.target.id === 'rediscoverOnly') {
      setFilter({ ...curFilter, smart: '', redisc: !(curFilter.redisc && !curFilter.smart) });
      const inForce = filterWords(curFilter);
      toast(inForce ? 'Mixes now pick only: ' + inForce : 'Mixes may pick any song again');
      return;
    }
    if (e.target.id !== 'steerReset' || S.seed == null) return;
    if (S.kind === 'blend' && S.seeds.length >= 2) doBlend(S.seeds.slice());
    else if (S.kind === 'adventure' && S.seedTail.length) doAdventure([S.seeds[0], S.seedTail[0]]);
    else doMix(S.seed);
  });

  // toolbar
  $('btnMix').onclick = () => doMix(firstSelected());
  $('btnGenius').onclick = geniusMix;
  // right rail, Track Info tab: pivot the mix onto the track you're hearing.
  // Same doMix() path as Create Mix — different seed integer, so no ear gate.
  $('tiMixFrom').onclick = () => {
    const i = Player.currentPool();
    if (i < 0) return toast('Nothing is playing', true);
    doMix(i);
  };
  $('btnShuffle').onclick = () => {
    const rows = S.rows.slice();
    for (let i = rows.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1)); [rows[i], rows[j]] = [rows[j], rows[i]];
    }
    if (S.view === 'mix') S.mix = rows.map(r => r.i);
    renderRows(rows, { seed: S.seed });
  };
  // Undo and Redo: the toolbar pair and the two lines at the top of the right-click menu
  $('btnUndo').onclick = () => History.undo();
  $('btnRedo').onclick = () => History.redo();
  History.paint();
  const pop = (btn, panel) => $(btn).onclick = () => {
    const p = $(panel); const other = panel === 'optionsPanel' ? 'exportPanel' : 'optionsPanel';
    $(other).hidden = true; p.hidden = !p.hidden;
    if (!p.hidden) updateSelStatus();
  };
  pop('btnOptions', 'optionsPanel'); pop('btnExport', 'exportPanel');
  // What the paths in the exported playlist will actually say, before you press anything.
  // Attune never guesses a root: if one is missing, the
  // export keeps LOCAL paths, and this line has to say so up front -- and name Preferences,
  // which is where the roots live now. It used to read "Not configured in .env", which was
  // the wrong place and said nothing about what would happen.
  const showRoot = () => {
    const r = (S.stats && S.stats.roots) || {};
    const flavor = $('flavor').value;
    const el = $('flavorRoot');
    const target = r[flavor] || '';
    const missing = [];
    if (flavor !== 'local' && !target)
      missing.push(flavor === 'unc' ? 'the network folder other players see'
                                    : 'the library path your Plex server uses');
    // every rewrite is relative to the local root, so an unset local root breaks unc/plex too
    if (flavor !== 'local' && !r.local) missing.push('your own library folder');
    if (flavor === 'local') {
      el.className = 'hint';
      el.textContent = 'Paths will read exactly as your library stores them.';
    } else if (!missing.length) {
      // the root is set -- but does it cover the library? A root one folder off rewrites
      // every path it does cover and gets all of them wrong, which is the failure refusing
      // to guess cannot catch (see PathMapper.coverage).
      const cov = (S.stats && S.stats.root_coverage) || {};
      const short = cov.total && cov.ok < cov.total;
      const tail = target + (flavor === 'plex' ? '/…' : '\\…');   // Plex paths are POSIX
      el.className = short ? 'hint warn' : 'hint';
      el.textContent = short
        ? `Paths will read: ${tail} — but only ${fmt(cov.ok)} of ${fmt(cov.total)} tracks `
          + `sit under your library folder, so ${fmt(cov.total - cov.ok)} will keep local `
          + `paths. Check the path in Preferences, Playlists and export.`
        : 'Paths will read: ' + tail;
    } else if (flavor === 'unc' && !r.unc) {
      // No network folder has ever been set: the ordinary case for someone whose music
      // lives on this PC and nowhere else. The playlist still writes and still plays
      // here, so this says so plainly and is not coloured as a fault. A half-finished
      // setup (the branch below) keeps the warning.
      el.className = 'hint';
      el.textContent = `Paths will be this PC's own, which is all you need to play the `
        + `list here. To play it from another device on your network, set the network `
        + `folder in Preferences, Playlists and export.`;
    } else {
      el.className = 'hint warn';
      el.textContent = `Paths will stay local: Attune still needs ${missing.join(' and ')}. `
        + `Set it in Preferences, Playlists and export`
        + (r.local_suggested && !r.local ? ` (your music looks like it lives under ${r.local_suggested})` : '')
        + '.';
    }
  };
  $('flavor').addEventListener('change', showRoot);
  showRoot._run = showRoot;
  // path_flavor is now the one memory for this choice (contract F1) -- the old
  // localStorage restore in studio.html is gone. Guarded against the synthetic change
  // event initCore() dispatches at boot: without the guard every page load would
  // rewrite settings.json with the value it had just read out of it, moving the file's
  // timestamp on a plain refresh and making a real edit impossible to spot.
  $('flavor').addEventListener('change', () => {
    const v = $('flavor').value;
    if (v === savedFlavor) return;
    savedFlavor = v;
    jpost('/api/settings', { path_flavor: v }).catch(() => {});
  });
  $('btnSaveDir').onclick = exportSaveDir;
  $('btnDownload').onclick = exportDownload;
  $('btnPlex').onclick = exportPlex;
  $('copyBrowse').onclick = copyBrowse;
  $('btnCopy').onclick = startCopy;
  $('btnCopyCancel').onclick = cancelCopy;
  // if a copy is already running (started before this page loaded), surface it. A copy
  // and a Plex folder mirror are PC-only, so a laptop does not ask about either.
  if (!REMOTE) jget('/api/export/copy/status').then(st => { if (st.running) startCopyPoll(); }).catch(() => {});

  // folder -> Plex playlist mirror. Editing either field retracts the Update button:
  // the parked preview belongs to the folder+title it was taken for, and the server
  // refuses a mismatch anyway — this just stops the button lying about it first.
  $('psBrowse').onclick = psBrowse;
  $('btnPsCheck').onclick = psCheck;
  $('btnPsApply').onclick = psApply;
  $('btnPsCancel').onclick = psCancel;
  $('btnPsRescan').onclick = psRescan;
  $('btnPsOpen').onclick = psOpen;
  // Editing the name or the order invalidates the parked check -- the server refuses a
  // mismatch anyway, this just stops the button lying about it first.
  $('psTitle').addEventListener('input', () => {
    psShowApply(false); $('psReport').hidden = true; psSetLink(''); psPaintName();
  });
  $('psOrder').addEventListener('change', () => {
    psShowApply(false); $('psReport').hidden = true;
  });
  // /api/settings answers {settings, path, restart_keys, env_overrides} -- the values
  // are one level down. Reading the top level looked like it worked and silently left
  // both fields blank on every load.
  jget('/api/settings').then(r => {
    const s = (r && r.settings) || {};
    $('psFolder').value = s.plex_sync_folder || '';
    $('psTitle').value = s.plex_sync_title || 'DrivingTunesUSB ({date})';
    $('psOrder').value = s.plex_sync_order || 'folder';
    psPaintName();
  }).catch(() => {});
  if (!REMOTE) jget('/api/plexsync/status').then(st => { if (st.running) startPsPoll(); }).catch(() => {});

  $('reloadNow').onclick = startReload;
  // if a reload was already running before this page loaded (e.g. a refresh mid-reload),
  // surface it instead of silently missing the in-flight job.
  jget('/api/lib/reload/status').then(st => {
    if (!st.running) return;
    $('reloadMsg').textContent = 'Reloading library…';
    $('reloadBar').hidden = false;
    $('reloadNow').disabled = true;
    $('reloadBanner').hidden = false;
    clearInterval(reloadTimer);
    reloadTimer = setInterval(pollReload, 800);
  }).catch(() => {});

  // "Hide missing files" — purely a client-side display toggle (row visibility via
  // CSS; the underlying query/mixes are unchanged). Default off, persisted.
  $('hideMissing').checked = store.get('hideMissing', false);
  document.body.classList.toggle('hideMissing', $('hideMissing').checked);
  $('hideMissing').addEventListener('change', () => {
    store.set('hideMissing', $('hideMissing').checked);
    document.body.classList.toggle('hideMissing', $('hideMissing').checked);
  });

  document.querySelectorAll('.chip[data-preset]').forEach(b => b.onclick = () => {
    const w = ['sound', 'musicip'].includes(b.dataset.preset) ? ENGINE_DEFAULTS
      : b.dataset.preset === 'nobpm'
      ? { clap: 1.0, lib: 0.4, genre: 0.3, bpm: 0.0, era: 0.1 }
      : { clap: 1.0, lib: 0.4, genre: 0.3, bpm: 0.3, era: 0.1 };
    for (const [k, v] of Object.entries(w)) { $(k).value = v; $(k).dispatchEvent(new Event('input')); }
  });

  // context menu
  /* One right-click menu for a song, wherever the song is: a row in any list, or the song
     playing now in the bottom bar's display or the Track Info panel (2026-10-01, "the same
     as anywhere else"). `ctxOn` is what the menu acts on: the song clicked, its row, and
     the songs a selection-wide item applies to. From a list that is the selection; from
     the playing song it is that one song. */
  const ctx = $('ctx');
  let ctxOn = { i: -1, row: {}, ids: [] };
  const openCtx = (i, row, ids, x, y) => {
    ctxOn = { i, row: row || {}, ids };
    ctx.dataset.i = i;
    // live rate + love state inside the menu
    $('ctxStars').dataset.i = i;
    const rt = ctxOn.row.rating || 0;
    $('ctxStars').innerHTML = [1, 2, 3, 4, 5].map(n =>
      `<i data-s="${n}" class="${n <= rt ? 'on' : ''}">${n <= rt ? '★' : '☆'}</i>`).join('');
    ctx.querySelector('[data-act="love"] span').textContent =
      ctxOn.row.loved ? '♥ Un-love' : '♥ Love';
    const onPlex = S.view === 'playlist' && S.plex;
    $('ctxPlRemove').hidden = !(onPlex && !S.plex.smart);
    const tgt = S.plexLast;
    $('ctxPlAdd').hidden = !tgt || !!(onPlex && S.plex.key === tgt.key);
    if (tgt) $('ctxPlAdd').textContent = `Add to "${tgt.title}" on Plex`;
    History.paint();
    placeFloating(ctx, x, y);
  };
  $('tbody').addEventListener('contextmenu', e => {
    const tr = e.target.closest('tr'); if (!tr) return;
    e.preventDefault();
    const i = +tr.dataset.i; if (i < 0) return;
    if (!S.sel.has(i)) { S.sel.clear(); S.sel.add(i); S.anchor = i; repaintRowState(); }
    const sel = selectedIds();
    openCtx(i, S.rows.find(r => r.i === i), sel.length ? sel : [i], e.clientX, e.clientY);
  });
  const ctxPlaying = async e => {
    e.preventDefault();
    const i = Player.currentPool();
    if (i < 0) return toast('Nothing is playing', true);
    const row = await Player.rowOf(i);
    openCtx(i, row, [i], e.clientX, e.clientY);
  };
  for (const id of ['lcd', 'railInfo', 'miniBar']) {
    const el = $(id); if (el) el.addEventListener('contextmenu', ctxPlaying);
  }
  ctx.addEventListener('click', async e => {
    const star = e.target.closest('#ctxStars i');
    const li = e.target.closest('li[data-act]'); if (!li) return;
    if (li.classList.contains('off')) return;   // Undo / Redo with nothing to do
    const { i, row } = ctxOn;
    if (star) {
      const n = +star.dataset.s;
      rateTrack(i, n === (row.rating || 0) ? 0 : n);
      ctx.hidden = true;
      return;
    }
    if (li.dataset.act === 'rate') return;      // only the stars inside act
    ctx.hidden = true;
    songAct(li.dataset.act, ctxOn, e.clientX, e.clientY);
  });
  // live filter chips: click a chip to undo that one filter, "Clear all" to drop them all
  const fb = $('fbChips');
  if (fb) fb.addEventListener('click', e => {
    const chip = e.target.closest('.chip'); if (!chip) return;
    undoFilter(chip.dataset.kind, chip.dataset.key);
  });
  const fbc = $('fbClear');
  if (fbc) fbc.addEventListener('click', clearFilters);

  document.addEventListener('click', e => {
    if (!e.target.closest('.ctxmenu')) { $('ctx').hidden = true; closeSideMenu(); }
    if (!e.target.closest('#colMenu') && !e.target.closest('#thead-row')) $('colMenu').hidden = true;
    if (!e.target.closest('.why')) $('why').hidden = true;
    if (!e.target.closest('.popover') && !e.target.closest('#toolbar button') && !e.target.closest('#toolbar .pill')
        && !e.target.closest('#queueTools button') && !e.target.closest('#listTools button')
        && !e.target.closest('#sendBar button'))
      { $('optionsPanel').hidden = true; $('exportPanel').hidden = true; }
    if (!e.target.closest('#eqPanel') && !e.target.closest('#tEq')) $('eqPanel').hidden = true;
  });

  // keyboard — the full map (see also player.js for transport keys it owns)
  document.addEventListener('keydown', e => {
    if (e.target.matches('input,select,textarea')) {
      if (e.key === 'Escape') e.target.blur();
      return;
    }
    const k = e.key.toLowerCase();
    // Undo / Redo first: plain Z is Previous, so Ctrl+Z must be caught before it
    if ((e.ctrlKey || e.metaKey) && ((k === 'z' && e.shiftKey) || k === 'y')) { e.preventDefault(); History.redo(); }
    else if ((e.ctrlKey || e.metaKey) && k === 'z') { e.preventDefault(); History.undo(); }
    else if ((e.ctrlKey || e.metaKey) && k === 'm' && !e.shiftKey) { e.preventDefault(); doMix(firstSelected()); }
    else if ((e.ctrlKey || e.metaKey) && k === 'g' && !e.shiftKey) { e.preventDefault(); geniusMix(); }
    else if ((e.ctrlKey || e.metaKey) && e.shiftKey && k === 'm') { e.preventDefault(); Prefs.toggleMini(); }
    else if ((e.ctrlKey || e.metaKey) && k === ',') { e.preventDefault(); Prefs.open(); }
    else if ((e.ctrlKey || e.metaKey) && k === 'a') {
      e.preventDefault();
      selectAllRows();
    }
    else if (e.key === '/') { e.preventDefault(); $('q').focus(); $('q').select(); }
    else if (e.key === ' ') { e.preventDefault(); Player.togglePlay(); }
    else if (k === 'q') {
      const ids = selectedIds();
      if (ids.length) queueStep(ids.length > 1 ? `Queue ${ids.length} songs` : `Queue ${songLabel(ids[0])}`, () => {
        Player.queueAdd(ids);
        if (S.view === 'nowplaying') showNowPlaying();
        toast(`Queued ${ids.length}`);
      });
    }
    else if (k === 't' && !e.ctrlKey && !e.metaKey && (S.view === 'mix' || S.view === 'magic')) { if (S.view === 'magic') showMix(); else showMagic(); }
    else if (k === 'z') Player.prev();
    else if (k === 'v') Player.stop();
    else if (k === 'b') Player.next();
    else if (k === 's') Player.toggleShuffle();
    else if (k === 'r') Player.cycleRepeat();
    else if (k === 'd') Player.toggleAutoDj();
    else if (k === 'j') Player.toggleRadio();
    else if (k === 'e') Player.toggleEqPanel();
    else if (e.key === 'F2') { const i = firstSelected(); if (i != null) Prefs.openTagEditor(i); }
    else if (e.key === 'Delete') removeSelectedHere();
    else if (e.key >= '0' && e.key <= '5' && !e.ctrlKey && !e.metaKey) {
      const i = firstSelected(); if (i != null) rateTrack(i, +e.key);
    }
    else if (e.key === 'Escape') { $('ctx').hidden = true; $('why').hidden = true;
      $('eqPanel').hidden = true; $('colMenu').hidden = true; closeSideMenu(); }
  });
  initSideMenus();
}

/* ------------------------------------------------------------------ side column menus
   A right-click on anything in the left column opens a menu that fits it (asked for
   2026-12-21: "everything on the left column needs to have a right click appropriate
   menu"). One menu element, filled per kind of thing by sideMenuFor(); it is the same
   .ctxmenu the song menu and the column chooser are, placed by placeFloating().
   Every item calls what its button or click already calls, so there is one way to do each
   thing. The one new server call is /api/open-location (this PC only).
   The Menu key and Shift+F10 open the same menu on the item last clicked; the arrows and
   Enter work it; Escape closes it. A right-click marks the item it landed on (ctxOn) and
   does not open it: opening is the menu's first item. */
let closeSideMenu = () => {};

/* A menu is a list of {label, fn, bold, off, pc, tip} and '-' for a line. The side
   column's menus and the menu bar at the top of the window (menubar.js) are both drawn
   from such a list by these two, so there is one menu system. The menu bar adds `keys`
   (the keyboard shortcut, shown at the right), `check` (a tick) and `items` (a submenu). */
/* What does not apply here is left out (`pc` items on a home-network browser, where the
   thing they do happens at the PC), then no line first, last or twice running. */
function menuShown(list, remote = REMOTE) {
  list = list.filter(it => it && !(remote && it.pc));
  const items = list.filter((it, k) => it !== '-' || (k > 0 && list[k - 1] !== '-'));
  while (items[0] === '-') items.shift();
  while (items[items.length - 1] === '-') items.pop();
  return items;
}
function menuHtml(items, gutter) {
  return items.map((it, k) => it === '-' ? '<li class="sep" role="separator"></li>'
    : `<li data-k="${k}" role="${it.check === undefined ? 'menuitem' : 'menuitemcheckbox'}"`
      + `${it.check === undefined ? '' : ` aria-checked="${!!it.check}"`}`
      + `${it.items ? ' aria-haspopup="true"' : ''}${it.off ? ' aria-disabled="true"' : ''}`
      + ` class="${it.off ? 'off' : ''}${it.pc ? ' pc-only' : ''}${it.items ? ' sub' : ''}"`
      + `${it.tip ? ` title="${esc(it.tip)}"` : ''}>`
      + `${gutter ? `<span class="ck">${it.check ? '✓' : ''}</span>` : ''}`
      + `${it.bold ? `<b>${esc(it.label)}</b>` : `<span class="hlbl">${esc(it.label)}</span>`}`
      + `${it.keys ? `<kbd>${esc(it.keys)}</kbd>` : ''}${it.items ? '<span class="arr">▸</span>' : ''}</li>`).join('');
}

function sideIds() {
  const rowsIn = j => (j.rows || []).filter(r => r.i >= 0).map(r => r.i);
  // the two that answer with the first 500 of a longer list say how long it is
  const outOf = (ids, j) => Object.assign(ids, { total: j.total });
  return {
    playlist: async name => rowsIn(await jget('/api/playlist?name=' + encodeURIComponent(name))),
    smartlist: async id => (await jget('/api/smartlist/open?id=' + id)).ids || [],
    collection: async id => (await jget('/api/collection/open?id=' + encodeURIComponent(id))).ids || [],
    plex: async key => rowsIn(await jget('/api/plex/list?key=' + encodeURIComponent(key))),
    folder: async path => {
      const j = await jget('/api/lib/folders?deep=1&path=' + encodeURIComponent(path));
      return outOf(j.ids, j);
    },
    smart: async view => {
      const j = await jget('/api/lib/tracks?' +
        new URLSearchParams({ smart: view, tn: '0', offset: '0', limit: '500' }));
      return outOf(rowsIn(j), j);
    },
  };
}

/* Play, Play next, Add to queue: the three every list of songs gets. `get` fetches the
   songs when the item is picked, so a menu costs nothing to open. */
function sidePlayItems(what, get) {
  const got = async () => {
    const ids = await get();
    if (!ids.length) { toast(`No songs of your library in ${what}`, true); return null; }
    return ids;
  };
  const howMany = ids => ids.total > ids.length
    ? `the first ${ids.length} of ${ids.total.toLocaleString()} songs`
    : `${ids.length} song${ids.length === 1 ? '' : 's'}`;
  const queue = next => async () => {
    const ids = await got(); if (!ids) return;
    queueStep(`${next ? 'Play' : 'Queue'} ${what}${next ? ' next' : ''}`, () => {
      Player.queueAdd(ids, { next });
      if (S.view === 'nowplaying') showNowPlaying();
      toast(`${next ? 'Playing next' : 'Queued'}: ${howMany(ids)} from ${what}`);
    });
  };
  return [
    { label: 'Play', fn: async () => {
        const ids = await got(); if (!ids) return;
        Player.playList(ids, 0);
        if (ids.total > ids.length) toast(`Playing ${howMany(ids)} from ${what}`);
      } },
    { label: 'Play next', fn: queue(true) },
    { label: 'Add to queue', fn: queue(false) },
  ];
}

function sideOpenLocation(kind, name) {
  return jpost('/api/open-location', { kind, name });
}
function sidePrefsTab(tab) {
  Prefs.open();
  const b = document.querySelector(`#prefNav button[data-tab="${tab}"]`);
  if (b) b.click();
}
async function sideSaveAsPlaylist(ids, suggested) {
  const name = (prompt(`Name for the new playlist (${ids.length} songs):`, suggested) || '').trim();
  if (!name) return;
  const j = await jpost('/api/export/m3u_dir', { ids, name, new: true, flavor: $('flavor').value });
  await loadPlaylists();
  toast(`Saved "${j.name}" · ${j.count} songs`);
}

/* The menu for what was right-clicked: a list of {label, fn, bold, off, pc, tip} and '-'
   for a line. `off` shows the item greyed; `pc` items are left out on a home-network
   browser, where the thing they do happens at the PC. */
function sideMenuFor(li) {
  const ids = sideIds();
  const plDir = !$('lSaveNew').disabled;                 // a playlist folder is set (loadPlaylists)
  const plexOn = !!(S.stats && S.stats.plex);
  const listOf = li && li.closest('#plList,#slList,#collList,#plxList,#folderTree');
  const head = id => document.querySelector(`.foldhead[data-fold="${id}"]`);

  const foldItem = id => {
    const ul = $(id), shut = secFold.includes(id);
    const empty = !!(ul && ul.querySelector('.empty-tree'));
    return { label: shut ? 'Open this list' : 'Fold this list shut', off: empty && !shut,
             fn: () => head(id).click() };
  };
  const headMenu = id => ({
    slList: () => [
      { label: 'New auto-playlist…', bold: true, fn: () => Smart.openEditor(null) },
      '-', foldItem(id),
      { label: 'Refresh', fn: () => Smart.loadList() },
    ],
    collList: () => [
      { label: 'New collection from what is on screen…', bold: true, fn: saveCollectionFromScreen },
      { label: 'Mix from the full library', off: !curCollection, fn: () => selectCollection('') },
      '-', foldItem(id),
      { label: 'Refresh', fn: loadCollections },
    ],
    plList: () => {
      const folders = [...$('plList').querySelectorAll('li.plFolder')].map(f => f.dataset.pf);
      const open = store.get('plOpen', []);
      const setOpen = list => { store.set('plOpen', list); return loadPlaylists(); };
      return [
        { label: 'Save the list on screen as a new playlist…', bold: true,
          off: $('listTools').hidden || !plDir, fn: () => { if ($('saveNewBox').hidden) openSaveNew(); } },
        '-', foldItem(id),
        folders.length && { label: 'Open every folder', off: folders.every(f => open.includes(f)), fn: () => setOpen(folders) },
        folders.length && { label: 'Close every folder', off: !folders.some(f => open.includes(f)), fn: () => setOpen([]) },
        { label: 'Refresh', fn: loadPlaylists },
        '-',
        { label: 'Open the playlist folder', pc: true, off: !plDir, fn: () => sideOpenLocation('playlists', '') },
        { label: 'Change the playlist folder…', pc: true, fn: () => sidePrefsTab('playlists') },
      ];
    },
    plxList: () => [
      { label: 'Refresh from Plex', bold: true, fn: loadPlexLists },
      foldItem(id),
      '-',
      { label: 'Plex settings…', pc: true, fn: () => sidePrefsTab('plex') },
    ],
  })[id]();
  const paneMenu = () => {
    const all = ['slList', 'collList', 'plList', 'plxList'];
    const setFolds = list => { secFold = list; store.set('secFold', secFold); paintFolds(); };
    return [
      { label: 'Fold every list shut', off: all.every(x => secFold.includes(x)), fn: () => setFolds(all.slice()) },
      { label: 'Open every list', off: !secFold.length, fn: () => setFolds([]) },
    ];
  };

  if (!li) return paneMenu();
  if (li.classList.contains('empty-tree')) return headMenu(listOf.id);
  if (li.classList.contains('plFilterRow')) return headMenu('plList');
  if (li.dataset.fold) return headMenu(li.dataset.fold);

  if (li.id === 'smartHead') {
    const open = !document.body.classList.contains('smartShut');
    return [{ label: open ? 'Hide the smart views' : 'Show the smart views', bold: true, fn: () => li.click() }];
  }
  if (li.id === 'foldersHead') {
    const open = !$('folderTree').hidden;
    return [
      { label: open ? 'Hide the folders' : 'Show the folders', bold: true, fn: toggleFolderPane },
      { label: 'Refresh the folder list', fn: async () => {
          _folderPaneLoaded = true; await loadFolderRoots();
          if ($('folderTree').hidden) { $('folderTree').hidden = false; $('foldersTog').textContent = '▾'; }
        } },
      '-',
      { label: 'Change the music folders…', pc: true, fn: () => sidePrefsTab('library') },
    ];
  }

  // a saved playlist: a file in the playlist folder
  if (listOf && listOf.id === 'plList' && li.classList.contains('plFolder')) {
    const f = li.dataset.pf, open = store.get('plOpen', []).includes(f);
    return [
      { label: open ? 'Hide its playlists' : 'Show its playlists', bold: true, fn: () => li.click() },
      '-',
      { label: 'Open location', pc: true, fn: () => sideOpenLocation('playlists', f) },
    ];
  }
  if (listOf && listOf.id === 'plList' && li.dataset.name) {
    const name = li.dataset.name;
    const shown = name.split('/').pop().replace(/\.m3u8?$/i, '');
    const onScreen = S.view === 'playlist' && !S.plex && S.playlist === name;
    // the Library view loads a page at a time, so what is on screen there is not a list
    const screen = onScreen || S.view === 'library' ? [] : sendIds();
    return [
      { label: 'Open', bold: true, fn: () => showPlaylist(name) },
      ...sidePlayItems(`"${shown}"`, () => ids.playlist(name)),
      '-',
      { label: 'Duplicate…', fn: async () => {
          const j = await jget('/api/playlist?name=' + encodeURIComponent(name));
          const got = j.rows.map(r => r.i);
          if (!got.length) return toast(`No songs of your library in "${shown}"`, true);
          if (j.missing.length && !confirm(`${j.missing.length} song${j.missing.length === 1 ? '' : 's'} in "${shown}" `
            + `${j.missing.length === 1 ? 'is' : 'are'} not in your library and will not be in the copy. Go on?`)) return;
          await sideSaveAsPlaylist(got, shown + ' (copy)');
        } },
      { label: screen.length ? `Put the ${screen.length} song${screen.length === 1 ? '' : 's'} on screen into it…` : 'Put the list on screen into it…', off: !screen.length,
        tip: 'Replace what this playlist holds with the list on screen, in the order shown',
        fn: async () => {
          if (!confirm(`Replace what "${shown}" holds with the ${screen.length} songs on screen?\n\n`
            + 'The file as it stood before the first change of the day is kept in playlist-backups, beside Attune\'s settings.')) return;
          const j = await jpost('/api/export/m3u_dir', { ids: screen, replace: name, flavor: $('flavor').value });
          await loadPlaylists();
          toast(`Saved "${j.name}" · ${j.count} songs${j.kept ? `. The file as it was is kept in ${j.kept}` : ''}`);
        } },
      { label: 'Send to Plex as a playlist', off: !plexOn,
        tip: plexOn ? 'Make a playlist of this name on your Plex server' : 'Plex is not set up: Preferences, Plex',
        fn: async () => {
          const got = await ids.playlist(name);
          if (!got.length) return toast(`No songs of your library in "${shown}"`, true);
          toast(`Creating the Plex playlist "${shown}", ${got.length} songs…`);
          const j = await plexCreate(got, got[0], shown);
          toast(`On Plex now: "${j.title || shown}" · ${j.matched ?? '?'} of ${got.length} songs`);
          loadPlexLists();
        } },
      '-',
      { label: 'Rename…', pc: true, fn: async () => {
          const to = (prompt('New name for this playlist:', shown) || '').trim();
          if (!to || to === shown) return;
          const j = await jpost('/api/playlist/rename', { name, to });
          if (S.view === 'playlist' && !S.plex && S.playlist === name) {
            S.playlist = j.rel; $('viewLabel').textContent = j.rel;
          }
          await loadPlaylists();
          // read again only when nothing is waiting to be saved: reading drops a new order
          if (S.view === 'playlist' && !S.plex && S.playlist === j.rel && !S.plDirty) showPlaylist(j.rel);
          toast(`Renamed to "${j.name}"`);
        } },
      { label: 'Open location', pc: true, fn: () => sideOpenLocation('playlist', name) },
      '-',
      { label: 'Delete…', pc: true, fn: async () => {
          if (!confirm(`Delete the playlist "${shown}"?\n\nThe file goes from the playlist folder. `
            + 'The songs stay in your library, and a copy of the file is kept in playlist-backups, beside Attune\'s settings.')) return;
          const j = await jpost('/api/playlist/delete', { name });
          await loadPlaylists();
          if (S.view === 'playlist' && !S.plex && S.playlist === name) loadLibrary(true);
          toast(`Deleted "${shown}". A copy is kept in ${j.kept}`);
        } },
    ];
  }

  // an auto-playlist: saved rules
  if (listOf && listOf.id === 'slList' && li.dataset.slid) {
    const id = +li.dataset.slid;
    const s = (S._smartlists || []).find(x => x.id === id);
    if (!s) return null;
    const filtering = curFilter.smart === String(id);
    const saved = async () => { await Smart.loadList(); await loadFilterLists(); };
    return [
      { label: 'Open', bold: true, fn: () => Smart.open(id) },
      ...sidePlayItems(`"${s.name}"`, () => ids.smartlist(id)),
      '-',
      { label: 'Edit rules…', fn: () => Smart.openEditor(s) },
      { label: 'Rename…', fn: async () => {
          const name = (prompt('New name for this auto-playlist:', s.name) || '').trim();
          if (!name || name === s.name) return;
          await jpost('/api/smartlist/save', { id, name, rules: s.rules });
          await saved();
          if (S.view === 'smartlist' && S._slId === id) $('viewLabel').textContent = name;
          toast(`Renamed to "${name}"`);
        } },
      { label: 'Duplicate…', fn: async () => {
          const name = (prompt('Name for the copy:', s.name + ' (copy)') || '').trim();
          if (!name) return;
          await jpost('/api/smartlist/save', { name, rules: s.rules });
          await saved();
          toast(`Made "${name}" with the same rules`);
        } },
      filtering
        ? { label: 'Stop using its rules as the mix filter', fn: () => { setFilter({ ...curFilter, smart: '' }); toast('Filter cleared: any song may be picked'); } }
        : { label: 'Use its rules as the mix filter', fn: () => {
            setFilter({ ...curFilter, smart: String(id), smartName: s.name, smartRules: s.rules });
            toast(`Mixes now pick only from the rules of ${s.name}`);
          } },
      { label: 'Save its songs as a playlist…', off: !plDir, fn: async () => {
          const got = await ids.smartlist(id);
          if (!got.length) return toast(`"${s.name}" matches no songs right now`, true);
          await sideSaveAsPlaylist(got, s.name);
        } },
      '-',
      { label: 'Delete…', fn: async () => {
          if (!confirm(`Delete the auto-playlist "${s.name}"? Its rules go; the songs stay in your library.`)) return;
          await Smart.remove(id);
          await loadFilterLists();
          toast(`Deleted ${s.name}`);
        } },
    ];
  }

  // a collection: a saved subset a mix can be drawn from
  if (listOf && listOf.id === 'collList' && li.dataset.cid) {
    const id = li.dataset.cid, c = findCollection(id);
    if (!c) return null;
    return [
      { label: 'Open', bold: true, fn: () => openCollection(id) },
      ...sidePlayItems(`"${c.name}"`, () => ids.collection(id)),
      '-',
      curCollection === id
        ? { label: 'Mix from the full library again', fn: () => selectCollection('') }
        : { label: 'Mix only from this collection', fn: () => selectCollection(id) },
      { label: 'Rename…', fn: async () => {
          const name = (prompt('New name for this collection:', c.name) || '').trim();
          if (!name || name === c.name) return;
          if (c.missing && !confirm(`${c.missing} song${c.missing === 1 ? '' : 's'} of "${c.name}" `
            + `${c.missing === 1 ? 'is' : 'are'} no longer in your library and will not be carried into "${name}". Go on?`)) return;
          // A collection is kept under its name, so a new name is a new collection with
          // the same songs; the old one goes only after the new one is safely saved.
          const got = await ids.collection(id);
          const j = await jpost('/api/collection/save', { name, ids: got });
          await jpost('/api/collection/delete', { id });
          const fed = curCollection === id, shown = S.view === 'collection' && S._collId === id;
          if (fed) { curCollection = j.id; store.set('collection', j.id); }
          await loadCollections();
          if (shown) openCollection(j.id);
          toast(`Renamed to "${name}"`);
        } },
      '-',
      { label: 'Remove this collection…', tip: 'The collection goes; the songs stay in your library',
        fn: () => deleteCollection(id) },
    ];
  }

  // a playlist on the Plex server
  if (listOf && listOf.id === 'plxList' && li.dataset.plex) {
    const key = li.dataset.plex, p = S.plexLists.find(x => x.key === key);
    if (!p) return null;
    const sel = selectedIds();
    const why = p.smart ? 'Plex builds this playlist from a rule, so it cannot be changed here' : '';
    return [
      { label: 'Open', bold: true, fn: () => showPlexList(key) },
      ...sidePlayItems(`"${p.title}"`, () => ids.plex(key)),
      '-',
      { label: sel.length ? `Add the ${sel.length} selected song${sel.length === 1 ? '' : 's'} to it` : 'Add the selected songs to it',
        off: p.smart || !sel.length, tip: why || 'Select songs in the list first', fn: () => plexAdd(key, sel) },
      { label: 'Rename…', off: p.smart, tip: why, fn: async () => { await showPlexList(key); await plexRename(); } },
      { label: 'Delete from Plex…', off: p.smart, tip: why, fn: async () => { await showPlexList(key); await plexDelete(); } },
      '-',
      { label: 'Refresh from Plex', fn: loadPlexLists },
    ];
  }

  // a folder of the library
  if (listOf && listOf.id === 'folderTree' && li.dataset.path != null) {
    const path = li.dataset.path;
    const shown = path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || path;
    return [
      { label: 'Show its songs', bold: true, fn: () => openFolder(path) },
      { label: li._kids ? 'Hide its subfolders' : 'Show its subfolders', fn: () => toggleFolderChildren(li) },
      ...sidePlayItems(`the folder ${shown}`, () => ids.folder(path)),
      '-',
      { label: 'Open in Explorer', pc: true, fn: () => sideOpenLocation('folder', path) },
    ];
  }

  // a smart view
  if (li.dataset.smart) {
    const view = li.dataset.smart, label = SMART_LABELS[view];
    const fresh = async () => {
      try { S.stats = await jget('/api/lib/stats'); paintStats(S.stats); } catch {}
      if (S.view === 'library' && S.smart === view) loadLibrary(false);
    };
    if (view === 'missing') return [
      { label: 'Open', bold: true, fn: () => loadSmart(view) },
      { label: 'Refresh the count', fn: fresh },
      '-',
      { label: 'Look for the files again', pc: true, off: $('btnVerify').disabled,
        tip: 'Check every song of the library is still where it was. Reads only; nothing is moved or removed',
        fn: () => { loadSmart(view); return startVerify(); } },
    ];
    return [
      { label: 'Open', bold: true, fn: () => loadSmart(view) },
      ...sidePlayItems(label, () => ids.smart(view)),
      '-',
      { label: 'Refresh', fn: fresh },
    ];
  }

  // the top items
  const view = li.dataset.view;
  if (view === 'library') return [
    { label: 'Open', bold: true, fn: () => { S.smart = ''; S.folder = null; return loadLibrary(true); } },
    { label: 'Show as a list', off: S.viewMode !== 'grid', fn: () => setViewMode('list') },
    { label: 'Show as album covers', off: S.viewMode === 'grid', fn: () => setViewMode('grid') },
    '-',
    { label: 'Read the library again', pc: true, off: $('reloadNow').disabled,
      tip: 'Load the library afresh, so songs added by a scan show up. The same as Reload in Preferences',
      fn: startReload },
  ];
  if (view === 'nowplaying') {
    const n = Player.q.filter(i => i >= 0).length;
    return [
      { label: 'Open', bold: true, fn: showNowPlaying },
      '-',
      { label: 'Shuffle what is left', off: n < 2, fn: () => $('qShuffle').click() },
      { label: 'Save the queue as a new playlist…', off: !n || !plDir,
        fn: async () => { await showNowPlaying(); if ($('saveNewBox').hidden) openSaveNew(); } },
      '-',
      { label: 'Clear the queue', off: !n, fn: () => $('qClear').click() },
    ];
  }
  if (view === 'mix') {
    const none = !S.mix.length;
    return [
      { label: 'Open', bold: true, fn: showMix },
      { label: 'Play', off: none, fn: () => Player.playList(keepIds(S.mix, S.outside), 0) },
      '-',
      { label: 'Save as a new playlist…', off: none || !plDir,
        fn: async () => { await showMix(); if ($('saveNewBox').hidden) openSaveNew(); } },
      { label: 'Send to Plex', off: none || !plexOn,
        tip: plexOn ? '' : 'Plex is not set up: Preferences, Plex', fn: async () => { await showMix(); return sendPlexNow(); } },
      '-',
      { label: 'Show the magic', off: none, fn: showMagic },
    ];
  }
  if (view === 'magic') return [{ label: 'Open', bold: true, fn: showMagic }];
  if (view === 'failures') return [
    { label: 'Open', bold: true, fn: showFailures },
    { label: 'Refresh the count', fn: async () => {
        try { S.stats = await jget('/api/lib/stats'); paintStats(S.stats); } catch {}
        if (S.view === 'failures') showFailures();
      } },
  ];
  if (view === 'diagnostics') return [{ label: 'Open', bold: true, fn: showDiagnostics }];
  return paneMenu();
}

function initSideMenus() {
  const left = $('left'); if (!left) return;
  const m = document.createElement('ul');
  m.id = 'sideMenu'; m.className = 'ctxmenu'; m.hidden = true; m.tabIndex = -1;
  m.setAttribute('role', 'menu');
  document.body.appendChild(m);
  let items = [], on = null, byKeys = false;

  closeSideMenu = () => {
    if (m.hidden) return;
    m.hidden = true;
    if (on) { on.classList.remove('ctxOn'); if (byKeys && on.isConnected) on.focus({ preventScroll: true }); }
    on = null; byKeys = false;
  };
  const openAt = (list, x, y, li, keys) => {
    closeSideMenu();
    $('ctx').hidden = true; $('colMenu').hidden = true;
    items = menuShown(list);
    if (!items.length) return;
    m.innerHTML = menuHtml(items);
    on = li; byKeys = keys;
    if (on) on.classList.add('ctxOn');
    placeFloating(m, x, y);
    if (keys) { m.focus({ preventScroll: true }); step(1); }
  };
  const live = () => [...m.querySelectorAll('li[data-k]:not(.off)')];
  const step = d => {
    const l = live(); if (!l.length) return;
    const at = l.findIndex(x => x.classList.contains('kb'));
    l.forEach(x => x.classList.remove('kb'));
    const nx = l[(at < 0 ? (d > 0 ? 0 : l.length - 1) : (at + d + l.length) % l.length)];
    nx.classList.add('kb'); nx.scrollIntoView({ block: 'nearest' });
  };
  const run = li => {
    if (!li || li.classList.contains('off')) return;
    const it = items[+li.dataset.k];
    closeSideMenu();
    // after this click has finished, so the window's own "click elsewhere closes it"
    // handlers do not shut what the item is about to open
    setTimeout(async () => {
      try { await it.fn(); } catch (e) { toast(e.message, true); }
    }, 0);
  };
  m.addEventListener('click', e => run(e.target.closest('li[data-k]')));
  m.addEventListener('contextmenu', e => e.preventDefault());
  m.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') step(1);
    else if (e.key === 'ArrowUp') step(-1);
    else if (e.key === 'Enter' || e.key === ' ') run(m.querySelector('li.kb'));
    else if (e.key === 'Escape' || e.key === 'Tab') closeSideMenu();
    else return;
    e.preventDefault(); e.stopPropagation();
  });

  // A click on an item makes it the one the Menu key and Shift+F10 act on.
  left.addEventListener('mousedown', e => {
    const li = e.target.closest('li');
    if (!li || e.target.closest('input')) return;
    li.tabIndex = -1;
    if (e.button === 2) li.focus({ preventScroll: true });
  });
  left.addEventListener('click', e => {
    const li = e.target.closest('li');
    if (li && li.isConnected && !e.target.closest('input')) { li.tabIndex = -1; li.focus({ preventScroll: true }); }
  });
  left.addEventListener('contextmenu', e => {
    if (e.target.closest('input')) return;          // the find box keeps its own Copy and Paste
    e.preventDefault();
    const li = e.target.closest('li');
    const list = sideMenuFor(li);
    if (!list) return;
    const keys = e.button !== 2;                    // the Menu key or Shift+F10, not the mouse
    let x = e.clientX, y = e.clientY;
    if (keys && li) { const r = li.getBoundingClientRect(); x = r.left + 28; y = r.bottom - 2; }
    openAt(list, x, y, li, keys);
  });
}

/* ------------------------------------------------------------------ boot (called by boot.js) */

/* Fetch that tolerates a server still coming up. The window can be on screen
   before the library finishes loading, so a refused connection early in boot is
   normal, not fatal — retry with backoff instead of killing the UI. */
async function jgetReady(url, { tries = 40, delay = 250, maxDelay = 1500 } = {}) {
  let last;
  for (let n = 0; n < tries; n++) {
    try { return await jget(url); }
    catch (e) {
      last = e;
      await new Promise(r => setTimeout(r, Math.min(delay * Math.pow(1.3, n), maxDelay)));
    }
  }
  throw last;
}

/* Never throws. Returns {ok, error} so boot.js can bring the rest of the UI up
   regardless. Each section below degrades on its own: a dead playlist folder
   must not cost you the library, and neither must cost you the player. */
async function initCore() {
  try { renderHead(); bindSliders(); bindEvents(); bindRecipeEvents(); renderAzBar(); }
  catch (e) { console.error('[core] chrome', e); }

  // Where the window was at the last close. Read here, at the very start, and put back
  // by restorePlace() once everything else is up. Until then nothing is written over it.
  S.booting = true;
  _savedPlace = { mix: store.get('lastMix', null), view: store.get('lastView', null),
                  scroll: store.get('lastScroll', 0) };

  try {
    S.stats = await jgetReady('/api/lib/stats');
  } catch (e) {
    toast('Cannot reach server: ' + e.message, true);
    return { ok: false, error: e.message };
  }

  try { addEarfeelCols(S.stats.earfeel); renderHead(); }
  catch (e) { console.error('[core] Earfeel columns', e); }
  try { paintFilter(); paintDescribe(); }
  catch (e) { console.error('[core] the mix filter fields', e); }

  try {
    const s = S.stats;
    paintEngineName(s);
    $('mipControls').hidden = s.engine !== 'musicip';
    $('v2Controls').hidden = s.engine === 'musicip';
    $('btnPlex').disabled = !s.plex;
    if (!$('sendBar').hidden) paintSendBar(true);
    paintStats(s);
  } catch (e) { console.error('[core] header', e); }

  // Recipes load before the flavor dispatch (the applied default writes the dials the
  // dispatch then reflects), isolated like every other section: a failed
  // /api/recipe/list costs the recipe select, never the library or the player.
  try { await initRecipes(); }
  catch (e) { console.error('[core] recipes', e); }

  // Collections and the fit line, isolated the same way: a failed
  // /api/collection/list costs the chooser, never the library or the player.
  try { await initCollections(); }
  catch (e) { console.error('[core] collections', e); }

  // #flavor and #copyLayout start from the SAVED settings now (contract F1/F3) --
  // this replaces the localStorage-only flavor restore that used to run inline in
  // studio.html before this script loaded. Read here, before the dispatch below, so
  // showRoot() shows the real starting value on first paint instead of flashing
  // whatever the <select> markup defaults to.
  try {
    const st = await jget('/api/settings');
    const sv = (st && st.settings) || {};
    if (['unc', 'local', 'plex'].includes(sv.path_flavor)) $('flavor').value = sv.path_flavor;
    if (['flat', 'tree'].includes(sv.copy_layout)) $('copyLayout').value = sv.copy_layout;
    savedFlavor = $('flavor').value;   // what is on disk, so the change handler below
                                       // can tell a real choice from this boot restore
  } catch (e) { console.error('[core] settings (flavor/copyLayout)', e); }

  try { $('flavor').dispatchEvent(new Event('change')); }
  catch (e) { console.error('[core] flavor', e); }

  // Playlists live in a folder that may be a network drive (M:) — slow or gone.
  // Isolated: losing the playlist tree must never cost the library or the player.
  let softFail = null;
  try { await loadPlaylists(); }
  catch (e) {
    console.error('[core] playlists', e);
    softFail = 'playlist folder unavailable';
    try { $('exportDir').textContent = 'Playlist folder unavailable'; } catch {}
  }

  try { await loadLibrary(true); }
  catch (e) {
    console.error('[core] library', e);
    softFail = 'library view failed to load';
  }

  // Plex is a server on the network: slow or off must never cost the window, so this is
  // not awaited.
  loadPlexLists().catch(e => console.error('[core] plex playlists', e));

  return softFail ? { ok: false, error: softFail } : { ok: true };
}
