"""Unit tests of impact.py (epic T161; trackers T263, T264, T344): the declaration parser and its refusals, judge on
synthetic child results (and its agreement with run_mutations.verdict where both apply), the variant selection, the
stale-build rule, the sketch report reader and the report; switch mode's guard hook (on fake packages), guard sets,
unions, passes and report; regen-check's rules on copies of a real manifest; coverage's changed lines (a git repo in
tmp), map, statement rule, classes, dispositions and command (a fake scratch tree). No build, no uedge import; the
real families' blocks, manifests and inventory are read for the translated mutation headers.
"""
import json
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE / "tools"))

import impact  # noqa: E402
import run_mutations as rm  # noqa: E402

from yldot.harness import inputs, variants  # noqa: E402

S2 = ("continuity_ion_divergence_sign", "momentum_ion_divergence_sign", "energy_e_divergence_sign",
      "energy_i_divergence_sign", "gas_divergence_sign", "gas_energy_divergence_sign", "potential_poloidal_sign",
      "plate_bohm_sign", "core_ni_off_by_one", "pfwall_te_sheath_factor2", "plate_te_fixed_wrong_side",
      "timestep_flag_gating")

# ---------------------------------------------------------------- synthetic facts

BLOCKS = ["ni[1]", "ni[2]", "up[1]", "te[1]", "ti[1]", "phi[1]"]


def var(key, tagged=True):
    pkg, _, name = key.partition(".")
    return inputs.Var(key=key, package=pkg, name=name, type="integer", dims="", dynamic=False, group="G", attrs=(),
                      tagged=tagged)


def entry(cls, config="steady", base=None, layout=None):
    e = {"class": cls, "config": config, "applied": None}
    if base:
        e["base"] = base
    if layout:
        e["layout"] = layout
    return e


VARIABLES = {
    "bbb.istepfc=4": entry("SENSITIVE"),
    "bbb.ts": entry("SENSITIVE", "timestep"),
    "bbb.inert": entry("INERT"),
    "bbb.marg": entry("MARGINAL"),
    "bbb.inv": entry("INVALID"),
    "bbb.excl": entry("EXCLUDED"),
    "bbb.eq": entry("EQSET", layout={"rows": {"ni[1]": 3, "ng[2]": 3}}),
    "set:a": entry("SENSITIVE"),
    "set:a-b": entry("INERT", base="set:a"),
    "set:m": entry("MARGINAL"),
    "set:m-b": entry("INERT", base="set:m"),
    "set:i": entry("INERT"),
    "set:i-b": entry("INERT", base="set:i"),
}


def plan():
    out = {vid: variants.Variant(id=vid, key=vid.partition("=")[0], rule="default") for vid in VARIABLES
           if not vid.startswith("set:")}
    out["set:a"] = variants.Variant(id="set:a", key="set:a", rule="set", assign=(("bbb.ibctepl", "value", 0, ()),
                                                                                    ("bbb.x", "value", 1, ())))
    for sid in ("set:a-b", "set:m", "set:m-b", "set:i", "set:i-b"):
        out[sid] = variants.Variant(id=sid, key=sid, rule="set", assign=(("bbb.y", "value", 1, ()),))
    return out


def fx():
    stores = {f: {"neq": 60 + i, "blocks": list(BLOCKS), "equations": ["ni", "phi", "te", "ti", "up"]}
              for i, f in enumerate(("fa", "fb", "fc"))}
    manifests = {"fa": {"store": "full", "variables": VARIABLES}, "fb": {"store": "full", "variables": VARIABLES},
                 "fc": {"store": "sketch", "variables": VARIABLES}}
    inventory = {k: var(k) for k in ("bbb.cfnew", "bbb.cfold", "bbb.istepfc", "bbb.ibctepl")}
    inventory["bbb.hidden"] = var("bbb.hidden", tagged=False)
    return impact.Facts(stores, manifests, plan(), inventory)


def block(**keys):
    base = {"Guard": "diff", "Check": "yldot", "Configs": "steady, timestep", "Families": "fa",
            "Blocks": ["fa: primary te[1]"], "Description": "a test declaration"}
    base.update(keys)
    lines = []
    for k, v in base.items():
        if v is None:
            continue
        if isinstance(v, list):
            lines += ["{}: {}".format(k, v[0])] + [" " + x for x in v[1:]]
        else:
            lines.append("{}: {}".format(k, v))
    return "```impact\n" + "\n".join(lines) + "\n```\n"


def decls(*texts):
    return impact.loads("\n".join(texts), "decl.md")


def refused(*texts):
    return impact.problems(decls(*texts), fx())


# ---------------------------------------------------------------- reading blocks


def test_fenced_reads_only_impact_blocks():
    text = "# spec\n\n```python\nx = 1\n```\n\n" + block() + "\ntext\n\n" + block(Guard="bbb.cfnew=1")
    found = impact.fenced(text)
    assert [line for line, _ in found] == [7, 18]
    assert found[0][1].startswith("Guard: diff")


def test_unclosed_block_refused():
    with pytest.raises(ValueError, match="not closed"):
        impact.fenced("```impact\nGuard: diff\n")


def test_no_block_refused():
    with pytest.raises(ValueError, match="no ```impact block"):
        impact.loads("# nothing here\n", "x.md")


@pytest.mark.parametrize("text, match", [
    ("Guard: diff\nGuard: diff\nCheck: yldot\nConfigs: steady\nFamilies: fa\nDescription: d", "twice"),
    ("Guard: diff\nCheck: yldot\nConfigs: steady\nFamilies: fa", "missing"),
    ("Guard: diff\nCheck: yldot\nConfigs: steady\nFamilies: fa\nDescription: d\nColour: red", "unknown key"),
    (" continued\nGuard: diff", "continuation"),
    ("Guard diff", "Key: value"),
])
def test_malformed_keys(text, match):
    with pytest.raises(ValueError, match=match):
        impact.parse_keys(text)


def test_continuation_and_lists():
    d = decls(block(Blocks=["fa: primary te[1]; coupled ti[1]", "fb: primary ni[1]"], Families="fa, fb",
                    Description="first line"))[0]
    assert d.blocks["yldot"] == {"fa": {"primary": ["te[1]"], "coupled": ["ti[1]"]},
                                 "fb": {"primary": ["ni[1]"], "coupled": []}}
    assert d.source == "decl.md:1"


@pytest.mark.parametrize("entries, families, want", [
    (["bbb.istepfc=4"], ["fa", "fb"], {"fa": "bbb.istepfc=4", "fb": "bbb.istepfc=4"}),
    (["fa: bbb.istepfc=4", "fb: set:a"], ["fa", "fb"], {"fa": "bbb.istepfc=4", "fb": "set:a"}),
])
def test_variant_forms(entries, families, want):
    assert impact.parse_variant(entries, families) == want


@pytest.mark.parametrize("entries", [["fa: x", "fa: y"], ["fa: two words"], ["a", "b"]])
def test_variant_forms_refused(entries):
    with pytest.raises(ValueError):
        impact.parse_variant(entries, ["fa"])


def test_variant_blocks_and_accepted_parse():
    d = decls(block(**{"Variant blocks": ["fa set:a-b: ti[1], up[1]"], "Accepted": [
        "fa ti[1] (owner, 2026-11-29, a route through rscalf)", "unobservable (owner, 2026-11-29, T999)"]}))[0]
    assert d.variant_blocks == {("fa", "set:a-b"): ["ti[1]", "up[1]"]}
    assert d.accepted == [("fa", "ti[1]", "owner, 2026-11-29, a route through rscalf")]
    assert d.unobservable == "owner, 2026-11-29, T999"


@pytest.mark.parametrize("over, match", [
    ({"Accepted": ["fa ti[1] no reason"]}, "Accepted entry"),
    ({"Accepted": ["unobservable (a)", "unobservable (b)"]}, "unobservable twice"),
    ({"Variant blocks": ["fa: ti[1]"]}, "Variant blocks entry"),
    ({"Blocks": ["fa: te[1]"]}, "primary"),
])
def test_malformed_entries(over, match):
    with pytest.raises(ValueError, match=match):
        decls(block(**over))


# ---------------------------------------------------------------- refusals


def test_valid_declaration():
    assert refused(block()) == []


@pytest.mark.parametrize("over, match", [
    ({"Guard": "bbb.nosuch=1"}, "no such variable"),
    ({"Guard": "bbb.hidden=1"}, "not tagged"),
    ({"Guard": "bbb.cfnew=on"}, "not a finite number"),
    ({"Guard": "cfnew"}, "need diff, all"),
    ({"Check": "yldot, locality"}, "Check"),
    ({"Configs": "steady, intake"}, "Configs"),
    ({"Families": "fa, fa"}, "repeated"),
    ({"Families": "fa, fz", "Blocks": ["fa: primary te[1]", "fz: primary te[1]"]}, "not a family with references"),
    ({"Families": "fa, fb"}, "fb has no entry"),
    ({"Blocks": ["fa: primary te[1]", "fb: primary te[1]"]}, "fb is not in Families"),
    ({"Blocks": ["fa: primary te[1], tg[1]"]}, "tg[1] is not a block of the stored reference"),
    ({"Blocks": ["fa: primary Te1"]}, "not eq[species]"),
    ({"Blocks": ["fa: primary te[1]; coupled te[1]"]}, "both primary and coupled"),
    ({"Blocks": ["fa: primary ; coupled te[1]"]}, "unobservable"),
    ({"Check": "yldot, flag difference"}, "Flag blocks is missing"),
    ({"Flag blocks": ["fa: primary te[1]"]}, "Check does not name flag difference"),
    ({"Cells": ["fa: ti[1] (1,2)"]}, "not a primary block"),
    ({"Variant": ["bbb.nostored"]}, "stores no variant"),
    ({"Variant": ["bbb.marg"]}, "not judged"),
    ({"Variant": ["bbb.ts"]}, None),  # timestep is among Configs: valid
    ({"Configs": "steady", "Variant": ["bbb.ts"]}, "runs in timestep, not among Configs"),
    ({"Families": "fa, fc", "Blocks": ["fa: primary te[1]", "fc: primary te[1]"], "Variant": ["fc: bbb.istepfc=4"]},
     "a base needs a full store"),
    ({"Variant": ["fb: bbb.istepfc=4"]}, "fb is not in Families"),
    ({"Variant blocks": ["fa bbb.eq: ng[2]"]}, None),  # an EQSET variant's own rows: valid
    ({"Variant blocks": ["fa bbb.eq: ti[1]"]}, "ti[1] is not a block of the stored reference"),
    ({"Variant blocks": ["fa bbb.inv: ti[1]"]}, "not judged"),
    ({"Intermediate": "resee; fb: none (owner, 2026-11-29, why)"}, "not in Families"),
    ({"Accepted": ["fa te[1] (owner, 2026-11-29, why)"]}, "still a primary block"),
    ({"Accepted": ["fb ti[1] (owner, 2026-11-29, why)"]}, "fb is not in Families"),
])
def test_block_refusals(over, match):
    found = refused(block(**over))
    if match is None:
        assert found == []
    else:
        assert any(match in p for p in found), found


def test_variant_only_part_declared():
    """A part with no key of its own moves only in the variants Variant blocks names: Blocks alone parses then."""
    over = {"Check": "yldot, flag difference"}
    vb = {"Variant blocks": ["fa bbb.istepfc=4: te[1]"]}
    assert refused(block(**over, **vb)) == []
    assert any("Flag blocks is missing" in p for p in refused(block(**over)))
    # the converse stays: a key for a part Check does not name
    assert any("Check does not name flag difference" in p
               for p in refused(block(**vb, **{"Flag blocks": ["fa: primary te[1]"]})))


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_description_refused(value):
    with pytest.raises(ValueError, match="Description is empty"):
        decls(block(Description=value))


def test_unobservable_accepted():
    assert refused(block(Guard="bbb.cfnew=1", Blocks=["fa: primary ; coupled te[1]"],
                         Accepted=["unobservable (owner, 2026-11-29, T999)"])) == []


@pytest.mark.parametrize("variant, ok", [("bbb.istepfc=4", False), ("set:a", False), ("bbb.ts", True)])
def test_guard_among_a_named_variants_keys(variant, ok):
    """A switch guard that is a key of the base or a Variant blocks variant: the order of the two would decide."""
    for over in ({"Variant": [variant]}, {"Variant blocks": ["fa {}: ti[1]".format(variant)]}):
        guard = "bbb.ibctepl=1" if variant.startswith("set:") else "bbb.istepfc=1" if "istepfc" in variant else \
            "bbb.ts=2"
        found = refused(block(Guard=guard, **over))
        if guard == "bbb.ts=2":
            assert any("no such variable" in p for p in found)  # bbb.ts is not in this inventory
            continue
        assert ok == (not any("is one of" in p for p in found)), found


def test_diff_alone():
    found = refused(block(), block())
    assert any("must be the only block" in p for p in found)


def test_two_switch_guards_need_all():
    g1 = block(Guard="bbb.cfnew=1")
    g2 = block(Guard="bbb.cfold=1", Blocks=["fa: primary ti[1]"])
    assert any("need one Guard: all block" in p for p in refused(g1, g2))
    ok = block(Guard="all", Blocks=["fa: primary te[1], ti[1]"])
    assert refused(g1, g2, ok) == []
    short = block(Guard="all", Blocks=["fa: primary te[1]"])
    assert any("lacks bbb.cfold=1's blocks ['ti[1]']" in p for p in refused(g1, g2, short))
    narrow = block(Guard="all", Families="fb", Blocks=["fb: primary te[1], ti[1]"])
    assert any("lacks bbb.cfnew=1's families ['fa']" in p for p in refused(g1, g2, narrow))


def test_all_needs_two_guards():
    assert any("needs two or more" in p for p in refused(block(Guard="bbb.cfnew=1"), block(Guard="all")))


def test_same_guard_twice():
    assert any("in more than one block" in p for p in refused(block(Guard="bbb.cfnew=1"), block(Guard="bbb.cfnew=2"),
                                                              block(Guard="all")))


def test_parse_without_references(monkeypatch, tmp_path, capsys):
    """A worktree with no reference installed: parse refuses (exit 1) naming fetch_data.py, no traceback (T267)."""
    from yldot.harness.store import StoreError

    def missing(families):
        raise StoreError("references/d_c.h5 is missing or a dangling link: run python tests/yldot/tools/fetch_data.py "
                         "d_c")

    monkeypatch.setattr(impact.rm, "referenced", lambda: ["d_c"])
    monkeypatch.setattr(impact.rm, "store_facts", missing)
    decl = tmp_path / "decl.md"
    decl.write_text(block(Guard="bbb.cfnew=1"))
    assert impact.main(["impact.py", "parse", str(decl)]) == 1
    err = capsys.readouterr().err
    assert "the reference files are not all present: run tests/yldot/tools/fetch_data.py" in err
    assert "d_c.h5 is missing" in err


def test_parse_store_error_other(monkeypatch):
    """Only a StoreError becomes the refusal; another failure reading the stores still raises."""
    monkeypatch.setattr(impact.rm, "store_facts", lambda families: (_ for _ in ()).throw(KeyError("x")))
    with pytest.raises(KeyError):
        impact.facts(["d_c"])


# ---------------------------------------------------------------- the real headers


@pytest.fixture(scope="module")
def real():
    return impact.facts()


@pytest.mark.parametrize("name", S2)
def test_s2_translations_parse(real, name):
    """Each S2 mutation's header translates into a valid declaration against the stored references (T263, S2)."""
    m = rm.load(rm.MUTATIONS / "{}.patch".format(name))
    d = impact.loads(impact.from_mutation(m), name)
    assert impact.problems(d, real) == []
    assert d[0].families == m.families and d[0].configs == m.configs
    assert d[0].blocks[m.check] == m.blocks


def test_locality_mutation_has_no_form():
    with pytest.raises(ValueError, match="no impact form"):
        impact.from_mutation(rm.load(rm.MUTATIONS / "range_loop_bound.patch"))


# ---------------------------------------------------------------- judge on synthetic results


def part(cells=None, ratio=5.0):
    cells = cells or {}
    return {"ok": not cells, "n_fail": sum(len(c) for c in cells.values()), "max_ratio": ratio if cells else 0.0,
            "cells": cells, "block_ratio": {b: ratio for b in cells}}


def run(configs=("steady", "timestep"), yldot=None, flag=None, intermediate=None):
    return {c: {"status": "ok", "parts": {"yldot": part(yldot), "flag difference": part(flag)},
                "intermediate": intermediate} for c in configs}


QUIET = run()
TE = {"te[1]": [[1, 1], [2, 1]]}


def judged(text, family, runs, baseline=None):
    d = decls(text)[0]
    baseline = baseline if baseline is not None else {n: run(tuple(r)) for n, r in runs.items()}
    return impact.judge(d, family, runs, baseline)


