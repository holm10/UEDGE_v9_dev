"""Which rate files of tests/yldot/data a family's runs read, against its family.toml rate_files list (tracker T220).

Usage (from anywhere):
    python rate_file_reads.py check [FAMILY ...] [--scope default|readers|all] [--jobs N]

Fortran opens files Python cannot see, so the reads are observed by absence. Each run executes in a sandbox
<tmp>/families/<family>/ (a symlink to every entry of the real family directory) beside <tmp>/data/, which holds
only chosen files. The decks reach the rate files only as ../../data from the family directory (aph.aphdir,
api.apidir, com.coronalimpfname; e.g. families/d_only/input.py:19-21), so the sandbox redirects every read;
the POST hook paths_in_sandbox fails a run whose paths lead elsewhere. A missing file stops the run, and the
readers name it on a "not found" or "Cannot find" line of the message or the log tail: findFile prints
"Cannot find <name> in:" (aph/aphread.m:213-251) before aphread's xerrab, which does not name it; readpost,
readmc and readrates name it in their xerrab (api/apip93.m:18-29, api/fimp.m:300-313, api/apifcn.m:250-257).
readrates also prints the name of a file it did read, hence the line filter.

A run's read set is found by discovery: run with a set, add the first data file a "not found" line names that
the set lacks, repeat until the run passes (at most one run per data file, plus one). The default starts from
nothing; every variant starts from the default's read set D, so most variants take one run, and the union is
exact: a variant that passes with D reads a subset of D, which the default reads anyway. The union over the runs
in scope must equal the list both ways (owner, 2026-11-28, T220 D3).

Scopes (owner, 2026-11-28, T220 D2): default, the default evaluation only; readers, the default and every
planned variant and set of the family (variants.plan) whose stored manifest class is runnable (RUNNABLE) and that
assigns a READERS key, the PR tier; all, every runnable variant and set, the nightly tier. INVALID and EXCLUDED
entries are never run.

Parts: check(..., part=(k, n)) runs only every n-th run of the scope from the k-th, without the default, each from
the listed files instead of D, and reports only the reads the list lacks and the failed runs: the other direction
needs every run. The nightly tier runs the scope all in such parts, one test item each, so pytest-xdist spreads
them over its workers (the PR tier's readers check, whose runs are a subset, keeps the listed-but-unread
direction). One item that ran its runs in four threads on a 4-core CI runner beside three other workers slowed
them past their timeouts (T220, PR #143's first CI run).

Out of scope: the CRUMPET files, which import uedge points aph.crmdir at inside the installed package
(src/uedge/__init__.py:72-80). findFile falls back to the working directory (aph/aphread.m:236-238), so a family
directory holding a file named like a rate file is refused.

Exit codes: 0 every family's list equals its reads, 1 a difference or a run that failed without naming a rate
file, 2 usage.
"""
import argparse
import os
import re
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # tests/, for the yldot package

from yldot.harness import FAMILIES, Runner, variants  # noqa: E402
from yldot.harness import manifest as mf  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
NAMES = sorted(p.name for p in DATA.iterdir() if p.is_file() and p.name != "README.md")
PATTERN = re.compile(r"(?<![\w.])(" + "|".join(re.escape(n) for n in NAMES) + r")(?![\w.])")
MISSING = re.compile(r"not found|Cannot find")
HOOK = "rate_file_reads:paths_in_sandbox"
SCOPES = ("default", "readers", "all")
RUNNABLE = ("SENSITIVE", "INERT", "MARGINAL", "EQSET")
# the keys that choose a reader or its file: ueinit's reads (bbb/odesetup.m:1134-1178), aphread's file per istabon
# (aph/aphread.m:33-130, com/com.v:323-345), readmc's names (com.nzdf, com.mcfilename; com.nhdf, com.hdfilename for
# istabon = 16), readpost's coronalimpfname, inelinput's names (api/inelrates.m), CRUMPET (aph/aphread.m:183-190)
# and findFile's directories (aph/aphread.m:213-251)
READERS = frozenset({"com.istabon", "bbb.newaph", "bbb.newapi", "bbb.isimpon", "bbb.ismctab", "com.nzdf", "com.nhdf",
                     "com.mcfilename", "com.hdfilename", "com.coronalimpfname", "aph.isaphdir", "aph.aphdir",
                     "api.apidir", "bbb.ismolcrm", "bbb.ishymol", "api.inelmc", "api.inelrad", "aph.crmdir",
                     "aph.data_directory"})


