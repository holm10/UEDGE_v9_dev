"""tests/compat: the provenance group in saves (T258). Every UEDGE step runs in a fresh child of the installed build."""
import json
import os
import subprocess
import sys

import pytest

# The child: a slab case (the snapshot's reference allocation) with a deterministic state, then one subcommand
CHILD = r"""
import hashlib, json, os, sys
cmd, args = sys.argv[1], sys.argv[2:]
sys.argv = sys.argv[:1] + ["--dummy"]
import urllib.request
def _off(*a, **k):
    raise OSError("offline")
urllib.request.urlopen = _off
import numpy as np
import h5py
import uedge
from uedge import bbb, com
from uedge.hdf5 import hdf5_save, hdf5_restore, hdf5_restore_dump
from uedge.compat import provenance, schema

def slab():
    com.nxleg[0, :] = [0, 2]; com.nxcore[0, :] = [0, 4]; com.nycore[0] = 0; com.nysol[0] = 2; com.nyout[0] = 0
    com.geometry = "snull"; com.nhsp = 1; com.ngsp = 1; bbb.mhdgeo = -1; bbb.gengrid = 1; bbb.newgeo = 1
    bbb.allocate()

def state():
    rng = np.random.default_rng(7)
    for n in ("nis", "tes", "tis", "ups", "phis", "ngs", "tgs", "ni", "te", "ti", "up", "phi", "ng", "tg"):
        a = getattr(bbb, n)
        a[...] = rng.uniform(1.0, 2.0, a.shape)

def zero(names):
    for n in names:
        a = getattr(bbb, n)
        a[...] = 0.0

def groups(hf):
    if "restore" in hf:
        return {"bbb": hf["restore/bbb"]}
    return {g: hf[g] for g in hf if g != "provenance"}

out = {}
if cmd == "make":
    d = args[0]
    slab(); state()
    hdf5_save(os.path.join(d, "new.h5"))
    real = provenance.write_provenance
    provenance.write_provenance = lambda h5, prov=None: None
    hdf5_save(os.path.join(d, "old.h5"))
    def boom(h5, prov=None):
        h5.create_group("provenance").attrs["half"] = 1
        raise RuntimeError("forced")
    provenance.write_provenance = boom
    hdf5_save(os.path.join(d, "failed.h5"))
    provenance.write_provenance = real
    with h5py.File(os.path.join(d, "new.h5"), "r") as src, h5py.File(os.path.join(d, "uetools.h5"), "w") as dst:
        dst.create_group("restore")
        src.copy("bbb", dst["restore"])
        src.copy("provenance", dst)
    out["read"] = provenance.read_provenance(os.path.join(d, "new.h5"))
    out["record"] = provenance._build_info()
    out["cwd"] = os.getcwd()
    provenance._build_info = lambda: None  # an editable install: no build record
    out["no_record"] = provenance.collect_provenance()["attrs"]
elif cmd == "restore":
    path, reader = args
    slab()
    with h5py.File(path, "r") as hf:
        saved = {g: {n: d[()] for n, d in grp.items() if isinstance(d, h5py.Dataset)} for g, grp in groups(hf).items()}
    zero([n for n in saved["bbb"] if n in ("nis", "tes", "tis", "ups", "phis", "ngs", "tgs", "ni", "te", "ti", "up",
                                            "phi", "ng", "tg")])
    if reader == "hdf5_restore":
        hdf5_restore(path)
        check = {"bbb": [n for n in ("tes", "tis", "ups", "nis", "phis", "ngs", "tgs") if n in saved["bbb"]]}
    else:
        hdf5_restore_dump(path, quiet=True)
        check = {g: list(v) for g, v in saved.items()}
    bad, n = [], 0
    for g, names in check.items():
        mod = getattr(uedge, g)
        for name in names:
            n += 1
            live, want = np.asarray(getattr(mod, name)), np.asarray(saved[g][name])
            if live.dtype.kind in "SU":
                continue
            if live.shape != want.shape or not np.array_equal(live, want):
                bad.append("%s.%s" % (g, name))
    out.update(compared=n, bad=bad, prov=provenance.read_provenance(path) is not None)
elif cmd == "files":
    d = args[0]
    from uedge import aph, api, flx
    def write(name, text):
        with open(os.path.join(d, name), "w") as f:
            f.write(text)
    def roles():
        return provenance.file_inputs(provenance._packages())
    write("gridue_t", "  4  2\n 1.0 2.0\n" + "x" * 50 + "\n" + "runid of the synthetic grid\n\n")
    bbb.GridFileName = "gridue_t"
    out["generated"] = sorted(roles())  # slab: gengrid = 1, mhdgeo = -1, istabon = 7, isimpon = 0
    bbb.gengrid = 0
    calls = []
    real = provenance.hashlib.sha256
    def counting(*a):
        calls.append(1)
        return real(*a)
    provenance.hashlib.sha256 = counting
    f1 = roles()
    n1 = len(calls)
    f2 = roles()
    n2 = len(calls)
    with open("gridue_t", "a") as f:
        f.write("changed runid\n")
    f3 = roles()
    provenance.hashlib.sha256 = real
    out.update(grid=[f1["grid"], f2["grid"], f3["grid"]], calls=[n1, n2, len(calls)],
               want=hashlib.sha256(open("gridue_t", "rb").read()).hexdigest())
    write("gridue_blank", "  4  2\n 1.0 2.0\n 1.000000000000000E+00 2.0E+00 3.0E+00\n" + " " * 60 + "\n")
    bbb.GridFileName = "gridue_blank"
    out["grid_blank"] = roles()["grid"]
    bbb.gengrid = 1
    # EFIT files: mhdgeo = 1 with gengrid = 1 reads both (flxrun), not with mdsefit
    write("a_t", "aeqdsk first line\n 1 2\n"); write("g_t", "geqdsk first line   3 65 65\n 1.0\n")
    com.aeqdskfname = "a_t"; com.geqdskfname = "g_t"; bbb.mhdgeo = 1
    out["efit"] = {k: v for k, v in roles().items() if k in ("aeqdsk", "geqdsk")}
    flx.mdsefit = 1
    out["efit_mds"] = sorted(roles())
    flx.mdsefit = 0; bbb.mhdgeo = -1
    # aphread: per istabon, through findFile (aphdir, data_directory, the cwd; the bare name unless isaphdir = 1)
    os.makedirs("aphd")
    write("aphd/rates.adpak", "header line\n label kept in the file " + "y" * 200 + "\n 1 2 3\n")
    write("rates.adpak", "cwd copy\n other label\n")
    write("aphd/ehr1.dat", "ehr1 first line\n 1.0\n")
    write("aphd/nwfits", " 1.0 2.0\n")
    write("aphd/ehr2.dat", "\x00\x01 not text\n 1.0\n")
    aph.aphdir = "aphd"; aph.isaphdir = 1
    com.istabon = 1
    out["adpak"] = roles()
    aph.labelht = "label UEDGE kept"
    out["adpak_label"] = roles()["aph_rates.adpak"]
    aph.labelht = ""
    aph.isaphdir = 0
    out["adpak_cwd"] = roles()["aph_rates.adpak"]
    aph.isaphdir = 1
    com.istabon = 8; out["ehr1"] = roles()
    com.istabon = 4; out["nwfits"] = roles()
    com.istabon = 9; out["ehr2"] = roles()
    com.istabon = 2; out["strahl"] = roles()  # in no directory: name only
    com.istabon = 7; out["campbell"] = sorted(roles())
    # b2frates (readmc, apidir/<name>): hydrogenic for istabon = 16; impurity for ismctab = 2 and isimpon 4..7
    os.makedirs("apid")
    for n in ("hyd_t", "imp1_t", "imp2_t"):
        write("apid/" + n, " idcod idtyp 1 id1\n label of " + n + "\n")
    api.apidir = "apid"
    com.nhdf = 1; com.hdfilename[0] = "hyd_t"; com.istabon = 16
    out["hyd"] = roles()
    com.nzspt = 1; bbb.isimpon = 6; bbb.ismctab = 2; com.nzdf = 2
    com.mcfilename[0] = "imp1_t"; com.mcfilename[1] = "imp2_t"
    com.labelrt[0] = "kept label of imp1_t"
    out["imp"] = roles()
    com.mcfilename[1] = ""  # a blank slot: apidir + "/" names a directory, never recorded
    out["imp_blank"] = roles()["mcfilename_2"]
    com.mcfilename[1] = "imp2_t"
    com.istabon = 7
    # INEL tables (isimpon = 3: inelrad; 4..7 with ismctab = 1: inelmc), Post tables (isimpon = 2 or 7)
    write("inelrad_t", " &inrad\n terad = 1.0\n /\n"); write("inelmc_t", " 1.0 2.0\n")
    write("mist_t", "post header line\n\n\n\n 6\n")
    api.inelrad[0] = "inelrad_t"; api.inelmc[0] = "inelmc_t"; com.coronalimpfname = "mist_t"
    bbb.isimpon = 3; out["inel3"] = roles()
    bbb.isimpon = 5; bbb.ismctab = 1; out["inel5"] = roles()
    bbb.isimpon = 2; out["post"] = roles()
    bbb.isimpon = 0
    # CRUMPET (ismolcrm != 0 and ishymol = 1): findFile from crmdir, then aphdir
    os.makedirs("crm")
    write("crm/n_t", "crumpet n header\n 1.0\n"); write("aphd/e_t", "crumpet e header\n 1.0\n")
    aph.crmdir = "crm"; aph.crmnfname = "n_t"; aph.crmefname = "e_t"; bbb.ismolcrm = 1.0; bbb.ishymol = 1
    out["crm"] = roles()
    aph.crmnfname = os.path.join(d, "private", "n_absent")  # a path typed into the setting, not found
    out["crm_absent"] = roles()["crumpet_n"]
    bbb.ishymol = 0
    # every attribute of every entry: no directory or path
    out["values"] = [str(v) for f in (out["adpak"], out["hyd"], out["imp"], out["crm"], out["strahl"],
                                      {"a": out["imp_blank"], "b": out["crm_absent"]}) for e in f.values()
                     for v in e.values()]
    out["cwd"] = os.getcwd()
print("RESULT " + json.dumps(out, default=str))
"""


