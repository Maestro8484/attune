"""The hybrid ("pro") mixing engine — Attune's best, and the default when neural
embeddings are present.

It blends a music-trained CLAP embedding (the "ears") with a z-scored librosa timbre
vector and light rules:

  score(track) =  w_clap  * cosine(CLAP)
                + w_lib   * cosine(z-scored librosa 79-dim)   # the "lib" timbre term
                + w_genre * genre-tag Jaccard(seed)
                - w_bpm   * |tempo gap| / 40                    # linear (see below)
                - w_era   * |year gap| / 25
                + w_key   * key_compatibility(seed)            # OFF by default

This is **V2**, the recipe that came out ahead of genuine MusicIP in a five-seed, partly
blind A/B/C/V2/V3 listening test (human_ratings.md, in the private MusicIP research
folder, not in this repository; docs/ENGINES.md has the public account). Notes from that result:
  * the librosa "lib" term stays — dropping it (the V3/V4 lineage) lost by ear;
  * the key term is OFF by default: it lost by ear, and its _key_compat was reversed
    until fixed. It's available (set "key">0) now that the formula is correct;
  * tempo is a LINEAR gap, not octave-folded — folding is an un-eared idea kept out of
    the shipped default (the folded form lives in coherence.py's offline metric).

Default weights = V2 (see DEFAULT_WEIGHTS); override via data/engine_v2.json or the
constructor. Requires a `clap` table (see embed.py) and, for the lib term, librosa
features (scan.py analyze); with lib active the pool is the clap∩librosa intersection.
If CLAP is absent, use the librosa engine in mixer.py.
"""
from __future__ import annotations
import copy, os, json, re, sqlite3, pathlib, threading
from concurrent.futures import ThreadPoolExecutor
import numpy as np

# V2 — the recipe that came out ahead in the partly blind listening test (human_ratings.md,
# in the private MusicIP research folder, not in this repository).
# CLAP ears + librosa 'lib' timbre + genre + linear tempo + era. NO key term by default:
# the key idea was sound but lost by ear (and its code was reversed until fixed). The key
# term remains available (set "key">0) now that _key_compat is correct, but ships off.
DEFAULT_WEIGHTS = {"clap": 1.0, "lib": 0.4, "genre": 0.3, "bpm": 0.3, "era": 0.1, "key": 0.0,
                   "earfeel": 0.0, "loud": 0.0}

# The loudness ingredient (2026-10-06, TODO.md row 65): how near a candidate's measured loudness
# sits to the seed's, as integrated LUFS (EBU R128) from the library's add-on `loudness` table
# (tools/loudness_scan.py). The same shape as the year term: the gap in LU over LOUD_SCALE,
# subtracted, 0.5 when either song has no measurement. Off (weight 0) in every profile; it acts
# only in a library that holds the table. With the scale at 10 LU an unknown side counts as a
# 5 LU gap; on the z scale the scale itself cancels and only that 5 LU matters.
LOUD_SCALE = 10.0

# Scoring switches (2026-10-01). ALL OFF BY DEFAULT: with fusion "raw", clap_space "raw"
# and the Earfeel weight at 0, _score() runs the V2 code it always ran and the byte-identical
# regression gate holds it there. None of them becomes a default on a number (LAW 1); each
# waits on a blind listening test.
#
#   fusion      how the ingredients are put on one scale before their weights apply.
#               "raw"  add the raw numbers (V2 as eared).
#               "z"    each ingredient as distance from its own library average, in units
#                      of its own spread, for this seed.
#               "rank" each ingredient as its percentile in the library for this seed, so a
#                      weight is a share of say rather than a multiplier on whatever range
#                      the raw number happens to have. This is the search-engine practice
#                      of normalizing scores before combining them (CombSUM score fusion).
#   clap_space  which form of the stored fingerprint the clap term compares.
#               "raw"       the stored vectors.
#               "centered"  the library's average fingerprint subtracted, length 1 again.
#               "abtt1..3"  centered, then the 1 to 3 strongest shared directions removed
#                           ("all-but-the-top", Mu and Viswanath 2018).
#               Computed in memory at load from the stored vectors; nothing is written.
#   earfeel     weight of the Earfeel-closeness ingredient: how near a candidate's Earfeel
#               scores sit to the seed's. Earfeel is the owner's name (2026-10-01) for the
#               framework of sound sensations a song is measured on, never to be read as
#               genre. Its five units, each a two-ended scale:
#                   Pulse  still to driving          Glow   somber to bright
#                   Heat   cool to fiery             Voice  wordless to sung
#                   Grain  circuit to wood
#               The scores come from the stored fingerprints and a small file of text
#               directions, models/earfeel.json; see _load_earfeel(). That file is made
#               for the fingerprint model's trained weights and ships only with them.
#   family_credit  the genre ingredient in two tiers. 0 (the default) is the genre term as it
#               always was: shared tags over all tags. Above 0, two songs that share a broad
#               family (Punk and Grunge are both Rock) get that share of the credit the
#               tags left unclaimed:
#                   tags + family_credit * (1 - tags)      when they share a family
#                   tags                                   when they do not
#               so the same value still scores 1, no shared family still scores what the
#               tags alone give, a family-only match scores exactly family_credit, and a
#               song that shares a tag never scores below one that shares only the family.
#               A song in two families (a hybrid such as Punk with a Hip Hop style) shares a
#               family with either. The families come from the genre_family table
#               (src/enrich.py); a library without it has none and the term is unchanged
#               whatever this is set to.
#   clap_space also takes "head": the fingerprint through a small trained head,
#               models/sound_head.npz, two layers that reshape the 512 numbers into 256 so
#               that songs by artists listeners play together sit closer. Made for
#               fingerprints from the model's trained weights. See _apply_head().
FUSIONS = ("raw", "z", "rank")
CLAP_SPACES = ("raw", "centered", "abtt1", "abtt2", "abtt3", "head")
EARFEEL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models",
                         "earfeel.json")
HEAD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models",
                         "sound_head.npz")
# The MusicIP-taught head (2026-10-06, TODO.md row 62): the same two-layer shape as the sound
# head, taught instead by MusicIP Mixer's own lists, pulled through its local API for every
# song it knows at the owner's setting (style 5, variety 0). The trainer is
# eval/train_musicip_head.py; the file carries what taught it in its `taught_by` field.
MUSICIP_HEAD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models",
                                 "musicip_head.npz")

# THE SOUND PROFILE (2026-10-01). The configuration a library gets when its fingerprints were
# made with the fingerprint model's TRAINED weights. A library says so itself, in its meta
# table: clap_weights = TRAINED_CLAP_WEIGHTS. A library that does not say so scores as V2,
# exactly as before, and the byte-identical regression gate holds it there.
#
# It was chosen on offline evidence in place of a listening test, on the owner's ruling for
# that task: 158 versions scored on which artists real listeners play together and on the
# catalog's styles, artists held out of everything trained, weights picked on one half of the
# seeds and reported on the other. The table, the rule that picked these numbers and where
# the evidence is thin: audit-sonic/sound_lab_results.txt in the development workspace.
#
#   fingerprint  through the trained head ("head"), weight 1
#   genre        the shared-tag match, 0.2
#   year         1.5
#   Earfeel      0.25
#   artist       0.12, how often listeners play the two artists together; it acts only in a
#                library that holds the artist_similarity table
#   descriptors and tempo get no weight: on this evidence they added nothing once the
#   fingerprint came from trained weights
#   scale        "z": each ingredient as distance from its own average in units of its own
#                spread. Of the four scales tried it scored best, the rank scale worst.
TRAINED_CLAP_WEIGHTS = "music_audioset_epoch_15_esc_90.14"
SOUND_PROFILE = {
    "weights": {"clap": 1.0, "lib": 0.0, "genre": 0.2, "bpm": 0.0, "era": 1.5, "key": 0.0,
                "earfeel": 0.25, "artist": 0.12, "loud": 0.0},
    "fusion": "z", "clap_space": "head", "family_credit": 0.0,
}
# THE MUSICIP PROFILE (2026-10-06, TODO.md row 62). The fingerprint through the MusicIP-taught
# head, nothing else: MusicIP Mixer ranks by its own similarity function alone (genre is a
# pre-filter there, never a term; measured July 2026), so the head that imitates it is the whole
# recipe. On the z scale so the fit line means the same share of a twin's score as the other
# profiles. Chosen by agreement with MusicIP's own lists on seeds it was never taught, on the
# owner's ruling for that one task (his words: "make my ears secondary to the musicIP product");
# the measurement, its ceiling and the pool: ISSUES.md row 100 and
# audit-sonic/musicip_agreement.json in the development workspace. NEVER the default: a
# trained-weight library still gets the sound profile unless the profile is asked for by name
# (the app's --profile flag). Whether it becomes the default is the owner's call, by ear.
MUSICIP_PROFILE = {
    "weights": {"clap": 1.0, "lib": 0.0, "genre": 0.0, "bpm": 0.0, "era": 0.0, "key": 0.0,
                "earfeel": 0.0, "artist": 0.0, "loud": 0.0},
    "fusion": "z", "clap_space": "head", "family_credit": 0.0,
}
PROFILES = ("v2", "sound", "musicip")

# The fit line: the count becomes a MAXIMUM, not a quota, when a walk is given `min_fit`.
# Both values are PROVISIONAL starting points (LAW 1: where "fits" ends is judged by ear,
# never by a retrieval number). They are NOT tuned. They are applied on top of the scores
# above, which are computed exactly as before.
#
#   FIT_LINE_DEFAULT  applies to the weighted walks (mix, radio): fit is the candidate's
#                     score divided by the seed's own score against itself, so 1.0 is a
#                     perfect twin under the active weights and the line means the same
#                     thing under every recipe. 0.70 is a starting point placed inside
#                     the range the scores actually occupy (measured 2026-09-30, see
#                     audit-collections/harness/score_shape.txt), so the switch does
#                     something on day one. It is NOT justified by that measurement or
#                     by any rank or retrieval figure: whether 0.70 is where "fits"
#                     ends is a listening decision, and the listening set is staged.
#   CLAP_LINE_DEFAULT applies to the CLAP-only walks (blend, steering, adventure), where
#                     the number is the plain cosine. Same status: a starting point in
#                     the occupied range. The CLAP cosines of a whole library sit between
#                     about 0.88 and 1.00, so this line has little to bite on; that is a
#                     finding about the stored vectors, reported in ISSUES.md, not
#                     something this file changes.
FIT_LINE_DEFAULT = 0.70
CLAP_LINE_DEFAULT = 0.99
# The same two lines for a library whose fingerprints came from the trained weights. Fit is a
# share of the seed's own score, and both the scale and the fingerprints changed what that
# share looks like: measured 2026-10-01 on the corrected copy of the reference library (pool
# 21,101, 200 seeds), the 10th song of a typical list fits at 0.72 under the sound profile
# and 0.65 under V2, so the 0.70 line would end most lists in a handful of songs; and two
# trained-weight fingerprints almost never reach a cosine of 0.99. Each line below is placed
# where 0.70 sits under V2 on the old fingerprints: at the fit of the 100th song of a typical
# seed. Starting points with the same standing as the two above, not tuned values.
#
# FIT_LINE_SOUND was first placed (0.55) on that corrected copy, which also held catalog tags
# and artist links. Re-placed 2026-10-02 by the same rule on the reference library itself, which
# holds neither, with the head that ships (pool 21,118, 200 seeds): the 100th song fits at 0.54.
# The line is one number for every seed and seeds differ widely: on that measurement a quarter
# of seeds reach it within 10 songs. That is a property of a single line, not of where it sits.
#
# MOVED 0.54 to 0.30 on 2026-10-06, on the owner's yes ("1 yes"), placed by the same measured rule as
# the MusicIP profile's line: where a 100-song list fills for nearly every seed, as MusicIP's does.
# At 0.54, 65 of 198 held-out seeds filled 100 of 100 and the median list kept 58; at 0.30, 192 of
# 198 filled and none kept under 10 (eval/musicip_line.py --profile sound, audit-sonic/sound_line.json).
# The picks and their order do not change; only how many are kept before the floor fills in. Three
# outside judges (Last.fm, ListenBrainz links, two blind readers) ranked this profile's picks above
# MusicIP's and above the MusicIP-taught head's, so the count was the whole of what was sub-par
# (ISSUES.md row 100). The ear has still not ruled on where "fits" ends; this line says where lists fill.
FIT_LINE_SOUND = 0.30          # the sound profile
FIT_LINE_V2_TRAINED = 0.50     # the V2 recipe on trained-weight fingerprints
# The MusicIP profile's line is placed by measurement, not by the 100th-song rule: on the 198
# held-out seeds, the share of a fit band's songs that MusicIP also picked, band by band, and
# the line sits at the bottom of the last band where that share still beats what a random song
# gets (eval/musicip_line.py, 2026-10-06, the head that ships, candidates the 17,124 songs
# MusicIP knows): 0.30 to 0.35 is 1.6 times random, 0.25 to 0.30 is 0.9 times, so the fit has
# nothing left to say below 0.30. At this line every one of the 198 seeds fills 100 of 100,
# which is what MusicIP does: it has no line and fills the count asked for, for every seed it
# knows. For scale, the 100th song of a typical seed fits at 0.58 here (middle half 0.55 to
# 0.63), so the 100th-song rule would have cut a third of seeds short at 100 asked.
FIT_LINE_MUSICIP = 0.30        # the MusicIP profile: where the fit stops predicting MusicIP's picks
# CLAP_LINE_TRAINED was 0.79 from 2026-10-01, placed by the same 100th-song rule, and it kept
# 2 or 3 of 50 after one vote (ISSUES.md row 97). Re-placed 2026-10-05 BY EAR (LAW 1): a
# steered Sandstorm list (one Less Like This) was staged as four playlists at 0.79, 0.74 and
# 0.70 and the ten songs just below 0.70, down to 0.668 (audit-collections/listening-set,
# one list per line). The verdict by ear, one per list: "steer below 070 - all good,
# steer_line_070 - all good, steer_line_074 - all pretty good, steer_line_079 - all good
# really". Every song heard sat at 0.668 or above and every one sounded like the seed, so the line sits just
# under the lowest song heard. Nothing below 0.668 was heard; the line does not go lower on
# this evidence. One seed, one vote: a second seed's ear test would make it firmer.
CLAP_LINE_TRAINED = 0.66       # the CLAP-only walks on trained-weight fingerprints