def missing_names(text, have=()):
    """The rate-file names on the "not found" / "Cannot find" lines of text, in order, without those in have."""
    out = []
    for line in text.splitlines():
        if MISSING.search(line):
            out += [n for n in PATTERN.findall(line) if n not in have and n not in out]
    return out


def listed(family):
    with open(FAMILIES / family / "family.toml", "rb") as f:
        return list(tomllib.load(f)["family"].get("rate_files", []))


def rate_files_in(directory):
    """The entries of directory named like a rate file (findFile would read them from the working directory)."""
    return sorted(p.name for p in Path(directory).iterdir() if p.name in NAMES)


def sandbox(root, family, files):
    """<root>/families/<family>/ linking every entry of the family directory, and <root>/data/ holding files."""
    real = FAMILIES / family
    found = rate_files_in(real)
    if found:
        raise ValueError("{}: the family directory holds {}, which findFile reads from the working directory"
                         .format(family, ", ".join(found)))
    fdir = Path(root) / "families" / family
    fdir.mkdir(parents=True)
    for p in real.iterdir():
        (fdir / p.name).symlink_to(p.resolve())
    (Path(root) / "data").mkdir()
    for n in files:
        (Path(root) / "data" / n).symlink_to((DATA / n).resolve())
    return fdir


def paths_in_sandbox(bbb, com):
    """POST hook, in the child (cwd the sandbox's family directory): the readers' paths lead to the sandbox data.

    It runs before the variant's POST application (harness/state.py, steps 4 and 6a), so it sees the deck's paths
    and a PRE variant's, not a POST one's. That suffices because these keys are character variables, which
    variants.plan always EXCLUDES ("character/filename input", harness/variants.py:375-376), so no variant sets
    them; test_scope_selection pins that none of them is runnable."""
    from uedge import aph, api

    from yldot.harness.state import text
    data = (Path.cwd().parent.parent / "data").resolve()
    bad = ["{}={!r}".format(n, d) for n, d in (("aph.aphdir", text(aph.aphdir)), ("api.apidir", text(api.apidir)))
           if Path(d).resolve() != data]
    # findFile's second directory (aph/aphread.m:232): empty by default, so it searches "/<name>", outside any tree
    second = text(aph.data_directory)
    if second and Path(second).resolve() != data:
        bad.append("aph.data_directory={!r}".format(second))
    corona = text(com.coronalimpfname)
    # its directory, not the file: the sandbox's files are links into tests/yldot/data, which resolve() would follow
    if Path(os.path.abspath(corona)).parent.resolve() != data and Path(corona).exists():
        bad.append("com.coronalimpfname={!r}".format(corona))
    if bad:
        raise RuntimeError("rate-file paths outside the sandbox data directory {}: {}".format(data, ", ".join(bad)))


def runs(family, scope, part=None):
    """The variants of the scope (the default, None, is run separately); part (k, n): every n-th from the k-th."""
    if part is not None and not 0 <= part[0] < part[1]:
        raise ValueError("part {!r}, expected (k, n) with 0 <= k < n".format(part))
    if scope == "default":
        return []
    if not mf.path(family).is_file():
        raise ValueError("{}: no manifest, so no stored class selects the runs of scope {}".format(family, scope))
    stored = mf.load(family)["variables"]
    out = [v for v in variants.plan(family=family)
           if stored.get(v.id, {}).get("class") in RUNNABLE and (scope == "all" or READERS & set(v.keys))]
    return out if part is None else out[part[0]::part[1]]


