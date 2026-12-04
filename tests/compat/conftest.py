"""tests/compat (T254): the compat package's schema, data and snapshot dump.

Run as ``pytest tests/compat`` (never ``pytest tests/``). The tree's ``src/uedge/compat/schema.py`` and
``snapshot.py`` are loaded by path, so this process never imports ``uedge``: the schema tests need no build, and every
dump runs in a fresh child process that imports the installed build.
"""
import importlib.util
import os

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
COMPAT = os.path.join(ROOT, "src", "uedge", "compat")


def _load(name):
    spec = importlib.util.spec_from_file_location("tree_compat_" + name, os.path.join(COMPAT, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def schema():
    return _load("schema")


@pytest.fixture(scope="session")
def snapshot():
    return _load("snapshot")