# The floor under the line (2026-10-02: "the recipe shall always produce results").
# With a line on, a walk still takes at least this share of the count asked for, best
# first, and reports which of them sit past the line, so the window can mark them instead
# of showing nothing. The line still decides where "fits" ends; the floor decides that a
# mix is never empty. A caller that wants the old behaviour (an Adventure judging each
# stop on its own) passes no floor. Not a tuned value: one half, so that "count as a
# maximum" still means something and the list is never shorter than half of it.
FLOOR_SHARE = 0.5

# Relevance feedback weights (refine, adventure). Rocchio's textbook values: Manning,
# Raghavan and Schutze, Introduction to Information Retrieval, section 9.1.1, "Reasonable
# values might be alpha = 1, beta = 0.75, and gamma = 0.15", and "positive feedback also
# turns out to be much more valuable than negative feedback, and so most IR systems set
# gamma < beta". Until 2026-10-02 a dislike was subtracted at beta, five times the
# textbook gamma: on the reference library one Less Like This on a three-song Blend moved
# the query to where no song came within the sound-alike line, and kept 8 of the Blend's
# 100 songs even with the line off (ISSUES.md row 95, audit-sonic/harness/never_empty.py).
# At gamma the same vote keeps 71 of the 100 and the line still has 100 to take.
ROCCHIO_BETA = 0.75            # a liked song's pull
ROCCHIO_GAMMA = 0.15           # a disliked song's push

# Krumhansl-Schmuckler key profiles (major / minor) for key estimation from chroma.
_KRUM_MAJ = np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88])
_KRUM_MIN = np.array([6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17])


def _connect_readonly(db_path, timeout=30):
    """Open db_path strictly read-only via a file: URI (mode=ro), so this engine can
    never accidentally CREATE the DB file (e.g. a typo'd path) or write to it. Falls
    back to a plain (non-uri) connect if db_path can't be turned into a file: URI —
    e.g. it's already a "file:...?..." URI itself, or pathlib chokes on it."""
    if db_path.startswith("file:"):
        return sqlite3.connect(db_path, timeout=timeout, uri=True)
    try:
        uri = pathlib.Path(os.path.abspath(db_path)).as_uri() + "?mode=ro"
        return sqlite3.connect(uri, timeout=timeout, uri=True)
    except ValueError:
        # not representable as a URI for some reason -- fall back rather than fail
        return sqlite3.connect(db_path, timeout=timeout)


def _pct(x):
    """Each value's place in x as 0..1 (0 = lowest, 1 = highest); tied values share the
    average of the places they cover, so a column that is all one value reads 0.5
    throughout and has no say in an order."""
    x = np.asarray(x, np.float64)
    n = x.shape[0]
    if n < 2:
        return np.full(n, 0.5)
    _, inv, cnt = np.unique(x, return_inverse=True, return_counts=True)
    avg = np.cumsum(cnt) - (cnt + 1) / 2.0      # 0-based average place of each tied group
    return (avg / (n - 1))[inv]


def _tags(g):
    if not g:
        return set()
    return {t.strip().lower() for part in g.split(";") for t in part.split(",") if t.strip()}


# Values a tagger writes into GENRE that say what a song IS, not what it sounds like. "Punk; Covers"
# is a punk song that happens to be a cover; counting "covers" in the overlap halves its genre credit
# against every other punk song and pulls it toward covers of any genre. Owner ruling 2026-10-01.
# Applied only to a library that has imported the catalog tables, so a plain library scores
# exactly as V2 was eared (the regression gate) until the listening test rules on it.
THEME_TAGS = frozenset({"covers", "cover"})


def _genre_tags(genre, style=None, themes=THEME_TAGS):
    """The genre term's tag set: GENRE, plus STYLE when the catalog supplies one, minus themes."""
    return (_tags(genre) | _tags(style)) - themes


def _load_catalog(conn):
    """The additive tables src/enrich.py writes (tools/import_catalog.py, or the scan reading
    the files' own tags), read here because the app loads this file by path and it imports
    nothing from src/. Returns (ids, similar, families): ids maps path to (recording_mbid,
    [artist_mbids], original_year, style); similar maps an artist mbid to {other artist mbid:
    best score across sources}, read both ways; families maps a genre or style value,
    lowercased, to its broad family. All empty when the tables are absent, which is every
    library that never imported anything."""
    have = {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    ids, similar, families = {}, {}, {}
    if "catalog_ids" in have:
        for p, rec, arts, year, style in conn.execute(
                "SELECT path, recording_mbid, artist_mbids, original_year, style FROM catalog_ids"):
            ids[p] = (rec, [a.strip() for a in (arts or "").split(";") if a.strip()], year, style)
    if "artist_similarity" in have:
        for a, b, score in conn.execute("SELECT artist_mbid, similar_mbid, score FROM artist_similarity"):
            for x, y in ((a, b), (b, a)):
                d = similar.setdefault(x, {})
                if score > d.get(y, 0.0):
                    d[y] = score
    if "genre_family" in have:
        for value, family in conn.execute("SELECT value, family FROM genre_family"):
            if value and family:
                families[value.strip().lower()] = family.strip().lower()
    return ids, similar, families


def _fingerprint_weights(db_path):
    """What the library says made its fingerprints: the meta table's clap_weights value, or
    None when it does not say (every library written before 2026-10-01, and any database
    without a meta table)."""
    try:
        conn = _connect_readonly(db_path, timeout=30)
    except sqlite3.Error:
        return None
    try:
        row = conn.execute("SELECT value FROM meta WHERE key='clap_weights'").fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _load_loudness(db_path, paths):
    """(lufs, lra) over the pool, each an array with NaN where a song has no measurement, or
    (None, None) when the library holds no `loudness` table or no measured row in it. The
    table is tools/loudness_scan.py's add-on, outside SCHEMA_VERSION like `filestate`; its
    absence is asked about, not caught, so a table of the wrong shape still raises."""
    conn = _connect_readonly(db_path, timeout=30)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='loudness'"
                            ).fetchone():
            return None, None
        got = {p: (l, r) for p, l, r in conn.execute(
            "SELECT path, lufs, lra FROM loudness WHERE error IS NULL AND lufs IS NOT NULL")}
    finally:
        conn.close()
    if not got:
        return None, None
    rows = [got.get(p, (None, None)) for p in paths]
    lufs = np.array([np.nan if l is None else l for l, _r in rows], float)
    lra = np.array([np.nan if r is None else r for _l, r in rows], float)
    return lufs, lra


def _load_head(path=None):
    """The trained head's numbers from models/sound_head.npz, or None when the file is absent
    or not a head this engine can run. Two layers: mean (512), w1 (hidden x 512), b1, w2
    (out x hidden), b2. Stored as 16-bit floats; read back as 32-bit.

    A head may also take the 79 sound descriptors beside the fingerprint (the MusicIP-taught
    head, 2026-10-06): then the file carries lib_mu, lib_sd and lib_clip, the z-score the
    descriptors were trained with, and w1 is as wide as the fingerprint and the descriptors
    together. Those stats are the TRAINING pool's and are never recomputed from the library."""
    try:
        with np.load(path or HEAD_FILE, allow_pickle=False) as f:
            h = {k: f[k].astype(np.float32) for k in ("mean", "w1", "b1", "w2", "b2")}
            if "lib_mu" in f:
                h.update({k: f[k].astype(np.float32) for k in ("lib_mu", "lib_sd", "lib_clip")})
    except (OSError, ValueError, KeyError):
        return None
    extra = h["lib_mu"].shape[0] if "lib_mu" in h else 0
    ok = (h["w1"].ndim == 2 and h["w2"].ndim == 2 and h["mean"].ndim == 1
          and h["mean"].shape[0] + extra == h["w1"].shape[1]
          and h["b1"].shape == (h["w1"].shape[0],) and h["w2"].shape[1] == h["w1"].shape[0]
          and h["b2"].shape == (h["w2"].shape[0],)
          and (not extra or (h["lib_sd"].shape == h["lib_mu"].shape and h["lib_clip"].shape == ())))
    return h if ok else None


_HEAD_ROWS, _HEAD_THREADS = 64, 8
_SPACES_LOCK = threading.Lock()     # one fingerprint table is built at a time: see _clap_matrix


def _gelu_rows(blk):
    """The tanh form of GELU over a block of rows, written back into the block."""
    blk[:] = 0.5 * blk * (1.0 + np.tanh(0.7978845608028654 * (blk + 0.044715 * blk ** 3)))


def _apply_head(h, X, L=None):
    """Run the head over fingerprints X (rows), with numpy alone: subtract the mean the head
    was trained with, make each row length 1, one hidden layer with the tanh form of GELU,
    then the output layer, length 1 again. No model is loaded and nothing is written.

    `L`, the raw sound descriptors in the same row order, is read only by a head that takes
    them (see _load_head): z-scored with the head's own stats, clipped, and put beside the
    centered fingerprint. A row with no descriptors (all zeros) scores as the average song."""
    Xc = X.astype(np.float32) - h["mean"]
    Xc /= np.maximum(np.linalg.norm(Xc, axis=1, keepdims=True), 1e-9)
    if "lib_mu" in h:
        if L is None or L.shape != (X.shape[0], h["lib_mu"].shape[0]):
            raise ValueError("this head takes the sound descriptors beside the fingerprint, "
                             "and none of the right shape were given")
        c = float(h["lib_clip"])
        sd = np.where(h["lib_sd"] < 1e-9, 1e-9, h["lib_sd"])
        LZ = np.clip((L.astype(np.float32) - h["lib_mu"]) / sd, -c, c).astype(np.float32)
        LZ[~np.isfinite(LZ)] = 0.0
        Xc = np.hstack([Xc, LZ])
    a = Xc @ h["w1"].T
    a += h["b1"]
    del Xc
    # The curve treats every number on its own, so it is done a few rows at a time, in place,
    # on several threads: the same bits as the one whole-table line it replaces, in a third of
    # the time and without four more tables the size of `a` (2026-12-19; measured in
    # _build-log/vetting/head-probe-*.txt, held by tests/test_head_same_numbers.py). The two
    # matrix products stay whole: cut into row blocks they move the 7th decimal place.
    cuts = [a[i:i + _HEAD_ROWS] for i in range(0, a.shape[0], _HEAD_ROWS)]
    workers = min(_HEAD_THREADS, os.cpu_count() or 1, len(cuts))
    if workers > 1:
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(_gelu_rows, cuts))
    else:
        for blk in cuts:
            _gelu_rows(blk)
    y = a @ h["w2"].T + h["b2"]
    del a
    return (y / np.maximum(np.linalg.norm(y, axis=1, keepdims=True), 1e-9)).astype(np.float32)


