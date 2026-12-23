"""describe.py - songs by a description in words, inside the running app.

The fingerprint model was trained on sound and text together, so "calm instrumental piano"
has a place in the same space as every song's stored fingerprint. This module turns a
description into that place with the model's text half, exported once to ONNX, and ranks
songs by how near they sit to it. No torch, no transformers: onnxruntime and the
`tokenizers` package only, which is why the installed program can do it.

src/textsearch.py does the same thing with the heavy stack and stays as the reference
this file's model was checked against (mixer-ng/clap_onnx_work/t1_export_text.py:
40 descriptions, cosine 1.000000, the same 25 songs for every one).

Only a library whose fingerprints came from the trained weights can be searched this way.
The Hugging Face release's text half was never trained (ISSUES.md row 81), so for a
library of that kind there is nothing honest to offer and available() says so.

Two files, both beside this module in models/ or in a folder the caller names:
  clap_text.onnx             input_ids, attention_mask (int64) -> one unit vector of 512
  clap_text_tokenizer.json   the model's own tokenizer, as the `tokenizers` package reads it
"""
from __future__ import annotations

import os
import threading
import time

import numpy as np

MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
MODEL_FILE = "clap_text.onnx"
TOKENIZER_FILE = "clap_text_tokenizer.json"
CLAP_WEIGHTS = "music_audioset_epoch_15_esc_90.14"   # must match embed_onnx.CLAP_WEIGHTS
MAX_TOKENS = 128         # longer text is cut, well inside the 512 positions the model has
MAX_CHARS = 300
IDLE_SECONDS = 600       # the model is about half a gigabyte in memory; let it go when unused

NOT_TRAINED = ("This library's sound fingerprints are the earlier kind, which were never "
               "matched to words. Preferences, Library, Sound fingerprints moves a library "
               "across; after that it can be searched by description.")
NO_SONGS = ("No song in this library has a sound fingerprint yet. Scan your music first; "
            "after that, songs can be found by description.")
NO_MODEL = ("The file that reads descriptions is not in this copy of Attune, so songs "
            "cannot be found by description here.")
NO_TOKENIZERS = ("This copy of Attune was built without the piece that splits a description "
                 "into words, so songs cannot be found by description here.")
DAMAGED = ("The file that reads descriptions is damaged in this copy of Attune, so nothing was "
           "searched. Installing Attune again puts a good one back, and your library and settings "
           "stay as they are.")


def find_files(extra_dirs=()):
    """(model_path, tokenizer_path) from the first folder that holds the model, or
    (None, None). The tokenizer may sit beside the model or in models/."""
    for d in list(extra_dirs) + [MODELS_DIR]:
        if not d:
            continue
        m = os.path.join(d, MODEL_FILE)
        if os.path.isfile(m) and os.path.getsize(m) > 1_000_000:
            for td in (d, MODELS_DIR):
                t = os.path.join(td, TOKENIZER_FILE)
                if os.path.isfile(t):
                    return m, t
    return None, None


class Describer:
    """Turns descriptions into fingerprint-space vectors. Loads nothing until the first
    description is asked for, and lets the model go after IDLE_SECONDS without one."""

    def __init__(self, extra_dirs=()):
        self.extra_dirs = tuple(extra_dirs)
        self._lock = threading.Lock()
        self._sess = None
        self._tok = None
        self._used = 0.0
        self._timer = None
        self._cache = {}                 # text -> vector, a few dozen at most

    # ------------------------------------------------------------------ can it be used
    def available(self, trained_fingerprints):
        """(True, "") when a description can be searched for in this library with this
        build, else (False, the sentence that says why). Cheap: looks at files only."""
        # What this copy lacks is said before what the library lacks: moving a library to the
        # newer fingerprints takes about 1.6 seconds a song, and nobody should spend that
        # only to learn afterwards that the description file was never here.
        model, tok = find_files(self.extra_dirs)
        if not model:
            return False, NO_MODEL
        try:
            import tokenizers  # noqa: F401
        except ImportError:
            return False, NO_TOKENIZERS
        if not trained_fingerprints:
            return False, NOT_TRAINED
        return True, ""

    # ------------------------------------------------------------------ the model
    def _load(self):
        model, tok = find_files(self.extra_dirs)
        if not model:
            raise RuntimeError(NO_MODEL)
        try:
            from tokenizers import Tokenizer
        except ImportError:
            raise RuntimeError(NO_TOKENIZERS)
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.log_severity_level = 3
        try:
            sess = ort.InferenceSession(model, sess_options=so, providers=["CPUExecutionProvider"])
        except Exception:
            # a file cut short or changed on disk: onnxruntime's own message is a path and
            # "Protobuf parsing failed", which tells a person nothing they can do
            raise RuntimeError(DAMAGED)
        said = (sess.get_modelmeta().custom_metadata_map or {}).get("clap_weights")
        if said != CLAP_WEIGHTS:
            raise RuntimeError(f"The description model in this copy was made from {said or 'unnamed'} "
                               f"weights, and this build's fingerprints come from {CLAP_WEIGHTS}. "
                               "Nothing was searched.")
        try:
            tk = Tokenizer.from_file(tok)
        except Exception:
            raise RuntimeError(DAMAGED)
        tk.enable_truncation(max_length=MAX_TOKENS)
        tk.no_padding()
        self._sess, self._tok = sess, tk

    def _arm_idle(self):
        if self._timer is not None:
            self._timer.cancel()
        t = threading.Timer(IDLE_SECONDS, self._idle)
        t.daemon = True
        t.start()
        self._timer = t

    def _idle(self):
        with self._lock:
            if self._sess is not None and time.time() - self._used >= IDLE_SECONDS - 1:
                self._sess = self._tok = None

    def loaded(self):
        return self._sess is not None

    def vector(self, text):
        """The unit vector of 512 for a description. Raises RuntimeError with a sentence
        for the user when it cannot be made, ValueError when there is no text."""
        text = " ".join(str(text or "").split())[:MAX_CHARS]
        if not text:
            raise ValueError("no description")
        with self._lock:
            v = self._cache.get(text)
            if v is not None:
                return v
            if self._sess is None:
                self._load()
            try:
                enc = self._tok.encode(text)
                out = self._sess.run(None, {
                    "input_ids": np.array([enc.ids], np.int64),
                    "attention_mask": np.array([enc.attention_mask], np.int64)})[0][0]
            finally:
                # also when the run fails: a loaded model that nothing can use is let go
                # after the same wait, not held until Attune closes
                self._used = time.time()
                self._arm_idle()
            v = np.asarray(out, np.float32)
            n = float(np.linalg.norm(v))
            if not np.isfinite(n) or n <= 1e-9:
                raise RuntimeError("The file that reads descriptions gave no usable answer "
                                   "for those words.")
            v = v / n
            if len(self._cache) > 64:
                self._cache.clear()
            self._cache[text] = v
            return v


def rank(X, vec, among=None, n=100):
    """The n rows of X (unit fingerprints, one a song) nearest the description's vector,
    best first, as (row, score) pairs. `among` limits the search to those rows."""
    if X is None or len(X) == 0:
        return []
    if among is None:
        idx = np.arange(len(X))
        scores = X @ vec
    else:
        idx = np.asarray(list(among), dtype=np.int64)
        if idx.size == 0:
            return []
        scores = X[idx] @ vec
    n = max(1, min(int(n), idx.size))
    part = np.argpartition(-scores, n - 1)[:n]
    part = part[np.argsort(-scores[part], kind="stable")]
    return [(int(idx[k]), float(scores[k])) for k in part]
