"""Reference and base states for the yldot families (epic AIUE-9, PRD section 7.1).

Usage (from anywhere; paths in --state/--source are absolute or relative to the family directory):
    python make_base_state.py check <family> [--state FILE] [--fixed-point-only]
    python make_base_state.py make <family> --source FILE --seed N [--sigmas 0.02,0.03,0.05] [--accept-ratio BLOCK ...]

check  evaluates the family at a state (default reference_state.h5) with issfon=1 and prints nksol's
       convergence norm max|sfscal*yldot| next to the case's ftol and the L2 fnrm, and whether the state is
       a round-trip fixed point (below). Report only: the reference states are the pytests templates, not
       reconverged, converged or not (owner, 2026-10-19). With --fixed-point-only it skips nksol's scaling,
       whose Jacobian takes most of the time: an issfon=0 evaluation only checks that yldot is finite, then
       the round trip (test_states.py; owner, 2026-11-18, tracker T12).
make   restores --source and writes it, re-saved after one exmain, as reference_state.h5, then perturbs it
       with a seeded draw (log-normal on nis, tes, tis, ngs, tgs; sound-speed-scaled noise on ups; sigma*Te
       on phis) and writes that, re-saved the same way, as base_state.h5. It takes the smallest sigma at
       which every (equation, species) block of the raw yldot has an RMS at least 10x the reference
       state's, with the floor guards passing. The blocks come only from UEDGE's idx* arrays. Prints a
       TOML fragment for family.toml. --accept-ratio BLOCK (repeatable; a label as printed, e.g. idxtg[0], whose
       species index is 0-based: idxtg[0] is tg[1] of the reports, Fortran's first gas) lets that one block miss the 10x rule: the owner's recorded exception, for a family
       whose reference state is far from balance in it (owner, 2026-11-24, tracker T22). It accepts only named
       blocks; a name that is no block, or a block that meets the rule at the sigma taken, is refused (exit 2), so
       an acceptance cannot outlive its need. The fragment then also prints accepted_ratio.

Round-trip fixed points (owner, 2026-10-21, AIUE-140): exmain builds the solver unknowns yl from the saved
state (convert, bbb/convert.m), pandf converts them back (convsr_vo1), and after a converged call gridseq
re-saves the round-tripped values (bbb/griddubl.m). That round trip is not exact, so a second exmain from a
state as supplied starts from slightly different saved arrays and its yldot can differ by an ulp. A state
that has been through it once is a fixed point. make writes only such states: it refuses (exit 6) a
re-save that changes the source beyond round-off, or a written state that one more exmain still changes.
The re-save also overwrites saved values that are not unknowns (e.g. ngs of a neutral solved as an ion
species), so the floor guards run again on the re-saved base state.

Inertial atoms (isupgon(1) = 1, every family; indices Fortran, 1-based). The hydrogenic atoms are ion
species iigsp (ifld = 2 here, bbb/odesetup.m:918-919); ng(,,1) is a copy of ni(,,iigsp) (bbb/convert.m:282-284),
and with istgon(1) = 0 tg(,,1) is set from ti. The perturbation is not specific to them, and works through
the re-save (owner, 2026-10-22, AIUE-91: kept as is): (1) only the draw on nis(,,iigsp) counts, the re-save
replaces the draw on ngs(,,1) by it; (2) nis(,,iigsp) is neither an impurity nor a gas density, so its only
floor is the second guard, through the copy ngs(,,1) >= 0.1*ngbackg(1); (3) ups(,,iigsp) gets the same noise
as the ions, sigma*sqrt((Te+Ti)/mi); (4) with istgon(1) = 0 the draw on tgs(,,1) is replaced by tis.

Every UEDGE evaluation runs in a fresh child process (Forthon state is global), with HOME in an empty
temporary directory, UEDGE_BANNER=0 and one thread. A family directory holding .uedgerc.py is refused,
because import uedge would execute it. Exit codes: 0 ok, 2 usage or evaluation error, 3 a family the
owner has to look at (svrpkg/ifixpsor), 4 the idx* map is not a bijection onto the rows, 5 no sigma
passes the rule, 6 a guard failed (floors, a re-save beyond round-off, or a state that is not a
round-trip fixed point). A failed make leaves no base_state.h5 behind.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

FAMILIES = Path(__file__).resolve().parent.parent / "families"
STATE_VARS = ["nis", "ups", "tes", "tis", "phis", "ngs", "tgs"]
OPTIONAL_VARS = ["tipers"]  # hdf5_save adds these only if the build has them (src/uedge/hdf5.py:105-109)
IDX_ARRAYS = ["idxn", "idxu", "idxte", "idxti", "idxg", "idxtg", "idxphi"]
RATIO_MIN = 10.0  # owner, 2026-10-19
NEAR_FLOOR = 1.1  # a cell counts as "at the floor" when value <= NEAR_FLOOR * floor
BACKG_FRACTION = 0.1  # ng, impurity ni floors are this fraction of ngbackg, nzbackg (owner, 2026-10-19)
ROUNDTRIP_RTOL = 1e-14  # the re-save of a source state changes it by round-off only (AIUE-140: <= 2.1e-16 seen)


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def plus_zero(a):
    """a with every zero as +0.0. The round trip can re-save a zero as -0.0 (slab_fixlb2's ups at the corner ix = iy = 0,
    tracker T16); exmain then sets ylodt = 0*yl + yloext (bbb/odesolve.m:152), which turns that -0.0 into +0.0, so
    test_smoke.py's bitwise ylodt == y_c check of the timestep configuration fails. The fixed-point checks compare
    values (changes()), so a state written this way stays a round-trip fixed point."""
    a = np.asarray(a, dtype=float)
    return np.where(a == 0, 0.0, a)


def positive_state(pkg):
    """Set each saved variable of pkg (bbb, or a stand-in with the same attributes) to plus_zero of itself, before
    hdf5_save writes them."""
    for v in STATE_VARS:
        setattr(pkg, v, plus_zero(getattr(pkg, v)))


def saved_vars(d):
    """The datasets hdf5_save writes for this build: STATE_VARS plus the optional ones present in d."""
    return STATE_VARS + [v for v in OPTIONAL_VARS if v in d]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def data_sha256(path):
    """Hash of the bbb datasets (name, dtype, shape, bytes): hdf5_save stamps ctime/time, so the file hash
    differs on every run while the data does not."""
    import h5py
    h = hashlib.sha256()
    with h5py.File(path, "r") as hf:
        for v in sorted(hf["bbb"]):
            a = np.ascontiguousarray(hf["bbb"][v][()])
            h.update("{}:{}:{}".format(v, a.dtype.str, a.shape).encode())
            h.update(a.tobytes())
    return h.hexdigest()


# ---------------------------------------------------------------- child process side


def worker(job):
    """Runs in the child, cwd = family directory. Writes its results to job['out']."""
    family = Path.cwd()
    if (family / ".uedgerc.py").exists():
        print("refused: {} holds .uedgerc.py".format(family), file=sys.stderr)
        return 2
    code = compile((family / "input.py").read_text(), "input.py", "exec")
    exec(code, {"__name__": "__family_input__"})

    from uedge import bbb, com
    from uedge.hdf5 import hdf5_restore, hdf5_save

    svrpkg = bbb.svrpkg.tobytes().decode().strip() if hasattr(bbb.svrpkg, "tobytes") else str(bbb.svrpkg).strip()
    if svrpkg.strip("b'\" ") != "nksol" or int(bbb.ifixpsor) != 0:
        print("svrpkg={!r} ifixpsor={}: ask the owner (PRD section 6)".format(svrpkg, int(bbb.ifixpsor)),
              file=sys.stderr)
        return 3
    ftol_case = float(bbb.ftol)

    bbb.allocate()
    hdf5_restore(job["state"])
    bbb.restart = 1
    out = {"ftol_case": ftol_case}

    if job["mode"] == "roundtrip":
        # One exmain that takes no Newton step: convert builds yl from the saved state, pandf converts it back
        # (bbb/convert.m), and gridseq re-saves the round-tripped values into nis, ups, tes, ... (bbb/griddubl.m).
        # The result is a fixed point of that round trip (AIUE-140). Written in the hdf5_restore format.
        saved = STATE_VARS + [v for v in OPTIONAL_VARS if v in bbb.varlist()]
        for v in saved:
            out["before_" + v] = np.array(getattr(bbb, v)).copy()
        bbb.issfon = 0
        bbb.ftol = 1e50
        bbb.dtreal = 1e20
        bbb.exmain()
        if int(bbb.iterm) != 1:
            print("exmain ended with iterm={}, not 1".format(int(bbb.iterm)), file=sys.stderr)
            return 2
        if job.get("save_to"):
            positive_state(bbb)  # every zero as +0.0 (plus_zero): equal in value, so still a fixed point
            hdf5_save(job["save_to"], varlist=["bbb." + v for v in STATE_VARS])  # fresh list: hdf5_save appends
        for v in saved:
            out[v] = np.array(getattr(bbb, v)).copy()
        out["temin"] = float(bbb.temin)
        out["tgmin"] = float(bbb.tgmin)
        out["ngbackg"] = np.array(bbb.ngbackg).copy()
        out["nzbackg"] = np.array(bbb.nzbackg).copy()
        out["ev"] = float(bbb.ev)
        out["mi"] = np.array(bbb.mi).copy()
        for n in ("nhsp", "nisp", "nusp", "ngsp"):
            out[n] = int(getattr(com, n))
        out["ineudif"] = int(bbb.ineudif)
        np.savez(job["out"], **out)
        return 0

    bbb.issfon = job["issfon"]
    bbb.ftol = 1e50
    bbb.dtreal = 1e20
    bbb.exmain()
    neq = int(bbb.neq)
    if bbb.yl.size < neq + 2:
        print("yl holds {} entries, need neq+2 = {}".format(bbb.yl.size, neq + 2), file=sys.stderr)
        return 2
    bbb.yl[neq] = -1.0  # nksol-RHS flag
    bbb.yl[neq + 1] = 0.0  # nufak
    bbb.pandf(-1, -1, neq, 0.0, bbb.yl, bbb.yldot)

    out.update(neq=neq, yldot=bbb.yldot[:neq].copy(), sfscal=bbb.sfscal[:neq].copy(),
               isflxlde=int(bbb.isflxlde), conxe=np.array(bbb.conxe).copy(),
               hcxe=np.array(bbb.hcxe).copy(), sx=np.array(com.sx).copy(), gxf=np.array(com.gxf).copy(),
               uedge_ver=bbb.uedge_ver.tobytes().decode(errors="replace").strip()
               if hasattr(bbb.uedge_ver, "tobytes") else str(bbb.uedge_ver).strip())
    for name in IDX_ARRAYS:
        out[name] = np.array(getattr(bbb, name)).copy()
    np.savez(job["out"], **out)
    return 0


# ---------------------------------------------------------------- parent side


def run_child(family_dir, job, log):
    """One fresh process per evaluation; returns the loaded results."""
    with tempfile.TemporaryDirectory(prefix="yldot-home-") as home, \
            tempfile.TemporaryDirectory(prefix="yldot-out-") as outdir:
        job = dict(job, out=os.path.join(outdir, "out.npz"))
        env = dict(os.environ, HOME=home, UEDGE_BANNER="0", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_worker", json.dumps(job)],
                              cwd=family_dir, env=env, capture_output=True, text=True)
        log.write(proc.stdout + proc.stderr)
        if proc.returncode != 0:
            tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-20:])
            raise Stop(3 if proc.returncode == 3 else 2,
                       "child exit {} in {}:\n{}".format(proc.returncode, family_dir.name, tail))
        with np.load(job["out"]) as data:
            return {k: data[k] for k in data.files}


def resolve(family_dir, path):
    p = Path(path)
    return p if p.is_absolute() else (family_dir / p)


def norms(res):
    scaled = res["sfscal"] * res["yldot"]
    return float(np.max(np.abs(scaled))), float(np.sqrt(np.sum(scaled ** 2)))


def blocks(res):
    """(label, rows) per equation and species, from the idx* arrays only; checks the bijection."""
    neq = int(res["neq"])
    found = []
    for name in IDX_ARRAYS:
        idx = res[name]
        slices = [(name, idx)] if idx.ndim == 2 else [("{}[{}]".format(name, s), idx[:, :, s])
                                                      for s in range(idx.shape[2])]
        for label, a in slices:
            rows = a[a > 0].astype(np.int64) - 1
            if rows.size:
                found.append((label, rows))
    claimed = np.concatenate([r for _, r in found]) if found else np.array([], dtype=np.int64)
    counts = np.bincount(claimed, minlength=neq) if claimed.size else np.zeros(neq, dtype=np.int64)
    if claimed.size and claimed.max() >= neq:
        raise Stop(4, "idx* entries point past neq={} (max row {}): ask the owner".format(neq, claimed.max() + 1))
    if np.any(counts[:neq] != 1):
        missing = np.flatnonzero(counts[:neq] == 0)[:10] + 1
        twice = np.flatnonzero(counts[:neq] > 1)[:10] + 1
        raise Stop(4, "idx* map is not a bijection onto 1..{}: {} rows unclaimed (first {}), {} claimed "
                      "more than once (first {}): ask the owner".format(
                          neq, int(np.sum(counts[:neq] == 0)), missing.tolist(),
                          int(np.sum(counts[:neq] > 1)), twice.tolist()))
    return found


def floors(ref):
    """(array name, floor array broadcast to the array's shape), owner decision 2026-10-19."""
    out = []
    te_floor = ref["temin"] * ref["ev"]
    out.append(("tes", np.full(ref["tes"].shape, te_floor)))
    out.append(("tis", np.full(ref["tis"].shape, te_floor)))
    ngsp = int(ref["ngsp"])
    out.append(("tgs", np.full(ref["tgs"].shape, ref["tgmin"] * ref["ev"])))
    # ngbackg, nzbackg set soft background sources (bbb/bbb.v:68-81), not floors: converged states sit below them
    out.append(("ngs", BACKG_FRACTION * np.broadcast_to(ref["ngbackg"][:ngsp], ref["ngs"].shape)))
    nhsp, nisp = int(ref["nhsp"]), int(ref["nisp"])
    if nisp > nhsp:  # impurity species: ifld >= nhsp (0-based)
        imp = np.zeros(ref["nis"].shape)
        imp[:, :, nhsp:] = BACKG_FRACTION * np.broadcast_to(ref["nzbackg"][nhsp:nisp],
                                                            ref["nis"][:, :, nhsp:].shape)
        out.append(("nis_imp", imp))
    return out


def check_accepted(labels, accepted):
    """Stop(2) if an accepted block is not one of the family's blocks."""
    unknown = [a for a in accepted if a not in labels]
    if unknown:
        raise Stop(2, "--accept-ratio {}: no such block; the blocks are {}".format(", ".join(unknown),
                                                                                   ", ".join(labels)))


def judge(ratios, accepted):
    """Whether a sigma is taken: every block (label, ..., ratio) meets RATIO_MIN or is an accepted one. Stop(2) when
    it is taken and an accepted block meets the rule anyway: the acceptance is not needed and must not stay."""
    if not all(t[4] >= RATIO_MIN or t[0] in accepted for t in ratios):
        return False
    needless = [t[0] for t in ratios if t[0] in accepted and t[4] >= RATIO_MIN]
    if needless:
        raise Stop(2, "--accept-ratio {}: meets the rule (>= {:g}) at this sigma; drop it".format(", ".join(needless),
                                                                                             RATIO_MIN))
    return True


def perturb(ref, sigma, seed):
    rng = np.random.default_rng(seed)
    new = {v: ref[v].copy() for v in saved_vars(ref)}
    # Fixed draw order; the same seed for every sigma, so only the amplitude changes
    for v in ("nis", "tes", "tis", "ngs", "tgs"):
        new[v] = ref[v] * np.exp(sigma * rng.standard_normal(ref[v].shape))
    nusp = int(ref["nusp"])
    noise = rng.standard_normal(ref["ups"].shape)
    for ifld in range(nusp):
        cs = np.sqrt((ref["tes"] + ref["tis"]) / ref["mi"][ifld])
        new["ups"][:, :, ifld] = ref["ups"][:, :, ifld] + sigma * cs * noise[:, :, ifld]
    new["phis"] = ref["phis"] + sigma * (ref["tes"] / ref["ev"]) * rng.standard_normal(ref["phis"].shape)
    return new


def guards(ref, new):
    """Hard failures, never a clamp or a re-draw. Returns the guard summary for family.toml."""
    for v in saved_vars(new):
        if not np.all(np.isfinite(new[v])):
            bad = np.argwhere(~np.isfinite(new[v]))[0].tolist()
            raise Stop(6, "{} is not finite at {}".format(v, bad))
    for v in ("nis", "ngs"):
        if np.any(new[v] <= 0):
            raise Stop(6, "{} <= 0 at {} (log(ng) guard for ineudif=3; densities)".format(
                v, np.argwhere(new[v] <= 0)[0].tolist()))
    summary = {}
    for name, floor in floors(ref):
        v = "nis" if name == "nis_imp" else name
        sel = floor > 0
        below_new = sel & (new[v] < floor)
        below_ref = sel & (ref[v] < floor)
        near_new = int(np.sum(sel & (new[v] <= NEAR_FLOOR * floor)))
        near_ref = int(np.sum(sel & (ref[v] <= NEAR_FLOOR * floor)))
        if np.any(below_new & ~below_ref):
            cell = np.argwhere(below_new & ~below_ref)[0].tolist()
            raise Stop(6, "{} drops below its floor at {}: {:.4e} < {:.4e}".format(
                name, cell, new[v][tuple(cell)], floor[tuple(cell)]))
        if near_new > near_ref:
            raise Stop(6, "{}: {} cells within {}x the floor at base, {} at the reference".format(
                name, near_new, NEAR_FLOOR, near_ref))
        summary[name] = {"near_floor_ref": near_ref, "near_floor_base": near_new,
                         "below_floor_ref": int(np.sum(below_ref))}
    return summary


def write_state(template, target, new):
    """base_state.h5: a copy of reference_state.h5 with the perturbed datasets."""
    import h5py
    shutil.copyfile(template, target)
    with h5py.File(target, "r+") as hf:
        for v in saved_vars(new):
            ds = hf["bbb"][v]
            if ds.shape != new[v].shape:
                raise Stop(2, "{}: dataset shape {} != array shape {}".format(v, ds.shape, new[v].shape))
            ds[...] = new[v]


def read_back(path, expect):
    import h5py
    with h5py.File(path, "r") as hf:
        for v in saved_vars(expect):
            if v not in hf["bbb"]:
                raise Stop(2, "{} lacks bbb/{}".format(path, v))
            if not np.array_equal(hf["bbb"][v][()], expect[v]):
                raise Stop(2, "{}: bbb/{} differs from the array written".format(path, v))


def roundtrip(family_dir, state, log, save_to=None):
    """One exmain at state in a fresh child (allocate resets nxold, so ueinit copies, never interpolates); with
    save_to, the re-saved state is written there."""
    job = {"mode": "roundtrip", "state": str(state)}
    if save_to is not None:
        job["save_to"] = str(save_to)
    return run_child(family_dir, job, log)


def changes(res):
    """Entries of each saved array that the round trip changed."""
    return {v: int(np.sum(res[v] != res["before_" + v])) for v in saved_vars(res)}


def check_roundoff(res, name):
    """The re-save of a source state may change it by round-off only (no Newton step, nothing else)."""
    for v in ("nis", "ups", "tes", "tis", "ngs", "tgs", "phis"):
        before, after = res["before_" + v], res[v]
        d = before != after
        if d.any():
            rel = float(np.max(np.abs(after[d] - before[d]) / np.abs(before[d])))
            if not rel <= ROUNDTRIP_RTOL:
                raise Stop(6, "{}: exmain changed {} beyond round-off (max relative {:.3e} > {:g}): ask the owner"
                              .format(name, v, rel, ROUNDTRIP_RTOL))


def require_fixed_point(family_dir, state, log):
    """A fresh exmain at the written state must change no saved entry."""
    n = changes(roundtrip(family_dir, state, log))
    if sum(n.values()):
        raise Stop(6, "{}: {} is not a round-trip fixed point; one exmain changes {}".format(
            family_dir.name, Path(state).name, {v: k for v, k in n.items() if k}))


def limiter_count(res):
    """Faces where the electron parallel heat-flux limiter dominates (qr >= 1); report only."""
    if int(res["isflxlde"]) != 0:
        return None
    csh = res["sx"] * res["hcxe"] * res["gxf"]
    ok = (csh > 0) & (res["conxe"] > 0)
    qr = np.sqrt(csh[ok] / res["conxe"][ok]) - 1.0
    return int(np.sum(qr >= 1.0))


def cmd_check(args, log):
    family_dir = FAMILIES / args.family
    state = resolve(family_dir, args.state)
    if args.fixed_point_only:
        res = run_child(family_dir, {"mode": "eval", "state": str(state), "issfon": 0}, log)
        if not np.all(np.isfinite(res["yldot"])):
            raise Stop(2, "{}: non-finite yldot at {}".format(args.family, state.name))
        n = sum(changes(roundtrip(family_dir, state, log)).values())
        print("{:9s} state={} neq={} yldot_finite=true fixed_point={} roundtrip_changes={}".format(
            args.family, state.name, int(res["neq"]), str(n == 0).lower(), n))
        return 0
    res = run_child(family_dir, {"mode": "eval", "state": str(state), "issfon": 1}, log)
    fmax, fnrm = norms(res)
    ftol = float(res["ftol_case"])
    if not (np.isfinite(fmax) and np.isfinite(fnrm)):
        raise Stop(2, "{}: non-finite yldot at {}".format(args.family, state.name))
    n = sum(changes(roundtrip(family_dir, state, log)).values())
    print("{:9s} state={} neq={} fmax={:.4e} ftol={:.1e} fnrm={:.4e} converged={} fixed_point={} "
          "roundtrip_changes={}".format(args.family, state.name, int(res["neq"]), fmax, ftol, fnrm,
                                        str(fmax <= ftol).lower(), str(n == 0).lower(), n))
    return 0


def cmd_make(args, log):
    family_dir = FAMILIES / args.family
    source = resolve(family_dir, args.source)
    reference = family_dir / "reference_state.h5"
    base = family_dir / "base_state.h5"
    raw = family_dir / "base_state.raw.h5"  # the perturbed state before its re-save; removed below
    try:
        return make_states(args, log, family_dir, source, reference, base, raw)
    except Stop:
        if base.exists():  # never leave a base state that failed a gate (or belongs to the old reference)
            base.unlink()
        raise
    finally:
        if raw.exists():
            raw.unlink()


def make_states(args, log, family_dir, source, reference, base, raw):
    ref = roundtrip(family_dir, source, log, save_to=reference)
    check_roundoff(ref, source.name)
    source_changes = changes(ref)
    read_back(reference, ref)
    require_fixed_point(family_dir, reference, log)

    ref_eval = run_child(family_dir, {"mode": "eval", "state": str(reference), "issfon": 0}, log)
    found = blocks(ref_eval)
    accepted = list(dict.fromkeys(args.accept_ratio))
    check_accepted([label for label, _ in found], accepted)
    sigmas = [float(s) for s in args.sigmas.split(",")]
    chosen = None
    for sigma in sigmas:
        new = perturb(ref, sigma, args.seed)
        try:
            guards(ref, new)
        except Stop as stop:
            print("sigma={}: guard failed: {}".format(sigma, stop))
            chosen = ("guard", sigma, stop)
            break
        write_state(reference, raw, new)
        read_back(raw, new)
        new = roundtrip(family_dir, raw, log, save_to=base)
        try:
            guard_summary = guards(ref, new)  # again: the re-save overwrites saved values that are not unknowns
        except Stop as stop:
            print("sigma={}: guard failed after the re-save: {}".format(sigma, stop))
            chosen = ("guard", sigma, stop)
            break
        read_back(base, new)
        require_fixed_point(family_dir, base, log)
        base_eval = run_child(family_dir, {"mode": "eval", "state": str(base), "issfon": 0}, log)
        if int(base_eval["neq"]) != int(ref_eval["neq"]):
            raise Stop(2, "neq differs between reference and base")
        ratios = []
        for label, rows in found:
            r_ref = float(np.sqrt(np.mean(ref_eval["yldot"][rows] ** 2)))
            r_base = float(np.sqrt(np.mean(base_eval["yldot"][rows] ** 2)))
            ratio = np.inf if r_ref == 0 and r_base > 0 else (0.0 if r_base == 0 else r_base / r_ref)
            ratios.append((label, rows.size, r_ref, r_base, ratio))
        worst = min(ratios, key=lambda t: t[4])
        print("sigma={}: min block ratio {:.3g} ({})".format(sigma, worst[4], worst[0]))
        if judge(ratios, accepted):
            chosen = ("ok", sigma, ratios, guard_summary, base_eval)
            break
    if chosen is None or chosen[0] != "ok":
        for label, n, r_ref, r_base, ratio in ratios if chosen is None else []:
            print("  {:12s} rows={:5d} rms_ref={:.3e} rms_base={:.3e} ratio={:.3g}".format(
                label, n, r_ref, r_base, ratio))
        if base.exists():
            base.unlink()
        if chosen is not None:
            raise chosen[2]
        raise Stop(5, "{}: no sigma in {} gives every block{} ratio >= {}: ask the owner".format(
            args.family, sigmas, " (but the accepted {})".format(", ".join(accepted)) if accepted else "",
            RATIO_MIN))

    _, sigma, ratios, guard_summary, base_eval = chosen
    for label, n, r_ref, r_base, ratio in ratios:
        print("  {:12s} rows={:5d} rms_ref={:.3e} rms_base={:.3e} ratio={:.3g}".format(
            label, n, r_ref, r_base, ratio))
    print("\n# --- family.toml fragment ---")
    print("[perturbation]")
    print("sigma = {}".format(sigma))
    print("seed = {}".format(args.seed))
    print('rule = "every (equation, species) block: RMS(raw yldot at base) / RMS(at reference) >= {:g}"'.format(
        RATIO_MIN))
    kept = [t[4] for t in ratios if t[0] not in accepted]
    print("min_block_ratio = {}{}".format("{:.4g}".format(min(kept)) if kept else "nan",
                                          "  # over the blocks not accepted" if accepted else ""))
    if accepted:
        print("accepted_ratio = {{ {} }}  # the owner's exceptions to the rule (--accept-ratio)".format(
            ", ".join('"{}" = {:.4g}'.format(t[0], t[4]) for t in ratios if t[0] in accepted)))
    print('floors = "te, ti >= temin*ev; tg >= tgmin*ev; ng >= {0:g}*ngbackg(igsp); impurity ni >= {0:g}*nzbackg(ifld)"'
          .format(BACKG_FRACTION))
    print("near_floor_factor = {}".format(NEAR_FLOOR))
    for name, s in guard_summary.items():
        print("near_floor_{} = {{ reference = {}, base = {} }}".format(name, s["near_floor_ref"],
                                                                     s["near_floor_base"]))
    print('base_state_sha256 = "{}"'.format(sha256(base)))
    print('reference_state_sha256 = "{}"'.format(sha256(reference)))
    print('base_state_data_sha256 = "{}"'.format(data_sha256(base)))
    print('reference_state_data_sha256 = "{}"'.format(data_sha256(reference)))
    print('source_state_sha256 = "{}"'.format(sha256(source)))
    print("roundtrip_fixed_point = true  # both states: one exmain changes no saved entry (AIUE-140)")
    print("roundtrip_changes_source = {{ {} }}".format(", ".join("{} = {}".format(v, n)
                                                                for v, n in source_changes.items())))
    print("\n[limiter_report]")
    lim_ref, lim_base = limiter_count(ref_eval), limiter_count(base_eval)
    if lim_ref is None:
        print('note = "isflxlde != 0: not computed"')
    else:
        print("flalfe_qr_ge_1_reference = {}".format(lim_ref))
        print("flalfe_qr_ge_1_base = {}".format(lim_base))
    return 0


def main(argv):
    if len(argv) > 1 and argv[1] == "_worker":
        return worker(json.loads(argv[2]))
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="report nksol's convergence norm at a state")
    p.add_argument("family")
    p.add_argument("--state", default="reference_state.h5")
    p.add_argument("--fixed-point-only", action="store_true",
                   help="no nksol scaling: an issfon=0 finite check of yldot, then the round trip (test_states.py)")
    p = sub.add_parser("make", help="write reference_state.h5 and base_state.h5")
    p.add_argument("family")
    p.add_argument("--source", required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--sigmas", default="0.02,0.03,0.05")
    p.add_argument("--accept-ratio", action="append", default=[], metavar="BLOCK",
                   help="accept that this block misses the ratio rule (the owner's decision; repeatable); a label as "
                        "printed, species 0-based, e.g. idxtg[0] for tg[1]")
    p.add_argument("--log", help="child output log (default: discarded)")
    p_check = sub.choices["check"]
    p_check.add_argument("--log", help="child output log (default: discarded)")
    args = parser.parse_args(argv[1:])
    if not (FAMILIES / args.family / "input.py").exists():
        print("no family {} under {}".format(args.family, FAMILIES), file=sys.stderr)
        return 2
    log = open(args.log, "a") if args.log else open(os.devnull, "w")
    try:
        return (cmd_check if args.cmd == "check" else cmd_make)(args, log)
    except Stop as stop:
        print(str(stop), file=sys.stderr)
        return stop.code
    finally:
        log.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