# One recording once, without a catalog (2026-10-06, ISSUES.md row 101). A library holds the same
# song in more than one file (another album, a compilation, a live and a studio take under one
# title): on the reference library 2,759 artist-and-title names are held by 6,929 files. Two blind
# readers found the same song twice in 4 of 10 seeds' lists, and the seed's own twin as the first
# pick. The walk now blocks a candidate that carries the NAME of the seed or of a song already
# taken: the same artist and title once the title is stripped of its suffixes (live, remastered,
# alternate take, a bracketed note). The report names the reason 'duplicate', the word the window
# already has for the same song twice. A twin by FINGERPRINT (the same recording under another
# title) is left to the app's existing near-twin re-pick, the recipe switch, so there is one such
# rule, not two; TWIN_COSINE below is off, and exists for a library whose tags are too poor for
# names. Measured on 500 random seeds of the reference library, should it ever be turned on: of
# neighbour pairs at a cosine of 0.98 or more, 81 in 100 are the same artist and title; at 0.95,
# 47 in 100. The synthetic library of tests/test_collections_fit.py puts distinct songs at 0.99.
TWIN_COSINE = None
_TWIN_SUFFIX = re.compile(r"\s*-\s*(live|remaster(ed)?|mono|stereo|single version|album version|"
                          r"previously unreleased|alternate take|alt\.? take|demo|edit|radio edit|"
                          r"acoustic|instrumental|take \d+)\b.*$")
_TWIN_BRACKETS = re.compile(r"[\(\[].*?[\)\]]")
_TWIN_PLAIN = re.compile(r"[^a-z0-9]+")


def _twin_key(artist, title):
    """(artist, title) as the walk compares them: lower case, the title without a bracketed note or
    a dash suffix, punctuation collapsed. None when there is no title to compare."""
    t = (title or "").lower()
    t = _TWIN_BRACKETS.sub("", t)
    t = _TWIN_SUFFIX.sub("", t)
    t = _TWIN_PLAIN.sub(" ", t).strip()
    if not t:
        return None
    return (_TWIN_PLAIN.sub(" ", (artist or "").lower()).strip(), t)


def _key_from_chroma(chroma12):
    """(tonic 0-11, is_major) by profile correlation, or None."""
    if chroma12 is None or chroma12.std() < 1e-9:
        return None
    best = (-2.0, None)
    for rot in range(12):
        c = np.roll(chroma12, -rot)
        for prof, ismaj in ((_KRUM_MAJ, True), (_KRUM_MIN, False)):
            s = float(np.corrcoef(c, prof)[0, 1])
            if s > best[0]:
                best = (s, (rot, ismaj))
    return best[1]


