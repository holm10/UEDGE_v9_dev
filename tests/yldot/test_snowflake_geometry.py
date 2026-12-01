"""The snowflake geometries no yldot family runs on its own grid (tracker T237; owner, 2026-11-30).

snowflake135: its neighbour block in bbb/odesetup.m (geometry == "snowflake135") is snowflake105's copied, and every
other snowflake branch treats 135 as 105 (bbb/geometry.m, bbb/pandf_boundary.m, bbb/convert.m), so on sf105_imp6's
grid the 135 run must give sf105_imp6's yldot bit for bit (tracker T238, finding F2: 0 of 29820 rows differ). The
test runs sf105_imp6 twice in one build, as 105 and with com.geometry = "snowflake135" set by a PRE hook (after the
deck, before exmain: harness/state.py), in steady and timestep. It fails when the 135 block or a 135 test anywhere
diverges from 105's. A family of its own would only duplicate sf105_imp6's sweep (owner, 2026-11-30).

The isnfmiy = 1 refusal: allocate stops for every snowflake angle above 15 (bbb/odesetup.m, "isnfmiy=1 not option
here"). It is raised before the grid is used, so all five angles run on sf105_imp6's files; the control is the plain
sf105_imp6 run (isnfmiy = 0) of the first test. Never a 15 control on this grid: a grid that does not fit
com.geometry hangs pandf's core walk (tracker T295). On their own grids, the INGRID families sf45_imp6, sf75i_imp6 and
sf165_imp6 run 45, 75 and 165 with isnfmiy = 0 in every test of their shards (tracker T300).

Both tests take the family as their parameter, so they run in sf105_imp6's shard (tools/shards.py), PR tier.
"""
import numpy as np
import pytest

from yldot.harness.compare import grid_geometry

HOOKS = "yldot.test_snowflake_geometry:"
REFUSED = ("snowflake45", "snowflake75", "snowflake105", "snowflake135", "snowflake165")  # bbb/odesetup.m isnfmiy
REFUSAL = "isnfmiy=1 not option here; set to 0"


def _pre_sf135(bbb, com):
    com.geometry = "snowflake135"


def _isnfmiy_hook(geometry):
    def hook(bbb, com):
        com.geometry = geometry
        bbb.isnfmiy = 1
    return hook


for _g in REFUSED:  # module-level names: a hook is "module:function" (harness/state.py hook)
    globals()["_pre_isnfmiy_" + _g] = _isnfmiy_hook(_g)


def describe(x):
    return "status {} {}\n{}".format(x.status, x.message, x.log_tail)


@pytest.mark.parametrize("family", ["sf105_imp6"])
@pytest.mark.parametrize("config", ["steady", "timestep"])
def test_sf135_equals_sf105(runner, family, config):
    base = runner.evaluate(family, config=config)
    sf135 = runner.evaluate(family, config=config, pre=HOOKS + "_pre_sf135")
    assert base.ok, describe(base)
    assert sf135.ok, describe(sf135)
    assert grid_geometry(base.data["grid"]) == "snowflake105"
    assert grid_geometry(sf135.data["grid"]) == "snowflake135"
    a, b = base.data["yldot"], sf135.data["yldot"]
    assert a.shape == b.shape == (29820,)
    differ = np.flatnonzero(a != b)
    assert differ.size == 0, "{} of {} yldot rows differ between 105 and 135, first rows {}".format(
        differ.size, a.size, differ[:10].tolist())


@pytest.mark.parametrize("family", ["sf105_imp6"])
@pytest.mark.parametrize("geometry", REFUSED)
def test_isnfmiy_refused(runner, family, geometry):
    x = runner.evaluate(family, pre=HOOKS + "_pre_isnfmiy_" + geometry)
    assert x.status == "error", describe(x)
    assert REFUSAL in x.message, describe(x)