@pytest.mark.parametrize("over, family, defaults, want, problem", [
    ({}, "fa", run(yldot=TE), "expected", None),
    ({}, "fa", QUIET, "missed", "primary ['te[1]'] did not fire"),
    ({}, "fa", run(("steady",), yldot=TE), "expected", None),  # a configuration the run lacks is not judged
    ({"Blocks": ["fa: primary te[1], ti[1]"]}, "fa", run(yldot=TE), "missed", "['ti[1]'] did not fire"),
    ({}, "fa", run(yldot=dict(TE, **{"ni[1]": [[1, 1]]})), "unexpected", "ni[1] fired outside primary and coupled"),
    ({"Blocks": ["fa: primary te[1]; coupled ni[1]"]}, "fa", run(yldot=dict(TE, **{"ni[1]": [[1, 1]]})), "expected",
     None),
    ({}, "fa", run(yldot=TE, flag={"te[1]": [[1, 1]]}), "unexpected", "a part Check does not name"),
    ({"Configs": "steady"}, "fa", run(yldot=TE), "unexpected", "a configuration Configs does not name"),
    ({"Cells": ["fa: te[1] (1,1)"]}, "fa", run(yldot=TE), "unexpected", "failed in cells [(2, 1)]"),
    ({"Cells": ["fa: te[1] (1,1), (2,1)"]}, "fa", run(yldot=TE), "expected", None),
    ({}, "fb", QUIET, "expected", None),  # a negative control, quiet
    ({}, "fb", run(yldot=TE), "unexpected", "where the change is inactive"),
    ({"Check": "flag difference", "Blocks": None, "Flag blocks": ["fa: primary te[1]"], "Configs": "timestep"},
     "fa", run(flag=TE), "unexpected", "steady flag difference: te[1] fired in a configuration"),
    ({"Check": "flag difference", "Blocks": None, "Flag blocks": ["fa: primary te[1]"], "Configs": "timestep"},
     "fa", run(("timestep",), flag=TE), "expected", None),
])
def test_judge_defaults(over, family, defaults, want, problem):
    r = judged(block(**over), family, {"defaults": defaults})
    assert r["base_verdict"] == want == r["verdict"], r
    if problem:
        assert any(problem in p["text"] for p in r["runs"]["defaults"]["problems"]), r


def test_missed_in_every_declared_config():
    """The primary must fire in each declared configuration the base run evaluates."""
    defaults = {"steady": run(("steady",), yldot=TE)["steady"], "timestep": run(("timestep",))["timestep"]}
    r = judged(block(), "fa", {"defaults": defaults})
    assert r["base_verdict"] == "missed"
    assert [p["config"] for p in r["runs"]["defaults"]["problems"]] == ["timestep"]


def test_unexpected_wins_over_missed():
    r = judged(block(Blocks=["fa: primary te[1], ti[1]"]), "fa", {"defaults": run(yldot={"ni[1]": [[1, 1]], **TE})})
    kinds = {p["kind"] for p in r["runs"]["defaults"]["problems"]}
    assert kinds == {"missed", "unexpected"} and r["verdict"] == "unexpected"


def test_crash_and_layout():
    crashed = {"steady": {"status": "crash", "message": "exit -11"}, "timestep": run(("timestep",), yldot=TE)
               ["timestep"]}
    r = judged(block(), "fa", {"defaults": crashed}, {"defaults": run()})
    assert r["verdict"] == "crash"
    moved = {"steady": {"status": "layout", "message": "neq 60 -> 57"}}
    r = judged(block(), "fa", {"defaults": run(yldot=TE), "bbb.inert": moved},
               {"defaults": run(), "bbb.inert": run(("steady",))})
    assert r["runs"]["bbb.inert"]["verdict"] == "unexpected"
    assert "layout changed" in r["runs"]["bbb.inert"]["problems"][0]["text"]


def test_baseline_excludes_without_attributing():
    """A run that fails or fires unmodified is excluded with its reason; the change is not blamed for it."""
    noisy = run(("steady",), yldot={"ni[2]": [[3, 3]]})
    r = judged(block(), "fa", {"defaults": run(yldot=TE), "bbb.inert": run(("steady",), yldot={"ni[2]": [[3, 3]]})},
               {"defaults": run(), "bbb.inert": noisy})
    assert r["runs"]["bbb.inert"]["verdict"] == "excluded" and r["verdict"] == "expected"
    assert "baseline fired" in r["runs"]["bbb.inert"]["excluded"][0]
    failed = {"steady": {"status": "error", "message": "boom"}}
    r = judged(block(), "fa", {"defaults": run(yldot=TE), "bbb.inert": run(("steady",), yldot={"ni[2]": [[1, 1]]})},
               {"defaults": run(), "bbb.inert": failed})
    assert r["runs"]["bbb.inert"]["verdict"] == "excluded" and "baseline error" in r["runs"]["bbb.inert"]["excluded"][0]


def test_baseline_excludes_one_config_only():
    base = {"steady": run(("steady",), yldot={"te[1]": [[1, 1]]})["steady"], "timestep": run(("timestep",))["timestep"]}
    r = judged(block(), "fa", {"defaults": run(yldot=TE)}, {"defaults": base})
    run_ = r["runs"]["defaults"]
    assert run_["verdict"] == "expected" and run_["excluded"] and list(run_["fired"]) == ["timestep yldot"]


VARIANT_RUNS = {"defaults": run(yldot=TE), "bbb.istepfc=4": run(("steady",), yldot=TE),
                "set:a": run(("steady",)), "set:a-b": run(("steady",), yldot={"te[1]": [[1, 1]], "ti[1]": [[1, 1]]})}


def test_variant_rules():
    r = judged(block(), "fa", VARIANT_RUNS)
    runs = r["runs"]
    assert runs["bbb.istepfc=4"]["verdict"] == "expected"  # within the declaration
    assert runs["set:a"]["verdict"] == "expected"  # a primary that does not fire in a variant is not a miss
    assert runs["set:a-b"]["verdict"] == "unexpected"  # ti[1] outside
    assert r["base_verdict"] == "expected" and r["verdict"] == "unexpected"
    allowed = judged(block(**{"Variant blocks": ["fa set:a-b: ti[1]"]}), "fa", VARIANT_RUNS)
    assert allowed["verdict"] == "expected"


def test_variant_base():
    """With a Variant base, the primary must fire there; the defaults may stay quiet."""
    text = block(Configs="steady", Variant=["bbb.istepfc=4"])
    r = judged(text, "fa", {"defaults": run(("steady",)), "bbb.istepfc=4": run(("steady",), yldot=TE)})
    assert r["base"] == "bbb.istepfc=4" and r["base_verdict"] == "expected" and r["verdict"] == "expected"
    r = judged(text, "fa", {"defaults": run(("steady",), yldot=TE), "bbb.istepfc=4": run(("steady",))})
    assert r["base_verdict"] == "missed"
    assert r["runs"]["defaults"]["verdict"] == "expected"  # fired within its blocks: allowed, not required


def test_variant_only_part_judged():
    """Check yldot + flag difference, Flag blocks absent, Variant blocks naming te[1] for one variant: the flag
    difference may fire that block in that variant only, and the part-agnostic entry stays so."""
    text = block(Check="yldot, flag difference", **{"Variant blocks": ["fa bbb.istepfc=4: te[1]"]})
    v = "bbb.istepfc=4"
    r = judged(text, "fa", {"defaults": run(yldot=TE), v: run(("steady",), yldot=TE, flag=TE)})
    assert r["verdict"] == "expected", r
    r = judged(text, "fa", {"defaults": run(yldot=TE, flag=TE)})  # the same block on the defaults
    assert r["verdict"] == "unexpected"
    assert any("flag difference: te[1] fired outside" in p["text"] for p in r["runs"]["defaults"]["problems"])
    r = judged(text, "fa", {"defaults": run(yldot=TE), v: run(("steady",), yldot=TE, flag={"ti[1]": [[1, 1]]})})
    assert r["verdict"] == "unexpected" and r["runs"]["defaults"]["verdict"] == "expected"
    assert any("ti[1]" in p["text"] for p in r["runs"][v]["problems"])


def test_cells_only_in_the_base_run():
    text = block(Cells=["fa: te[1] (1,1)"])
    r = judged(text, "fa", {"defaults": run(yldot={"te[1]": [[1, 1]]}), "bbb.istepfc=4": run(("steady",), yldot=TE)})
    assert r["runs"]["bbb.istepfc=4"]["verdict"] == "expected" and r["verdict"] == "expected"


def test_intermediate_only_on_the_defaults():
    text = block(Configs="steady", Variant=["bbb.istepfc=4"], Intermediate="resee")
    r = judged(text, "fa", {"defaults": run(("steady",)), "bbb.istepfc=4": run(("steady",), yldot=TE)})
    assert r["base"] == "bbb.istepfc=4" and r["flags"] == [] and r["verdict"] == "expected"


def test_undeclared_configuration_is_not_missed():
    """A base run that evaluated a configuration outside Configs, with no primary firing there, is not missed."""
    defaults = {"steady": run(("steady",), yldot=TE)["steady"], "timestep": run(("timestep",))["timestep"]}
    r = judged(block(Configs="steady"), "fa", {"defaults": defaults})
    assert r["verdict"] == "expected" and r["runs"]["defaults"]["problems"] == []


def test_negative_control_variant_fires():
    r = judged(block(), "fb", {"defaults": QUIET, "bbb.istepfc=4": run(("steady",), yldot=TE)})
    assert r["base_verdict"] == "expected" and r["runs"]["bbb.istepfc=4"]["verdict"] == "unexpected"


def test_accepted_blocks_listed_apart():
    text = block(Blocks=["fa: primary te[1]; coupled ti[1]"], Accepted=["fa ti[1] (owner, 2026-11-29, rscalf)"])
    r = judged(text, "fa", {"defaults": run(yldot={"te[1]": [[1, 1]], "ti[1]": [[2, 2]]})})
    assert r["verdict"] == "expected"
    assert r["runs"]["defaults"]["accepted"] == ["steady yldot: ti[1]", "timestep yldot: ti[1]"]
    md = impact.markdown(decls(text)[0], {"fa": r}, {"base": "b" * 40, "change": "c" * 40})
    assert "## Accepted (owner)" in md and "fa ti[1]: owner, 2026-11-29, rscalf" in md


# T359: the derived flag difference of an equation-off timestep variant, and Accepted lines naming a run or a part
FLAG_TE = {"te[1]": [[1, 1], [2, 1]]}


def eqoff(run_id, text=None, yldot=None, flag=None, configs=("timestep",)):
    """The judged run run_id of family fa (its defaults fire te[1] in yldot) with flag (and yldot) fired."""
    text = text if text is not None else block()
    r = judged(text, "fa", {"defaults": run(yldot=TE), run_id: run(configs, yldot=yldot, flag=flag)})
    return r["runs"][run_id]


COUPLED_TI = {"Blocks": ["fa: primary te[1]; coupled ti[1]"]}


@pytest.mark.parametrize("run_id, over, flag, verdict, derived", [
    ("bbb.fdttexy", {}, FLAG_TE, "expected", ["timestep flag difference: te[1]"]),
    ("bbb.fdttexy=0.5", {}, FLAG_TE, "expected", ["timestep flag difference: te[1]"]),  # any value of the key
    ("bbb.fdttixy", {}, FLAG_TE, "unexpected", []),  # another equation's off variant
    ("bbb.fdttixy", COUPLED_TI, {"ti[1]": [[1, 1]]}, "expected", ["timestep flag difference: ti[1]"]),  # coupled
    ("bbb.fdttexy", COUPLED_TI, {"ti[1]": [[1, 1]]}, "unexpected", []),  # ti[1] in te's off variant
    ("bbb.fdttexy", {"Configs": "steady"}, FLAG_TE, "unexpected", []),  # timestep not among Configs
    ("bbb.istepfc=4", {}, FLAG_TE, "unexpected", []),  # not an equation-off variant
])
def test_derived_equation_off(run_id, over, flag, verdict, derived):
    r = eqoff(run_id, block(**over), flag=flag)
    assert r["verdict"] == verdict, r["problems"]
    assert r["derived"] == derived


def test_derived_needs_yldot_in_check():
    """A declaration that checks only the flag difference derives nothing (its blocks are the flag ones)."""
    text = block(Check="flag difference", Blocks=None, **{"Flag blocks": ["fa: primary ti[1]"]})
    r = judged(text, "fa", {"defaults": run(flag={"ti[1]": [[1, 1]]}), "bbb.fdttexy": run(("timestep",), flag=FLAG_TE)})
    assert r["runs"]["bbb.fdttexy"]["derived"] == []
    assert r["runs"]["bbb.fdttexy"]["verdict"] == "unexpected"


def test_derived_not_in_steady_nor_yldot():
    """Only the timestep flag difference is derived: the same block in steady, or in yldot, stays unexpected."""
    r = eqoff("bbb.fdttexy", flag=FLAG_TE, configs=("steady", "timestep"))
    assert r["derived"] == ["timestep flag difference: te[1]"]
    assert [p["config"] for p in r["problems"]] == ["steady"]
    r = eqoff("bbb.fdttexy", text=block(Blocks=["fa: primary te[1]"]), yldot={"ti[1]": [[1, 1]]})
    assert r["verdict"] == "unexpected" and r["derived"] == []


def test_derived_excludes_phi():
    text = block(Blocks=["fa: primary phi[1]"])
    r = judged(text, "fa", {"defaults": run(yldot={"phi[1]": [[1, 1]]}),
                            "bbb.fdtphixy": run(("timestep",), flag={"phi[1]": [[1, 1]]})})
    assert "fdtphixy" not in "".join(impact.EQ_OFF.values())
    assert r["runs"]["bbb.fdtphixy"]["verdict"] == "unexpected" and r["runs"]["bbb.fdtphixy"]["derived"] == []


def test_derived_not_on_the_base_run():
    """A family whose base is the equation-off variant is judged as declared (agreement with run_mutations)."""
    text = block(Variant=["bbb.fdttexy"])
    r = judged(text, "fa", {"defaults": QUIET, "bbb.fdttexy": run(("timestep",), yldot=TE, flag=FLAG_TE)})
    assert r["runs"]["bbb.fdttexy"]["base"] and r["runs"]["bbb.fdttexy"]["derived"] == []
    assert r["runs"]["bbb.fdttexy"]["verdict"] == "unexpected"


def test_derived_not_in_a_negative_control():
    text = block(Families="fa, fb", Blocks=["fa: primary te[1]", "fb: primary ni[1]"])
    r = judged(text, "fa", {"defaults": run(yldot=TE), "bbb.fdtnixy": run(("timestep",), flag={"ni[1]": [[1, 1]]})})
    assert r["runs"]["bbb.fdtnixy"]["verdict"] == "unexpected"  # ni[1] is fb's, not fa's
    text = block(Families="fb", Blocks=["fb: primary ni[1]"])
    r = judged(text, "fa", {"defaults": QUIET, "bbb.fdttexy": run(("timestep",), flag=FLAG_TE)})
    assert r["runs"]["bbb.fdttexy"]["verdict"] == "unexpected" and r["runs"]["bbb.fdttexy"]["derived"] == []


def test_derived_listed_in_markdown():
    text = block()
    r = judged(text, "fa", {"defaults": run(yldot=TE), "bbb.fdttexy": run(("timestep",), flag=FLAG_TE)})
    assert r["verdict"] == "expected"
    md = impact.markdown(decls(text)[0], {"fa": r}, {"base": "b" * 40, "change": "c" * 40})
    assert "## Derived (equation-off timestep variants)" in md
    assert "- fa bbb.fdttexy: timestep flag difference: te[1]" in md


def test_t267_switch_all_1_rejudged():
    """T267's switch-all-1 (exit 3): its ti term (yldot primary ti[1] in d_mols_tg) fired the flag difference ti[1] in
    bbb.fdttixy; with the derivation that run is expected."""
    text = block(Blocks=["fa: primary ti[1]"])
    r = judged(text, "fa", {"defaults": run(yldot={"ti[1]": [[3, 4]]}),
                            "bbb.fdttixy": run(("timestep",), yldot={"ti[1]": [[3, 4]]}, flag={"ti[1]": [[3, 4]]})})
    assert r["verdict"] == "expected" and impact.exit_code({"fa": r}) == 0
    assert r["runs"]["bbb.fdttixy"]["derived"] == ["timestep flag difference: ti[1]"]


@pytest.mark.parametrize("entry, want", [
    ("fa bbb.fdttixy flag difference ti[1] (owner, 2026-12-03, w)",
     ("fa", "bbb.fdttixy", "flag difference", "ti[1]", "owner, 2026-12-03, w")),
    ("fa bbb.ts ti[1] (owner, 2026-12-03, w)", ("fa", "bbb.ts", None, "ti[1]", "owner, 2026-12-03, w")),
    ("fa flag difference te[1] (owner, 2026-12-03, w)", ("fa", None, "flag difference", "te[1]",
                                                         "owner, 2026-12-03, w")),
    ("fa yldot ni[1] (owner, 2026-12-03, w)", ("fa", None, "yldot", "ni[1]", "owner, 2026-12-03, w")),
    ("fa defaults yldot ni[1] (owner, 2026-12-03, w)", ("fa", "defaults", "yldot", "ni[1]", "owner, 2026-12-03, w")),
])
def test_accepted_part_parse(entry, want):
    d = decls(block(Accepted=[entry]))[0]
    assert d.accepted_parts == [want] and d.accepted == []


@pytest.mark.parametrize("entry, match", [
    ("fb bbb.ts yldot ti[1] (owner, 2026-12-03, w)", "fb is not in Families"),
    ("fa bbb.nostored yldot ti[1] (owner, 2026-12-03, w)", "stores no variant bbb.nostored"),
    ("fa bbb.ts yldot tz[1] (owner, 2026-12-03, w)", "not eq[species]"),
    ("fa bbb.ts yldot tg[1] (owner, 2026-12-03, w)", "not a block of the stored reference"),  # no layout: defaults
    ("fa bbb.eq yldot ng[2] (owner, 2026-12-15, w)", None),  # a block the named EQSET variant stores (T107-B5)
    ("fa bbb.eq yldot tg[1] (owner, 2026-12-15, w)", "not a block of the stored reference"),  # in neither
    ("fa defaults yldot ng[2] (owner, 2026-12-15, w)", "not a block of the stored reference"),  # defaults: theirs
    ("fa yldot ng[2] (owner, 2026-12-15, w)", "not a block of the stored reference"),  # no run: the defaults'
    ("fa flag difference te[1] (owner, 2026-12-03, w)", None),  # a primary may be named with a part
    ("fa defaults yldot ni[1] (owner, 2026-12-03, w)", None),
])
def test_accepted_part_refusals(entry, match):
    found = refused(block(Accepted=[entry]))
    if match is None:
        assert found == []
    else:
        assert any(match in p for p in found), found


