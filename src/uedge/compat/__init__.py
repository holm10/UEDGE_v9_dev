"""Version compatibility of UEDGE inputs across releases (epic T159).

- ``schema``: the schema version, the canonical JSON writer and the validators of the data below.
- ``snapshot``: the defaults snapshot of a build (every tracked variable and each package's routines), always taken
  in a fresh process; ``python -m uedge.compat.snapshot --help``.
- ``data/exclusions.json``: the variables that are not tracked, by class, and the derived-when and run-state-when
  rules of tracked ones (reviewed by the owner, T253).
- ``data/snapshots/dev.json``: the snapshot of the development tip (no tag, commit or version); ``<tag>.json``: the
  snapshots of the 20 v8/v9 release tags (``tools/compat/build_history.py``, T255).

Importing this package imports nothing else: the restore engine comes later (T257).
"""
