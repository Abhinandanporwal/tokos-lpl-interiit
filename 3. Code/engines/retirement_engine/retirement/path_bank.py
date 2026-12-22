"""A stored BANK of simulated paths for the  path generator (RE-144): generate the paths once, read them in a fraction of a second.

What is stored: the zero-mean LOG SHOCKS of every model class (after all adjustments, caps and the slow components; volatility_scale 1), shape paths x months x classes, float64, built with the
generator's own per-path streams. A request reads the first N paths and first M months (np.load memory map), applies what the generator applies AFTER the shocks (volatility_scale, the return
table, the inflation line, derived classes) and returns the same array set as `generate_monthly(..., as_arrays=True)` (equal to the last digit for chunks of two or more paths).

Safeguards (each one is tested):
  - the bank is served only when the request matches the build: seed, default copula and cap settings, months <= bank months, paths <= bank paths; anything else returns (None, reason) and the
    caller falls back to live generation (parallel); settings applied after the shocks (volatility_scale, return_table, inflation, widen) are served at read time;
  - the metadata records the sha256 of calibration.json, monthly_adjustment.json and yearly_adjustment.json: a changed configuration refuses the bank;
  - a PER-PATH CRC32 (computed at build, stored in the metadata) is checked over every path a request reads, so damage ANYWHERE in the served rows is refused (an audit showed that a spot
    check of three paths alone served damaged and composite banks);
  - a LIVE SPOT CHECK at every load regenerates three paths (first, middle, last of the served slice) with the live generator and refuses the bank if they differ by more than 1e-9 (this
    catches a stale bank after a code change and a wrong build, whatever the metadata says; 1e-9 is above the 1e-11 noise between CPUs and below any model change);
  - a build takes a lock file (one build at a time), writes to a unique temporary name that is removed on failure, hashes it, renames it to a VERSIONED name (bank_shocks_<sha12>.npy) and writes
    the metadata last: a crashed build leaves no valid bank, and a rebuild never has to replace a file that a reader has mapped (Windows would refuse); old versions are removed best-effort;
  - the file is opened read-only (memory map); `verify` re-hashes the whole file and every path.
What a bank cannot serve: other seeds, the t copula, other caps / variance ceiling / monthly adjustment / slow components / dependence weight, horizons or path counts above the build, a custom
calibration object. The bank is not shipped (792 MB for 10,000 paths x 900 months); `tools/build_path_bank.py` builds it in about half a minute on 8 cores.
Messages name the bank folder by its last name only (never an absolute path: they end up in scenario-set notes and engine flags).
"""
import gc
import hashlib
import json
import math
import os
import pathlib
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import path_generator as G

FORMAT = 2
META, LOCK = "bank_meta.json", "bank.lock"
SERVED = ("copula", "copula_df", "shock_cap", "monthly_cap_factor", "yearly_cap_sd", "variance_ceiling", "monthly_adjustment", "slow_component", "dependence_weight")   # must equal the build
CONFIG = ("calibration.json", "monthly_adjustment.json", "yearly_adjustment.json", "volatility_regime.json")       #: the regime scales the stored shocks
TOL = 1e-9