@pytest.mark.parametrize("entry, run_id, verdict", [
    ("fa bbb.fdttixy flag difference ti[1] (o, 2026-12-03, w)", "bbb.fdttixy", "expected"),
    ("fa bbb.fdttixy ti[1] (o, 2026-12-03, w)", "bbb.fdttixy", "expected"),  # any part of that run
    ("fa flag difference ti[1] (o, 2026-12-03, w)", "bbb.fdttixy", "expected"),  # any run, that part
    ("fa bbb.fdttixy yldot ti[1] (o, 2026-12-03, w)", "bbb.fdttixy", "unexpected"),  # another part
    ("fa bbb.fdtnixy flag difference ti[1] (o, 2026-12-03, w)", "bbb.fdttixy", "unexpected"),  # another run
    ("fa bbb.fdttixy flag difference up[1] (o, 2026-12-03, w)", "bbb.fdttixy", "unexpected"),  # another block
])
def test_accepted_part_judged(entry, run_id, verdict):
    """An Accepted line naming a run or part passes that block there only, listed apart; Check stays yldot."""
    text = block(Accepted=[entry])
    r = judged(text, "fa", {"defaults": run(yldot=TE), run_id: run(("timestep",), flag={"ti[1]": [[1, 1]]})})
    x = r["runs"][run_id]
    assert x["verdict"] == verdict, x["problems"]
    assert x["accepted"] == (["timestep flag difference: ti[1]"] if verdict == "expected" else [])
    assert decls(text)[0].check == ["yldot"]


def test_accepted_part_never_passes_a_miss():
    text = block(Accepted=["fa defaults yldot te[1] (o, 2026-12-03, w)"])
    r = judged(text, "fa", {"defaults": QUIET})
    assert r["verdict"] == "missed"


def test_accepted_part_in_markdown_and_union():
    text = block(Accepted=["fa bbb.fdttixy flag difference ti[1] (owner, 2026-12-03, why)"])
    d = decls(text)[0]
    r = judged(text, "fa", {"defaults": run(yldot=TE), "bbb.fdttixy": run(("timestep",), flag={"ti[1]": [[1, 1]]})})
    md = impact.markdown(d, {"fa": r}, {"base": "b" * 40, "change": "c" * 40})
    assert "- fa bbb.fdttixy flag difference ti[1]: owner, 2026-12-03, why" in md
    assert impact.union([d], "all").accepted_parts == d.accepted_parts


@pytest.mark.parametrize("intermediate, first, flagged", [
    ("resee", "resee", False), ("resee", "resco", True), ("none", None, False), ("none", "resee", True),
    ("resee; fa: none (owner, 2026-11-29, why)", None, False), (None, "resco", False)])
def test_intermediate_flag(intermediate, first, flagged):
    r = judged(block(Intermediate=intermediate), "fa", {"defaults": run(yldot=TE, intermediate=first)})
    assert bool(r["flags"]) == flagged
    assert impact.exit_code({"fa": r}) == (3 if flagged else 0)


def test_guard_missed_when_no_base_run_judged():
    d = decls(block(Families="fa, fb", Blocks=["fa: primary te[1]", "fb: primary te[1]"]))[0]
    excluded = {"base_verdict": "excluded"}
    assert impact.guard_missed(d, {"fa": excluded, "fb": {"base_verdict": "not run"}})
    whole = impact.judge(d, "fa", {"defaults": run(yldot=TE)}, {"defaults": run()})
    assert impact.guard_missed(d, {"fa": excluded, "fb": whole}) is None


def test_guard_missed_declared_config_never_judged():
    """A declared configuration whose base runs were excluded in every family with a primary block is a declaration
    problem (exit 3), although the verdicts read expected."""
    d = decls(block(Families="fa, fb", Blocks=["fa: primary te[1]", "fb: primary ; coupled ni[1]"]))[0]
    base = {"steady": run(("steady",), yldot={"te[1]": [[1, 1]]})["steady"], "timestep": run(("timestep",))["timestep"]}
    fa = impact.judge(d, "fa", {"defaults": run(yldot=TE)}, {"defaults": base})
    fb = impact.judge(d, "fb", {"defaults": QUIET}, {"defaults": run()})  # judged, but has no primary block
    assert fa["verdict"] == "expected" and fa["runs"]["defaults"]["judged_configs"] == ["timestep"]
    found = impact.guard_missed(d, {"fa": fa, "fb": fb})
    assert found and "steady" in found and "timestep" not in found
    assert impact.exit_code({"fa": fa, "fb": fb}, [found]) == 3
    whole = impact.judge(d, "fa", {"defaults": run(yldot=TE)}, {"defaults": run()})
    assert impact.guard_missed(d, {"fa": whole, "fb": fb}) is None


def test_exit_code():
    assert impact.exit_code({"fa": {"verdict": "expected", "flags": []}}) == 0
    assert impact.exit_code({"fa": {"verdict": "excluded", "flags": []}}) == 0
    for v in ("missed", "unexpected", "crash"):
        assert impact.exit_code({"fa": {"verdict": v, "flags": []}}) == 3
    assert impact.exit_code({"fa": {"verdict": "expected", "flags": []}}, ["no base run"]) == 3


# ---------------------------------------------------------------- agreement with run_mutations.verdict


def mutation(**over):
    m = rm.Mutation(Path("m.patch"), {"Intermediate": "none"}, "", name="m", kind="physics", equation="te",
                    fault="sign", check="yldot", configs=["steady", "timestep"],
                    blocks={"fa": {"primary": ["te[1]"], "coupled": ["ti[1]"]}}, intermediate="none",
                    families=["fa"])
    for k, v in over.items():
        setattr(m, k, v)
    return m


SHARED = [  # (family, result, run_mutations' verdict, impact's base verdict): the cases both define the same way
    ("fa", run(yldot=TE), "expected", "expected"),
    ("fa", run(yldot=dict(TE, **{"ti[1]": [[1, 1]]})), "expected", "expected"),
    ("fa", run(), "missed", "missed"),
    ("fa", run(yldot=dict(TE, **{"ni[1]": [[1, 1]]})), "unexpected", "unexpected"),
    ("fa", run(yldot=TE, flag={"te[1]": [[1, 1]]}), "unexpected", "unexpected"),
    ("fb", run(), "quiet", "expected"),
    ("fb", run(yldot=TE), "unexpected", "unexpected"),
]


@pytest.mark.parametrize("family, result, rm_want, im_want", SHARED)
def test_agrees_with_run_mutations(family, result, rm_want, im_want):
    """impact.judge's base verdict follows run_mutations.verdict on the cases both define (caught <-> expected, quiet
    <-> expected on a negative control); the declaration is the mutation's translation."""
    m = mutation()
    assert rm.verdict(m, family, result)["verdict"] == rm_want
    d = impact.loads(impact.from_mutation(m), "m")[0]
    r = impact.judge(d, family, {"defaults": result}, {"defaults": run()})
    assert r["base_verdict"] == im_want


def test_cells_agree_with_run_mutations():
    m = mutation(cells={"fa": ("te[1]", [(1, 1)])})
    result = run(yldot=TE)
    assert rm.verdict(m, "fa", result)["verdict"] == "unexpected"
    d = impact.loads(impact.from_mutation(m), "m")[0]
    assert impact.judge(d, "fa", {"defaults": result}, {"defaults": run()})["base_verdict"] == "unexpected"


def test_partial_primary_differs_from_run_mutations():
    """Some primaries fire, others not: run_mutations says unexpected, impact missed (epic, not pinned by S2)."""
    m = mutation(blocks={"fa": {"primary": ["te[1]", "ti[1]"], "coupled": []}})
    result = run(yldot=TE)
    assert rm.verdict(m, "fa", result)["verdict"] == "unexpected"
    d = impact.loads(impact.from_mutation(m), "m")[0]
    assert impact.judge(d, "fa", {"defaults": result}, {"defaults": run()})["base_verdict"] == "missed"


# ---------------------------------------------------------------- selection, tasks, stale rule, sketch reader


@pytest.mark.parametrize("vid, want", [
    ("bbb.istepfc=4", ("variant", "bbb.istepfc=4")), ("bbb.eq", ("eqset", "bbb.eq")), ("bbb.inert", ("default", None)),
    ("set:a-b", ("variant", "set:a")), ("set:i-b", ("default", None)), ("set:m-b", (None, "INERT, base set:m MARGINAL")),
    ("bbb.marg", (None, "MARGINAL")), ("bbb.inv", (None, "INVALID")), ("bbb.excl", (None, "EXCLUDED"))])
def test_reference_of(vid, want):
    assert impact.reference_of(VARIABLES, vid) == want


def test_reference_of_based_inert_chain():
    v = {"e": entry("EQSET"), "ie": entry("INERT", base="e"), "i": entry("INERT"), "ii": entry("INERT", base="i"),
         "iii": entry("INERT", base="ii"), "x": entry("INERT", base="gone")}
    assert impact.reference_of(v, "ie") == ("eqset", "e")  # a based INERT set on an EQSET base: that base's reference
    assert impact.reference_of(v, "ii") == ("default", None)
    assert impact.reference_of(v, "iii") == (None, "INERT, base ii INERT")  # one link only
    assert impact.reference_of(v, "x") == (None, "INERT, base gone not stored")


def test_selection():
    m = fx().manifests
    ids, skipped = impact.selection(["fa", "fc"], m, {"fa": "bbb.istepfc=4"})
    judged_ids = [v for v in VARIABLES if impact.reference_of(VARIABLES, v)[0]]
    assert ids["fa"] == judged_ids and ids["fc"] == []
    assert skipped["fa"] == {"MARGINAL": 2, "INVALID": 1, "EXCLUDED": 1, "INERT, base set:m MARGINAL": 1}
    assert skipped["fc"]["not run (--owner-variants)"] == len(judged_ids)
    ids, _ = impact.selection(["fa", "fc"], m, {"fa": "bbb.istepfc=4"}, owner_variants=True)
    assert ids["fc"] == judged_ids
    ids, skipped = impact.selection(["fa"], m, {"fa": "bbb.istepfc=4"}, variants="none")
    assert ids["fa"] == ["bbb.istepfc=4"] and skipped["fa"]["not run (--variants none)"] == len(judged_ids) - 1


def test_tasks_of(tmp_path):
    tasks = impact.tasks_of(["small", "big"], {"big": list("abcde"), "small": ["x"]}, tmp_path, 2,
                            weight=lambda f: {"big": 2, "small": 1}[f])
    assert [(f, o.name, d, ids) for f, o, d, ids in tasks] == [
        ("big", "defaults.json", True, []), ("big", "variants-0.json", False, ["a", "c", "e"]),
        ("big", "variants-1.json", False, ["b", "d"]), ("small", "defaults.json", True, []),
        ("small", "variants-0.json", False, ["x"])]


REC = {"git_sha": "a" * 40, "git_dirty": False}


@pytest.mark.parametrize("builds, shas, record, sha, match", [
    ([], {"bbbpy": "1", "apipy": "2"}, REC, "a" * 40, None),
    ([{"bbbpy": "1", "apipy": "2"}], {"bbbpy": "1", "apipy": "3"}, REC, "a" * 40, None),  # api/ only: built
    ([{"bbbpy": "1", "apipy": "2"}], {"bbbpy": "1", "apipy": "2"}, REC, "a" * 40, "unchanged"),
    ([{"bbbpy": "1", "apipy": "2"}], {"bbbpy": "9"}, REC, "a" * 40, "missing"),
    ([], {}, REC, "a" * 40, "no uedge extension"),
    ([], {"bbbpy": "1"}, None, "a" * 40, "no build record"),
    ([], {"bbbpy": "1"}, REC, "b" * 40, "names commit"),
    ([], {"bbbpy": "1"}, dict(REC, git_dirty=True), "a" * 40, "dirty"),
    ([], {"bbbpy": "1"}, dict(REC, git_dirty=None), "a" * 40, "dirty"),
])
def test_stale_problem(builds, shas, record, sha, match):
    found = impact.stale_problem(builds, shas, record, sha)
    assert (found is None) if match is None else (match in found)


def test_extension_shas_every_package(tmp_path):
    site = tmp_path / "lib" / "python3.x" / "site-packages" / "uedge"
    site.mkdir(parents=True)
    for name in ("bbbpy.cpython-3x.so", "apipy.cpython-3x.so"):
        (site / name).write_bytes(name.encode())
    (site / "notes.txt").write_text("x")
    assert sorted(impact.extension_shas(tmp_path)) == ["apipy", "bbbpy"]


def test_sketch_parts_reads_store_reports():
    """The failing blocks of a sketch comparison and of an EQSET's added rows, from the real report formats."""
    import numpy as np

    from yldot.harness import compare, store

    imap = compare.IndexMap(6, np.array(["ni", "ni", "te", "te", "ti", "ti"]), np.ones(6, dtype=int),
                            np.array([1, 2, 1, 2, 1, 2]), np.ones(6, dtype=int), np.array(["core"] * 6))
    labels, rows, _ = store.blocks(imap)
    ref = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    new = ref.copy()
    new[2] += 10.0
    tol = np.full(6, 1e-3)
    sk = store.sketch_compare(store.sketch(ref, labels, rows), store.sketch(new, labels, rows), tol, labels, rows,
                              imap, what="yldot")
    added = store.Store._full_check(None, new, ref, tol, imap, "added rows: flag difference")
    lines = sk.lines + store.Check(True, ["flag difference PASS: all blocks"]).lines + added.lines
    parts = impact.sketch_parts(lines)
    assert set(parts["yldot"]["cells"]) == {"te[1]"} and parts["yldot"]["block_ratio"]["te[1]"] > 1
    assert set(parts["flag difference"]["cells"]) == {"te[1]"} and not parts["flag difference"]["ok"]


def test_sketch_parts_reads_failing_per_equation():
    """compare's report lists only the worst entries; the per-equation line names every failing block."""
    lines = ["added rows: yldot FAIL: 12 of 40 entries out of tolerance", "failing per equation: ni[1] 11, te[1] 1, "
             "ti[1] 0", "worst entries (ratio = |new - ref| / tol; rel = (new - ref) / |ref|, n/a at ref = 0):",
             "  te[1] ix=3 iy=1 core (row 5)                ref  1.0e+00 new  2.0e+00 diff  1.0e+00 tol 1.0e-03 "
             "ratio 1e+03 rel 1"]
    parts = impact.sketch_parts(lines)
    assert set(parts["yldot"]["cells"]) == {"ni[1]", "te[1]"} and parts["yldot"]["block_ratio"] == {"te[1]": 1e3}


def test_markdown_names_every_unexpected_block():
    text = block(Families="fa, fb", Blocks=["fa: primary te[1]", "fb: primary te[1]"])
    d = decls(text)[0]
    results = {"fa": impact.judge(d, "fa", VARIANT_RUNS, {n: run(tuple(r)) for n, r in VARIANT_RUNS.items()},
                                  {"MARGINAL": 2}),
               "fb": impact.judge(d, "fb", {"defaults": run(yldot={"te[1]": [[1, 1]], "ni[2]": [[4, 4]]},
                                                            intermediate="resco")}, {"defaults": run()})}
    md = impact.markdown(d, results, {"base": "b" * 40, "change": "c" * 40})
    assert ("- fa unexpected: yldot: ti[1] fired outside primary and coupled: 1 run (1 variant), config steady; "
            "largest |diff|/tol 5 in set:a-b (steady); cells [[1, 1]]; e.g. set:a-b\n") in md
    assert ("- fb unexpected: yldot: ni[2] fired outside primary and coupled: 1 run (defaults), configs steady, "
            "timestep; largest |diff|/tol 5 in defaults (steady); first intermediate resco (defaults); "
            "cells [[4, 4]]\n") in md
    assert "| fa | 3 | 1 | 1 | 1 | 0 | 0 | 0 | MARGINAL 2 |" in md
    json.dumps(results)  # the result is JSON as written to impact.json


# T377: impact.md groups a family's problems per kind and problem text across runs and configurations


def rated(configs, yldot=None, ratio=5.0, intermediate=None, flag=None):
    """run() with the parts' |diff|/tol set to ratio."""
    return {c: {"status": "ok", "parts": {"yldot": part(yldot, ratio), "flag difference": part(flag, ratio)},
                "intermediate": intermediate} for c in configs}


def problems_section(md):
    section = md[md.index("## Problems"):].split("\n## ")[0]
    return [line for line in section.splitlines() if line.startswith("- ")]


def test_markdown_groups_runs_per_block():
    """T374 run 1a's shape: one planted block fires in the defaults and every variant; one line, not one per run."""
    both = {"te[1]": [[1, 1]], "ti[1]": [[1, 1], [2, 1]]}
    runs = {"defaults": rated(("steady", "timestep"), both, 2.0, intermediate="seic")}
    runs.update({"set:v{:02d}".format(i): rated(("steady",), both, 10.0 + i, "segc") for i in range(40)})
    r = judged(block(), "fa", runs)
    assert sum(len(x["problems"]) for x in r["runs"].values()) == 42  # impact.json keeps every run's problems
    md = impact.markdown(decls(block())[0], {"fa": r}, {"base": "b" * 40, "change": "c" * 40})
    assert problems_section(md) == [
        "- fa unexpected: yldot: ti[1] fired outside primary and coupled: 41 runs (defaults and 40 variants), configs "
        "steady, timestep; largest |diff|/tol 49 in set:v39 (steady); first intermediate seic (defaults); cells "
        "[[1, 1], [2, 1]]; e.g. set:v00, set:v01, set:v02 and 37 more"]
    assert "every run's problems are in impact.json" in md and "variant set:v" not in md
    json.dumps(r)


