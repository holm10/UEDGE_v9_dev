"""Version compatibility of UEDGE inputs across releases (epic T159).

- ``schema``: the schema version, the canonical JSON writer and the validators of the data below.
- ``snapshot``: the defaults snapshot of a build (every tracked variable and each package's routines), always taken
  in a fresh process; ``python -m uedge.compat.snapshot --help``.
- ``data/exclusions.json``: the variables that are not tracked, by class, and the derived-when and run-state-when
  rules of tracked ones (reviewed by the owner, T253).
- ``data/snapshots/dev.json``: the snapshot of the development tip (no tag, commit or version); ``<tag>.json``: the
  snapshots of the 20 v8/v9 release tags (``tools/compat/build_history.py``, T255).
- ``data/changes.json``: the change log and the snapshot graph it was seeded along (``tools/compat/seed_changes.py``,
  T256); each snapshot's ``entries`` lists the ids in its history.
- ``provenance``: the ``provenance`` group that ``hdf5_save`` writes into every save (``write_provenance``) and its
  reader ``read_provenance`` (T258).
- ``restore``: the restore engine (T257): ``restore_version(target)`` before a deck and ``finish_restore()`` after
  its ``allocate`` take the case's inputs to a release tag's (or a save's build's) defaults; ``check_settings()``
  warns for removed models the current settings select. Each prints and returns a ``Report``.

Importing this package imports the standard library only: ``restore`` imports ``uedge`` when it applies a restore.
"""
from .restore import Report, check_settings, finish_restore, restore_version  # noqa: F401
