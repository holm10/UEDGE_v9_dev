"""Provenance of a save (epic T159 6, ticket T258; owner decision D11): which build and change log made it, and which
external input files the run's settings read.

``hdf5_save`` writes a top-level ``provenance`` group next to ``bbb`` (UETOOLS writes the same group next to
``restore``) with ``write_provenance``; a failure while collecting or writing it never blocks the save:
``hdf5_save`` prints a message and writes the save without the group. ``read_provenance(file)`` returns the group as
a dict, or ``None`` for a save without it. The inputs themselves are not recorded (D11: UETOOLS keeps them, #376).

Layout of the group:

- attributes: ``schema``, ``uedge_ver``, ``changes_version`` (the change log's last entry id) and ``changes_sha256``,
  ``entries`` (JSON text: the ``entries`` list of the installed ``dev.json``); and only when ``_build_info.json``
  exists next to the package (wheels and ``pip install .``; ``setup.py`` writes it at build time), its ``git_sha``,
  ``git_branch``, ``git_commit_date_iso`` and ``git_dirty`` as written there (a field the record holds as null is left
  out) and ``build_options`` (JSON text of its ``options``). Without the file none of these is written: no git lookup,
  no placeholder (git describes the checkout as it is now, not the code that was compiled).
- ``files/<role>``: one group per external input file the settings select, as the Fortran readers choose it (see
  ``file_inputs``): attributes ``name`` (the base name, never a directory or a path), ``var`` (the setting that names
  or selects it), ``found``, and for a found file ``size``, ``sha256`` and, for a format with a text header, ``header``
  (one line as written, at most ``HEADER_CHARS`` characters; for a grid file its runid). Never the contents. Hashes
  are cached per process by resolved path, size and modification time (``hdf5_save`` runs on every intermediate
  save of ``rundt``); the cache key holds the path, the save does not.
"""
import hashlib
import json
import os

from . import schema

PROVENANCE_SCHEMA = 1
GROUP = "provenance"
HEADER_CHARS = 120
# The _build_info.json fields copied as written (setup.py build_info), and its options as build_options
BUILD_FIELDS = ("git_sha", "git_branch", "git_commit_date_iso", "git_dirty")

# aph/aphread.m:33-128: the file aphread reads per com.istabon, and where its header is. "label": the line readrt
# keeps as aph.labelht (line 2 after one column, '(1x,1a120)', aph/aphread.m:328); "first": a text line readehr1 or
# readehr2 reads and discards before the data (aph/aphread.m:528-533, 628-629); None: the data start at once (readeh,
# readatmc, readnw). istabon 16 reads com.hdfilename through readmc (below); 0 and 7 read no file.
APH_FILES = {1: (("rates.adpak", "label"),), 2: (("rates.strahl", "label"),),
             3: (("eh.dat", None), ("atmc.dat", None)), 4: (("nwfits", None),), 5: (("nwfits", None),),
             6: (("nwfits", None),), 8: (("ehr1.dat", "first"),), 9: (("ehr2.dat", "first"),),
             10: (("ehr2.dat", "first"),), 11: (("thin.dat", "first"),), 12: (("thickLyA.dat", "first"),),
             13: (("thickAllLy.dat", "first"),), 14: (("ehrtau.dat", "first"),), 15: (("ehrtau.dat", "first"),),
             17: (("ehr5.dat", "first"),)}

_hash_cache = {}


def _str(v):
    """A Forthon string variable (a numpy bytes array or a bytes scalar) as a str without trailing blanks or NULs;
    arrays element-wise."""
    import numpy as np
    a = np.asarray(v)
    if a.dtype.kind in "SU":
        items = [x.decode("latin-1") if isinstance(x, bytes) else str(x) for x in a.ravel(order="F")]
        items = [x.rstrip(" \x00") for x in items]
        return items[0] if a.size == 1 else items
    return v