TI = {"ti[1]": [[1, 1]]}


def test_markdown_keeps_flag_excluded_and_declaration_lines():
    """Flags, the base run's excluded configurations and declaration problems stay one line each, after the groups."""
    text = block(Intermediate="segc", Configs="steady")
    runs = {"defaults": rated(("steady", "timestep"), dict(TE, **TI), intermediate="seic")}
    baseline = {"defaults": dict(rated(("steady",)), timestep={"status": "crash", "message": "boom"})}
    r = judged(text, "fa", runs, baseline)
    md = impact.markdown(decls(text)[0], {"fa": r}, {"base": "b", "change": "c", "declaration_problems": ["x"]})
    got = problems_section(md)
    assert got[0].startswith("- fa unexpected: yldot: ti[1] fired outside primary and coupled: 1 run (defaults)")
    assert got[1:] == ["- fa defaults: flag: steady: first differing intermediate seic, expected segc",
                       "- fa defaults (base): excluded: timestep: baseline crash: boom", "- declaration: missed: x"]


@pytest.mark.parametrize("over, runs, want", [
    ({}, {"defaults": rated(("steady",), dict(TE, **TI)), "set:a": rated(("steady",), dict(TE, **{"ni[2]": [[3, 3]]}))},
     ["- fa unexpected: yldot: ti[1] fired outside primary and coupled: 1 run (defaults)",
      "- fa unexpected: yldot: ni[2] fired outside primary and coupled: 1 run (1 variant)"]),  # another block
    ({"Check": "yldot, flag difference"},
     {"defaults": rated(("steady",), dict(TE, **TI)), "set:a": rated(("steady",), TE, flag=TI)},
     ["- fa unexpected: yldot: ti[1] fired outside primary and coupled: 1 run (defaults)",
      "- fa unexpected: flag difference: ti[1] fired outside primary and coupled: 1 run (1 variant)"]),  # another part
    ({"Configs": "steady"}, {"defaults": rated(("steady", "timestep"), dict(TE, **TI))},
     ["- fa unexpected: yldot: ti[1] fired outside primary and coupled: 1 run (defaults), config steady",
      "- fa unexpected: yldot: te[1] fired in a configuration Configs does not name: 1 run (defaults), config "
      "timestep",
      "- fa unexpected: yldot: ti[1] fired in a configuration Configs does not name: 1 run (defaults), config "
      "timestep"]),  # another reason for the same block
    ({}, {"defaults": rated(("steady",), TE), "set:a": {"steady": {"status": "crash", "message": "A"}},
          "set:b": {"steady": {"status": "crash", "message": "A"}},
          "set:c": {"steady": {"status": "crash", "message": "B"}}},
     ["- fa crash: crash: A: 2 runs (2 variants), config steady; e.g. set:a, set:b",
      "- fa crash: crash: B: 1 run (1 variant), config steady; e.g. set:c"]),  # crash messages
    ({}, {"defaults": rated(("steady", "timestep"))},
     ["- fa missed: yldot: primary ['te[1]'] did not fire: 1 run (defaults), configs steady, timestep"]),  # missed
])
def test_markdown_groups_apart(over, runs, want):
    """Problems of another block, part, reason or message, and a missed primary, keep lines of their own."""
    text = block(**over)
    baseline = {n: rated(tuple(r)) for n, r in runs.items()}  # quiet in the configurations each run has
    md = impact.markdown(decls(text)[0], {"fa": judged(text, "fa", runs, baseline)}, {"base": "b", "change": "c"})
    got = problems_section(md)
    assert len(got) == len(want) and all(g.startswith(w) for g, w in zip(got, want)), got


@pytest.mark.parametrize("text, config, want", [
    ("steady yldot: ti[1] fired outside primary and coupled", "steady",
     "yldot: ti[1] fired outside primary and coupled"),
    ("timestep: crash: boom", "timestep", "crash: boom"),
    ("steady: the equation layout changed: x", "steady", "the equation layout changed: x"),
    ("steadyx yldot: ti[1]", "steady", "steadyx yldot: ti[1]"),  # a longer word is not the configuration
    ("yldot: ti[1]", "", "yldot: ti[1]"),
])
def test_without_config(text, config, want):
    assert impact.without_config({"text": text, "config": config}) == want


def test_references_problem(tmp_path):
    calls = []

    def fake(cmd, cwd=None):
        calls.append(cmd)
        return (1, "", "") if len(calls) == 2 else (0, "", "")

    assert "working tree" in impact.references_problem("a" * 40, "c" * 40, tmp_path, fake)
    assert calls[0][-4:] == ["a" * 40, "c" * 40, "--", "tests/yldot/references"]
    with pytest.raises(impact.Stop):
        impact.references_problem("a" * 40, "c" * 40, tmp_path, lambda cmd, cwd=None: (128, "", "bad"))


# ---------------------------------------------------------------- switch mode (T264)


def test_array_guard_refused():
    f = fx()
    f.inventory["bbb.arr"] = inputs.Var(key="bbb.arr", package="bbb", name="arr", type="real", dims="(10)",
                                        dynamic=False, group="G", attrs=(), tagged=True)
    assert any("a guard is a scalar switch" in p for p in impact.problems(decls(block(Guard="bbb.arr=1")), f))
    assert impact.problems(decls(block(Guard="bbb.cfnew=1")), f) == []


def test_guard_specs_phase():
    f = fx()
    f.plan["bbb.dyn=2"] = variants.Variant(id="bbb.dyn=2", key="bbb.dyn", rule="default", phase="POST")
    f.inventory["bbb.dyn"] = var("bbb.dyn")
    f.inventory["bbb.alloc"] = inputs.Var(key="bbb.alloc", package="bbb", name="alloc", type="real", dims="",
                                          dynamic=True, group="G", attrs=(), tagged=True)
    ds = decls(block(Guard="bbb.istepfc=4"), block(Guard="bbb.dyn=1.5"), block(Guard="bbb.alloc=2"),
               block(Guard="all"))
    assert impact.guard_specs([d for d in ds if d.switch], f) == [
        {"key": "bbb.istepfc", "value": 4.0, "phase": "PRE"},  # the inventory variant's phase
        {"key": "bbb.dyn", "value": 1.5, "phase": "POST"},  # a POST variant
        {"key": "bbb.alloc", "value": 2.0, "phase": "POST"}]  # no variant: dynamic, so POST


class Pkg:
    def __init__(self, **values):
        self.__dict__.update(values)


class Stuck(Pkg):
    """A package whose variable reads back a value other than the one set."""

    def __setattr__(self, name, value):
        super().__setattr__(name, value + 1)


def guards_env(monkeypatch, *guards):
    monkeypatch.setitem(impact.__dict__, "GUARDS_ENV", "IMPACT_GUARDS_TEST")
    monkeypatch.setenv("IMPACT_GUARDS_TEST", json.dumps(list(guards)))


def test_apply_guards(monkeypatch):
    import numpy as np

    bbb = Pkg(istepfc=np.int64(3), cf=np.float64(0.0), other=np.int64(1))
    guards_env(monkeypatch, {"key": "bbb.istepfc", "value": 4.0, "phase": "PRE"},
               {"key": "bbb.cf", "value": 0.25, "phase": "PRE"}, {"key": "bbb.other", "value": 7.0, "phase": "POST"})
    impact.apply_guards("PRE", {"bbb": bbb})
    assert bbb.istepfc == 4 and np.asarray(bbb.istepfc).dtype.kind == "i" and bbb.cf == 0.25
    assert bbb.other == 1  # another phase: untouched
    impact.apply_guards("POST", {"bbb": bbb})
    assert bbb.other == 7


@pytest.mark.parametrize("pkg, value, match", [
    (Pkg(x=__import__("numpy").int64(3)), 4.5, "not exact"),
    (Pkg(x=__import__("numpy").zeros(3)), 1.0, "scalar switch"),
    (Stuck(x=3), 4.0, "reads back"),
])
def test_apply_guards_refused(monkeypatch, pkg, value, match):
    guards_env(monkeypatch, {"key": "bbb.x", "value": value, "phase": "PRE"})
    with pytest.raises(RuntimeError, match=match):
        impact.apply_guards("PRE", {"bbb": pkg})


def test_apply_guards_none_set(monkeypatch):
    monkeypatch.setitem(impact.__dict__, "GUARDS_ENV", "IMPACT_GUARDS_TEST_UNSET")
    impact.apply_guards("PRE", {})  # no guards: nothing read, nothing imported


G1 = block(Guard="bbb.cfnew=1", Blocks=["fa: primary te[1]; coupled ni[1]"])
G2 = block(Guard="bbb.cfold=1", Families="fa, fb", Blocks=["fa: primary ti[1], ni[1]", "fb: primary up[1]"])
G3 = block(Guard="bbb.istepfc=4", Blocks=["fa: primary phi[1]"])
ALL = block(Guard="all", Families="fa, fb", Blocks=["fa: primary te[1], ti[1], ni[1], phi[1]", "fb: primary up[1]"])


@pytest.mark.parametrize("texts, names, sizes", [
    ((G1,), ["bbb.cfnew=1"], [1]),
    ((G1, G2, ALL), ["bbb.cfnew=1", "bbb.cfold=1", "all"], [1, 1, 2]),
    ((G1, G2, G3, ALL), ["bbb.cfnew=1", "bbb.cfold=1", "bbb.istepfc=4", "bbb.cfnew=1 + bbb.cfold=1", "all"],
     [1, 1, 1, 2, 3]),
])
def test_guard_sets(texts, names, sizes):
    sets = impact.guard_sets(decls(*texts))
    assert [n for n, _, _ in sets] == names
    assert [len(g) for _, g, _ in sets] == sizes
    if len(names) > 1:
        assert sets[-1][2].guard == "all"


def test_union():
    u = impact.union(decls(G1, G2), "both")
    assert u.families == ["fa", "fb"] and u.guard == "both" and u.variant == {}
    assert u.blocks["yldot"]["fa"] == {"primary": ["te[1]", "ti[1]", "ni[1]"], "coupled": []}  # ni[1]: primary wins
    assert u.blocks["yldot"]["fb"] == {"primary": ["up[1]"], "coupled": []}
    assert u.cells == {} and u.intermediate is None


def test_union_bases():
    a = block(Guard="bbb.cfnew=1", Variant="bbb.istepfc=4", Blocks=["fa: primary te[1]"])
    b = block(Guard="bbb.cfold=1", Variant="bbb.istepfc=4", Blocks=["fa: primary ti[1]"])
    c = block(Guard="bbb.ibctepl=1", Blocks=["fa: primary up[1]"])
    same = impact.union(decls(a, b), "ab")
    assert same.variant == {"fa": "bbb.istepfc=4"} and same.primary("yldot", "fa") == ["te[1]", "ti[1]"]
    mixed = impact.union(decls(a, c), "ac")  # bases differ: the defaults, a's primaries only coupled
    assert mixed.variant == {} and mixed.blocks["yldot"]["fa"] == {"primary": ["up[1]"], "coupled": ["te[1]"]}


def test_switch_runs(tmp_path):
    ids = {"fa": ["bbb.istepfc=4", "bbb.inert", "set:a"], "fb": ["bbb.inert"]}
    skipped = {"fa": {"MARGINAL": 2}, "fb": {}}
    one = block(Guard="bbb.ibctepl=1", Families="fa, fb", Blocks=["fa: primary te[1]", "fb: primary te[1]"])
    two = block(Guard="bbb.istepfc=1", Families="fa, fb", Blocks=["fa: primary ti[1]", "fb: primary ti[1]"])
    every = block(Guard="all", Families="fa, fb", Blocks=["fa: primary te[1], ti[1]", "fb: primary te[1], ti[1]"])
    passes = impact.switch_runs(decls(one, two, every), ids, skipped, plan(), tmp_path, 2, weight=lambda f: 1)
    assert [(p["name"], p["dir"]) for p in passes] == [("guards off", "off"), ("bbb.ibctepl=1", "set-1"),
                                                       ("bbb.istepfc=1", "set-2"), ("all", "set-3")]
    assert passes[0]["ids"] == ids and passes[0]["guards"] == [] and passes[0]["judged"] is None
    assert passes[1]["ids"]["fa"] == ["bbb.istepfc=4", "bbb.inert"]  # set:a assigns bbb.ibctepl
    assert passes[1]["skipped"]["fa"] == {"MARGINAL": 2, "sets a guard key": 1} and passes[1]["skipped"]["fb"] == {}
    assert passes[2]["ids"]["fa"] == ["bbb.inert", "set:a"]
    assert passes[3]["ids"]["fa"] == ["bbb.inert"] and passes[3]["skipped"]["fa"]["sets a guard key"] == 2
    assert all(t[1].parent.parent == tmp_path / p["dir"] for p in passes for t in p["tasks"])
    assert skipped == {"fa": {"MARGINAL": 2}, "fb": {}}  # not modified


def test_guards_off_problems():
    results = {"fa": {"defaults": run(yldot=TE), "bbb.inert": run(("steady",), yldot=TE)},
               "fb": {"defaults": {"steady": {"status": "error", "message": "boom"}}, "bbb.inert": run(("steady",))}}
    probs, notes = impact.guards_off_problems(results)
    assert len(probs) == 3 and "fa defaults steady: fired" in probs[0] and "fb defaults steady: error: boom" in probs[2]
    assert notes == ["fa bbb.inert steady: fired ['yldot [\\'te[1]\\']']"] or len(notes) == 1


def passes_of(text, on, off):
    ds = decls(text)
    sets = impact.guard_sets(ds)
    return [{"name": "guards off", "dir": "off", "guards": [], "judged": None, "results": off, "skipped": {}}] + [
        {"name": n, "dir": "set-1", "guards": g, "judged": j, "results": on, "skipped": {"fa": {}, "fb": {}}}
        for n, g, j in sets]


QUIET_FAMS = {"fa": {"defaults": QUIET}, "fb": {"defaults": QUIET}}


@pytest.mark.parametrize("on, off, code, text", [
    ({"fa": {"defaults": run(yldot=TE)}, "fb": {"defaults": QUIET}}, QUIET_FAMS, 0, "every default passes"),
    (QUIET_FAMS, QUIET_FAMS, 3, "primary ['te[1]'] did not fire"),
    ({"fa": {"defaults": run(yldot=TE)}, "fb": {"defaults": run(yldot=TE)}}, QUIET_FAMS, 3, "where the change is "
                                                                                              "inactive"),
    ({"fa": {"defaults": run(yldot=TE)}, "fb": {"defaults": QUIET}}, {"fa": {"defaults": QUIET},
                                                                       "fb": {"defaults": run(yldot=TE)}}, 3,
     "problem: fb defaults steady: fired"),
])
def test_switch_report(tmp_path, on, off, code, text):
    meta = {"declaration": "decl.md", "change": "c" * 40, "times": {}, "runs": {"guards off": 4}}
    got, digest = impact.switch_report(passes_of(block(Guard="bbb.cfnew=1"), on, off), ["fa", "fb"], meta, tmp_path)
    md = (tmp_path / "impact.md").read_text()
    assert got == code and text in md and digest == impact.sha256_file(tmp_path / "impact.md")
    assert "## Guard set bbb.cfnew=1: judged against bbb.cfnew=1" in md and "### Variants" in md
    j = json.loads((tmp_path / "impact.json").read_text())
    assert j["meta"]["exit"] == code and list(j["sets"]) == ["bbb.cfnew=1"]


def test_children_argv(tmp_path):
    seen = []

    def fake_parallel(argv, jobs, popen):
        seen.extend(argv)
        for _, cmd in argv:
            Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps({"defaults": {}}))

    c = impact.Installed(tmp_path / "venv" / "bin" / "python", tmp_path)
    assert c.venv == tmp_path / "venv" and c.env["OMP_NUM_THREADS"] == "1"
    tasks = [("fa", tmp_path / "fa" / "defaults.json", True, []), ("fa", tmp_path / "fa" / "v.json", False, ["x"])]
    g = [{"key": "bbb.cfnew", "value": 1.0, "phase": "PRE"}]
    assert c.evaluate(tasks, 2, g, run_parallel=fake_parallel) == {"fa": {"defaults": {}}}
    assert all("--guards" in cmd for _, cmd in seen)
    assert json.loads((tmp_path / "fa" / "defaults.guards.json").read_text()) == g
    seen.clear()
    c.evaluate(tasks, 2, [], run_parallel=fake_parallel)
    assert not any("--guards" in cmd for _, cmd in seen) and "--ids" in seen[1][1]


def fake_venv(tmp_path, sha, dirty=False):
    site = tmp_path / "venv" / "lib" / "python3.x" / "site-packages" / "uedge"
    site.mkdir(parents=True)
    (site / "bbbpy.cpython-3x.so").write_bytes(b"x")
    (site / "_build_info.json").write_text(json.dumps({"git_sha": sha, "git_dirty": dirty}))
    return tmp_path / "venv" / "bin" / "python"