def reads(runner, family, variant=None, start=()):
    """(read set, runs, error) of one run, discovered from start; error None or the reason discovery stopped."""
    have, n = list(start), 0
    while n <= len(NAMES):
        with tempfile.TemporaryDirectory(prefix="yldot-rates-") as tmp:
            r = runner.evaluate(str(sandbox(tmp, family, have)), variant=variant, post=HOOK)
        n += 1
        if r.ok:
            return sorted(have), n, None
        named = missing_names(r.message + "\n" + r.log_tail, have)
        if not named:
            last = (r.message.strip().splitlines() or [""])[-1]
            return sorted(have), n, "{}, naming no missing rate file: {}\n{}".format(r.status, last, r.log_tail)
        have.append(named[0])
    return sorted(have), n, "no pass after {} runs".format(n)


@dataclass
class Report:
    family: str
    scope: str
    listed: list
    default: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)  # run id -> the files it reads beyond the default's (a part: the list)
    errors: dict = field(default_factory=dict)  # run id -> reason
    runs: int = 0
    part: tuple = None  # (k, n) of a part: no default run, and no listed-but-unread files (they need every run)

    @property
    def union(self):
        return sorted(set(self.default).union(*self.extra.values()))

    @property
    def unlisted(self):
        return sorted(set(self.union) - set(self.listed))

    @property
    def unread(self):
        return [] if self.part else sorted(set(self.listed) - set(self.union))

    @property
    def ok(self):
        return not (self.unlisted or self.unread or self.errors)

    def readers_of(self, name):
        return (["default"] if name in self.default else []) + [k for k, v in self.extra.items() if name in v]

    def text(self):
        part = ", part {}/{}".format(*self.part) if self.part else ""
        out = ["{}: scope {}{}, {} runs; reads {}".format(self.family, self.scope, part, self.runs,
                                                          self.union or "none")]
        for n in self.unlisted:
            who = self.readers_of(n)
            out.append("{}: {} is read but not in rate_files (read by {}{})".format(
                self.family, n, ", ".join(who[:5]), ", ..." if len(who) > 5 else ""))
        for n in self.unread:
            out.append("{}: {} is in rate_files but no run of scope {} reads it".format(self.family, n, self.scope))
        for k, why in self.errors.items():
            out.append("{}: run {} failed: {}".format(self.family, k, why))
        return "\n".join(out)


def check(family, scope="readers", runner=None, jobs=1, files=None, part=None):
    """The Report of the family's runs in scope against files (default: its rate_files list); part: see Parts."""
    if scope not in SCOPES:
        raise ValueError("scope {!r}, expected one of {}".format(scope, SCOPES))
    runner = runner or Runner()
    rep = Report(family, scope, listed(family) if files is None else list(files), part=part)
    todo = runs(family, scope, part)
    if part is None:
        rep.default, rep.runs, err = reads(runner, family)
        if err:
            rep.errors["default"] = err
            return rep
    start = rep.listed if part else rep.default
    with ThreadPoolExecutor(max(1, jobs)) as ex:
        out = list(ex.map(lambda v: (v.id, reads(runner, family, v, start)), todo))
    for vid, (have, n, err) in out:
        rep.runs += n
        if err:
            rep.errors[vid] = err
        extra = sorted(set(have) - set(start))
        if extra:
            rep.extra[vid] = extra
    return rep


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="each family's reads against its rate_files list")
    p.add_argument("families", nargs="*", help="default: every family")
    p.add_argument("--scope", choices=SCOPES, default="readers")
    p.add_argument("--jobs", type=int, default=1, help="runs at once per family (threads)")
    args = parser.parse_args(argv[1:])
    names = sorted(d.name for d in FAMILIES.iterdir() if (d / "input.py").is_file())
    unknown = [f for f in args.families if f not in names]
    if unknown:
        print("error: unknown family {}".format(", ".join(unknown)), file=sys.stderr)
        return 2
    runner, bad = Runner(), 0
    for f in args.families or names:
        rep = check(f, args.scope, runner, args.jobs)
        print(rep.text(), flush=True)
        bad += not rep.ok
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