def _keys_from_chroma_batch(chroma_rows):
    """Vectorized _key_from_chroma over a list of 12-dim chroma vectors (or None).

    One (N,24) Pearson matrix + argmax instead of N*24 np.corrcoef calls -- the
    per-track loop was 23s of a 26s engine load on the 21k library (90% of boot),
    for a key term that ships with weight 0.0. Identity: corr(roll(c,-rot), prof)
    == corr(c, roll(prof, rot)), so the 24 rotated/standardized profiles are
    precomputed and each track is a single dot product. Column order (rot0 maj,
    rot0 min, rot1 maj, ...) mirrors the loop's scan order, so argmax's
    first-max tie-break matches the loop's strict '>'. Parity-gated: identical
    (tonic, is_major)/None on all 21,236 prod pool tracks (2026-07-22).
    """
    n = len(chroma_rows)
    have = [i for i, c in enumerate(chroma_rows) if c is not None]
    out = [None] * n
    if not have:
        return out
    C = np.vstack([np.asarray(chroma_rows[i], np.float64) for i in have])
    std = C.std(axis=1)
    valid = std >= 1e-9
    Cz = (C - C.mean(axis=1, keepdims=True)) / np.where(std < 1e-9, 1.0, std)[:, None]
    P = np.empty((24, 12))
    for rot in range(12):
        for k, prof in enumerate((_KRUM_MAJ, _KRUM_MIN)):
            pr = np.roll(prof, rot)
            P[rot * 2 + k] = (pr - pr.mean()) / pr.std()
    col = np.argmax(Cz @ P.T, axis=1)   # /12 omitted: constant scale, same argmax
    for r, i in enumerate(have):
        if valid[r]:
            out[i] = (int(col[r] // 2), col[r] % 2 == 0)
    return out


def _key_compat(k1, k2):
    """1.0 same key; 0.8 relative maj/min or a fifth away; 0.4 two fifths; else 0. None-safe."""
    if not k1 or not k2:
        return 0.5
    (t1, m1), (t2, m2) = k1, k2
    if m1 == m2:
        if t1 == t2:
            return 1.0
        step = (t2 - t1) % 12
        return {7: 0.8, 5: 0.8, 2: 0.4, 10: 0.4}.get(step, 0.0)
    # normalize to t1=minor tonic, t2=major tonic; relative pair iff major = minor+3
    # (e.g. A-minor tonic 9 is relative of C-major tonic 0: (9+3)%12 == 0).
    if m1 and not m2:
        t1, t2 = t2, t1
    return 0.8 if (t2 == (t1 + 3) % 12) else 0.0


class HybridEngine:
    """Load once, then mix() many times. Reads tracks + clap (+ chroma from features)."""

    # feature.py stores chroma means at offsets 40:52 in the 79-dim vector
    CHROMA_SLICE = (40, 52)
    LIB_DIM = 79            # expected librosa descriptor length (see features.FEATURE_DIM)
    CLAP_DIM = 512          # laion/larger_clap_music embedding length (LAW 2: never swapped).
                            # Only used to shape an EMPTY pool's matrix -- a pool with any
                            # track at all takes its width from the stored vectors, so this
                            # constant can never silently reshape real data.
    # features.py's FEATURE_GROUPS['texture'] = (71, 78), ordered centroid/bandwidth/
    # rolloff/zcr/rms_mean/rms_std/flatness -> rms_mean (loudness) is offset 71+4 = 75.
    # This is radio_next()'s energy-arc axis: measured as one of MusicIP's most
    # strongly-held corridor axes (ratio 0.563 vs a matched-CLAP-distance control,
    # second only to brightness/texture). Recorded in TEACHER_MECHANICS.md B.3, in
    # the private MusicIP research folder, not in this repository.
    RMS_MEAN_INDEX = 75

    # radio_next() energy-arc tuning (see that method's docstring for the corridor math).
    # Measured empirically against the prod-sized library (_scratch-journey, 21,236 tracks,
    # seed pool idx 100, variety=3, n=20): period=20/sigma=0.35 gives rise/fall/wave
    # Spearman rho vs. the target curve of 0.82 / -0.85 / 0.87, and holds a 'flat' pull
    # to a mean |deviation| of 0.25 (population std=1) from the seed's own energy --
    # period=40/sigma=0.8 only reached rho=0.41 for rise (too loose a corridor, and too
    # long a period to show a clear trend within one n=20 batch).
    ARC_PERIOD = 20         # tracks per full rise/fall/wave cycle
    ARC_SIGMA = 0.35        # corridor width, in z units of the arc's axis (std=1 population):
                            # rms_mean as tuned above, or LUFS where the library has the
                            # loudness table (energy_axis; about 1.4 LU on the real library).
                            # Measured 2026-10-06, 200 seeds, variety 3, n 20, judged in LUFS:
                            # flat keeps 88% within 2 LU of the seed (RMS 70%); rise/fall/wave
                            # track their target at 0.89/0.88/0.91 (RMS 0.77/0.73/0.81).

    def __init__(self, db_path, weights=None, fusion=None, clap_space=None, earfeel_file=None,
                 catalog=True, family_credit=None, profile=None, head_file=None):
        """`catalog=False` ignores the catalog tables (src/enrich.py) even when present: the
        A side of an ear test. The optional `artist` weight (not in DEFAULT_WEIGHTS, so 0
        unless the sound profile, engine_v2.json or the caller sets it) adds how often
        listeners play the two artists together, 0 to 1, from the artist_similarity table.

        `profile` picks the starting configuration: "v2" (the shipped recipe) or "sound"
        (SOUND_PROFILE above). Left as None the library decides: "sound" when it says its
        fingerprints came from the trained weights AND the head file is there to run, else
        "v2". The eval tools pass "v2" so their named versions always start from V2."""
        if profile is not None and profile not in PROFILES:
            raise ValueError(f"profile must be one of {PROFILES}, not {profile!r}")
        self.trained_fingerprints = _fingerprint_weights(db_path) == TRAINED_CLAP_WEIGHTS
        if profile == "musicip":
            # Asked for by name, never chosen for a library. Its head was taught on fingerprints
            # from the trained weights; on the earlier kind it would return lists nobody can
            # vouch for, so it refuses rather than runs (the learned engine's own rule).
            if not self.trained_fingerprints:
                raise ValueError(
                    "profile 'musicip' needs fingerprints made with the fingerprint model's "
                    "trained weights; this library's fingerprints are the earlier kind")
            head_file = head_file or MUSICIP_HEAD_FILE
        self._head_file = head_file
        self._head = _load_head(head_file)
        if profile == "musicip" and self._head is None:
            raise ValueError(f"profile 'musicip' needs its head file, {head_file}")
        if profile is None:
            profile = "sound" if self.trained_fingerprints and self._head is not None else "v2"
        self.profile = profile
        # where the app's fit switch draws its line for this library (see FIT_LINE_DEFAULT)
        self.fit_line = (FIT_LINE_SOUND if profile == "sound"
                         else FIT_LINE_MUSICIP if profile == "musicip"
                         else FIT_LINE_V2_TRAINED if self.trained_fingerprints else FIT_LINE_DEFAULT)
        self.clap_line = CLAP_LINE_TRAINED if self.trained_fingerprints else CLAP_LINE_DEFAULT
        self.w = dict(DEFAULT_WEIGHTS)
        self.fusion, self.clap_space = "raw", "raw"
        self.family_credit = 0.0
        if profile in ("sound", "musicip"):
            chosen = SOUND_PROFILE if profile == "sound" else MUSICIP_PROFILE
            self.w.update(chosen["weights"])
            self.fusion, self.clap_space = chosen["fusion"], chosen["clap_space"]
            self.family_credit = chosen["family_credit"]
        cfg = os.path.join(os.path.dirname(db_path), "engine_v2.json")
        if os.path.exists(cfg):
            try:
                saved = json.load(open(cfg))
                # A saved file is for the profile it names; one that names none was written
                # for V2 and leaves the sound profile alone.
                if saved.get("profile", "v2") != profile:
                    saved = {}
                self.w.update(saved.get("best_weights", {}))
                # the scoring switches ride the same file as the weights; a value this
                # engine does not know is ignored rather than trusted
                sc = saved.get("scoring", {})
                if sc.get("fusion") in FUSIONS:
                    self.fusion = sc["fusion"]
                if sc.get("clap_space") in CLAP_SPACES:
                    self.clap_space = sc["clap_space"]
                fc = sc.get("family_credit")
                if isinstance(fc, (int, float)) and not isinstance(fc, bool) and 0.0 <= fc <= 1.0:
                    self.family_credit = float(fc)
            except Exception:
                pass
        if weights:
            self.w.update(weights)
        if fusion is not None:
            self.fusion = fusion
        if clap_space is not None:
            self.clap_space = clap_space
        if family_credit is not None:
            self.family_credit = float(family_credit)
        if not 0.0 <= self.family_credit <= 1.0:
            raise ValueError(f"family_credit must be between 0 and 1, not {self.family_credit!r}")
        if self.fusion not in FUSIONS:
            raise ValueError(f"fusion must be one of {FUSIONS}, not {self.fusion!r}")
        if self.clap_space not in CLAP_SPACES:
            raise ValueError(f"clap_space must be one of {CLAP_SPACES}, not {self.clap_space!r}")

        conn = _connect_readonly(db_path, timeout=30)
        conn.execute("PRAGMA busy_timeout=15000")
        meta = {p: (a, t, al, g, y) for p, a, t, al, g, y in
                conn.execute("SELECT path,artist,album,title,genre,year FROM tracks")}
        # librosa 79-dim features: full vector (V2 'lib' term), chroma slice (key), tempo.
        a0, b0 = self.CHROMA_SLICE
        lib_vec, chroma, tempo = {}, {}, {}
        try:
            for p, blob, dim, tp in conn.execute(
                    "SELECT path,vec,dim,tempo FROM features WHERE vec IS NOT NULL"):
                v = np.frombuffer(blob, np.float32)
                # only the expected 79-dim descriptor: a stray dim (e.g. a 143-dim
                # experiment row) would break np.vstack, and a non-finite value would
                # poison the z-score stats and NaN out every lib score.
                if dim == self.LIB_DIM and v.shape[0] == dim and np.isfinite(v).all():
                    v = v.astype(np.float64)
                    lib_vec[p] = v
                    chroma[p] = v[a0:b0]
                if tp:
                    tempo[p] = tp
        except sqlite3.OperationalError:
            pass
        try:
            for p, tp in conn.execute("SELECT path,tempo FROM features WHERE tempo IS NOT NULL"):
                tempo.setdefault(p, tp)
        except sqlite3.OperationalError:
            pass
        # CLAP vectors. AN EMPTY POOL IS A NORMAL STATE, not an error: a brand-new
        # install has a database with no `clap` table at all until the first scan
        # reaches its embed stage. This used to SystemExit, which is what made the app
        # unopenable on a machine that had never analyzed anything.
        #
        # THE MISSING TABLE IS ASKED ABOUT, NOT CAUGHT. A bare `except
        # sqlite3.OperationalError` around the read would also swallow "no such column:
        # vec" on a clap table of the wrong shape, and turn a real fault on a real
        # library into a silent empty pool -- the loud-failure-to-quiet-wrong-answer
        # trade this project refuses. Asking sqlite_master separates "nothing embedded
        # yet", which is normal, from "this table is wrong", which is not and still
        # raises. (Raised by the Codex audit of this change, 2026-09-20.)
        clap = {}
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='clap'"
                        ).fetchone():
            for p, dim, blob in conn.execute("SELECT path,dim,vec FROM clap WHERE vec IS NOT NULL"):
                v = np.frombuffer(blob, np.float32)
                if v.shape[0] == dim:
                    clap[p] = v
        cat_ids, cat_similar, cat_families = _load_catalog(conn) if catalog else ({}, {}, {})
        conn.close()   # all reads done at load; don't leak the handle / WAL reader

        # z-score + L2-normalize the librosa matrix over ALL analyzed tracks, exactly as the
        # V2 tuner did, so the 'lib' cosine is comparable across dimensions.
        self.use_lib = bool(self.w.get("lib")) and len(lib_vec) > 0
        libN = {}
        if self.use_lib:
            lp = list(lib_vec)
            LZ = np.vstack([lib_vec[p] for p in lp])
            mu, sd = LZ.mean(0), LZ.std(0); sd[sd < 1e-9] = 1e-9
            LZ = (LZ - mu) / sd
            nrm = np.linalg.norm(LZ, axis=1, keepdims=True); nrm[nrm < 1e-9] = 1e-9
            LZ = LZ / nrm
            libN = {p: LZ[i] for i, p in enumerate(lp)}

        # engine pool: CLAP tracks; when the lib term is active, restrict to the
        # clap∩librosa joint pool exactly as V2 did (no librosa => can't score lib).
        paths = [p for p in clap if p in libN] if self.use_lib else list(clap)
        # Verified-missing files leave the pool (ruling C6, 2026-08-04): a row whose
        # audio is gone can only ever serve dead picks. `filestate` is libverify.py's
        # additive table -- absent (older DB) means no exclusions; relinking or a
        # fresh verify clears the flag and the next reload restores the track.
        # Fresh handle on purpose: `conn` above is already closed by here.
        fs_conn = _connect_readonly(db_path, timeout=30)
        try:
            gone = {p for (p,) in fs_conn.execute(
                "SELECT path FROM filestate WHERE missing=1")}
        except sqlite3.OperationalError:
            gone = set()          # no filestate table in this DB
        finally:
            fs_conn.close()
        if gone:
            n0 = len(paths)
            paths = [p for p in paths if p not in gone]
            if n0 != len(paths):
                print(f"pool: excluded {n0 - len(paths)} verified-missing file(s)")
        if not paths:
            # Empty pool: name WHICH empty state this is, once, and carry on. Nothing is
            # mixable until a scan runs, every route answers emptily rather than failing,
            # and the first-run wizard is the whole point of the window being open.
            #
            # Saying which one matters. "No music at all" and "music imported but never
            # embedded" look identical from outside -- both are a window with nothing in
            # it -- and they need completely different things done about them. This used
            # to be a SystemExit that took the whole app down with one message covering
            # all three.
            if not meta:
                print("pool: 0 tracks — the library is empty, nothing scanned yet")
            elif not clap:
                print(f"pool: 0 tracks — {len(meta)} in the library, none embedded yet. "
                      f"Run the scan again to finish its last stage.")
            else:
                print(f"pool: 0 tracks — {len(meta)} in the library, but none has both an "
                      f"embedding and an analysis. See Library, Not Mixable.")

        self.paths = paths
        self._all_clap = set(clap)                     # every CLAP-known path (superset of pool)
        # np.vstack refuses an empty list, so an empty pool gets explicitly-shaped
        # zero-row matrices instead. Shape, not just emptiness, matters: code downstream
        # reads .shape[1].
        self.X = (np.vstack([clap[p] for p in paths]) if paths
                  else np.zeros((0, self.CLAP_DIM), np.float32))   # L2-normalized already
        self.L = None
        if self.use_lib:
            self.L = (np.vstack([libN[p] for p in paths]) if paths
                      else np.zeros((0, self.LIB_DIM), np.float64))
        # The raw descriptors of every pool song, for a head that takes them beside the
        # fingerprint (see _apply_head); zeros where a song has none. Kept whatever the lib
        # weight is: the sound profile scores with lib at 0 and the MusicIP-taught head still
        # reads them.
        self._lib_raw = np.zeros((len(paths), self.LIB_DIM), np.float32)
        for i, p in enumerate(paths):
            v = lib_vec.get(p)
            if v is not None:
                self._lib_raw[i] = v
        self.idx = {p: i for i, p in enumerate(paths)}
        self.artist = [meta.get(p, (None,)*5)[0] for p in paths]
        # the name the twin block compares (see TWIN_COSINE); None where a song has no title
        self.twin = [_twin_key(meta.get(p, (None,)*5)[0], meta.get(p, (None,)*5)[2]) for p in paths]
        # Catalog fields per pool track (None where the library has no catalog row): STYLE joins
        # the genre tags, the original release year replaces the file's year in the era term,
        # and the recording id stops a walk taking one recording twice. "covers" leaves the
        # genre tags only when the catalog is loaded (see THEME_TAGS).
        cat = [cat_ids.get(p) for p in paths]
        themes = THEME_TAGS if cat_ids else frozenset()
        self.genre_tags = [_genre_tags(meta.get(p, (None,)*5)[3], c[3] if c else None, themes)
                           for p, c in zip(paths, cat)]
        # The broad families of each song's genre tags, for the two-tier genre term; None when
        # the library has no genre_family table, and unused while family_credit is 0.
        self.genre_fams = ([{cat_families[t] for t in ts if t in cat_families}
                            for ts in self.genre_tags] if cat_families else None)
        self.year = np.array([(c[2] if c and c[2] else None) or meta.get(p, (None,)*5)[4] or 0
                              for p, c in zip(paths, cat)], float)
        self.recording = [c[0] if c else None for c in cat]
        self.artist_ids = [c[1] if c else [] for c in cat]
        self.similar = cat_similar
        # For the listening test's key: the catalog rules (covers out, STYLE in, original
        # year, one recording once) ran. A family table alone runs none of them, and the
        # key records family_credit on its own.
        self.catalog_loaded = bool(cat_ids or cat_similar)
        self.bpm = np.array([tempo.get(p, 0) or 0 for p in paths], float)
        self.key = _keys_from_chroma_batch([chroma.get(p) for p in paths])
        self.meta = {p: {"artist": meta[p][0], "album": meta[p][1], "title": meta[p][2],
                         "genre": meta[p][3], "year": meta[p][4]} for p in meta}

        # radio_next()'s energy-arc axis: z-scored rms_mean (loudness), computed from
        # lib_vec (EVERY analyzed track, not libN) so the corridor works whether or not
        # the 'lib' weight/pool-restriction is active -- independent of self.use_lib by
        # design. NaN for a pool track with no librosa vector (e.g. lib=0 widened the pool
        # to CLAP-only tracks); radio_next() treats NaN as "unknown, don't bias".
        if lib_vec and paths:
            raw_e = np.array([v[self.RMS_MEAN_INDEX] for v in lib_vec.values()])
            mu_e, sd_e = raw_e.mean(), raw_e.std()
            sd_e = sd_e if sd_e > 1e-9 else 1e-9
            self.energy = np.array(
                [(lib_vec[p][self.RMS_MEAN_INDEX] - mu_e) / sd_e if p in lib_vec else np.nan
                 for p in paths])
            # np.nanpercentile over an all-NaN slice warns and returns nan; that can
            # only happen when the lib weight widened the pool to CLAP-only tracks.
            # `paths` non-empty is guaranteed above, so the empty-array case is gone.
            if np.isnan(self.energy).all():
                self._energy_lo, self._energy_hi = -1.0, 1.0
            else:
                lo, hi = np.nanpercentile(self.energy, [10, 90])
                self._energy_lo, self._energy_hi = float(lo), float(hi)
        else:
            self.energy = np.full(len(paths), np.nan)
            self._energy_lo, self._energy_hi = -1.0, 1.0   # unreachable: no energy data

        # Measured loudness, integrated LUFS and loudness range (EBU R128), for the `loud`
        # ingredient: None for a library without the loudness table, which then scores exactly
        # as before whatever the weight says. Read whatever the weight is, like the energy axis.
        self.lufs, self.lra = _load_loudness(db_path, paths)
        # Radio's arc steers by the measured loudness where the library has it (2026-10-06,
        # TODO.md row 69): the RMS above is a straight amplitude, so a corridor of one width in
        # its units is narrow for quiet songs and wide for loud ones, and of the songs the flat
        # arc let through as "as loud as the seed", about 1 in 4 sat more than 2 LU from it.
        # "rms" is the axis above, kept exactly for a library without the table.
        self.energy_axis = "rms"
        if self.lufs is not None:
            self.energy, self._energy_lo, self._energy_hi = self._lufs_energy()
            self.energy_axis = "lufs"

        # The other forms of the fingerprint, built on first use and kept; and the five
        # Earfeel scores, one 0..1 percentile per song, or None when the file is absent.
        self._spaces = {}
        self.earfeel, self.earfeel_names, self.earfeel_labels = None, [], []
        self.earfeel_ends = {}        # unit name -> (word for the low end, word for the high end)
        self._load_earfeel(earfeel_file)

    def _clap_matrix(self, name):
        """The fingerprint matrix in the named space (see CLAP_SPACES): unit rows, same
        row order as self.X. self.X itself is never changed, so every walk that reads it
        directly (blend, steering, adventure, flow) is exactly as it was."""
        if name == "raw" or self.X.shape[0] < 2:
            return self.X
        M = self._spaces.get(name)
        if M is not None:
            return M
        # One builder at a time: warm() builds this in the background when the library loads,
        # and a first mix that arrives meanwhile waits for that table instead of making a
        # second one beside it.
        with _SPACES_LOCK:
            return self._build_clap_matrix(name)

    def _build_clap_matrix(self, name):
        M = self._spaces.get(name)
        if M is None and name == "head":
            if self._head is None or self._head["mean"].shape[0] != self.X.shape[1]:
                raise ValueError("clap_space 'head' needs the head file models/sound_head.npz, "
                                 "made for fingerprints of this length")
            M = self._spaces[name] = _apply_head(self._head, self.X, self._lib_raw)
        if M is None:
            Xc = self.X.astype(np.float64)
            Xc = Xc - Xc.mean(0)
            d = CLAP_SPACES.index(name) - 1          # centered 0, abtt1 1, abtt2 2, abtt3 3
            if d > 0 and Xc.shape[0] > d:
                # the d strongest shared directions of what centering left: the top
                # eigenvectors of the 512x512 covariance (eigh returns them ascending)
                _, vecs = np.linalg.eigh(Xc.T @ Xc)
                U = vecs[:, -d:]
                Xc = Xc - (Xc @ U) @ U.T
            nrm = np.linalg.norm(Xc, axis=1, keepdims=True); nrm[nrm < 1e-9] = 1e-9
            M = (Xc / nrm).astype(np.float32)
            self._spaces[name] = M
        return M

    def warm(self):
        """Build now what the first mix would otherwise build while the listener waits: the
        fingerprint table in the space this profile scores in, and the lookups the genre and
        artist terms read. The same numbers a first mix would have made, made earlier; the
        window's loader calls this on a background thread (web/libreload.py). Never raises."""
        try:
            if self.clap_space != "raw":
                self._clap_matrix(self.clap_space)
            for name in ("genre_tags", "genre_fams", "artist_ids"):
                if getattr(self, name, None) is not None:
                    self._rows_index(name)
        except Exception:
            pass

    def _load_earfeel(self, path=None):
        """The Earfeel scores: one per unit per song (Pulse, Glow, Heat, Voice, Grain in the
        file as designed; the code takes whatever units the file names), from the stored
        fingerprints alone.

        The fingerprint model was trained on sound and text together, so a description
        such as "dance beat, steady tempo" has a direction in the same space as the
        audio. A song's score is how much nearer its fingerprint sits to the positive
        description than to the negative one, turned into its percentile in this library
        (0 = least, 1 = most). The approach and the starting prompt pairs are Music
        Assistant's Sonic Analysis provider (Apache-2.0; see NOTICE.md).

        The file holds the directions already computed, so no text model is ever loaded
        or shipped. Each score carries either "pos"/"neg" (lists of text embeddings,
        averaged per side) or a ready direction "w"; "space" names the form of the
        fingerprint they are compared with. A missing or unreadable file means no Earfeel
        scores, which is not an error: the Earfeel weight then has nothing to act on.

        The file that ships (models/earfeel.json) was made with the model's trained
        weights and names them. It is read only for a library whose fingerprints came from
        those weights; on any other library its directions would point nowhere and the
        scores would be noise under a real name, so there are none. A file passed by path
        is the caller's business and is always read."""
        shipped = path is None
        path = path or EARFEEL_FILE
        try:
            with open(path, encoding="utf-8") as fh:
                spec = json.load(fh)
        except (OSError, ValueError):
            return
        if shipped and spec.get("weights") and not self.trained_fingerprints:
            return
        if not self.paths:
            return
        space = spec.get("space", "raw")
        if space not in CLAP_SPACES:
            return
        M = self._clap_matrix(space).astype(np.float64)
        names, labels, cols, ends = [], [], [], {}
        for sc in spec.get("scores", []):
            if "w" in sc:
                wv = np.asarray(sc["w"], np.float64)
            else:
                wv = (np.asarray(sc["pos"], np.float64).reshape(-1, M.shape[1]).mean(0)
                      - np.asarray(sc["neg"], np.float64).reshape(-1, M.shape[1]).mean(0))
            if wv.shape != (M.shape[1],):
                continue
            names.append(sc["name"]); labels.append(sc.get("label", sc["name"]))
            ends[sc["name"]] = (str(sc.get("low") or "low"), str(sc.get("high") or "high"))
            cols.append(_pct(M @ wv))
        if cols:
            self.earfeel = np.column_stack(cols).astype(np.float32)
            self.earfeel_names, self.earfeel_labels = names, labels
            self.earfeel_ends = ends
        if space != self.clap_space:
            self._spaces.pop(space, None)     # only needed for this pass; do not hold it

    def _switched(self):
        """True when any scoring switch is on, i.e. when _score() leaves the V2 path."""
        return (self.fusion != "raw" or self.clap_space != "raw"
                or bool(self.w.get("earfeel") and self.earfeel is not None))

    def _terms(self, si):
        """The active ingredients of a switched score, in the order they are added: each
        as (name, weight, an array over the pool where BIGGER IS BETTER). The gaps (tempo,
        year, earfeel) are therefore negated here, which under "raw" fusion gives exactly the
        subtraction V2 writes."""
        w, out = self.w, []
        if w.get("clap"):
            M = self._clap_matrix(self.clap_space)
            out.append(("clap", w["clap"], (M @ M[si]).astype(np.float64)))
        if self.use_lib and w.get("lib"):
            out.append(("lib", w["lib"], self.L @ self.L[si]))
        if w.get("genre"):
            out.append(("genre", w["genre"], self._genre_closeness(si)))
        if w.get("bpm"):
            sb = self.bpm[si]
            out.append(("bpm", w["bpm"],
                        -np.where((self.bpm > 0) & (sb > 0), np.abs(self.bpm - sb) / 40.0, 0.5)))
        if w.get("key") and self.key[si]:
            out.append(("key", w["key"],
                        np.array([_key_compat(self.key[si], kj) for kj in self.key])))
        if w.get("era"):
            sy = self.year[si]
            out.append(("era", w["era"],
                        -np.where((self.year > 0) & (sy > 0), np.abs(self.year - sy) / 25.0, 0.5)))
        if w.get("artist") and self.artist_ids[si]:
            out.append(("artist", w["artist"], self._artist_affinity(si)))
        if w.get("loud") and self.lufs is not None:
            out.append(("loud", w["loud"], -self._loud_gap(si)))
        if w.get("earfeel") and self.earfeel is not None:
            # mean gap across the five scores, each already 0..1
            out.append(("earfeel", w["earfeel"],
                        -np.abs(self.earfeel - self.earfeel[si]).mean(axis=1).astype(np.float64)))
        return out

    def _rows_index(self, name):
        """The per-song list `name` (genre_tags, genre_fams, artist_ids) as three arrays, so a
        term over the whole pool is array work and not a Python loop over every song: (codes,
        bounds, vocab), every member of every song's row as a small whole number, row after
        row; bounds[i]:bounds[i+1] is song i's slice of codes; vocab maps a member to its
        number. Built on first use and kept for as long as the attribute is the same list
        object; a copy that replaces the list (without_catalog) gets its own."""
        rows = getattr(self, name)
        cache = self.__dict__.setdefault("_rows_cache", {})
        hit = cache.get(name)
        if hit is not None and hit[0] is rows:
            return hit[1]
        vocab, codes, bounds = {}, [], [0]
        for r in rows:
            for t in r:
                c = vocab.get(t)
                if c is None:
                    c = vocab[t] = len(vocab)
                codes.append(c)
            bounds.append(len(codes))
        out = (np.asarray(codes, np.int64), np.asarray(bounds, np.int64), vocab)
        cache[name] = (rows, out)
        return out

    def _shared_count(self, name, seed_row):
        """For every song, how many members of its `name` row are also in `seed_row`."""
        codes, bounds, vocab = self._rows_index(name)
        flag = np.zeros(len(vocab) + 1, np.int64)
        for t in seed_row:
            c = vocab.get(t)
            if c is not None:
                flag[c] = 1
        run = np.concatenate(([0], np.cumsum(flag[codes])))
        return run[bounds[1:]] - run[bounds[:-1]]

    def _genre_closeness(self, si):
        """The genre ingredient over the pool for one seed, 0 to 1. Shared tags over all tags
        (Jaccard), as V2 was eared. With family_credit above 0 and a family map loaded, a
        song that shares a family with the seed gets that share of whatever credit its
        tags left unclaimed; see the note on family_credit at the top of this file.

        Array work since 2026-12-19, the same numbers bit for bit as the loop it replaced
        (len(st & g) / len(st | g) per song, 0.0 when either side has no tag):
        tests/test_terms_same_numbers.py holds the loop and compares."""
        st = self.genre_tags[si]
        if st:
            shared = self._shared_count("genre_tags", st)
            _codes, bounds, _vocab = self._rows_index("genre_tags")
            # all tags = the seed's + the song's - the shared ones; never 0 while the seed has one
            jac = shared / (len(st) + np.diff(bounds) - shared)
        else:
            jac = np.zeros(len(self.genre_tags))
        if self.family_credit and self.genre_fams is not None:
            fam = (self._shared_count("genre_fams", self.genre_fams[si]) > 0).astype(np.float64)
            jac = jac + self.family_credit * (1.0 - jac) * fam
        return jac

    def _genre_pair(self, si, ci):
        """_genre_closeness() for one candidate, split into its two parts: (tags, family),
        which add up to that function's value at ci."""
        st, gt = self.genre_tags[si], self.genre_tags[ci]
        jac = len(st & gt) / len(st | gt) if st and gt else 0.0
        fam = 0.0
        if self.family_credit and self.genre_fams is not None:
            if self.genre_fams[si] & self.genre_fams[ci]:
                fam = self.family_credit * (1.0 - jac)
        return jac, fam

    def _fuse(self, g):
        """Put one ingredient on the common scale the fusion mode names."""
        if self.fusion == "rank":
            return _pct(g)
        if self.fusion == "z":
            sd = g.std()
            return (g - g.mean()) / sd if sd > 1e-12 else np.zeros_like(g)
        return g

    def _score_switched(self, si):
        s = np.zeros(len(self.paths))
        for _name, wk, g in self._terms(si):
            s = s + wk * self._fuse(g)
        return s

    def _score(self, si):
        if self._switched():
            return self._score_switched(si)
        w = self.w
        s = w["clap"] * (self.X @ self.X[si])
        # librosa timbre cosine (the V2 'lib' term)
        if self.use_lib and w.get("lib"):
            s = s + w["lib"] * (self.L @ self.L[si])
        # genre
        if w.get("genre"):
            s = s + w["genre"] * self._genre_closeness(si)
        # V2 tempo term: LINEAR |Δbpm|/40 (the eared engine did NOT octave-fold), 0.5 when
        # either tempo is unknown. Octave-folding is a later, un-eared idea — deliberately
        # kept out of the shipped default; the folded form lives in coherence.py's metric.
        if w.get("bpm"):
            sb = self.bpm[si]
            dbpm = np.where((self.bpm > 0) & (sb > 0), np.abs(self.bpm - sb) / 40.0, 0.5)
            s = s - w["bpm"] * dbpm
        # key compatibility (off by default; correct now, but lost by ear)
        if w.get("key") and self.key[si]:
            kc = np.array([_key_compat(self.key[si], kj) for kj in self.key])
            s = s + w["key"] * kc
        # era: |Δyear|/25, 0.5 when either year is unknown (V2 form)
        if w.get("era"):
            sy = self.year[si]
            dera = np.where((self.year > 0) & (sy > 0), np.abs(self.year - sy) / 25.0, 0.5)
            s = s - w["era"] * dera
        # artist adjacency (off unless the `artist` weight is set): how often listeners play
        # the candidate's artist with the seed's, 0 to 1; the same artist counts as 1.
        if w.get("artist") and self.artist_ids[si]:
            s = s + w["artist"] * self._artist_affinity(si)
        # loudness: |ΔLUFS|/LOUD_SCALE, 0.5 when either side is unmeasured (the era form);
        # only in a library that holds the loudness table
        if w.get("loud") and self.lufs is not None:
            s = s - w["loud"] * self._loud_gap(si)
        return s

    def _lufs_energy(self):
        """Radio's arc axis from measured loudness: (energy, lo, hi), energy being each pool
        song's LUFS as distance from the pool's average in units of its spread, and lo/hi its
        10th and 90th percentiles, the same shape as the RMS axis so ARC_SIGMA keeps its
        meaning. A song the loudness scan has not measured yet (added since it ran) gets its
        LUFS estimated from its stored RMS in decibels, by a straight line fitted at load over
        the songs that have both: on the real library 2026-10-06 that fit was r 0.916, nine in
        ten within 1.85 LU. A song with neither stays NaN, which radio_next() reads as unknown."""
        est = self.lufs.copy()
        rms = self._lib_raw[:, self.RMS_MEAN_INDEX].astype(np.float64)
        have = rms > 0
        both = have & ~np.isnan(est)
        need = have & np.isnan(est)
        if need.any() and both.sum() >= 10:
            a, b = np.polyfit(20.0 * np.log10(rms[both]), est[both], 1)
            est[need] = a * 20.0 * np.log10(rms[need]) + b
        if np.isnan(est).all():
            return np.full(len(est), np.nan), -1.0, 1.0
        mu, sd = np.nanmean(est), np.nanstd(est)
        sd = sd if sd > 1e-9 else 1e-9
        energy = (est - mu) / sd
        lo, hi = np.nanpercentile(energy, [10, 90])
        return energy, float(lo), float(hi)

    def _loud_gap(self, si):
        """The loudness gap over the pool for one seed: |LUFS - seed's LUFS| / LOUD_SCALE,
        0.5 where either song has no measurement. Needs self.lufs (a library with the
        loudness table)."""
        sl = self.lufs[si]
        if np.isnan(sl):
            return np.full(len(self.paths), 0.5)
        return np.where(np.isnan(self.lufs), 0.5, np.abs(self.lufs - sl) / LOUD_SCALE)

    def without_catalog(self):
        """A copy sharing this library's loaded vectors that scores as the engine did before
        the catalog tables existed: genre tags from GENRE alone with "covers" counted, the
        file's own year, no recording or artist ids. The A side of the catalog ear test."""
        e = copy.copy(self)
        e.w = dict(self.w)                 # a copy's weights are its own
        e._rows_cache = {}                 # and so are the arrays built from the lists below
        e.genre_tags = [_tags(self.meta.get(p, {}).get("genre")) for p in self.paths]
        e.year = np.array([self.meta.get(p, {}).get("year") or 0 for p in self.paths], float)
        e.recording = [None] * len(self.paths)
        e.artist_ids = [[] for _ in self.paths]
        e.similar = {}
        e.genre_fams = None
        e.catalog_loaded = False
        return e

    def _artist_affinity(self, si):
        seed = self.artist_ids[si]
        near = {}
        for a in seed:
            near[a] = 1.0
            for b, sc in self.similar.get(a, {}).items():
                if sc > near.get(b, 0.0):
                    near[b] = sc
        # Per song, the best of its artists' numbers in `near`, 0.0 for a song with no artist id.
        # Array work since 2026-12-19, the same numbers bit for bit as the loop it replaced
        # (max(near.get(a, 0.0) for a in ids) per song): tests/test_terms_same_numbers.py.
        codes, bounds, vocab = self._rows_index("artist_ids")
        by_code = np.zeros(len(vocab) + 1)
        for a, sc in near.items():
            c = vocab.get(a)
            if c is not None:
                by_code[c] = sc
        out = np.zeros(len(self.artist_ids))
        has = bounds[:-1] < bounds[1:]
        if has.any():
            out[has] = np.maximum.reduceat(by_code[codes], bounds[:-1][has])
        return out

    def resolve(self, seed):
        if seed in self.idx:
            return seed
        # a known CLAP track that the lib-restricted pool excluded is NOT mixable here;
        # return None rather than silently basename-matching a DIFFERENT same-named file.
        if seed in self._all_clap:
            return None
        base = os.path.basename(seed).lower()
        hits = [p for p in self.paths if os.path.basename(p).lower() == base]
        return hits[0] if len(hits) == 1 else None

    def _walk(self, order, scores, size, artist_spacing, excl, allowed=None, min_fit=None,
              ceiling=1.0, report=None, coin=None, floor=None):
        """The one best-first walk every list in this engine is built by.

        `order` is pool indices best-first, `scores` the number each was ranked by.
        Candidates in `excl` are skipped. With `allowed` (a boolean array over the pool,
        the collection mask), a candidate outside it is skipped and the pool the walk
        reports is the mask's size, not the library's (LAW 3). A candidate whose fit
        (score / ceiling) is below `min_fit` ENDS the walk: the order is best-first, so
        everything after it is below the line too. That is what makes the count a
        maximum instead of a quota. Without `min_fit` the walk is exactly the loop
        mix() has always run, and the byte-identical regression gate holds it there.

        `floor` (2026-10-02): with a line, the walk still takes at least this many songs,
        best first, past the line if it must, so a list is never empty while the pool has
        songs. The line still says where "fits" ends: every song taken past it is listed
        in the report under `past_line`, for the window to mark. `stopped` stays 'fit',
        because the line was met; the floor only decided how far past it to go. The
        coins do not run past the line: there the walk simply takes the next best.

        `coin(j)`, when given, is radio's variety and energy-corridor thinning: it says
        whether to keep candidate j, and runs AFTER the line check so the coins only
        ever choose among songs that fit.

        GOTCHA (do not "fix" without a human ear test first -- shipped behavior): a
        candidate skipped for violating artist_spacing is dropped for good, not
        deferred/retried later in this single pass -- see eval/harness.py's
        mix_rank_array() for a fuller writeup of the consequence.

        `report`, an optional dict, is filled with why the walk stopped and what sat on
        each side of the line, for the window to say in one sentence:
          stopped:        'size' (asked-for count reached), 'fit' (the next-best song sat
                          below the line), 'exhausted' (the pool ran out)
          pool:           how many songs the walk could choose from
          weakest_kept:   (pool index, fit) of the last song taken
          strongest_left: (pool index, fit) of the best song the line kept out
          fit:            {pool index: fit} for every song taken
          past_line:      [(pool index, fit)] taken past the line to keep the floor
          floor:          the floor the walk was given, or None
          rank:           {pool index: place in the ranking, 1 = best} for every song
                          taken (2026-10-05, the trace the window shows)
          score:          {pool index: the raw score} for every song taken
          dropped:        [(pool index, place, score, why)] for every song the walk
                          reached and did not take: 'artist' (the same artist within
                          artist_spacing), 'recording' (the same recording already on
                          the list), 'variety' and 'energy' (radio's two coins)
          next:           [(pool index, place, score)] the next songs in rank order
                          after the walk stopped, up to ten, so the window can say
                          what would have come next
        """
        out, recent = [], []
        past = []                   # songs taken past the line so the list is not empty
        passed = []                 # fitting songs the coins passed over, in order
        coin_taken = 0              # of those, how many the floor took back
        last_k = None               # where in `order` the last song taken sat
        kpos = {}                   # pool index -> its place in `order`, for the trace
        rank_of, score_of, dropped = {}, {}, []

        def _take(j, fit, is_past):
            a = self.artist[j]
            # the same song again (by name; by fingerprint only when TWIN_COSINE is set) is
            # judged before artist spacing: it is the more exact reason, and the one the
            # sentence gives
            tk = self.twin[j] if j < len(self.twin) else None
            if (tk is not None and tk in twins) or (
                    TWIN_COSINE is not None and rows_taken
                    and float((self.X[rows_taken] @ self.X[j]).max()) >= TWIN_COSINE):
                dropped.append((j, kpos.get(j), float(scores[j]), "duplicate"))
                return False
            if a and a in recent[-artist_spacing:]:
                dropped.append((j, kpos.get(j), float(scores[j]), "artist"))
                return False
            rec = self.recording[j]
            if rec and rec in recs:
                dropped.append((j, kpos.get(j), float(scores[j]), "recording"))
                return False
            if tk is not None:
                twins.add(tk)
            rows_taken.append(j)
            if rec:
                recs.add(rec)
            out.append(self.paths[j]); recent.append(a)
            rank_of[j] = kpos.get(j)
            score_of[j] = float(scores[j])
            if fit is not None:
                fit_of[j] = fit
                if is_past:
                    past.append((j, fit))
            return True
        # one recording once: the seed, anything excluded, and every pick block their own
        # recording id (only libraries with a catalog_ids table have any)
        recs = {self.recording[j] for j in excl if 0 <= int(j) < len(self.recording)} - {None}
        # the twin block starts from the seed (and anything excluded): its name and its row
        rows_taken = [int(j) for j in excl if 0 <= int(j) < len(self.paths)]
        twins = {self.twin[j] for j in rows_taken if j < len(self.twin)} - {None}
        fit_of = {}
        fit_of_passed = {}
        stopped = "exhausted"
        strongest_left = None
        coin_skipped = 0            # songs that fit but radio's coins passed over
        coin_left = None            # the best of those, (index, fit)
        pos = None                  # where in `order` the walk stopped
        for k, j in enumerate(order):
            j = int(j)
            if j in excl:
                continue
            if allowed is not None and not allowed[j]:
                continue
            kpos[j] = k
            below = False
            fit = float(scores[j]) / ceiling if min_fit is not None else None
            if min_fit is not None and fit < min_fit:
                if stopped != "fit":            # the first song below the line
                    strongest_left = (j, fit)
                    stopped = "fit"
                    pos = k
                    # The floor, part one: fitting songs the coins passed over come back
                    # first, best first, before any song below the line is taken.
                    if floor is not None and len(out) < floor:
                        for pj in passed:
                            if _take(pj, fit_of_passed[pj], False):
                                coin_taken += 1
                                if len(out) >= floor:
                                    break
                if floor is None or len(out) >= floor:
                    break
                below = True                    # the floor, part two: keep going, best first
            # coin() answers True to keep, or the name of the coin that said no
            # ('variety', 'energy'); an older coin answering False reads as 'variety'
            keep = True if coin is None or below else coin(j, len(out))
            if keep is not True:
                coin_skipped += 1
                passed.append(j)
                dropped.append((j, k, float(scores[j]),
                                keep if isinstance(keep, str) else "variety"))
                if min_fit is not None:
                    fit_of_passed[j] = fit
                    if coin_left is None:
                        coin_left = (j, fit)    # best song the coins passed over
                continue
            if not _take(j, fit, below):
                continue
            last_k = k
            if below and len(out) >= floor:
                break                           # the floor is met; the line ended the walk
            if len(out) >= size:
                stopped = "size"
                pos = k
                break
        if past:
            # The best song the line kept out is the next one the walk could have taken
            # after the floor was met, not the first below-line song (that one is on
            # the list now).
            strongest_left = None
            for j in order[(last_k + 1 if last_k is not None else 0):]:
                j = int(j)
                if j in excl or (allowed is not None and not allowed[j]):
                    continue
                strongest_left = (j, float(scores[j]) / ceiling)
                break
        if report is not None:
            # The next songs in rank order that are not on the list and were not dropped
            # for a reason of their own: what would have come next, for the trace.
            taken = set(rank_of)
            seen_drop = {d[0] for d in dropped}
            nxt = []
            for k, j in enumerate(order[(last_k + 1 if last_k is not None else 0):],
                                  start=(last_k + 1 if last_k is not None else 0)):
                j = int(j)
                if j in excl or (allowed is not None and not allowed[j]):
                    continue
                if j in taken or j in seen_drop:
                    continue
                nxt.append((j, k, float(scores[j])))
                if len(nxt) >= 10:
                    break
            report.update({"rank": {j: (k + 1 if k is not None else None)
                                    for j, k in rank_of.items()},
                           "score": score_of,
                           "dropped": [(j, (k + 1 if k is not None else None), s, why)
                                       for j, k, s, why in dropped],
                           "next": [(j, k + 1, s) for j, k, s in nxt]})
            # A full list left out its next-best song for COUNT, not for the line; name
            # it too, so a reader can see what the 51st would have been. Found by
            # scanning on from where the walk stopped to the next song it could have
            # taken; the picks above are already final and this changes nothing.
            left_for = "count" if stopped == "size" else "line"
            if stopped == "size" and min_fit is not None and pos is not None:
                for j in order[pos + 1:]:
                    j = int(j)
                    if j in excl or (allowed is not None and not allowed[j]):
                        continue
                    strongest_left = (j, float(scores[j]) / ceiling)
                    # exactly `size` songs fit: the next one was left out by the line,
                    # not by the count (cold reader, round two)
                    if strongest_left[1] < min_fit:
                        left_for = "line"
                    break
            report.update({
                "stopped": stopped,
                "pool": int(allowed.sum()) if allowed is not None else len(self.paths),
                "line": min_fit, "ceiling": float(ceiling),
                "weakest_kept": ((self.idx[out[-1]], fit_of[self.idx[out[-1]]])
                                 if out and min_fit is not None else None),
                "strongest_left": strongest_left,
                "left_for": left_for,
                "coin_skipped": coin_skipped,
                "coin_left": coin_left,
                "fit": fit_of,
                "past_line": past,
                "floor": floor,
                "coin_taken": coin_taken,
            })
        return out

    def mix(self, seed, size=25, artist_spacing=3, allowed=None, min_fit=None, report=None,
            floor=None):
        """Best-first playlist for one seed. See _walk() for `allowed` (a collection
        mask), `min_fit` (the count becomes a maximum), `floor` (but never fewer than
        this many) and `report` (why it stopped). With none of them, this is the walk
        that has shipped since V2, unchanged."""
        canon = self.resolve(seed)
        if canon is None:
            return None
        si = self.idx[canon]
        s = self._score(si)
        order = np.argsort(-s)
        # The seed's own score against itself is the best any song could do under the
        # active weights, so fit = score / that is 1.0 for a perfect twin. Also found
        # for a walk without a line that asks for a report, so the trace can say each
        # song's fit; the walk itself reads the ceiling only when there is a line.
        ceiling = (float(s[si]) if (min_fit is not None or report is not None)
                   and s[si] > 1e-9 else 1.0)
        return self._walk(order, s, size, artist_spacing, {si}, allowed=allowed,
                          min_fit=min_fit, ceiling=ceiling, report=report, floor=floor)

    def radio_next(self, seed, n=20, exclude=None, variety=0.0, artist_spacing=3,
                   arc="flat", pos=0, rng=None, allowed=None, min_fit=None, report=None,
                   floor=None):
        """Journey/Radio mode: one batch of the next `n` tracks for an infinite queue,
        stateless (caller tracks `exclude` + `pos` across calls).

        Reimplements MusicIP Mixer's actual variety mechanism, per the overnight
        teacher-loop measurement of the running program through its own local HTTP
        API (recorded in TEACHER_MECHANICS.md B.1/B.7, in the private MusicIP
        research folder, not in this repository; see NOTICE.md section 4): variety is
        NOT a diversity/packing constraint, it is i.i.d. Bernoulli thinning of a fixed
        rank list -- `p = 1/(1+variety)` per candidate, single ordered scan, no lookback,
        no walk relative to the previous pick. That is exactly what's below: the SAME
        _score(seed) ranking mix() uses, the SAME artist-spacing drop-for-good walk
        (mix()'s GOTCHA applies here too -- a spacing violator is skipped for good, not
        deferred), plus `exclude` (already played/queued) folded into the skip set.

        variety<=0 degenerates to a DETERMINISTIC top-k walk -- no coin flip, no energy
        bias -- so radio_next(seed, n, exclude=[], variety=0, arc=<anything>) is exactly
        mix(seed, size=n)'s walk (same order, same spacing), which is what the byte-
        identical /api/mix regression gate (and this feature's own verification #1)
        checks against. The energy-arc corridor is an IMPROVEMENT over the teacher (which
        has no corridor at all, see TEACHER_MECHANICS.md B.3 in that same private
        folder, and its finding that MusicIP DOES hold acoustic axes but not by any
        disclosed corridor mechanism): it only ever acts as a second, independent
        Bernoulli-style accept/reject layered on top of the variety coin, so it never fires in the deterministic v<=0 path either.

        arc: 'flat' holds near the SEED's own energy (steady); 'rise'/'fall' sweep
        linearly across the pool's 10th-90th percentile band over ARC_PERIOD tracks;
        'wave' is a sine over the same band/period. `pos` phases the arc across
        repeated calls (t = pos + tracks already accepted in THIS call).

        rng: optional numpy Generator (or anything with .random()) for deterministic
        tests; a fresh np.random.default_rng() is used if not given -- radio is meant
        to vary call to call, unlike mix()'s pinned rank order.
        """
        canon = self.resolve(seed)
        if canon is None:
            return None
        si = self.idx[canon]
        s = self._score(si)
        order = np.argsort(-s)
        rng = rng if rng is not None else np.random.default_rng()

        excl = {si}
        for e in (exclude or []):
            ei = self._as_index(e)
            if ei is not None:
                excl.add(ei)

        variety = max(0.0, float(variety))
        p_variety = 1.0 / (1.0 + variety)

        seed_energy = self.energy[si]
        lo, hi = self._energy_lo, self._energy_hi
        mid, amp = (lo + hi) / 2.0, (hi - lo) / 2.0

        def _target(t):
            frac = (t % self.ARC_PERIOD) / self.ARC_PERIOD
            if arc == "rise":
                return lo + (hi - lo) * frac
            if arc == "fall":
                return hi - (hi - lo) * frac
            if arc == "wave":
                return mid + amp * np.sin(2 * np.pi * frac)
            # 'flat' (or any unrecognised value -- fail toward the safe/inert default):
            # hold at the seed's own energy, or the corridor midpoint if unknown.
            return seed_energy if not np.isnan(seed_energy) else mid

        # The two coins, as a keep/skip test the shared walk runs per candidate. `taken`
        # is how many this call has accepted so far, handed in by the walk, so the arc
        # phases exactly as the inline loop did with len(out).
        def coin(j, taken):
            if variety <= 0:
                return True
            if rng.random() >= p_variety:
                return "variety"                  # variety coin: permanent skip, no lookback
            ej = self.energy[j]
            if not np.isnan(ej):
                target = _target(pos + taken)
                z = (ej - target) / self.ARC_SIGMA
                accept_prob = float(np.exp(-0.5 * z * z))
                if rng.random() >= accept_prob:
                    return "energy"               # corridor coin: also a permanent skip
            return True

        ceiling = (float(s[si]) if (min_fit is not None or report is not None)
                   and s[si] > 1e-9 else 1.0)
        return self._walk(order, s, n, artist_spacing, excl, allowed=allowed,
                          min_fit=min_fit, ceiling=ceiling, report=report, coin=coin,
                          floor=floor)

    # ------------------------------------------------------------------
    # Relevance-feedback / re-ranking helpers (additive; V2's mix()/_score()
    # above are untouched, and none of these are called by mix() or main()).
    # ------------------------------------------------------------------

    def _as_index(self, x):
        """Accept either a path (resolved like mix()'s seed) or a raw pool index.
        A raw index is bounds-checked: negative or out-of-range values are NOT passed
        through (numpy would silently wrap a negative index, or a plain > len fancy
        index would raise a confusing IndexError deep in some other call) -- reject
        them here with a clear error instead."""
        if isinstance(x, str):
            canon = self.resolve(x)
            return None if canon is None else self.idx[canon]
        i = int(x)
        if not (0 <= i < len(self.paths)):
            raise ValueError(
                f"track index out of range: {i} (pool has {len(self.paths)} tracks)")
        return i

    def _unit(self, v):
        v = np.asarray(v, dtype=np.float64)
        n = np.linalg.norm(v)
        return v / n if n > 1e-9 else v

    def mix_from_vector(self, q, size=25, artist_spacing=3, exclude=None, allowed=None,
                        min_fit=None, report=None, floor=None, _x64=None):
        """Rank the pool by cosine similarity to an arbitrary CLAP-space query vector
        `q` (e.g. a Rocchio-refined vector from refine()), instead of a library seed.
        Same top-K + artist-spacing behaviour as mix(). `exclude` is an optional
        iterable of paths/indices to drop from the results (e.g. tracks already shown).
        `allowed`, `min_fit`, `report`: see _walk(). Here fit is the plain cosine (the
        query is a unit vector, so a perfect twin scores 1.0)."""
        qn = self._unit(q)
        if np.linalg.norm(qn) < 1e-9:
            raise ValueError("zero query vector")
        # numpy turns the whole fingerprint table into 64-bit numbers to multiply it by the
        # 64-bit query, every call. A caller that asks many times in a row (adventure) makes
        # that copy once and hands it in as _x64: the same numbers, 22 ms less a call on
        # 21,000 songs.
        s = (self.X if _x64 is None else _x64) @ qn
        order = np.argsort(-s)
        excl = set()
        for e in (exclude or []):
            ei = self._as_index(e)
            if ei is not None:
                excl.add(ei)
        return self._walk(order, s, size, artist_spacing, excl, allowed=allowed,
                          min_fit=min_fit, ceiling=1.0, report=report, floor=floor)

    def refine(self, seed_or_vec, liked_idx=None, disliked_idx=None, alpha=1.0,
               beta=ROCCHIO_BETA, gamma=ROCCHIO_GAMMA):
        """Rocchio relevance feedback: q' = alpha*q0 + beta*mean(liked) - gamma*mean(disliked),
        re-normalized to unit length (all CLAP rows in self.X are already unit vectors, so
        this keeps q' comparable to them via plain dot product / mix_from_vector()).

        seed_or_vec: a library path/index (used as-is, i.e. its raw CLAP row) or an
        already-CLAP-space vector to start from.
        liked_idx / disliked_idx: iterables of paths or pool indices (thumbs-up/down).
        beta / gamma: the pull of a liked song and the push of a disliked one; the
        textbook values at ROCCHIO_BETA / ROCCHIO_GAMMA, and why gamma is the smaller.
        """
        if isinstance(seed_or_vec, (str, int, np.integer)):
            i0 = self._as_index(seed_or_vec)
            if i0 is None:
                raise ValueError(f"seed not found/not embedded: {seed_or_vec}")
            q0 = self.X[i0].astype(np.float64)
        else:
            q0 = self._unit(seed_or_vec)

        liked = [self._as_index(x) for x in (liked_idx or [])]
        liked = [i for i in liked if i is not None]
        disliked = [self._as_index(x) for x in (disliked_idx or [])]
        disliked = [i for i in disliked if i is not None]

        q = alpha * q0
        if liked:
            q = q + beta * self.X[liked].mean(axis=0)
        if disliked:
            q = q - gamma * self.X[disliked].mean(axis=0)
        return self._unit(q)

    def mix_multi(self, seeds, size=25, artist_spacing=3, allowed=None, min_fit=None,
                  report=None, floor=None):
        """Blend mix: rank the pool against the unit-mean of 2+ seeds' CLAP rows --
        refine()'s liked-centroid math with no starting seed -- via the same
        mix_from_vector() walk. Returns (paths, cohesion). `cohesion` is the seeds'
        mean pairwise cosine (rows of X are unit vectors, so V @ V.T is cosine):
        near 1.0 the seeds agree, near 0 the centroid sits in thin space and the
        caller should SAY so rather than serve it quietly (ruling A4). CLAP-only on
        purpose, like refine(): _score()'s genre/bpm/era terms have no meaning for
        a virtual seed (ruling A3). Deterministic for a given seed set."""
        idxs = []
        for s in seeds:
            i = self._as_index(s)
            if i is None:
                return None, None
            idxs.append(i)
        if len(idxs) < 2:
            raise ValueError("mix_multi needs at least 2 seeds")
        V = self.X[idxs].astype(np.float64)
        sims = V @ V.T
        n = len(idxs)
        cohesion = float((sims.sum() - np.trace(sims)) / (n * (n - 1)))
        picks = self.mix_from_vector(V.mean(axis=0), size=size,
                                     artist_spacing=artist_spacing, exclude=idxs,
                                     allowed=allowed, min_fit=min_fit, report=report,
                                     floor=floor)
        return picks, cohesion

    def adventure(self, a, b, size=25, artist_spacing=3, allowed=None, min_fit=None,
                  report=None, liked=None, disliked=None, keep=None, exclude=None,
                  beta=ROCCHIO_BETA, gamma=ROCCHIO_GAMMA):
        """Ordered path FROM a TO b: normalized-lerp waypoints along the CLAP-space
        segment between the two seeds, each snapped to the nearest not-yet-used
        track (mix_from_vector over a shortlist). Returns the full ordered path
        INCLUDING both endpoints; monotone because the waypoints are. Deterministic
        for (a, b, size). Artist spacing cannot ride mix_from_vector's own walk
        across separate size=1 calls (each call starts a fresh `recent`), so it is
        enforced here over the accumulating path instead.

        Adventure is built to wander: the middle songs are MEANT to be unlike both
        ends, so a fit line against either seed would be the wrong shape. What can
        fit or not fit is each STOP: how close the snapped song sits to its waypoint
        (cosine, 1.0 = exactly on the line between the two). With `min_fit` a stop
        whose nearest song is below the line is left out and the path has one fewer
        stop, instead of being padded with whatever was nearest however far. The two
        endpoints are always kept. `allowed` restricts the middle to a collection.

        Steering an Adventure (2026-10-01) keeps it an Adventure instead of turning it
        into a plain mix from its start. All four are optional; with none of them the
        walk is exactly the one above.
          liked / disliked: pool indices whose CLAP rows bend every waypoint, by the same
            Rocchio step refine() takes: wp' = unit(wp) + beta*mean(liked)
            - gamma*mean(disliked). The ends stay where they are.
          keep: pool indices that must be on the path (songs voted "more like this").
            Each sits right after the stop whose waypoint it is closest to.
          exclude: pool indices never picked (removed songs, blocked artists' songs,
            songs voted "less like this")."""
        ia, ib = self._as_index(a), self._as_index(b)
        if ia is None or ib is None:
            return None
        if ia == ib:
            raise ValueError("adventure needs two different tracks")
        size = max(int(size), 3)
        va = self.X[ia].astype(np.float64)
        vb = self.X[ib].astype(np.float64)
        keep = [k for k in dict.fromkeys(self._as_index(x) for x in (keep or []))
                if k is not None and k not in (ia, ib)]
        steer = None
        lk = [i for i in (self._as_index(x) for x in (liked or [])) if i is not None]
        dk = [i for i in (self._as_index(x) for x in (disliked or [])) if i is not None]
        if lk or dk:
            steer = np.zeros(self.X.shape[1])
            if lk:
                steer = steer + beta * self.X[lk].astype(np.float64).mean(axis=0)
            if dk:
                steer = steer - gamma * self.X[dk].astype(np.float64).mean(axis=0)
        used, middle = [ia, ib] + keep, []
        for x in (exclude or []):
            xi = self._as_index(x)
            if xi is not None and xi not in (ia, ib):
                used.append(xi)
        stops = []                                  # (unit waypoint, index in middle)
        recent = [self.artist[ia]]
        skipped, strongest_left, fit_of = 0, None, {}
        ran_out = False
        x64 = self.X.astype(np.float64)             # once, not once a stop: see mix_from_vector
        for t in np.linspace(0.0, 1.0, size)[1:-1]:
            wp = (1.0 - t) * va + t * vb
            if steer is not None:
                wp = self._unit(wp) + steer
            cands = self.mix_from_vector(wp, size=artist_spacing + 1, exclude=used,
                                         allowed=allowed, _x64=x64)
            if not cands:
                ran_out = True                     # the pool has no unused song left
                break
            if min_fit is not None:
                # The line is judged on the candidates BEFORE artist spacing chooses
                # among them, so a stop whose nearest song fits is never dropped just
                # because spacing preferred a farther one (cold reader, round two).
                wpu = self._unit(wp)
                fits = {p: float(self.X[self.idx[p]] @ wpu) for p in cands}
                ok = [p for p in cands if fits[p] >= min_fit]
                if not ok:
                    skipped += 1
                    best = cands[0]
                    if strongest_left is None or fits[best] > strongest_left[1]:
                        strongest_left = (self.idx[best], fits[best])
                    continue                       # this stop has no song near enough
                cands = ok
            pick = None
            for p in cands:
                pa = self.artist[self.idx[p]]
                if not pa or pa not in recent[-artist_spacing:]:
                    pick = p
                    break
            if pick is None:
                pick = cands[0]
            if min_fit is not None:
                fit_of[self.idx[pick]] = fits[pick]
            stops.append((self._unit(wp), len(middle)))
            middle.append(pick)
            used.append(self.idx[pick])
            recent.append(self.artist[self.idx[pick]])
        if keep:
            # each kept song goes right after the stop it sounds closest to; with no stop
            # at all it goes before the destination
            after = {}
            for k in keep:
                if stops:
                    j = max(range(len(stops)), key=lambda s: float(self.X[k] @ stops[s][0]))
                    after.setdefault(stops[j][1], []).append(self.paths[k])
                else:
                    after.setdefault(-1, []).append(self.paths[k])
            woven = list(after.get(-1, []))
            for m, p in enumerate(middle):
                woven.append(p)
                woven.extend(after.get(m, []))
            middle = woven
        if report is not None:
            weakest = min(fit_of.items(), key=lambda kv: kv[1]) if fit_of else None
            report.update({
                "stopped": "fit" if skipped else ("exhausted" if ran_out else "size"),
                "pool": int(allowed.sum()) if allowed is not None else len(self.paths),
                "line": min_fit, "ceiling": 1.0,
                "skipped_stops": skipped,
                "ran_out": ran_out,
                "weakest_kept": weakest, "strongest_left": strongest_left,
                "fit": fit_of,
            })
        return [self.paths[ia]] + middle + [self.paths[ib]]

    def mmr(self, candidates, k=None, lambda_=0.5, query=None):
        """Maximal Marginal Relevance re-ranking of `candidates` (paths, already ranked
        by relevance, e.g. the output of mix()/mix_from_vector()) for diversity.

        relevance(cand)  = cosine(cand, query) if `query` given, else the candidate's
                            rank position in the input list (first = most relevant);
        diversity(cand)  = max CLAP cosine similarity to an already-selected candidate.
        Greedily picks argmax[ lambda_*relevance - (1-lambda_)*diversity ] until k picked.
        lambda_=1.0 reduces to plain top-k by relevance; lower lambda_ favors diversity.
        """
        idxs = [self.idx[c] for c in candidates if c in self.idx]
        kept = [c for c in candidates if c in self.idx]
        if not idxs:
            return []
        k = len(idxs) if k is None else max(0, min(k, len(idxs)))
        if k == 0:
            return []
        Xc = self.X[idxs]
        if query is not None:
            rel = Xc @ self._unit(query)
        else:
            # no explicit query: trust the caller's input ordering as relevance rank
            rel = np.linspace(1.0, 0.0, num=len(idxs))
        sim = Xc @ Xc.T

        selected = [int(np.argmax(rel))]
        remaining = [i for i in range(len(idxs)) if i != selected[0]]
        while remaining and len(selected) < k:
            sel_arr = np.array(selected)
            best_j, best_score = None, -np.inf
            for j in remaining:
                div = float(np.max(sim[j, sel_arr]))
                score = lambda_ * rel[j] - (1.0 - lambda_) * div
                if score > best_score:
                    best_score, best_j = score, j
            selected.append(best_j)
            remaining.remove(best_j)
        return [kept[i] for i in selected]

    def order_by_flow(self, paths):
        """Greedy nearest-neighbour ordering over CLAP vectors: start at paths[0] and
        repeatedly append the closest not-yet-used track (by CLAP cosine), to minimize
        abrupt back-to-back jumps ("flow") in a mix. Unknown paths are dropped."""
        kept = [p for p in paths if p in self.idx]
        if len(kept) <= 2:
            return kept
        idxs = [self.idx[p] for p in kept]
        Xc = self.X[idxs]
        sim = Xc @ Xc.T
        n = len(kept)
        used = [False] * n
        order = [0]
        used[0] = True
        cur = 0
        for _ in range(n - 1):
            best_j, best_sim = None, -np.inf
            for j in range(n):
                if not used[j] and sim[cur, j] > best_sim:
                    best_sim, best_j = sim[cur, j], j
            order.append(best_j)
            used[best_j] = True
            cur = best_j
        return [kept[i] for i in order]

    def explain(self, seed, cand):
        """Per-term breakdown of _score() for a single (seed, candidate) pair: the same
        weighted clap/lib/genre/bpm/era/key contributions _score() sums over the whole
        pool, computed here for one candidate so comp["total"] == _score(si)[ci]."""
        si, ci = self._as_index(seed), self._as_index(cand)
        if si is None or ci is None:
            raise ValueError("seed/cand not found/not embedded")
        w = self.w
        comp = {"clap": 0.0, "lib": 0.0, "genre": 0.0, "bpm": 0.0, "key": 0.0, "era": 0.0}
        if self._switched():
            # same ingredients, same order, same adds as _score_switched(), so the total
            # here is that score to the last bit
            comp["earfeel"] = 0.0
            total = 0.0
            for name, wk, g in self._terms(si):
                comp[name] = float(wk * self._fuse(g)[ci])
                total = total + comp[name]
            comp["total"] = total
            return comp

        comp["clap"] = float(w["clap"] * (self.X[ci] @ self.X[si]))

        if self.use_lib and w.get("lib"):
            comp["lib"] = float(w["lib"] * (self.L[ci] @ self.L[si]))

        if w.get("genre"):
            # one bar for genre, both tiers together: the page draws a bar per key, so the
            # keys stay the terms of the sum. _genre_pair() has the split for anyone asking.
            jac, fam = self._genre_pair(si, ci)
            comp["genre"] = float(w["genre"] * (jac + fam))

        if w.get("bpm"):
            sb, cb = self.bpm[si], self.bpm[ci]
            dbpm = abs(cb - sb) / 40.0 if (sb > 0 and cb > 0) else 0.5
            comp["bpm"] = float(-w["bpm"] * dbpm)

        if w.get("key") and self.key[si]:
            comp["key"] = float(w["key"] * _key_compat(self.key[si], self.key[ci]))

        if w.get("era"):
            sy, cy = self.year[si], self.year[ci]
            dera = abs(cy - sy) / 25.0 if (sy > 0 and cy > 0) else 0.5
            comp["era"] = float(-w["era"] * dera)

        if w.get("artist") and self.artist_ids[si]:
            comp["artist"] = float(w["artist"] * self._artist_affinity(si)[ci])

        if w.get("loud") and self.lufs is not None:
            sl, cl = self.lufs[si], self.lufs[ci]
            dl = abs(cl - sl) / LOUD_SCALE if not (np.isnan(sl) or np.isnan(cl)) else 0.5
            comp["loud"] = float(-w["loud"] * dl)

        comp["total"] = (comp["clap"] + comp["lib"] + comp["genre"] + comp["bpm"] + comp["key"]
                         + comp["era"] + comp.get("artist", 0.0) + comp.get("loud", 0.0))
        return comp


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Attune hybrid (V2) engine: CLAP + librosa + rules")
    ap.add_argument("--db", default=os.path.join(os.path.dirname(__file__), "..", "data", "mixer.db"))
    ap.add_argument("--seed", required=True)
    ap.add_argument("--size", type=int, default=25)
    a = ap.parse_args()
    eng = HybridEngine(a.db)
    mix = eng.mix(a.seed, a.size)
    if mix is None:
        print("seed not found / not embedded"); raise SystemExit(1)
    for i, p in enumerate(mix, 1):
        m = eng.meta.get(p, {})
        print(f"{i:2d}. {m.get('artist','?')} - {m.get('title', os.path.basename(p))}")


if __name__ == "__main__":
    main()