def switch_env(monkeypatch, tmp_path, sha, evaluate):
    monkeypatch.setattr(impact.rm, "referenced", lambda: ["fa", "fb"])
    monkeypatch.setattr(impact, "facts", lambda families=None: fx())
    monkeypatch.setattr(impact.mr, "resolve", lambda rev, root, run=None: sha)
    monkeypatch.setattr(impact.mr, "owner_assets", lambda families, suite: {})
    monkeypatch.setattr(impact.mr, "check_tree", lambda *a, **k: None)
    monkeypatch.setattr(impact, "merge_base", lambda *a, **k: "b" * 40)
    monkeypatch.setattr(impact, "references_problem", lambda *a, **k: None)
    monkeypatch.setattr(impact.Installed, "evaluate", evaluate)
    monkeypatch.setattr(impact.mr, "family_weight", lambda f: 1)
    decl = tmp_path / "decl.md"
    decl.write_text(block(Guard="bbb.cfnew=1", Families="fa", Blocks=["fa: primary te[1]"]))
    import argparse
    return argparse.Namespace(declaration=str(decl), change="HEAD", python=None, variants="none",
                              owner_variants=False, jobs=2, out=str(tmp_path / "out"))


def test_switch_with_python(monkeypatch, tmp_path, capsys):
    calls = []

    def evaluate(self, tasks, jobs, guards=None):
        calls.append(guards)
        on = bool(guards)
        return {f: {"defaults": run(yldot=TE) if on and f == "fa" else QUIET} for f, _, _, _ in tasks}

    args = switch_env(monkeypatch, tmp_path, "c" * 40, evaluate)
    args.python = str(fake_venv(tmp_path, "c" * 40))
    assert impact.switch(args, run=None, stream=lambda cmd: 0) == 0
    assert calls == [[], [{"key": "bbb.cfnew", "value": 1.0, "phase": "PRE"}]]
    assert "switch bbb.cfnew exit 0 sha256 " in capsys.readouterr().out


@pytest.mark.parametrize("sha, dirty, match", [("d" * 40, False, "names commit"), ("c" * 40, True, "dirty")])
def test_switch_python_not_the_change(monkeypatch, tmp_path, sha, dirty, match):
    args = switch_env(monkeypatch, tmp_path, "c" * 40, None)
    args.python = str(fake_venv(tmp_path, sha, dirty))
    with pytest.raises(impact.Stop, match=match) as e:
        impact.switch(args, run=None, stream=lambda cmd: 0)
    assert e.value.code == 1


def test_switch_refuses_diff(monkeypatch, tmp_path):
    args = switch_env(monkeypatch, tmp_path, "c" * 40, None)
    Path(args.declaration).write_text(block())
    with pytest.raises(impact.Stop, match="use diff mode"):
        impact.switch(args, run=None, stream=lambda cmd: 0)


# ---------------------------------------------------------------- regen-check (T264)


IMAGE = "yldot-linux:24.04 sha256:{} (ubuntu:24.04@sha256:{})"


@pytest.fixture
def manifest():
    import copy

    m = json.loads((SUITE / "references" / "d_only.manifest.json").read_text())
    return lambda: copy.deepcopy(m)


def moved(m, *keys):
    for k in keys:
        m["guarded"][k] = "0" * 64 if m["guarded"][k] != "0" * 64 else "1" * 64
    return m


def regen(text, before, after):
    return impact.regen_judge(decls(text)[0], before, after)


STAND_IN = block(Guard="bbb.istepfc=4", Families="d_only", Blocks=["d_only: primary te[1]"])


def test_base_image_of(manifest):
    assert impact.base_image_of(manifest()["provenance"]["runner_image"]).startswith("ubuntu:24.04@sha256:")
    assert impact.base_image_of("host preview macOS 26.5.1 arm64 (T14-serial)") is None


def test_regen_declared_family_moves(manifest):
    _, res, _, code = regen(STAND_IN, {"d_only": manifest()}, {"d_only": moved(manifest(), "steady/default",
                                                                               "timestep/default")})
    assert code == 0 and len(res["d_only"]["moved"]) == 2
    _, res, _, code = regen(STAND_IN, {"d_only": manifest()}, {"d_only": moved(manifest(), "steady/default")})
    assert code == 3 and res["d_only"]["missed"] == ["d_only:timestep/default: the base entry did not move"]
    one = block(Guard="bbb.istepfc=4", Families="d_only", Configs="steady", Blocks=["d_only: primary te[1]"])
    assert regen(one, {"d_only": manifest()}, {"d_only": moved(manifest(), "steady/default")})[3] == 0


def test_regen_variant_base(manifest):
    text = block(Guard="bbb.istepfc=4", Families="d_only", Variant="bbb.istepfc=0", Blocks=["d_only: primary te[1]"])
    after = manifest()
    after["variables"]["bbb.istepfc=0"]["sha256"] = "2" * 64
    _, res, _, code = regen(text, {"d_only": manifest()}, {"d_only": after})
    assert code == 0 and res["d_only"]["moved"][0].startswith("d_only:bbb.istepfc=0: variant bbb.istepfc=0 changed")
    assert regen(text, {"d_only": manifest()}, {"d_only": moved(manifest(), "steady/default")})[3] == 3


def test_regen_unlisted_family(manifest):
    before = {"d_only": manifest(), "ortho": manifest()}
    after = {"d_only": moved(manifest(), "steady/default", "timestep/default"),
             "ortho": moved(manifest(), "steady/default")}
    _, res, _, code = regen(STAND_IN, before, after)
    assert code == 3 and "ortho:steady/default" in res["ortho"]["unexpected"][0]
    accepted = block(Guard="bbb.istepfc=4", Families="d_only", Blocks=["d_only: primary te[1]"],
                     Accepted=["ortho:steady/default (owner, 2026-12-02, the shared sheath row)"])
    _, res, _, code = regen(accepted, before, after)
    assert code == 0 and res["ortho"]["unexpected"] == [] and "the shared sheath row" in res["ortho"]["accepted"][0]


def test_regen_notes_are_not_moves(manifest):
    """A finding the guard does not count as a default change (an added variant) is a note, not a moved item."""
    after = manifest()
    after["variables"]["bbb.new=1"] = dict(after["variables"]["bbb.istepfc=3"])
    before = {"d_only": manifest(), "ortho": manifest()}
    _, res, _, code = regen(STAND_IN, before, {"d_only": moved(manifest(), "steady/default", "timestep/default"),
                                               "ortho": after})
    assert code == 0 and res["ortho"]["moved"] == [] and res["ortho"]["notes"] == ["addition: variants ['bbb.new=1']"]


@pytest.mark.parametrize("cls, fields, code", [
    ("INERT", {}, 0),  # EXCLUDED -> INERT, d and reason changed: the switch's own entry
    ("SENSITIVE", {}, 3),  # moved in a family where the switch is inactive
    ("INERT", {"block_l2": {"te[1] guard": 1.0}}, 3),  # changed beyond d, applied, reason and class
])
def test_regen_own_entry(manifest, cls, fields, code):
    after = manifest()
    e = after["variables"]["bbb.istepfc=3"]
    assert e["class"] == "EXCLUDED"
    e.update({"class": cls, "d": {"data": [4], "dtype": "int64", "shape": []}, "reason": ""}, **fields)
    before = {"d_only": manifest(), "ortho": manifest()}
    after_all = {"d_only": moved(manifest(), "steady/default", "timestep/default"), "ortho": after}
    _, res, _, got = regen(STAND_IN, before, after_all)
    assert got == code and (res["ortho"]["own"] != []) == (code == 0)
    other = block(Guard="bbb.cfnew=1", Families="d_only", Blocks=["d_only: primary te[1]"])  # not its own entry
    assert regen(other, before, after_all)[3] == 3


@pytest.mark.parametrize("change, match", [
    (lambda p: p.update(compiler="GNU Fortran (Homebrew GCC 15.2.0_1) 15.2.0"), "compiler"),
    (lambda p: p.update(flags="--serial --debug"), "flags"),
    (lambda p: p.update(runner_image=IMAGE.format("1" * 64, "2" * 64)), "base image"),
    (lambda p: p.update(runner_image="host preview macOS 26.5.1 arm64 (T14-serial)"), "base image"),
])
def test_regen_provenance(manifest, change, match):
    after = moved(manifest(), "steady/default", "timestep/default")
    change(after["provenance"])
    prov, _, _, code = regen(STAND_IN, {"d_only": manifest()}, {"d_only": after})
    assert code == 1 and match in prov[0]


def test_regen_provenance_absent(manifest):
    after = moved(manifest(), "steady/default", "timestep/default")
    del after["provenance"]
    prov, _, _, code = regen(STAND_IN, {"d_only": manifest()}, {"d_only": after})
    assert code == 1 and any("compiler" in p for p in prov) and any("base image" in p for p in prov)


def test_regen_provenance_local_image_id(manifest):
    """A local --platform linux preview builds its own image: another image id, the same base image."""
    after = moved(manifest(), "steady/default", "timestep/default")
    base = impact.base_image_of(after["provenance"]["runner_image"])
    after["provenance"]["runner_image"] = "yldot-linux:24.04 sha256:{} ({})".format("9" * 64, base)
    assert regen(STAND_IN, {"d_only": manifest()}, {"d_only": after})[:1] == ([],)


@pytest.mark.parametrize("nested", [True, False])
def test_preview_manifests(manifest, tmp_path, nested):
    ref = tmp_path / "references" if nested else tmp_path
    ref.mkdir(exist_ok=True)
    m = moved(manifest(), "steady/default", "timestep/default")
    release, external = m.pop("release"), m.pop("external")
    (ref / "d_only.json").write_text(json.dumps(m))
    (ref / "d_only.cost.json").write_text("[]")
    (ref / "d_only.findings.json").write_text("[]")
    before = {"d_only": manifest(), "ortho": manifest()}
    got = impact.preview_manifests(tmp_path, before)
    assert list(got) == ["d_only"] and got["d_only"][1] is None
    assert got["d_only"][0]["release"] is None and got["d_only"][0]["external"] == external and release
    _, _, not_checked, code = regen(STAND_IN, before, {"d_only": got["d_only"][0]})
    assert code == 0 and not_checked == ["ortho: not in the preview"]
    (ref / "d_only.json").write_text(json.dumps(dict(m, family="ortho")))
    m_, problem = impact.preview_manifests(tmp_path, before)["d_only"]
    assert m_ is None and problem.startswith("d_only: ") and "ortho" in problem


def test_accepted_item_parse():
    d = decls(block(Accepted=["ortho:steady/default (owner, 2026-12-02, why)", "fa ti[1] (owner, 2026-12-02, w)"]))[0]
    assert d.accepted_items == [("ortho", "steady/default", "owner, 2026-12-02, why")]
    assert d.accepted == [("fa", "ti[1]", "owner, 2026-12-02, w")]


def test_regen_check_command(monkeypatch, tmp_path, manifest, capsys):
    import argparse

    monkeypatch.setattr(impact.rm, "referenced", lambda: ["d_only"])
    monkeypatch.setattr(impact, "facts", lambda families=None: impact.Facts(
        {"d_only": {"neq": 1, "blocks": ["te[1]"], "equations": ["te"]}}, {"d_only": manifest()}, {},
        {"bbb.istepfc": var("bbb.istepfc")}))
    monkeypatch.setattr(impact.mr, "resolve", lambda rev, root, run=None: rev * 40)
    sides = {"b" * 40: {"d_only": (manifest(), None)},
             "a" * 40: {"d_only": (moved(manifest(), "steady/default", "timestep/default"), None)}}
    monkeypatch.setattr(impact.crc, "manifests_at", lambda root, rev: sides[rev])
    decl = tmp_path / "decl.md"
    decl.write_text(STAND_IN)
    args = argparse.Namespace(declaration=str(decl), guard="bbb.istepfc", before="b", after="a",
                              out=str(tmp_path / "out"))
    assert impact.regen_check(args) == 0
    out = capsys.readouterr().out
    assert "regen bbb.istepfc exit 0 sha256 " in out
    assert (tmp_path / "out" / "regen.md").is_file() and (tmp_path / "out" / "regen.json").is_file()
    for guard, match in (("all", "one guard"), ("bbb.cfnew", "no such block")):
        with pytest.raises(impact.Stop, match=match):
            impact.regen_check(argparse.Namespace(**dict(vars(args), guard=guard, out=str(tmp_path / guard))))


# ---------------------------------------------------------------- coverage (T344)

# A .m and the .F setup.py makes of it (MoveDecs moved the declarations below the Use line; the line count is kept)
M_TEXT = """\
c!include "../mppl.h"
      subroutine foo(n)
      implicit none
      Use(Dim)
      integer n, i
      real x
      x = float(n)   # cast
      if (n .gt. 0) then
         x = x + 1
      elseif (n .lt. 0)
         x = x - 1
      else
         continue
      endif
      do i = 1, n
         if (i .eq. 3) break
         x = x*2 +
     .       1
      enddo
c!ifdef FOO
      x = 0
c!endif
      return
      end"""
F_TEXT = """\
#include "../mppl.h"
      subroutine foo(n)
      use Dim
      implicit none
      integer n, i
      real x
      x = real(n)   ! cast
      if (n .gt. 0) then
         x = x + 1
      elseif (n .lt. 0) then
         x = x - 1
      else
         continue
      endif
      do i = 1, n
         if (i .eq. 3) exit
         x = x*2 +
     .       1
      enddo
#ifdef FOO
      x = 0
#endif
      return
      end"""
# gcov's records of the .F (P2's conventions: none on else/endif/enddo/continue/end; a continued statement on its
# last line; none in the uncompiled #ifdef branch)
RECORDS = {2: (1, []), 7: (1, []), 8: (1, [1, 0]), 9: (1, []), 10: (0, [0, 0]), 11: (0, []), 15: (1, [1, 1]),
           16: (4, [0, 3]), 18: (3, []), 23: (1, [])}


def classified(changed, records=RECORDS, compiled=True, m=M_TEXT, f=F_TEXT, path="bbb/foo.m"):
    es = impact.classify_file(path, changed, m.split("\n"), f.split("\n") if f is not None else None, records,
                              compiled)
    return {e["m_lines"][0]: e for e in es}


def test_record_wins_over_not_executable():
    """A line the text rule calls not executable but gcov records (a labelled continue, END SUBROUTINE, an automatic
    array's declaration) is judged by its count (T344 review I2-m1); without a record it stays not executable."""
    src = "      subroutine bar(n)\n      integer n\n      if (n .gt. 0) goto 10\n   10 continue\n      end subroutine bar"
    recs = {1: (1, []), 3: (1, [1, 0]), 4: (0, []), 5: (1, [])}
    c = classified([4, 5], records=recs, m=src, f=src)
    assert (c[4]["class"], c[4]["verdict"], c[4]["count"]) == ("statement", "untaken", 0)
    assert (c[5]["class"], c[5]["verdict"], c[5]["count"]) == ("statement", "executed", 1)
    c = classified([4, 5], records={1: (1, []), 3: (1, [1, 0])}, m=src, f=src)
    assert c[4]["class"] == c[5]["class"] == "not executable"
    c = classified([4], records=recs, m=src, f=src, compiled=False)
    assert c[4]["class"] == "not executable"


def test_m2f_pairs_are_setup_pys():
    import ast
    tree = ast.parse((SUITE.parents[1] / "setup.py").read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "M2F")
    rules = next(n for n in cls.body if isinstance(n, ast.Assign) and n.targets[0].id == "subrules").value.right
    assert tuple(tuple(e.value for e in el.elts) for el in rules.elts if isinstance(el, ast.Tuple)) == impact.M2F_PAIRS


@pytest.mark.parametrize("m, f", [
    ("      x = float(n)", "      x = real(n)"),
    ("      x = dfloat(n)  # d", "      x = real(n)  ! d"),
    ("         if (i .eq. 3) break", "         if (i .eq. 3) exit"),
    ("      elseif (n .lt. 0)", "      elseif (n .lt. 0) then"),
    ("      elseif (n .lt. 0)   # neg", "      elseif (n .lt. 0) then   ! neg"),
    ("c!ifdef FOO", "#ifdef FOO"),
])
def test_map_rewritten_lines(m, f):
    assert impact.map_lines([m], [f], [1]) == {1: 1}


def test_map_moved_and_unmapped():
    assert impact.map_lines(["a", "      x = 1"], ["      x = 1", "b"], [2]) == {2: 1}  # the one line with that text
    assert impact.map_lines(["      x = 1"], ["      x = 2"], [1]) == {1: None}
    assert impact.map_lines(["      x = 1", "y"], ["      x = 2", "      x = 1", "      x = 1"], [1]) == {1: None}


def test_statement_span():
    lines = M_TEXT.split("\n")
    assert impact.statement_span(lines, 17, "fixed") == (17, 18)
    assert impact.statement_span(lines, 18, "fixed") == (17, 18)
    assert impact.statement_span(lines, 9, "fixed") == (9, 9)
    with_comment = ["      x = a +", "c     a comment", "     .    b", "      y = 1"]
    assert impact.statement_span(with_comment, 3, "fixed") == (1, 3)
    free = ["  call f(a, &  ! args", "  ! note", "  &  b)", "  y = 1"]
    assert impact.statement_span(free, 3, "free") == (1, 3) and impact.statement_span(free, 4, "free") == (4, 4)


def test_classes():
    c = classified([1, 5, 7, 10, 12, 13, 14, 16, 17, 19, 21])
    assert {n: e["class"] for n, e in c.items()} == {
        1: "not executable", 5: "not executable", 7: "statement", 10: "statement", 12: "not executable",
        13: "not executable", 14: "not executable", 16: "statement", 17: "statement", 19: "not executable",
        21: "not compiled"}
    assert (c[1]["reason"], c[5]["reason"], c[12]["reason"]) == ("preprocessor", "declaration", "block structure")
    assert c[7]["verdict"] == "executed" and c[16]["verdict"] == "executed" and c[16]["branches"] == [1, 2]
    assert c[10]["verdict"] == "untaken" and c[10]["count"] == 0 and c[10]["f_lines"] == [10, 10]
    assert c[21]["verdict"] == "untaken" and "preprocessor branch" in c[21]["reason"]
    assert all(c[n]["verdict"] is None for n in (1, 5, 12, 13, 14, 19))


