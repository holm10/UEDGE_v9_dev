"""Unit tests of impact.py (epic T161, Phase 1; tracker T263): the declaration parser and its refusals, judge on
synthetic child results (and its agreement with run_mutations.verdict where both apply), the variant selection, the
stale-build rule, the sketch report reader and the report. No build, no uedge import; the real families' blocks,
manifests and inventory are read for the translated mutation headers.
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
    assert "fa variant set:a-b (steady): unexpected: steady yldot: ti[1] fired outside primary and coupled" in md
    assert "fb defaults (steady): unexpected: steady yldot: ni[2] fired outside" in md
    assert "first intermediate resco" in md and "cells [[4, 4]]" in md
    assert "| fa | 3 | 1 | 1 | 1 | 0 | 0 | 0 | MARGINAL 2 |" in md
    json.dumps(results)  # the result is JSON as written to impact.json


def test_references_problem(tmp_path):
    calls = []

    def fake(cmd, cwd=None):
        calls.append(cmd)
        return (1, "", "") if len(calls) == 2 else (0, "", "")

    assert "working tree" in impact.references_problem("a" * 40, "c" * 40, tmp_path, fake)
    assert calls[0][-4:] == ["a" * 40, "c" * 40, "--", "tests/yldot/references"]
    with pytest.raises(impact.Stop):
        impact.references_problem("a" * 40, "c" * 40, tmp_path, lambda cmd, cwd=None: (128, "", "bad"))