def child(*args, cwd):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["HOME"] = str(cwd)
    r = subprocess.run([sys.executable, "-I", "-c", CHILD] + [str(a) for a in args], cwd=str(cwd), env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
    assert r.returncode == 0, r.stdout[-3000:]
    line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")]
    assert line, r.stdout[-3000:]
    return json.loads(line[-1][len("RESULT "):]), r.stdout


@pytest.fixture(scope="module")
def saves(tmp_path_factory):
    d = tmp_path_factory.mktemp("saves")
    res, log = child("make", d, cwd=d)
    return d, res, log


BUILD_ATTRS = ("git_sha", "git_branch", "git_commit_date_iso", "git_dirty", "build_options")


def test_new_save_has_the_group_and_reads_back(saves, schema):
    import h5py
    d, res, _ = saves
    with h5py.File(str(d / "new.h5"), "r") as hf:
        assert "provenance" in hf and "bbb" in hf
        g = hf["provenance"]
        assert set(g) == {"files"}  # no inputs group: the inputs are UETOOLS's (owner D11)
        attrs = set(g.attrs)
    want = {"schema", "uedge_ver", "changes_version", "changes_sha256", "entries"}
    assert want <= attrs and not attrs - want - set(BUILD_ATTRS), sorted(attrs)
    read = res["read"]
    dev = schema.load(schema.data_path("snapshots", "dev.json"))
    assert read["attrs"]["entries"] == dev["entries"]
    changes = schema.load(schema.data_path("changes.json"))
    assert read["attrs"]["changes_version"] == changes["entries"][-1]["id"]
    assert read["attrs"]["changes_sha256"] == schema.sha256_file(schema.data_path("changes.json"))
    # the build fields are the installed record's, copied (none when the build has no record)
    record = res["record"]
    if record is None:
        assert not attrs & set(BUILD_ATTRS)
    else:
        for k in BUILD_ATTRS[:4]:
            assert read["attrs"].get(k) == record.get(k), k
        assert read["attrs"]["build_options"] == record["options"]
    # the slab case reads no file; nothing in the group names the directory
    assert read["files"] == {}
    assert res["cwd"] not in json.dumps(read)


def test_without_a_build_record_no_build_fields(saves):
    _, res, _ = saves
    attrs = res["no_record"]
    assert not set(attrs) & set(BUILD_ATTRS), sorted(attrs)
    assert {"schema", "uedge_ver", "changes_version", "entries"} <= set(attrs)


@pytest.mark.parametrize("name", ["new.h5", "old.h5"])
@pytest.mark.parametrize("reader", ["hdf5_restore", "hdf5_restore_dump"])
def test_both_readers_restore_the_saved_values(saves, name, reader):
    d, _, _ = saves
    res, _ = child("restore", d / name, reader, cwd=d)
    assert res["compared"] > 0 and res["bad"] == []
    assert res["prov"] == (name == "new.h5")


def test_uetools_layout_reads_with_hdf5_restore(saves):
    d, _, _ = saves
    res, _ = child("restore", d / "uetools.h5", "hdf5_restore", cwd=d)
    assert res["compared"] > 0 and res["bad"] == [] and res["prov"]


def test_forced_failure_still_writes_the_save(saves):
    import h5py
    d, _, log = saves
    with h5py.File(str(d / "failed.h5"), "r") as hf:
        assert "bbb" in hf and "provenance" not in hf  # the partial group is removed
        assert len(hf["bbb"]) > 5
    assert "provenance not written" in log and "RuntimeError: forced" in log
    res, _ = child("restore", d / "failed.h5", "hdf5_restore_dump", cwd=d)
    assert res["bad"] == [] and not res["prov"]


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("files")
    res, _ = child("files", d, cwd=d)
    return d, res


def sha(path):
    import hashlib
    with open(str(path), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def test_grid_by_its_runid_hashed_once_per_state(files):
    d, res = files
    assert res["generated"] == []  # a generated slab grid reads no file
    first, second, third = res["grid"]
    assert first["name"] == "gridue_t" and first["var"] == "bbb.GridFileName" and first["found"]
    assert first["header"] == "runid of the synthetic grid"  # the last line (grd/grdread.m rdgrid)
    assert third["header"] == "changed runid" and third["sha256"] == res["want"] != first["sha256"]
    assert first["sha256"] == second["sha256"]
    assert res["grid_blank"]["found"] and "header" not in res["grid_blank"]  # a blank runid: no data line instead
    n1, n2, n3 = res["calls"]
    assert n1 >= 1 and n2 == n1 and n3 == n1 + 1  # cached; the changed file hashed again, nothing else


def test_efit_files_when_flxrun_reads_them(files):
    d, res = files
    assert res["efit"]["aeqdsk"]["header"] == "aeqdsk first line"
    assert res["efit"]["geqdsk"]["header"] == "geqdsk first line   3 65 65"
    assert res["efit"]["geqdsk"]["sha256"] == sha(d / "g_t")
    assert "aeqdsk" not in res["efit_mds"] and "geqdsk" not in res["efit_mds"]


def test_aph_file_follows_istabon_and_find_file(files):
    d, res = files
    assert sorted(res["adpak"]) == ["aph_rates.adpak"]
    e = res["adpak"]["aph_rates.adpak"]
    assert e["name"] == "rates.adpak" and e["var"] == "com.istabon" and e["sha256"] == sha(d / "aphd" / "rates.adpak")
    # readrt's label line (line 2 after one column, at most 120 characters), or the label UEDGE kept
    assert e["header"] == ("label kept in the file " + "y" * 200)[:120]
    assert res["adpak_label"]["header"] == "label UEDGE kept"
    assert res["adpak_cwd"]["sha256"] == sha(d / "rates.adpak")  # isaphdir = 0: the bare name in the cwd
    assert res["ehr1"]["aph_ehr1.dat"]["header"] == "ehr1 first line"
    assert "header" not in res["nwfits"]["aph_nwfits"]  # data from the first line
    assert res["ehr2"]["aph_ehr2.dat"]["found"] and "header" not in res["ehr2"]["aph_ehr2.dat"]  # not text
    assert res["strahl"] == {"aph_rates.strahl": {"name": "rates.strahl", "var": "com.istabon", "found": False}}
    assert res["campbell"] == []


def test_b2frates_tables_and_their_labels(files):
    d, res = files
    assert sorted(res["hyd"]) == ["hdfilename_1"]
    assert res["hyd"]["hdfilename_1"]["header"] == "label of hyd_t"
    imp = res["imp"]
    assert sorted(imp) == ["hdfilename_1", "mcfilename_1", "mcfilename_2"]
    assert imp["mcfilename_1"]["header"] == "kept label of imp1_t"  # com.labelrt(1), set by the impurity read
    assert imp["mcfilename_2"]["header"] == "label of imp2_t"
    assert imp["hdfilename_1"]["header"] == "label of hyd_t"  # labelrt(1) is the impurity table's
    assert imp["mcfilename_2"]["sha256"] == sha(d / "apid" / "imp2_t")
    assert res["imp_blank"] == {"name": "", "var": "com.mcfilename", "found": False}  # not the directory's name


def test_inel_and_post_tables(files):
    d, res = files
    assert sorted(res["inel3"]) == ["inelrad"] and "header" not in res["inel3"]["inelrad"]
    assert sorted(res["inel5"]) == ["inelmc"] and "header" not in res["inel5"]["inelmc"]
    assert sorted(res["post"]) == ["coronal"] and res["post"]["coronal"]["header"] == "post header line"


def test_crumpet_files_from_crmdir_then_aphdir(files):
    d, res = files
    crm = res["crm"]
    assert crm["crumpet_n"]["sha256"] == sha(d / "crm" / "n_t") and crm["crumpet_n"]["header"] == "crumpet n header"
    assert crm["crumpet_e"]["sha256"] == sha(d / "aphd" / "e_t")
    assert res["crm_absent"] == {"name": "n_absent", "var": "aph.crmnfname", "found": False}  # never the typed path


def test_no_path_in_any_entry(files):
    d, res = files
    for v in res["values"]:
        assert "/" not in v and res["cwd"] not in v and str(d) not in v, v


def test_provenance_without_a_build_record_does_no_git_lookup(tmp_path):
    """src/uedge/_provenance.py alone, in a git checkout without _build_info.json: no git or build field (D11)."""
    import importlib.util
    import shutil
    pkg = tmp_path / "src" / "uedge"
    pkg.mkdir(parents=True)
    src = os.path.join(os.path.dirname(__file__), "..", "..", "src", "uedge")
    shutil.copy(os.path.join(src, "_provenance.py"), str(pkg))
    (pkg / "VERSION").write_text("1.2.3\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    spec = importlib.util.spec_from_file_location("t258_provenance", str(pkg / "_provenance.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["t258_provenance"] = mod  # dataclasses looks the module up
    try:
        spec.loader.exec_module(mod)
        calls = []
        real = subprocess.check_output
        subprocess.check_output = lambda *a, **k: calls.append(a) or real(*a, **k)
        try:
            prov = mod.get_uedge_provenance()
        finally:
            subprocess.check_output = real
    finally:
        del sys.modules["t258_provenance"]
    assert calls == []
    assert (prov.git_commit, prov.git_branch, prov.git_commit_date_iso, prov.git_dirty, prov.build_type) == (
        None, None, None, None, None)
    assert prov.version == "1.2.3"
    assert prov.as_text() == "UEDGE version 1.2.3"
    assert "Git" not in prov.bibtex() and "Git" not in prov.apa()