def test_first_line_counted_on_its_last():
    e = classified([17])[17]
    assert e["m_lines"] == [17, 18] and e["f_lines"] == [17, 18] and e["verdict"] == "executed" and e["count"] == 3
    zero = {**RECORDS, 18: (0, [])}
    assert classified([17], zero)[17]["verdict"] == "untaken"


def test_no_record_outside_a_branch():
    recs = {k: v for k, v in RECORDS.items() if k != 9}
    e = classified([9], recs)[9]
    assert e["class"] == "no record" and e["verdict"] == "untaken"


def test_unmapped_line():
    e = classified([9], f=F_TEXT.replace("x = x + 1", "x = x + 2"))[9]
    assert e["class"] == "unmapped" and e["verdict"] == "untaken"


def test_not_compiled_file():
    e = classified([7], records={}, compiled=False)[7]
    assert e["class"] == "not compiled" and e["verdict"] == "untaken" and ".gcno" in e["reason"]
    assert classified([7], records={}, compiled=True, f=None)[7]["class"] == "not compiled"
    assert classified([5], compiled=False)[5]["verdict"] is None  # a declaration still has no verdict


def test_compiled_file_without_counts():
    zero = {k: (0, [0] * len(b)) for k, (_, b) in RECORDS.items()}  # gcovr's report of a .gcno without .gcda (P3)
    c = classified([7, 16], zero)
    assert all(e["verdict"] == "untaken" and e["count"] == 0 for e in c.values())


def test_free_form_and_openmp_branch():
    src = ["subroutine g()", "#ifndef _OPENMP", "  call serial(a, &", "  & b)", "#else", "  call omp()", "#endif",
           "end subroutine g"]
    recs = {1: (2, []), 4: (2, [])}
    c = classified([3, 6, 8], recs, path="ppp/g.F90", m="\n".join(src), f="\n".join(src))
    assert c[3]["verdict"] == "executed" and c[3]["m_lines"] == [3, 4]
    assert c[6]["class"] == "not compiled" and c[8]["class"] == "not executable"


def test_line_counts_differ(tmp_path):
    (tmp_path / "bbb").mkdir()
    (tmp_path / "bbb" / "foo.m").write_text(M_TEXT)
    (tmp_path / "bbb" / "foo.F").write_text(F_TEXT + "\n      extra")
    with pytest.raises(impact.Stop, match="equal counts") as e:
        impact.analyse({"bbb/foo.m": [7]}, tmp_path, tmp_path, {})
    assert e.value.code == 2


def test_parse_hunks():
    text = ("diff --git a/bbb/a.m b/bbb/a.m\n--- a/bbb/a.m\n+++ b/bbb/a.m\n@@ -2,0 +3 @@\n+x\n@@ -4 +5 @@\n-y\n+z\n"
            "@@ -6 +6,0 @@\n-gone\n@@ -9,2 +8,3 @@\n"
            "diff --git a/bbb/b.m b/bbb/b.m\n--- a/bbb/b.m\n+++ /dev/null\n@@ -1 +0,0 @@\n-all\n")
    assert impact.parse_hunks(text) == {"bbb/a.m": [3, 5, 8, 9, 10]}


def test_changed_lines_from_git(tmp_path):
    import subprocess

    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path)] + list(a), check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.org")
    git("config", "user.name", "t")
    (tmp_path / "bbb").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "bbb" / "a.m").write_text("".join("      {} = {}\n".format(c, i) for i, c in enumerate("abcdef")))
    (tmp_path / "tests" / "t.m").write_text("      x = 1\n")
    (tmp_path / "bbb" / "bbb.v").write_text("x  integer\n")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    (tmp_path / "bbb" / "a.m").write_text("      a = 0\n      b = 1\n      z = 9\n      c = 2\n      d = 30\n"
                                          "          e = 4\n")  # added 3, modified 5, re-indented 6, f deleted
    (tmp_path / "tests" / "t.m").write_text("      x = 2\n")
    (tmp_path / "bbb" / "bbb.v").write_text("y  integer\n")
    git("commit", "-q", "-am", "change")
    assert impact.changed_lines("HEAD~1", "HEAD", tmp_path) == {"bbb/a.m": [3, 5]}


@pytest.mark.parametrize("entry, fields", [
    ("bbb/pandf_boundary.m:1430-1434 deferred T12 (owner, 2026-12-05, no family has a PF wall puff, yet)",
     {"first": 1430, "last": 1434, "kind": "deferred", "ticket": "T12", "who": "owner", "date": "2026-12-05",
      "why": "no family has a PF wall puff, yet"}),
    ("ppp/omp_parallel.F90:291 unreachable (not compiled in the serial coverage build; ppp/omp_parallel.F90:290)",
     {"first": 291, "last": 291, "kind": "unreachable", "cited": "ppp/omp_parallel.F90:290"}),
])
def test_untaken_parse(entry, fields):
    u = decls(block(Untaken=[entry]))[0].untaken[0]
    assert {k: getattr(u, k) for k in fields} == fields and u.text == entry


@pytest.mark.parametrize("entry, match", [
    ("bbb/a.m:3 deferred (owner, 2026-12-05, why)", "ticket"),
    ("bbb/a.m:3 deferred T12", "ticket and the owner's attribution"),
    ("bbb/a.m:3 deferred T12 (owner, Dec 5, why)", "attribution"),
    ("bbb/a.m:3 deferred T12 (owner, 2026-12-05)", "attribution"),
    ("bbb/a.m:3 unreachable (not compiled)", "cited line"),
    ("bbb/a.m:3 unreachable ( ; bbb/a.m:2)", "cited line"),
    ("bbb/bbb.v:3 unreachable (x; bbb/a.m:2)", "need"),
    ("bbb/a.m:5-3 deferred T12 (owner, 2026-12-05, why)", "not a range"),
    ("bbb/../a.m:3 deferred T12 (owner, 2026-12-05, why)", "relative"),
    ("bbb/a.m:3 taken", "need"),
])
def test_untaken_refused(entry, match):
    with pytest.raises(ValueError, match=match):
        decls(block(Untaken=[entry]))


def test_untaken_path_must_exist(tmp_path):
    (tmp_path / "bbb").mkdir()
    (tmp_path / "bbb" / "a.m").write_text("x\n")
    d = decls(block(Untaken=["bbb/a.m:1 deferred T1 (owner, 2026-12-05, w)",
                             "bbb/b.m:1 deferred T1 (owner, 2026-12-05, w)"]))
    assert impact.problems(d, fx(), root=tmp_path) == ["decl.md:1: Untaken names bbb/b.m: no such file in the tree"]


def stmt(path, a, b, verdict, branches=None):
    return {"path": path, "m_lines": [a, b], "changed": [a], "verdict": verdict, "disposition": None,
            "branches": branches}


def test_dispose_and_stale():
    entries = [stmt("bbb/a.m", 10, 12, "untaken"), stmt("bbb/a.m", 20, 20, "executed"),
               stmt("bbb/a.m", 30, 30, "untaken"), stmt("bbb/a.m", 40, 40, None)]
    us = [impact.parse_untaken("bbb/a.m:12-14 deferred T1 (owner, 2026-12-05, w)"),
          impact.parse_untaken("bbb/a.m:20 deferred T1 (owner, 2026-12-05, w)"),
          impact.parse_untaken("bbb/a.m:40 deferred T1 (owner, 2026-12-05, w)"),
          impact.parse_untaken("bbb/b.m:30 deferred T1 (owner, 2026-12-05, w)")]
    stale = impact.dispose(entries, us)
    assert entries[0]["disposition"] == us[0].text and entries[2]["disposition"] is None
    assert stale == [(us[1].text, "names only executed statements"), (us[2].text, "names no changed statement"),
                     (us[3].text, "names no changed statement")]
    assert impact.coverage_exit(entries) == 3
    impact.dispose(entries, [impact.parse_untaken("bbb/a.m:30 unreachable (r; bbb/a.m:29)")])
    assert impact.coverage_exit(entries) == 0


def test_branches_do_not_gate():
    assert impact.coverage_exit([stmt("bbb/a.m", 1, 1, "executed", branches=[0, 2])]) == 0


def test_coverage_passes_diff(tmp_path):
    ids = {"fa": ["bbb.inert"], "fb": ["bbb.inert"]}
    passes = impact.coverage_passes(decls(block()), fx(), ids, {}, tmp_path, 2, weight=lambda f: 1)
    assert [(p["name"], p["families"], p["guards"]) for p in passes] == [("diff", ["fa"], [])]
    assert {t[0] for t in passes[0]["tasks"]} == {"fa"}


def test_coverage_passes_switch(tmp_path):
    ids = {"fa": ["bbb.istepfc=4", "bbb.inert"], "fb": ["bbb.inert"], "fc": ["bbb.inert"]}
    g1 = block(Guard="bbb.cfnew=1", Families="fa", Blocks=["fa: primary te[1]"])
    g2 = block(Guard="bbb.cfold=1", Families="fb", Blocks=["fb: primary te[1]"])
    g3 = block(Guard="bbb.istepfc=1", Families="fa", Blocks=["fa: primary ti[1]"])
    every = block(Guard="all", Families="fa, fb", Blocks=["fa: primary te[1], ti[1]", "fb: primary te[1]"])
    passes = impact.coverage_passes(decls(g1, g2, g3, every), fx(), ids, {}, tmp_path, 2, weight=lambda f: 1)
    assert [(p["name"], p["families"]) for p in passes] == [
        ("guards off", ["fa", "fb"]), ("bbb.cfnew=1", ["fa"]), ("bbb.cfold=1", ["fb"]), ("bbb.istepfc=1", ["fa"]),
        ("all", ["fa", "fb"])]
    assert passes[3]["ids"]["fa"] == ["bbb.inert"]  # the variant that sets the guard key is not run with it on
    assert all({t[0] for t in p["tasks"]} == set(p["families"]) for p in passes)


BREW_GCOV = (
    "gcov (Homebrew GCC 15.2.0_1) 15.2.0\nJSON format version: 2\nCopyright (C) 2025 Free Software Foundation, Inc.\n"
    "This is free software; see the source for copying conditions.  There is NO\nwarranty; not even for "
    "MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.\n"
)
UBUNTU_GCOV = BREW_GCOV.replace("Homebrew GCC 15.2.0_1) 15.2.0", "Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0").replace("2025", "2023")
LLVM_GCOV = "Apple LLVM version 17.0.0\n  Optimized build.\n"


@pytest.mark.parametrize("version, ok", [(BREW_GCOV, True), (UBUNTU_GCOV, True), (LLVM_GCOV, False), ("", False)])
def test_gcov_executable(monkeypatch, version, ok):
    monkeypatch.delenv("GCOV", raising=False)

    def run(cmd):
        return (0, "15.2.0\n", "") if cmd[0] == "gfortran" else (0, version, "")

    if ok:
        assert impact.gcov_executable(run, which=lambda name: "/x/" + name) == "gcov-15"
        assert impact.gcov_executable(run, which=lambda name: None) == "gcov"
    else:
        with pytest.raises(impact.Stop, match="not GCC's gcov") as e:
            impact.gcov_executable(run, which=lambda name: None)
        assert e.value.code == 2


@pytest.mark.parametrize("fargs, match", [("-O0 --coverage", None), ("-O3", "not a coverage build")])
def test_coverage_build_record(tmp_path, fargs, match):
    s = impact.CoverageScratch("c" * 40, tmp_path, tmp_path, run=None, stream=lambda *a, **k: 0)
    assert s.env["YLDOT_START_METHOD"] == "spawn"
    site = tmp_path / "venv" / "lib" / "python3.x" / "site-packages" / "uedge"
    site.mkdir(parents=True)
    (site / "bbbpy.cpython-3x.so").write_bytes(b"x")
    (site / "_build_info.json").write_text(json.dumps({"git_sha": "c" * 40, "git_dirty": False, "fargs": fargs}))
    if match:
        with pytest.raises(impact.Stop, match=match):
            s.build(tmp_path / "build.log")
    else:
        assert s.build(tmp_path / "build.log")


class FakeScratch:
    """CoverageScratch without git, pip or a build: src/ holds the change's bbb/foo.m and its .F, the object
    directory the .gcno (and, when counted, a .gcda)."""
    root = None
    counted = True
    made = []

    def __init__(self, sha, out, root, run=None, stream=None):
        self.src, self.python = Path(out) / "src", "python"  # as run_mutations.Scratch: DIR/src
        FakeScratch.made.append(sha)

    def setup(self):
        (self.src / "bbb").mkdir(parents=True, exist_ok=True)
        (self.src / "bbb" / "foo.m").write_text(M_TEXT)
        (self.src / "bbb" / "foo.F").write_text(F_TEXT)
        obj = self.src / "build" / "temp.x"
        obj.mkdir(parents=True, exist_ok=True)
        (obj / "foo.gcno").write_text("")
        if FakeScratch.counted:
            (obj / "foo.gcda").write_text("")

    def build(self, log):
        return {}

    def evaluate(self, tasks, jobs, guards=None):
        return {f: {"defaults": {"steady": {"status": "ok"}}} for f, _, _, _ in tasks}

    def obj_dir(self):
        return self.src / "build" / "temp.x"

    def remove(self):
        import shutil
        shutil.rmtree(self.src)


def coverage_env(monkeypatch, tmp_path, changed, untaken=()):
    switch_env(monkeypatch, tmp_path, "c" * 40, None)
    FakeScratch.root, FakeScratch.counted, FakeScratch.made = tmp_path, True, []
    monkeypatch.setattr(impact, "CoverageScratch", FakeScratch)
    monkeypatch.setattr(impact, "changed_lines", lambda base, change, root, run=None: changed)
    monkeypatch.setattr(impact, "gcov_executable", lambda run=None: "gcov")
    monkeypatch.setattr(impact, "gcovr_records", lambda *a, **k: {"bbb/foo.F": RECORDS})
    decl = tmp_path / "decl.md"
    decl.write_text(block(Untaken=list(untaken) or None))
    monkeypatch.setattr(impact, "problems", lambda decls, fx, root=None: [])
    import argparse
    return argparse.Namespace(declaration=str(decl), change="HEAD", from_commit=None, variants="none",
                              owner_variants=False, jobs=2, out=str(tmp_path / "out"))


def test_coverage_untaken_then_disposed(monkeypatch, tmp_path, capsys):
    args = coverage_env(monkeypatch, tmp_path, {"bbb/foo.m": [7, 10, 17, 19]})
    assert impact.coverage(args, run=None, stream=lambda cmd: 0) == 3
    out = capsys.readouterr().out
    assert "untaken: bbb/foo.m:10 (no run executed it)" in out and "coverage: {} exit 3 sha256 ".format(args.declaration) in out
    md = (tmp_path / "out" / "coverage.md").read_text()
    assert "**untaken** `bbb/foo.m:10` (`bbb/foo.F` 10) changed 10" in md and "disposition: **none**" in md
    assert "`bbb/foo.m:17-18` (`bbb/foo.F` 17-18) changed 17: executed; count 3" in md
    assert json.loads((tmp_path / "out" / "coverage.json").read_text())["meta"]["exit"] == 3
    # the changed sources and their compiled text outlive the scratch tree DIR/src
    assert not (tmp_path / "out" / "src").exists()
    assert (tmp_path / "out" / "sources" / "bbb" / "foo.m").read_text() == M_TEXT
    assert (tmp_path / "out" / "sources" / "bbb" / "foo.F").read_text() == F_TEXT
    entry = "bbb/foo.m:10 deferred T344 (owner, 2026-12-02, stand-in)"
    stale = "bbb/foo.m:7 unreachable (r; bbb/foo.m:6)"
    (tmp_path / "two").mkdir()
    args = coverage_env(monkeypatch, tmp_path / "two", {"bbb/foo.m": [7, 10, 17, 19]}, [entry, stale])
    assert impact.coverage(args, run=None, stream=lambda cmd: 0) == 0
    md = (tmp_path / "two" / "out" / "coverage.md").read_text()
    assert "disposition: `Untaken: {}`".format(entry) in md
    assert "- `Untaken: {}`: names only executed statements".format(stale) in md


def test_coverage_no_fortran_change(monkeypatch, tmp_path, capsys):
    args = coverage_env(monkeypatch, tmp_path, {})
    assert impact.coverage(args, run=None, stream=lambda cmd: 1 / 0) == 0
    assert FakeScratch.made == []
    assert "no changed Fortran lines" in capsys.readouterr().out
    assert "No changed Fortran lines" in (tmp_path / "out" / "coverage.md").read_text()


def test_coverage_no_counts(monkeypatch, tmp_path):
    args = coverage_env(monkeypatch, tmp_path, {"bbb/foo.m": [7]})
    FakeScratch.counted = False
    with pytest.raises(impact.Stop, match="left no counts") as e:
        impact.coverage(args, run=None, stream=lambda cmd: 0)
    assert e.value.code == 2


def test_coverage_main_invalid_untaken(tmp_path):
    decl = tmp_path / "decl.md"
    decl.write_text(block(Untaken=["bbb/a.m:3 deferred T12"]))
    assert impact.main(["impact.py", "coverage", "--declaration", str(decl), "--out", str(tmp_path / "o")]) == 1


@pytest.mark.parametrize("line, why", [
    ("      real x, y", "declaration"),
    ("      real = 1", None),  # an assignment to a variable named like a declaration keyword
    ("      data(3) = 2", None),
    ("      real function f(x)", None),  # a function header: gcov counts it
    ("   10 continue", "block structure"),
    ("      enddo do_i1", "block structure"),
    ("      end subroutine foo", "block structure"),
    ("      elseif (a) then", None),
])
def test_not_executable(line, why):
    assert impact.not_executable(line, "fixed") == why


