"""Unit tests of make_limiter_family.py's deck rules (tracker T15; owner, 2026-11-29).

grid sets the family deck's one `bbb.gengrid = 0` line to 1 and makes its relative rate paths absolute, so the
generator runs in a temporary directory and never overwrites the committed gridue. Each rule has a positive and a
negative case. No build; one test checks the committed deck itself.
"""
import os
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE / "tools"))

import make_limiter_family as mlf  # noqa: E402


def test_generator_deck_sets_the_one_gengrid_line():
    text = "bbb.mhdgeo = 2\nbbb.gengrid = 0\t\t# read gridue\nbbb.ngrid = 1\n"
    out = mlf.generator_deck(text)
    assert out == "bbb.mhdgeo = 2\nbbb.gengrid = 1\t\t# read gridue\nbbb.ngrid = 1\n"


@pytest.mark.parametrize("text", [
    "bbb.mhdgeo = 2\n",                                   # none
    "bbb.gengrid = 0\nbbb.gengrid = 0\n",                 # two
    "bbb.gengrid = 1\n",                                  # already the generator
    "# bbb.gengrid = 0\n",                                # a comment is no setting
    "bbb.gengrid = 01\n",                                 # not the value 0
])
def test_generator_deck_refuses_anything_but_one_line(text):
    with pytest.raises(mlf.Stop) as e:
        mlf.generator_deck(text)
    assert e.value.code == 2


def test_generator_deck_accepts_the_committed_deck():
    text = (SUITE / "families" / "limiter_d" / "input.py").read_text()
    assert mlf.generator_deck(text).count("bbb.gengrid = 1") == 1


def test_absolute_resolves_a_relative_path_against_the_family(tmp_path):
    fam = tmp_path / "families" / "limiter_d"
    assert mlf.absolute("../../data ", fam) == os.path.normpath(str(tmp_path / "data"))


def test_absolute_keeps_an_absolute_path(tmp_path):
    assert mlf.absolute("/opt/rates/mist_c.synthetic", tmp_path) == "/opt/rates/mist_c.synthetic"