def sha256_cached(path):
    """sha256 hex digest of a file, cached per process by (real path, size, mtime_ns)."""
    real = os.path.realpath(path)
    st = os.stat(real)
    key = (real, st.st_size, st.st_mtime_ns)
    h = _hash_cache.get(key)
    if h is None:
        d = hashlib.sha256()
        with open(real, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                d.update(block)
        h = d.hexdigest()
        _hash_cache[key] = h
    return h


def _line(raw, skip=0):
    """One header line as text from column skip, at most HEADER_CHARS characters, trailing blanks dropped; None if it
    is not text."""
    if b"\x00" in raw:
        return None
    text = raw.decode("utf-8", errors="replace").rstrip("\r\n")[skip:skip + HEADER_CHARS]
    return text.rstrip()


def _text_line(path, index, skip=0):
    """Line ``index`` (0-based) of a text file from column ``skip``, from its first 64 kB; None when it has fewer
    lines."""
    with open(path, "rb") as f:
        lines = f.read(1 << 16).split(b"\n")
    return _line(lines[index], skip) if len(lines) > index else None


def _numbers(text):
    """True when every blank-separated token of the line reads as a number (a data line, not a header)."""
    try:
        for t in text.split():
            float(t.replace("D", "E").replace("d", "e"))
    except ValueError:
        return False
    return True


def _last_line(path):
    """A text gridue's runid: its last non-blank line (grd/grdread.m:258-290, rdgrid's last read), unless that line is
    numbers, which means the runid line was blank (grd/grdwrit.m writes it as a60)."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        f.seek(max(0, size - 4096))
        lines = [ln for ln in f.read().split(b"\n") if ln.strip()]
    text = _line(lines[-1]) if lines else None
    return None if not text or _numbers(text) else text


def _hdf5_runid(path):
    """The runid an hdf5 gridue holds (grid/com/runid, which uedge.gridue.read_gridue sets as com.runid)."""
    import h5py
    with h5py.File(path, "r") as hf:
        v = hf["grid"]["com"]["runid"][()]
    v = _str(v)
    if isinstance(v, list):
        v = v[0] if v else ""
    return _line(v.encode("utf-8") if isinstance(v, str) else bytes(v))


def _base(path):
    """The file's base name: never a directory or a path (owner D11). A name ending in a separator (a blank file
    name after a directory) gives ""."""
    return os.path.basename(path or "")


def _entry(var, path, header=None):
    """The record of one input file: base name, the setting, found, and size, sha256 and header when found.

    header: None, or a function of the path giving the header line (or None); a failure there drops the header
    only."""
    e = {"name": _base(path), "var": var, "found": bool(path) and os.path.isfile(path)}
    if e["found"]:
        e["size"] = os.path.getsize(path)
        e["sha256"] = sha256_cached(path)
        if header is not None:
            try:
                h = header(path)
            except Exception:  # noqa: BLE001 - a header is a convenience; the hash identifies the file
                h = None
            if h:
                e["header"] = h
    return e


def _find_file(base, dir1, dir2, flag):
    """aph/aphread.m:262-300 findFile: with flag 1, dir1/base, dir2/base, then base, the first that exists (the
    directories as written, so an empty one gives /base); otherwise base itself. None when flag is 1 and none
    exists (findFile then leaves its result unset and the reader stops)."""
    if flag != 1:
        return base
    for p in (dir1 + "/" + base, dir2 + "/" + base, base):
        if os.path.isfile(p):
            return p
    return None


def _first_or_label(label):
    """Header for a b2frates or ADPAK/STRAHL file: the label UEDGE kept from it when one is given, else the line the
    reader keeps (line 2 after its first column, '(1x,1a120)')."""
    def header(path):
        if label:
            return _line(label.encode("utf-8"))
        return _text_line(path, 1, skip=1)
    return header


def _first_line(path):
    return _text_line(path, 0)


def file_inputs(mods):
    """{role: entry} of the external input files the running case's settings select, each as the Fortran reader
    opens it (paths relative to the current directory as Fortran's are). A selected file that is not found is an
    entry with its name and found = False."""
    def get(pkg, name, default=None):
        m = mods.get(pkg)
        if m is None or name not in m.varlist():
            return default
        return _str(getattr(m, name))

    def ints(pkg, name, default=0):
        v = get(pkg, name)
        try:
            return int(v)
        except (TypeError, ValueError):
            return default

    def items(pkg, name):
        v = get(pkg, name)
        return v if isinstance(v, list) else [v] if v is not None else []

    out = {}

    def add(role, var, path, header=None, name=None):
        if path is None:  # findFile found no candidate: the name only
            out[role] = {"name": _base(name), "var": var, "found": False}
        else:
            out[role] = _entry(var, path, header)

    # Grid: allocate reads the gridue's parameters whenever gengrid = 0 (bbb/odesetup.m:150-177, readgridpars), and
    # nphygeo reads the grid for mhdgeo = 1 or 2 with gengrid = 0 and for mhdgeo outside -2..2 unless manualgrid
    # (bbb/geometry.m:660-730); with com.isgriduehdf5 = 1 uedge.gridue reads it, else as <name>.hdf5
    mhdgeo, gengrid = ints("bbb", "mhdgeo", -1), ints("bbb", "gengrid", 1)
    if gengrid == 0 or (mhdgeo not in (-2, -1, 0, 1, 2) and ints("bbb", "manualgrid") == 0):
        grid = get("bbb", "GridFileName") or ""
        if ints("com", "isgriduehdf5") == 1:
            path = grid if os.path.isfile(grid) or not os.path.isfile(grid + ".hdf5") else grid + ".hdf5"
            add("grid", "bbb.GridFileName", path, _hdf5_runid)
        else:
            add("grid", "bbb.GridFileName", grid, _last_line)
    # EFIT files: flxrun (mhdgeo = 1, gengrid = 1, not manualgrid; bbb/geometry.m:665-681) reads them through
    # readefit unless flx.mdsefit (flx/flxread.m:27-29); both start with a text line (flx/flxread.m:240, 419)
    if mhdgeo == 1 and gengrid == 1 and ints("bbb", "manualgrid") == 0 and ints("flx", "mdsefit") == 0:
        add("aeqdsk", "com.aeqdskfname", get("com", "aeqdskfname") or "", _first_line)
        add("geqdsk", "com.geqdskfname", get("com", "geqdskfname") or "", _first_line)

    # Hydrogenic rates: aphread's branch on istabon (aph/aphread.m:33-128), through findFile from aphdir,
    # data_directory and the current directory
    istabon = ints("com", "istabon", 7)
    aphdir, ddir, isaphdir = get("aph", "aphdir") or "", get("aph", "data_directory") or "", ints("aph", "isaphdir", 1)
    labelht = get("aph", "labelht") or ""
    for base, kind in APH_FILES.get(istabon, ()):
        header = _first_or_label(labelht) if kind == "label" else _first_line if kind == "first" else None
        add("aph_" + base, "com.istabon", _find_file(base, aphdir, ddir, isaphdir), header, name=base)

    # b2frates tables (api/fimp.m:265-426 readmc: apidir/<name>, header line 2 kept as com.labelrt(i)): hydrogenic
    # ones for istabon = 16, impurity ones for ismctab = 2 with isimpon 4..7 and impurity species
    # (bbb/odesetup.m:1170-1203); the impurity read comes second and overwrites labelrt(1:nzdf)
    apidir = get("api", "apidir") or ""
    isimpon, nzspt, ismctab = ints("bbb", "isimpon"), ints("com", "nzspt"), ints("bbb", "ismctab", 1)
    impurity_mc = 4 <= isimpon <= 7 and nzspt > 0 and ismctab == 2
    labelrt = items("com", "labelrt")
    nzdf = ints("com", "nzdf", 1) if impurity_mc else 0
    if istabon == 16:
        for i, base in enumerate(items("com", "hdfilename")[:ints("com", "nhdf", 1)]):
            label = labelrt[i] if i >= nzdf and i < len(labelrt) else ""
            add("hdfilename_%d" % (i + 1), "com.hdfilename", apidir + "/" + base, _first_or_label(label))
    if impurity_mc:
        for i, base in enumerate(items("com", "mcfilename")[:nzdf]):
            label = labelrt[i] if i < len(labelrt) else ""
            add("mcfilename_%d" % (i + 1), "com.mcfilename", apidir + "/" + base, _first_or_label(label))
    # INEL tables (api/inelrates.m inelinput): inelrad for the average-ion model (isimpon = 3, a namelist), inelmc
    # for the multi-charge models with ismctab = 1 (numbers from the first line); no header in either
    if isimpon == 3 and nzspt > 0:
        add("inelrad", "api.inelrad", (items("api", "inelrad") or [""])[0])
    if 4 <= isimpon <= 7 and nzspt > 0 and ismctab == 1:
        add("inelmc", "api.inelmc", (items("api", "inelmc") or [""])[0])
    # Post coronal tables (api/apip93.m readpost, isimpon = 2 or 7): four text lines read and discarded first
    if isimpon in (2, 7):
        add("coronal", "com.coronalimpfname", get("com", "coronalimpfname") or "", _first_line)
    # CRUMPET (aph/aphread.m:185-249 crumpetread, ismolcrm != 0 and ishymol = 1): findFile from crmdir then aphdir,
    # a text line first (readcrumpetn/readcrumpete)
    try:
        crm = float(get("bbb", "ismolcrm", 0.0)) != 0.0
    except (TypeError, ValueError):
        crm = False
    if crm and ints("bbb", "ishymol") == 1:
        crmdir = get("aph", "crmdir") or ""
        for role, name in (("crumpet_n", "crmnfname"), ("crumpet_e", "crmefname")):
            base = get("aph", name) or ""
            add(role, "aph." + name, _find_file(base, crmdir, aphdir, isaphdir), _first_line, name=base)
    return out


def _build_info():
    """The installed build's record (setup.py writes uedge/_build_info.json at build time), or None without one."""
    import uedge
    p = os.path.join(os.path.dirname(os.path.abspath(uedge.__file__)), "_build_info.json")
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _change_log():
    cpath = schema.data_path("changes.json")
    out = {}
    if os.path.exists(cpath):
        entries = schema.load(cpath).get("entries", [])
        out["changes_version"] = entries[-1]["id"] if entries else "none"
        out["changes_sha256"] = schema.sha256_file(cpath)
    else:
        out["changes_version"] = "none"
    out["entries"] = json.dumps(schema.load(schema.data_path("snapshots", "dev.json")).get("entries", []))
    return out


def _packages():
    import uedge
    return {p: getattr(uedge, p) for p in schema.PACKAGES if getattr(uedge, p, None) is not None}


def collect_provenance():
    """The provenance of the running case as a dict: attrs and files {role: entry}."""
    mods = _packages()
    attrs = {"schema": PROVENANCE_SCHEMA, "uedge_ver": _str(mods["bbb"].uedge_ver)}
    attrs.update(_change_log())
    info = _build_info()
    if info is not None:
        attrs.update((k, info[k]) for k in BUILD_FIELDS if info.get(k) is not None)
        if info.get("options") is not None:
            attrs["build_options"] = json.dumps(info["options"], sort_keys=True)
    return {"attrs": attrs, "files": file_inputs(mods)}


def write_provenance(h5, prov=None):
    """Write the provenance group into an open h5py File (or group); returns the group. Replaces an existing one."""
    prov = prov or collect_provenance()
    if GROUP in h5:
        del h5[GROUP]
    g = h5.create_group(GROUP)
    for k, v in prov["attrs"].items():
        g.attrs[k] = v
    gf = g.create_group("files")
    for role, e in prov["files"].items():
        gr = gf.create_group(role)
        for k, v in e.items():
            gr.attrs[k] = v
    return g


def _attr(v):
    import numpy as np
    if isinstance(v, bytes):
        return v.decode("utf-8", errors="replace")
    if isinstance(v, np.generic):
        return v.item()
    return v


def read_provenance(file):
    """The provenance group of a save as a dict {attrs, files {role: attrs}}, with ``entries`` and ``build_options``
    decoded from JSON, or None when the save has none."""
    import h5py
    with h5py.File(file, "r") as hf:
        if GROUP not in hf:
            return None
        g = hf[GROUP]
        attrs = {k: _attr(v) for k, v in g.attrs.items()}
        for k in ("entries", "build_options"):
            if isinstance(attrs.get(k), str):
                attrs[k] = json.loads(attrs[k])
        files = {r: {k: _attr(v) for k, v in gr.attrs.items()} for r, gr in g.get("files", {}).items()}
    return {"attrs": attrs, "files": files}