def test_map_same_line_then_rule_with_repeated_text():
    assert impact.map_lines(["      elseif (a)", "      elseif (a)"],
                            ["      elseif (a) then", "      elseif (a) then"], [2]) == {2: 2}


def test_statement_count_is_the_span_max():
    e = classified([17], {**RECORDS, 17: (0, []), 18: (3, [])})[17]
    assert e["verdict"] == "executed" and e["count"] == 3


# ---- round 1 (I1-B1): gfortran's tab form; (I1-m2): format, module lines, statement functions

@pytest.mark.parametrize("line, cont", [
    ("\t    if (isteonxy(ix,0).eq.1) then", False),  # bbb/pandf_boundary.m:96: a tab-led statement
    ("\tx = 1", False),
    ("\t\t   else", False),
    ("\t0x = 7", False),  # 0 after the tab: a statement (gfortran: invalid name), not a continuation
    ("\t1   + y", True),  # tab then a digit 1-9: a continuation
    ("\t9y", True),
    ("  \t2 y", True),  # blanks before the tab
    ("     \tx = 3", False),  # the tab in column 6
    ("10\tx = 5", False),  # a label, then the tab: a statement
    ("10\t1 y", False),  # a labelled line is no continuation (gfortran: bad continuation)
    ("\t", False),
    ("     .  b", True),  # no tab: column 6 as before
    ("     0  b", False),
    ("    1 x = 2", False),
])
def test_continuation_tab_form(line, cont):
    assert impact.is_continuation(line, "fixed") is cont


def test_span_tab_led_lines():
    lines = ["\tx = 1 +", "\t1   2", "\t    y = 2", "\tenddo", "\t    if (a .eq. 1) then", "10\tz = 3"]
    assert impact.statement_span(lines, 1, "fixed") == (1, 2) and impact.statement_span(lines, 2, "fixed") == (1, 2)
    assert impact.statement_span(lines, 3, "fixed") == (3, 3)  # apart from the executed statement before it
    assert impact.statement_span(lines, 5, "fixed") == (5, 5) and impact.statement_span(lines, 6, "fixed") == (6, 6)


TAB_TEXT = "\n".join(["      subroutine t(n)", "\tdo i = 1, n", "\t  x = 1", "\tenddo", "\t    if (n .eq. 1) then",
                      "\t      y = 2", "\t    endif", "\tend"])


def test_tab_led_untaken_statement():
    recs = {1: (1, []), 2: (1, [1, 1]), 3: (4, []), 5: (1, [0, 1]), 6: (0, [])}
    c = classified([3, 5, 6, 7], recs, m=TAB_TEXT, f=TAB_TEXT, path="bbb/t.m")
    assert c[6]["m_lines"] == [6, 6] and c[6]["verdict"] == "untaken" and c[6]["count"] == 0
    assert c[5]["m_lines"] == [5, 5] and c[5]["verdict"] == "executed"  # not swallowed by the enddo before it
    assert c[3]["verdict"] == "executed" and c[7]["class"] == "not executable"


@pytest.mark.parametrize("line, form, why", [
    ("  100 format(1x, 'a=', i3)", "fixed", "format"),
    ("      format (a)", "fixed", "format"),
    ("      format(1) = 2", "fixed", None),  # an array named format
    ("module ppp_m", "free", "specification"),
    ("  module procedure f", "free", "specification"),
    ("  private", "free", "specification"),
    ("  public :: a, b", "free", "specification"),
    ("  public a", "free", "specification"),
    ("  private = 1", "free", None),
    ("  module subroutine g(x)", "free", None),  # a separate module procedure: a header gcov counts
    ("  contains", "free", "block structure"),
])
def test_not_executable_specification(line, form, why):
    assert impact.not_executable(line, form) == why


@pytest.mark.parametrize("decl, form, n, result", [
    (["      subroutine s(a)", "      implicit none", "      real a, ave, t0, t1", "      ave(t0,t1) = 2*t0*t1",
      "      a = ave(a, a)", "      end"], "fixed", 4, True),
    (["      subroutine s(a)", "      real a, wsmo,", "     .  ave, t0", "      ave(t0) = t0"], "fixed", 4, True),
    (["\tsubroutine s(a)", "\treal a, wsmo,", "\t1  ave, t0", "\tave(t0) = t0"], "fixed", 4, True),
    (["      real function f(x)", "      real x, sq", "c     a note", "      sq(x) = x*x", "      f = sq(x)"],
     "fixed", 4, True),
    (["      subroutine s(i)", "      real ave(3)", "      integer i", "      ave(i) = 1"], "fixed", 4, False),
    (["      subroutine s(i)", "      real ave", "      integer i", "      dimension ave(3)", "      ave(i) = 1"],
     "fixed", 5, False),
    (["      subroutine s(i)", "      real ave", "      integer i", "      common /b/ ave(3)", "      ave(i) = 1"],
     "fixed", 5, False),
    (["      subroutine s(ix,iy)", "      Use(Dim)", "      integer ix, iy", "      ni(ix,iy) = 0"], "fixed", 4, False),
    (["      subroutine s(i)", "      real ave", "      integer i", "      end", "      ave(i) = 1"], "fixed", 5,
     False),
    (["      real ave", "      integer i", "      ave(i) = 1"], "fixed", 3, False),  # no unit header
    (["      subroutine s(i)", "      real ave", "      integer i", "      ave(i,2) = 1"], "fixed", 4, False),
    (["      subroutine s(i)", "      real ave", "      integer i", "      ave(i) == 1"], "fixed", 4, False),
    (["subroutine s(i)", "  real, dimension(3) :: ave", "  integer :: i", "  ave(i) = 1"], "free", 4, False),
    (["subroutine s(x)", "  real :: ave, x", "  ave(x) = 2*x"], "free", 3, True),
])
def test_statement_function(decl, form, n, result):
    assert impact.statement_function(decl, n, form) is result


def test_statement_function_not_executable():
    m = "\n".join(["      subroutine s(a)", "      real a, ave, t0, t1", "      ave(t0,t1) = 2*t0*t1 / (t0+t1)",
                   "      a = ave(a, a)", "      end"])
    c = classified([3, 4], {1: (1, []), 4: (1, []), 5: (1, [])}, m=m, f=m, path="bbb/s.m")
    assert c[3]["class"] == "not executable" and c[3]["reason"] == "statement function" and c[3]["verdict"] is None
    assert c[4]["verdict"] == "executed"


# ---------------------------------------------------------------- Guard: none and coverage in CI (T358)


def none_block(**keys):
    base = {"Guard": "none", "Check": None, "Configs": None, "Blocks": None, "Families": "fa"}
    base.update(keys)
    return block(**base)


def test_guard_none_parse():
    d = decls(none_block(Untaken=["bbb/a.m:3 deferred T12 (owner, 2026-12-03, why)"]))[0]
    assert d.guard == "none" and d.families == ["fa"] and d.check == [] and d.configs == []
    assert not d.switch and d.guard_key is None and len(d.untaken) == 1
    assert refused(none_block()) == []


def test_guard_none_families_all():
    ds = decls(none_block(Families="all"))
    assert impact.problems(ds, fx()) == [] and ds[0].families == ["fa", "fb", "fc"]


@pytest.mark.parametrize("key, value", [
    ("Check", "yldot"), ("Configs", "steady"), ("Blocks", ["fa: primary te[1]"]),
    ("Flag blocks", ["fa: primary te[1]"]), ("Cells", ["fa: te[1] (1,2)"]), ("Variant", ["bbb.inert"]),
    ("Variant blocks", ["fa bbb.inert: te[1]"]), ("Intermediate", "none"),
    ("Accepted", ["fa ti[1] (owner, 2026-12-03, why)"])])
def test_guard_none_refuses_predictions(key, value):
    found = refused(none_block(**{key: value}))
    assert any("Guard none predicts no result: {} is not allowed".format(key) in p for p in found), found


@pytest.mark.parametrize("over, match", [
    ({"Families": "fa, fz"}, "fz is not a family with references"),
    ({"Families": "fa, fa"}, "empty or repeated"),
])
def test_guard_none_family_refusals(over, match):
    assert any(match in p for p in refused(none_block(**over)))


def test_guard_none_needs_families():
    with pytest.raises(ValueError, match="keys missing"):
        decls("```impact\nGuard: none\nDescription: d\n```\n")


def test_guard_none_only_block():
    found = refused(none_block(), block(Guard="bbb.cfnew=1"))
    assert any("a Guard: none block must be the only block of its file" in p for p in found)


def test_guard_none_refused_by_diff_switch_regen(monkeypatch, tmp_path):
    import argparse

    args = switch_env(monkeypatch, tmp_path, "c" * 40, None)
    Path(args.declaration).write_text(none_block())
    with pytest.raises(impact.Stop, match="only parse and coverage"):
        impact.switch(args, run=None, stream=lambda cmd: 0)
    with pytest.raises(impact.Stop, match="only parse and coverage"):
        impact.diff(argparse.Namespace(**dict(vars(args), from_commit=None)), run=None, stream=lambda cmd: 0)
    with pytest.raises(impact.Stop, match="only parse and coverage"):
        impact.regen_check(argparse.Namespace(declaration=args.declaration, guard="none", before="b", after="a",
                                              out=str(tmp_path / "r")))


def test_coverage_passes_none(tmp_path):
    ids = {"fa": ["bbb.inert"], "fb": []}
    passes = impact.coverage_passes(decls(none_block(Families="fa, fb")), fx(), ids, {}, tmp_path, 2,
                                    weight=lambda f: 1)
    assert [(p["name"], p["families"], p["guards"]) for p in passes] == [("none", ["fa", "fb"], [])]


def test_restrict_passes(tmp_path):
    ids = {"fa": ["bbb.istepfc=4", "bbb.inert"], "fb": ["bbb.inert"]}
    g1 = block(Guard="bbb.cfnew=1", Families="fa", Blocks=["fa: primary te[1]"])
    g2 = block(Guard="bbb.cfold=1", Families="fb", Blocks=["fb: primary te[1]"])
    every = block(Guard="all", Families="fa, fb", Blocks=["fa: primary te[1]", "fb: primary te[1]"])
    passes = impact.coverage_passes(decls(g1, g2, every), fx(), ids, {}, tmp_path, 2, weight=lambda f: 1)
    kept = impact.restrict_passes(passes, ["fb"], tmp_path, 2, weight=lambda f: 1)
    assert [(p["name"], p["families"]) for p in kept] == [("guards off", ["fb"]), ("bbb.cfold=1", ["fb"]),
                                                         ("all", ["fb"])]
    assert all({t[0] for t in p["tasks"]} == {"fb"} for p in kept)
    assert impact.restrict_passes(passes, None, tmp_path, 2) is passes


def test_coverage_families_option(monkeypatch, tmp_path, capsys):
    args = coverage_env(monkeypatch, tmp_path, {"bbb/foo.m": [7, 10, 17, 19]})
    args.families = "fa"
    assert impact.coverage(args, run=None, stream=lambda cmd: 0) == 3
    c = json.loads((tmp_path / "out" / "coverage.json").read_text())
    assert c["meta"]["families_subset"] == ["fa"] and c["runs"][0]["families"] == ["fa"]
    (tmp_path / "x").mkdir()
    args = coverage_env(monkeypatch, tmp_path / "x", {"bbb/foo.m": [7]})
    args.families = "fb"
    with pytest.raises(impact.Stop, match="not in the declaration's coverage scope") as e:
        impact.coverage(args, run=None, stream=lambda cmd: 0)
    assert e.value.code == 1


def test_coverage_references_rule(monkeypatch, tmp_path):
    """coverage checks the working tree's references against the change's only, never the base's."""
    calls = []

    def run(cmd):
        calls.append(cmd[4:])
        return 0, "", ""

    assert impact.references_problem("c" * 40, "c" * 40, tmp_path, run) is None
    assert calls == [["--quiet", "c" * 40, "--", "tests/yldot/references"]]
    got = impact.references_problem("c" * 40, "c" * 40, tmp_path, lambda cmd: (1, "", ""), why="w")
    assert got == "tests/yldot/references differs between {} and the working tree: w".format("c" * 12)
    calls.clear()
    impact.references_problem("b" * 40, "c" * 40, tmp_path, run)
    assert len(calls) == 2


@pytest.mark.parametrize("line, why", [
    ("      entry rhsnk (neq, yl, yldot)", "specification"),
    ("      entry e", "specification"),
    ("      entryx = 1", None),  # an assignment
])
def test_entry_not_executable(line, why):
    assert impact.not_executable(line, "fixed") == why


def test_entry_with_a_record_is_judged():
    """GCC 15 records an entry statement (GCC 13 does not): the record wins, as for END SUBROUTINE."""
    src = ["      subroutine f(n)", "      integer n", "      n = 1", "      entry g(n)", "      n = 2",
           "      return", "      end"]
    e = impact.classify_file("a/x.f", [4], src, src, {4: (2, [])}, True)
    assert e[0]["class"] == "statement" and e[0]["verdict"] == "executed"
    e = impact.classify_file("a/x.f", [4], src, src, {3: (2, [])}, True)
    assert e[0]["class"] == "not executable" and e[0]["verdict"] is None


# coverage-plan and coverage-merge


def test_coverage_shards():
    manifests = {"fa": {"store": "full"}, "fb": {"store": "full"}, "fc": {"store": "sketch"}, "fd": {"store": "sketch"}}
    got = impact.coverage_shards(["fa", "fc", "fb", "fd"], manifests, weight=lambda f: {"fb": 3}.get(f, 1))
    assert got == [{"name": "fb", "families": ["fb"]}, {"name": "fa", "families": ["fa"]},
                   {"name": "owner", "families": ["fc", "fd"]}]
    assert impact.coverage_shards(["fa"], manifests, weight=lambda f: 1) == [{"name": "fa",
                                                                             "families": ["fa"]}]


def test_declaration_text(tmp_path):
    body = "intro\n<!-- ```impact\nGuard: diff\n``` -->\n" + none_block()
    assert impact.declaration_text("description", body, tmp_path) == "intro\n\n" + none_block()
    (tmp_path / "docs" / "physics_specs").mkdir(parents=True)
    (tmp_path / "docs" / "physics_specs" / "x.md").write_text("spec")
    assert impact.declaration_text("docs/physics_specs/x.md", body, tmp_path) == "spec"
    with pytest.raises(impact.Stop, match="which the change does not hold"):
        impact.declaration_text("docs/physics_specs/y.md", body, tmp_path)


def plan_env(monkeypatch, tmp_path, changed, body):
    import argparse

    switch_env(monkeypatch, tmp_path, "c" * 40, None)
    monkeypatch.setattr(impact, "changed_lines", lambda base, change, root, run=None: changed)
    monkeypatch.setattr(impact.mr, "resolve", lambda rev, root, run=None: ("c" if rev == "HEAD" else rev) * 40)
    (tmp_path / "body.md").write_text(body)
    return argparse.Namespace(body=str(tmp_path / "body.md"), from_commit="b", change="HEAD",
                              out=str(tmp_path / "plan"))


COV_LINE = "Coverage: description exit 0 sha256 " + "3f" * 32


@pytest.mark.parametrize("body, code, shards, source", [
    ("A refactor.\n\n" + none_block(Families="fa, fc") + "\n" + COV_LINE + "\n", 0, ["fa", "owner"], "description"),
    ("- `" + COV_LINE + "`\n" + none_block(Families="all"), 0, ["fa", "fb", "owner"], "description"),
    (none_block(), 1, None, None),  # no Coverage line
    (COV_LINE + "\n" + COV_LINE.replace("description", "docs/physics_specs/x.md") + "\n" + none_block(), 1, None,
     None),  # two sources
    ("```\n" + COV_LINE + "\n```\n" + none_block(), 1, None, None),  # hidden in a fence
    (COV_LINE + "\nno block here\n", 1, None, None),
    (COV_LINE + "\n" + none_block(Check="yldot"), 1, None, None),  # an invalid declaration
])
def test_coverage_plan(monkeypatch, tmp_path, capsys, body, code, shards, source):
    args = plan_env(monkeypatch, tmp_path, {"bbb/foo.m": [7]}, body)
    if code:
        with pytest.raises(impact.Stop) as e:
            impact.coverage_plan(args, run=None)
        assert e.value.code == code
        return
    assert impact.coverage_plan(args, run=None) == 0
    plan = json.loads((tmp_path / "plan" / "plan.json").read_text())
    assert [x["name"] for x in plan["shards"]] == shards and plan["source"] == source
    assert plan["changed_files"] == ["bbb/foo.m"] and plan["base"] == "b" * 40
    assert "```impact" in (tmp_path / "plan" / "declaration.md").read_text()
    assert "shards: {}".format(json.dumps(shards)) in capsys.readouterr().out


def test_coverage_plan_no_fortran_change(monkeypatch, tmp_path, capsys):
    """No changed Fortran line: no shard, and no Coverage line needed."""
    args = plan_env(monkeypatch, tmp_path, {}, "a workflow change only")
    assert impact.coverage_plan(args, run=None) == 0
    plan = json.loads((tmp_path / "plan" / "plan.json").read_text())
    assert plan["shards"] == [] and plan["source"] is None
    assert "shards: []" in capsys.readouterr().out


def cstmt(path, lines, verdict, count=None, branches=None):
    return {"path": path, "m_lines": list(lines), "changed": [lines[0]], "class": "statement", "verdict": verdict,
            "reason": None if verdict != "untaken" else "no run executed it", "f_lines": list(lines),
            "count": count, "branches": branches, "text": "x = 1", "disposition": None}