def _sha(path):
    """sha256 of a text file after CRLF -> LF (a Windows checkout does not change it)"""
    return hashlib.sha256(pathlib.Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _sha_big(path, block=1 << 24):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(block)
            if not b:
                return h.hexdigest()
            h.update(b)


def _config_hashes():
    return {n: _sha(G.ROOT / "config" / n) for n in CONFIG if (G.ROOT / "config" / n).exists()}


def _crcs(block):
    """crc32 of every path of a (paths, months, classes) float64 block"""
    return [zlib.crc32(np.ascontiguousarray(block[i]).tobytes()) for i in range(block.shape[0])]


def _chunk(args):
    months, n, seed, p0 = args
    part = G.generate_monthly(months, n, seed, None, first_path=p0, as_arrays="shocks")["class_return"]
    return part, _crcs(part)


def _edges(paths, chunk):
    """chunk boundaries with no chunk of fewer than two paths (a one-path chunk differs from the rest by about 2e-16: another matrix routine)"""
    e = list(range(0, paths, int(chunk))) + [paths]
    if len(e) > 2 and e[-1] - e[-2] < 2:
        del e[-2]
    return e


def _name(folder):
    return pathlib.Path(folder).name or "bank"


def _data_file(folder, meta):
    return pathlib.Path(folder) / meta["data_file"]


def build_bank(folder, paths=10000, months=900, seed=1, workers=None, chunk=500):
    """Builds the bank in `folder` (made if needed) and returns the metadata. One build at a time (a lock file); the previous bank stays valid until the new one is complete."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths, months, seed = int(paths), int(months), int(seed)
    if paths < 2:
        raise ValueError("a bank needs at least two paths")
    workers = int(workers) if workers else max(1, min(8, (os.cpu_count() or 2) - 1))
    try:
        fd = os.open(folder / LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise RuntimeError("another build is running in this folder (lock file %s): if none is, delete the lock file" % LOCK) from None
    tag = "%d_%d" % (os.getpid(), int(time.time() * 1000))
    tmp, tmpm = folder / ("bank_shocks.%s.tmp" % tag), folder / ("%s.%s.tmp" % (META, tag))
    mm = None
    try:
        os.write(fd, ("%d %f" % (os.getpid(), time.time())).encode())
        t0 = time.time()
        s = G._settings(None)
        cal = G.load_calibration()
        K = len(cal["classes_order"])
        mm = np.lib.format.open_memmap(tmp, mode="w+", dtype=np.float64, shape=(paths, months, K))
        edges = _edges(paths, chunk)
        jobs = [(months, edges[i + 1] - edges[i], seed, edges[i]) for i in range(len(edges) - 1)]
        crc = []
        with ProcessPoolExecutor(workers) as pool:
            for (m, n, sd, p0), (part, c) in zip(jobs, pool.map(_chunk, jobs)):
                mm[p0:p0 + n] = part
                crc += c
        mm.flush()
        del mm
        data_sha = _sha_big(tmp)
        size = os.path.getsize(tmp)
        data_file = "bank_shocks_%s.npy" % data_sha[:12]
        os.replace(tmp, folder / data_file)
        meta = {"format": FORMAT, "built_by": "retirement/path_bank.py", "paths": paths, "months": months, "seed": seed, "classes": list(cal["classes_order"]),
                "settings": dict({k: s[k] for k in SERVED}, volatility_regime=s.get("volatility_regime")), "config_sha256": _config_hashes(), "code_sha256": _sha(G.ROOT / "retirement" / "path_generator.py"),
                "numpy": np.__version__, "data_file": data_file, "data_sha256": data_sha, "data_bytes": size, "path_crc32": crc, "build_seconds": round(time.time() - t0, 1),
                "meaning": "zero-mean monthly log shocks of the model's classes, volatility_scale 1; real return = exp(shock * volatility_scale + ln(1 + yearly average) / 12) - 1"}
        tmpm.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
        os.replace(tmpm, folder / META)                                    # the metadata is written last: no metadata, no valid bank
        for f in folder.glob("bank_shocks_*.npy"):                         # old versions, best effort (Windows refuses while a reader has one mapped)
            if f.name != data_file:
                try:
                    f.unlink()
                except OSError:
                    pass
        return meta
    finally:
        mm = None                                                          # Windows cannot delete a file that is still mapped
        gc.collect()
        os.close(fd)
        for f in (tmp, tmpm, folder / LOCK):
            try:
                f.unlink()
            except OSError:
                pass


def info(folder):
    p = pathlib.Path(folder) / META
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def verify(folder):
    """Full check: the data hash and size, every path's crc32, the configuration hashes, a spot check. Returns a list of problems (empty = fine)."""
    folder = pathlib.Path(folder)
    m = info(folder)
    if m is None or not _data_file(folder, m).exists():
        return ["no bank in %s" % _name(folder)]
    out = []
    f = _data_file(folder, m)
    if os.path.getsize(f) != m["data_bytes"]:
        return ["the data file has another size than recorded"]
    if _sha_big(f) != m["data_sha256"]:
        out.append("the data file's sha256 differs from the record")
    try:
        L = np.load(f, mmap_mode="r")
    except (ValueError, OSError):
        return out + ["the data file cannot be read (damaged header)"]
    bad = [i for i, c in enumerate(_crcs(L)) if c != m["path_crc32"][i]]
    if bad:
        out.append("%d path(s) differ from their recorded crc32 (first: path %d)" % (len(bad), bad[0]))
    cur = _config_hashes()
    out += ["configuration changed since the build: %s" % n for n in CONFIG if cur.get(n) != m["config_sha256"].get(n)]
    scen, why = serve(folder, min(24, m["months"]), min(5, m["paths"]), m["seed"])
    if scen is None:
        out.append(why)
    return out


def serve(folder, months, paths, seed, settings=None, calibration=None, real_return=None, inflation=None, first_month=None):
    """(array set, None) when the bank can serve the request, else (None, the reason): it never raises for a bank problem. The set equals generate_monthly(..., as_arrays=True)."""
    folder = pathlib.Path(folder)
    try:
        m = info(folder)
    except (OSError, ValueError):
        return None, "the metadata of the bank in %s cannot be read" % _name(folder)
    if m is None or not _data_file(folder, m).exists():
        return None, "no bank in %s" % _name(folder)
    if m.get("format") != FORMAT:
        return None, "the bank has another format version"
    if calibration is not None:
        return None, "a custom calibration object is not served by the bank"
    months, paths, seed = int(months), int(paths), int(seed)
    if months < 1 or paths < 1:
        return None, "months and paths must be at least 1"
    if seed != m["seed"]:
        return None, "the bank was built with seed %d, the request has seed %d" % (m["seed"], seed)
    if months > m["months"] or paths > m["paths"]:
        return None, "the request (%d paths x %d months) is larger than the bank (%d x %d)" % (paths, months, m["paths"], m["months"])
    s = G._settings(settings)
    diff = [k for k in SERVED + ("volatility_regime",) if s.get(k) != m["settings"].get(k)]          #: a bank built with another volatility regime (or before it existed) is not served
    if diff:
        return None, "the request changes settings the bank cannot serve: %s" % ", ".join(diff)
    cur = _config_hashes()
    bad = [n for n in CONFIG if cur.get(n) != m["config_sha256"].get(n)]
    if bad:
        return None, "the configuration changed since the bank was built (%s): rebuild it" % ", ".join(bad)
    f = _data_file(folder, m)
    if os.path.getsize(f) != m["data_bytes"]:
        return None, "the data file has another size than recorded: damaged"
    try:
        L = np.load(f, mmap_mode="r")                                      # allow_pickle stays False: an object array is refused
        if L.shape != (m["paths"], m["months"], len(m["classes"])) or L.dtype != np.float64:
            return None, "the data file has another shape or type than recorded: damaged"
        rows = np.asarray(L[:paths])                                       # the served paths with all their months: contiguous, and what the crc32 covers
        crc = _crcs(rows)
        if crc != m["path_crc32"][:paths]:
            first = next(i for i in range(paths) if crc[i] != m["path_crc32"][i])
            return None, "path %d differs from its recorded crc32: the bank file is damaged" % first
        # live generation of ONE path: the notes, the inflation line and the check of the final numbers (return table, volatility_scale) for path 0
        live = G.generate_monthly(months, 1, seed, s, None, real_return, inflation, first_month, as_arrays=True)
        classes_out = live["classes"]
        order = m["classes"]
        src = [order.index(c) if c in order else order.index(G.DERIVED[c]) for c in classes_out]
        rr, cfg = G._means(s["return_table"], real_return)
        off, _ = G._anchor_offsets(classes_out, rr, cfg, s, calibration or G.load_calibration())       #: the same offsets live generation uses (compound classes and arithmetic-anchored ones)
        mu = np.array([off[c] for c in classes_out])
        pshift, _ = G.premium_shifts(classes_out, s, seed, paths, 0, calibration or G.load_calibration(), cfg, real_return)     #: the per-path premium shifts of live generation
        arr = np.exp(rows[:, :months][:, :, src] * float(s["volatility_scale"]) + mu + (0.0 if pshift is None else pshift[:, None, :])) - 1.0           # what generate_monthly applies after the shocks
        del rows
        if not np.allclose(arr[0], live["class_return"][0], rtol=0, atol=TOL):
            return None, "spot check failed on path 0: the bank does not match live generation (stale or damaged)"
        base = {k: s[k] for k in G.DEFAULTS}
        base.update({k: m["settings"][k] for k in SERVED})
        base["volatility_scale"] = 1.0
        for j in sorted({paths // 2, paths - 1} - {0}):
            chk = G.generate_monthly(months, 1, seed, base, None, None, None, None, first_path=j, as_arrays="shocks")["class_return"][0]
            if not np.allclose(chk, L[j, :months], rtol=0, atol=TOL):
                return None, "spot check failed on path %d: the bank does not match live generation (stale or damaged)" % j
    except (ValueError, OSError) as exc:                                    # a damaged header, a file that vanished, a request live generation itself refuses (it will raise the same there)
        return None, "the bank could not be read or checked (%s)" % type(exc).__name__
    out = dict(live)
    out["class_return"], out["paths"], out["first_path"] = arr, paths, 0
    drift = ("code changed since the build but the checks passed" if _sha(G.ROOT / "retirement" / "path_generator.py") != m["code_sha256"] else "code unchanged since the build")
    out["notes"] = list(live["notes"]) + ["paths read from the stored bank (%d paths x %d months, built with seed %d, data sha256 %s...), every served path checked against its crc32 and three against live "
                                          "generation; %s%s" % (m["paths"], m["months"], m["seed"], m["data_sha256"][:12], drift,
                                                                "" if m.get("numpy") == np.__version__ else "; numpy %s now, %s at the build" % (np.__version__, m.get("numpy")))]
    return out, None