def write_shard(d, families, statements, change="c" * 40, files=("bbb/foo.m",), not_ok=()):
    d.mkdir(parents=True)
    meta = {"declaration": "decl.md", "base": "b" * 40, "change": change, "changed_files": list(files),
            "families_subset": families, "times": {"build_s": 1.0}, "not_ok": list(not_ok), "gcda_files": 77}
    runs = [{"name": "none", "guards": [], "families": families, "runs": 3, "seconds": 1.0}]
    (d / "coverage.json").write_text(json.dumps({"meta": meta, "runs": runs, "statements": statements}))
    return str(d)


def merge_env(tmp_path, decl_text, shards=("fa", "fb")):
    import argparse

    plan = tmp_path / "plan"
    plan.mkdir()
    (plan / "declaration.md").write_text(decl_text)
    (plan / "plan.json").write_text(json.dumps({
        "source": "description", "base": "b" * 40, "change": "c" * 40, "changed_files": ["bbb/foo.m"],
        "shards": [{"name": f, "families": [f]} for f in shards]}))
    return lambda dirs: argparse.Namespace(plan=str(plan), out=str(tmp_path / "out"), shards=dirs)


def test_coverage_merge(tmp_path, capsys):
    args = merge_env(tmp_path, none_block())
    a = write_shard(tmp_path / "a", ["fa"], [cstmt("bbb/foo.m", (7, 7), "untaken", 0, [0, 2]),
                                              cstmt("bbb/foo.m", (10, 10), "untaken", 0),
                                              cstmt("bbb/foo.m", (12, 12), "executed", 4, [1, 2])])
    b = write_shard(tmp_path / "b", ["fb"], [cstmt("bbb/foo.m", (7, 7), "executed", 5, [1, 2]),
                                              cstmt("bbb/foo.m", (10, 10), "untaken", 0),
                                              cstmt("bbb/foo.m", (12, 12), "executed", 9, [2, 2])])
    assert impact.coverage_merge(args([a, b])) == 3
    out = capsys.readouterr().out
    assert "untaken: bbb/foo.m:10 (no run executed it)" in out and "untaken: bbb/foo.m:7" not in out
    assert "coverage: description exit 3 sha256 " in out
    c = json.loads((tmp_path / "out" / "coverage.json").read_text())
    by = {tuple(e["m_lines"]): e for e in c["statements"]}
    assert by[(7, 7)]["verdict"] == "executed" and by[(7, 7)]["count"] == 5
    assert by[(12, 12)]["count"] == 9 and by[(12, 12)]["branches"] == [2, 2]
    assert c["meta"]["shards"] == ["fa", "fb"] and c["meta"]["gcda_files"] == 154
    md = (tmp_path / "out" / "coverage.md").read_text()
    assert "# Coverage: description" in md and "| fa none | none | fa | 3 |" in md
    assert c["coverage_md_sha256"] in out


def test_coverage_merge_untaken_applied(tmp_path):
    args = merge_env(tmp_path, none_block(Untaken=["bbb/foo.m:10 deferred T12 (owner, 2026-12-03, why)",
                                                   "bbb/foo.m:7 unreachable (r; bbb/foo.m:6)"]))
    a = write_shard(tmp_path / "a", ["fa"], [cstmt("bbb/foo.m", (7, 7), "untaken", 0),
                                              cstmt("bbb/foo.m", (10, 10), "untaken", 0)])
    b = write_shard(tmp_path / "b", ["fb"], [cstmt("bbb/foo.m", (7, 7), "executed", 1),
                                              cstmt("bbb/foo.m", (10, 10), "untaken", 0)])
    assert impact.coverage_merge(args([a, b])) == 0
    md = (tmp_path / "out" / "coverage.md").read_text()
    assert "- `Untaken: bbb/foo.m:7 unreachable (r; bbb/foo.m:6)`: names only executed statements" in md


@pytest.mark.parametrize("kw, match", [
    ({"change": "d" * 40}, "change"),
    ({"files": ("bbb/bar.m",)}, "changed_files"),
])
def test_coverage_merge_mismatch(tmp_path, kw, match):
    args = merge_env(tmp_path, none_block(), shards=("fa",))
    a = write_shard(tmp_path / "a", ["fa"], [], **kw)
    with pytest.raises(impact.Stop, match=match) as e:
        impact.coverage_merge(args([a]))
    assert e.value.code == 2


def test_coverage_merge_missing_shard(tmp_path):
    args = merge_env(tmp_path, none_block())
    a = write_shard(tmp_path / "a", ["fa"], [cstmt("bbb/foo.m", (7, 7), "executed", 1)])
    with pytest.raises(impact.Stop, match=r"no shard covered \['fb'\]"):
        impact.coverage_merge(args([a]))
    with pytest.raises(impact.Stop, match="no coverage.json"):
        impact.coverage_merge(args([str(tmp_path / "nothing")]))


def test_coverage_merge_no_shards(tmp_path, capsys):
    import argparse

    plan = tmp_path / "plan"
    plan.mkdir()
    (plan / "plan.json").write_text(json.dumps({"source": None, "base": "b" * 40, "change": "c" * 40,
                                                "changed_files": [], "shards": []}))
    assert impact.coverage_merge(argparse.Namespace(plan=str(plan), out=str(tmp_path / "out"), shards=[])) == 0
    assert "coverage: none exit 0 sha256 " in capsys.readouterr().out


def test_coverage_cli_parses(tmp_path):
    """The new subcommands and --families reach their functions through main."""
    assert impact.main(["impact.py", "coverage-merge", "--plan", str(tmp_path / "none"), "--out",
                        str(tmp_path / "o")]) != 0


def test_accepted_part_never_passes_a_cells_violation():
    """Review I1-m1: an Accepted line naming the primary's run and part does not waive Cells."""
    text = block(Cells=["fa: te[1] (1,1)"], Accepted=["fa defaults yldot te[1] (o, 2026-12-03, w)"])
    r = judged(text, "fa", {"defaults": run(yldot=TE)})  # TE fails in (2,1) too
    assert r["verdict"] == "unexpected" and any("outside" in p["text"] for p in r["runs"]["defaults"]["problems"])


def test_derived_when_check_names_only_yldot():
    """Review I1-m2: with Check yldot alone a flag difference elsewhere is unexpected (a part Check does not name), but
    in the equation's off variant it is derived (T359: the yldot term moves it there by add_timestep)."""
    r = eqoff("bbb.fdttexy", flag=FLAG_TE)
    assert decls(block())[0].check == ["yldot"]
    assert r["verdict"] == "expected" and r["derived"] == ["timestep flag difference: te[1]"]
    r = eqoff("bbb.istepfc=4", flag=FLAG_TE)
    assert r["verdict"] == "unexpected" and "a part Check does not name" in r["problems"][0]["text"]


# ---------------------------------------------------------------- T399: a covered family (`<family>: none`)
COV = {"Families": "fa, fb", "Blocks": ["fa: primary te[1]", "fb: none"]}


def test_covered_parses():
    d = decls(block(**COV))[0]
    assert refused(block(**COV)) == []
    assert d.covered == ["fb"] and d.covered_in == {"yldot": ["fb"]} and "fb" not in d.blocks["yldot"]
    assert d.active("fa") and not d.active("fb") and not d.active("fc")
    assert d.summary()["covered"] == ["fb"]
    # Flag blocks takes it too (a declaration whose Check names only the flag difference has no Blocks key)
    flag = block(Check="flag difference", Blocks=None, Families="fa, fb",
                 **{"Flag blocks": ["fa: primary te[1]", "fb: none"]})
    assert refused(flag) == [] and decls(flag)[0].covered == ["fb"]
    # without the entry the family is refused as before
    assert any("fb has no entry" in p for p in refused(block(Families="fa, fb")))


@pytest.mark.parametrize("over, match", [
    ({"Blocks": ["fa: primary te[1]", "fb: none"]}, "Blocks: fb is not in Families"),
    ({"Families": "fa, fb", "Check": "yldot, flag difference", "Blocks": ["fa: primary te[1]", "fb: none"],
      "Flag blocks": ["fa: primary te[1]", "fb: primary te[1]"]}, "fb is covered (`fb: none`) but has blocks"),
    ({"Families": "fa, fb", "Check": "yldot, flag difference", "Blocks": ["fa: primary te[1]", "fb: primary ni[1]"],
      "Flag blocks": ["fa: primary te[1]", "fb: none"]}, "fb is covered (`fb: none`) but has blocks"),
    ({**COV, "Variant": ["fa: bbb.istepfc=4", "fb: bbb.istepfc=4"]}, "Variant: fb is covered"),
    ({**COV, "Variant blocks": ["fb bbb.istepfc=4: ti[1]"]}, "Variant blocks fb bbb.istepfc=4: fb is covered"),
    ({**COV, "Cells": ["fb: te[1] (1,1)"]}, "Cells fb: te[1] is not a primary block"),
    ({**COV, "Intermediate": "resee; fb: none (owner, 2026-12-07, why)"}, "exception for fb, which is covered"),
    ({**COV, "Accepted": ["fb ti[1] (owner, 2026-12-07, why)"]}, "Accepted fb ti[1]: fb is covered"),
    ({**COV, "Accepted": ["fb defaults yldot ti[1] (owner, 2026-12-07, why)"]},
     "Accepted fb defaults yldot ti[1]: fb is covered"),
    ({"Families": "fa, fb", "Blocks": ["fa: none", "fb: none"]}, "no primary block in any family"),
])
def test_covered_refusals(over, match):
    found = refused(block(**over))
    assert any(match in p for p in found), found


@pytest.mark.parametrize("entries, match", [
    (["fa: primary te[1]", "fb: none", "fb: none"], "Blocks: family fb twice"),
    (["fa: primary te[1]", "fa: none"], "Blocks: family fa twice"),
    (["fa: primary te[1]", "fb: none; coupled ti[1]"], "need `<family>: primary"),
    (["fa: primary te[1]", "fb: None"], "need `<family>: primary"),
])
def test_covered_malformed(entries, match):
    with pytest.raises(ValueError, match=match):
        decls(block(Families="fa, fb", Blocks=entries))


def test_covered_bare_variant_skips_it():
    d = decls(block(**COV, Variant=["bbb.istepfc=4"]))[0]
    assert d.variant == {"fa": "bbb.istepfc=4"} and d.base("fb") == "defaults"
    assert refused(block(**COV, Variant=["bbb.istepfc=4"])) == []


@pytest.mark.parametrize("runs, verdict, text", [
    ({"defaults": QUIET}, "expected", None),  # no primary: a quiet covered family is no miss
    ({"defaults": run(yldot=TE)}, "unexpected", "te[1] fired in a covered family (`fb: none`, a negative control)"),
    ({"defaults": QUIET, "bbb.istepfc=4": run(("steady",), yldot=TE)}, "unexpected", "in a covered family"),
    ({"defaults": run(flag=TE)}, "unexpected", "in a covered family"),  # a part Check does not name
    ({"defaults": QUIET, "bbb.fdttexy": run(("timestep",), flag=FLAG_TE)}, "unexpected", "in a covered family"),
])
def test_covered_judged_as_negative_control(runs, verdict, text):
    r = judged(block(**{**COV, "Blocks": ["fa: primary te[1]; coupled ti[1]", "fb: none"]}), "fb", runs)
    assert r["verdict"] == verdict and r["base"] == "defaults"
    found = [p["text"] for x in r["runs"].values() for p in x["problems"]]
    assert all(p["kind"] != "missed" for x in r["runs"].values() for p in x["problems"])
    assert all(x["derived"] == [] and not x["base"] for x in r["runs"].values())
    if text:
        assert any(text in t for t in found), found
    else:
        assert found == []


def test_covered_same_as_outside_families():
    """The covered family is judged as a family outside Families; the family with blocks as before."""
    fired = {"defaults": run(yldot=dict(TE, **{"ni[1]": [[1, 1]]}))}
    cov = judged(block(**COV), "fb", fired)
    out = judged(block(), "fb", fired)
    assert cov["verdict"] == out["verdict"] == "unexpected"
    assert [p["block"] for p in cov["runs"]["defaults"]["problems"]] == \
        [p["block"] for p in out["runs"]["defaults"]["problems"]]
    assert judged(block(**COV), "fa", {"defaults": run(yldot=TE)})["verdict"] == "expected"
    assert judged(block(**COV), "fa", {"defaults": QUIET})["verdict"] == "missed"


def test_covered_guard_missed_and_markdown():
    d = decls(block(**COV))[0]
    fa = impact.judge(d, "fa", {"defaults": run(yldot=TE)}, {"defaults": run()})
    fb = {"base_verdict": "excluded"}
    assert impact.guard_missed(d, {"fa": fa, "fb": fb}) is None  # fb has no primary: never required
    assert impact.guard_missed(d, {"fa": {"base_verdict": "excluded"}, "fb": fb})
    fb = impact.judge(d, "fb", {"defaults": QUIET}, {"defaults": run()})
    md = impact.markdown(d, {"fa": fa, "fb": fb}, {"base": "b" * 40, "change": "c" * 40})
    assert "declared families fa, fb (covered, judged as negative controls: fb)" in md
    assert "declared families fa;" in impact.markdown(decls(block())[0], {"fa": fa}, {})


def test_covered_coverage_scope_and_passes(tmp_path):
    ds = decls(block(**COV))
    assert impact.coverage_scope(ds) == ["fa", "fb"]
    ids = {"fa": ["bbb.inert"], "fb": ["bbb.inert"]}
    passes = impact.coverage_passes(ds, fx(), ids, {}, tmp_path, 2, weight=lambda f: 1)
    assert [(p["name"], p["families"]) for p in passes] == [("diff", ["fa", "fb"])]
    assert {t[0] for t in passes[0]["tasks"]} == {"fa", "fb"}
    g1 = block(Guard="bbb.cfnew=1", **COV)
    g2 = block(Guard="bbb.cfold=1", Families="fa", Blocks=["fa: primary ti[1]"])
    every = block(Guard="all", **{**COV, "Blocks": ["fa: primary te[1], ti[1]", "fb: none"]})
    assert impact.problems(decls(g1, g2, every), fx()) == []
    passes = impact.coverage_passes(decls(g1, g2, every), fx(), ids, {}, tmp_path, 2, weight=lambda f: 1)
    assert [(p["name"], p["families"]) for p in passes] == [
        ("guards off", ["fa", "fb"]), ("bbb.cfnew=1", ["fa", "fb"]), ("bbb.cfold=1", ["fa"]), ("all", ["fa", "fb"])]
    # Guard: all must list a guard's covered family, as any of its families
    lacking = block(Guard="all", Families="fa", Blocks=["fa: primary te[1], ti[1]"])
    assert any("lacks bbb.cfnew=1's families ['fb']" in p for p in impact.problems(decls(g1, g2, lacking), fx()))


def test_covered_union():
    g1 = block(Guard="bbb.cfnew=1", **COV)
    g2 = block(Guard="bbb.cfold=1", Families="fa, fb", Blocks=["fa: primary ti[1]", "fb: none"])
    g3 = block(Guard="bbb.istepfc=4", Families="fb", Variant=["fb: bbb.inert"], Blocks=["fb: primary up[1]"])
    u = impact.union(decls(g1, g2), "12")
    assert u.covered == ["fb"] and not u.active("fb") and "fb" not in u.blocks["yldot"]
    u = impact.union(decls(g1, g3), "13")  # covered by one guard, blocks in the other: judged by those blocks
    assert u.covered == [] and u.active("fb") and u.blocks["yldot"]["fb"] == {"primary": ["up[1]"], "coupled": []}
    assert u.variant == {"fb": "bbb.inert"}  # the covering guard adds no base


def test_covered_regen(manifest):
    text = block(Guard="bbb.istepfc=4", Families="d_only, ortho", Blocks=["d_only: primary te[1]", "ortho: none"])
    before = {"d_only": manifest(), "ortho": manifest()}
    quiet = {"d_only": moved(manifest(), "steady/default", "timestep/default"), "ortho": manifest()}
    _, res, nc, code = regen(text, before, quiet)
    assert code == 0 and res["ortho"]["missed"] == [] and res["ortho"]["unexpected"] == []  # no base entry required
    after = dict(quiet, ortho=moved(manifest(), "steady/default"))
    _, res, _, code = regen(text, before, after)
    assert code == 3 and "in a covered family (`ortho: none`" in res["ortho"]["unexpected"][0]
    accepted = block(Guard="bbb.istepfc=4", Families="d_only, ortho", Blocks=["d_only: primary te[1]", "ortho: none"],
                     Accepted=["ortho:steady/default (owner, 2026-12-07, why)"])
    assert regen(accepted, before, after)[3] == 0  # an item acceptance passes, as for any negative control
    _, _, nc, _ = regen(text, before, {"d_only": quiet["d_only"]})
    assert not any("ortho" in x and "declared family" in x for x in nc)
    md = impact.regen_markdown(decls(text)[0], res, [], [], {"before": "b", "after": "a"})
    assert "| ortho | covered |" in md
    assert "declared families d_only, ortho (covered, judged as negative controls: ortho)." in md


def test_covered_base_is_the_defaults_even_with_a_variant():
    """A per-family Variant naming a covered family is refused by parse; judge still never uses it as a base."""
    text = block(**COV, Variant=["fa: bbb.istepfc=4", "fb: bbb.istepfc=4"])
    r = judged(text, "fb", {"defaults": QUIET, "bbb.istepfc=4": run(("steady",))})
    assert r["base"] == "defaults" and not any(x["base"] for x in r["runs"].values())
