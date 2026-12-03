# src/uedge/_provenance.py
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


def _read_build_info(pkg_root: Path) -> dict | None:
    """
    Read metadata baked into the wheel/sdist at build time.
    Expected path: src/uedge/_build_info.json (installed into package).
    """
    p = pkg_root / "_build_info.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None

@dataclass(frozen=True)
class UEDGEProvenance:
    name: str
    version: str
    build_type: str | None          # "wheel" (any build with _build_info.json); None without the record
    git_branch: str | None
    git_commit: str | None
    git_commit_date_iso: str | None  # e.g. "2026-01-14T03:21:10-08:00"
    git_dirty: bool | None
    repo_url: str | None            # e.g. "https://github.com/LLNL/UEDGE"

    # ---------- human-readable ----------
    def as_text(self) -> str:
        parts: list[str] = [f"{self.name} version {self.version}"]

        if self.build_type:
            parts.append(f"Build type: {self.build_type}")
        if self.git_commit:
            parts.append(f"Git commit: {self.git_commit}")
        if self.git_branch and self.git_branch != "HEAD":
            parts.append(f"Git branch: {self.git_branch}")
        if self.git_dirty:
            parts.append("Working tree contained local modifications")

        return "; ".join(parts)

    # ---------- BibTeX ----------
    def bibtex(self, *, key: str = "uedge") -> str:
        """
        Returns a BibTeX @software entry suitable for copy/paste.
        """
        year = self._year_or_none()
        url = self.repo_url or "https://github.com/LLNL/UEDGE"

        note_bits: list[str] = []
        if self.git_commit:
            note_bits.append(f"Git commit: {self.git_commit}")
        if self.git_branch and self.git_branch != "HEAD":
            note_bits.append(f"branch: {self.git_branch}")
        if self.build_type:
            note_bits.append(f"build: {self.build_type}")
        if self.git_dirty:
            note_bits.append("local modifications present")

        note = "; ".join(note_bits) if note_bits else None

        def f(field: str, value: str | None) -> str:
            if not value:
                return ""
            return f"  {field:<12}= {{{_escape_bibtex(value)}}},\n"

        out = "@software{" + key + ",\n"
        out += f("title", self.name)
        out += f("author", "UEDGE Development Team")
        out += f("organization", "Lawrence Livermore National Laboratory")
        out += f("year", year)
        out += f("version", self.version if self.version != "unknown" else None)
        out += f("url", url)
        out += f("note", note)
        out += "}\n"
        return out

    def write_bibtex(self, path: str | Path, *, key: str = "uedge") -> Path:
        p = Path(path)
        p.write_text(self.bibtex(key=key), encoding="utf-8")
        return p

    # ---------- CSL-JSON ----------
    def csl_json(self, *, id: str = "uedge") -> str:
        """
        Returns a CSL-JSON record as a JSON string for Zotero/Pandoc etc.
        """
        url = self.repo_url or "https://github.com/LLNL/UEDGE"

        note_bits: list[str] = []
        if self.git_commit:
            note_bits.append(f"Git commit: {self.git_commit}")
        if self.git_branch and self.git_branch != "HEAD":
            note_bits.append(f"branch: {self.git_branch}")
        if self.build_type:
            note_bits.append(f"build: {self.build_type}")
        if self.git_dirty:
            note_bits.append("local modifications present")
        note = "; ".join(note_bits) if note_bits else None

        year_int = self._year_int_or_none()

        record: dict = {
            "id": id,
            "type": "software",
            "title": self.name,
            "author": [{"literal": "UEDGE Development Team"}],
            "publisher": "Lawrence Livermore National Laboratory",
            "version": self.version if self.version != "unknown" else None,
            "URL": url,
            "note": note,
        }
        # Remove Nones
        record = {k: v for k, v in record.items() if v is not None}

        if year_int is not None:
            record["issued"] = {"date-parts": [[year_int]]}

        return json.dumps(record, indent=2, sort_keys=False) + "\n"

    def write_csl_json(self, path: str | Path, *, id: str = "uedge") -> Path:
        p = Path(path)
        p.write_text(self.csl_json(id=id), encoding="utf-8")
        return p

    # ---------- APA-style ----------
    def apa(self) -> str:
        """
        Returns an APA-ish reference string for software, suitable for copy/paste.

        Example:
          UEDGE Development Team. (2026). UEDGE (Version 7.2.1) [Computer software].
          Lawrence Livermore National Laboratory. https://github.com/LLNL/UEDGE
          (Git commit: abc123; build: editable).
        """
        year = self._year_or_nd()
        url = self.repo_url or "https://github.com/LLNL/UEDGE"

        version_part = ""
        if self.version and self.version != "unknown":
            version_part = f" (Version {self.version})"

        trailing_bits: list[str] = []
        if self.git_commit:
            trailing_bits.append(f"Git commit: {self.git_commit}")
        if self.git_branch and self.git_branch != "HEAD":
            trailing_bits.append(f"branch: {self.git_branch}")
        if self.build_type:
            trailing_bits.append(f"build: {self.build_type}")
        if self.git_dirty:
            trailing_bits.append("local modifications present")
        trailing = f" ({'; '.join(trailing_bits)})." if trailing_bits else "."

        return (
            f"UEDGE Development Team. ({year}). {self.name}{version_part} "
            f"[Computer software]. Lawrence Livermore National Laboratory. {url}{trailing}\n"
        )

    def write_apa(self, path: str | Path) -> Path:
        p = Path(path)
        p.write_text(self.apa(), encoding="utf-8")
        return p

    # ---------- helpers ----------
    def _year_int_or_none(self) -> int | None:
        y = self._year_or_none()
        if not y:
            return None
        try:
            return int(y)
        except Exception:
            return None

    def _year_or_none(self) -> str | None:
        # Prefer git commit date (most defensible); otherwise none.
        if self.git_commit_date_iso:
            try:
                # Accept "YYYY-..." formats; parse first 4 digits.
                return str(int(self.git_commit_date_iso[:4]))
            except Exception:
                return None
        return None

    def _year_or_nd(self) -> str:
        return self._year_or_none() or "n.d."


def _escape_bibtex(s: str) -> str:
    # Minimal BibTeX escaping (good enough for these fields).
    return (
        s.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
    )


def _read_version(pkg_root: Path) -> str:
    """uedge.__version__ when uedge is imported, else the VERSION file it is read from (src/uedge/__init__.py), so
    this module also works loaded on its own, without the Fortran packages."""
    version = getattr(sys.modules.get("uedge"), "__version__", None)
    if version:
        return version
    try:
        return (pkg_root / "VERSION").read_text(encoding="utf-8").strip()
    except Exception:
        return "unknown"

def get_uedge_provenance(*, repo_url: str | None = "https://github.com/LLNL/UEDGE") -> UEDGEProvenance:
    """The installed UEDGE's identity. The git and build fields come only from the build record _build_info.json,
    which setup.py writes at build time (wheels and pip install .); without it (an editable install) they are None,
    with no git lookup: the checkout as it is now need not be the code that was compiled (owner, T159 D11)."""
    pkg_root = Path(__file__).resolve().parent

    version = _read_version(pkg_root)

    build_info = _read_build_info(pkg_root)
    if build_info:
        branch = build_info.get("git_branch")
        commit = build_info.get("git_sha")
        commit_date_iso = build_info.get("git_commit_date_iso") or None
        dirty = build_info.get("git_dirty")  # None when the source tree had no .git of its own (setup.py)
        build_type = build_info.get("source") or "wheel"
        repo_url = build_info.get("repo_url") or repo_url
    else:
        build_type = branch = commit = commit_date_iso = dirty = None

    return UEDGEProvenance(
        name="UEDGE",
        version=version,
        build_type=build_type,
        git_branch=branch,
        git_commit=commit,
        git_commit_date_iso=commit_date_iso,
        git_dirty=dirty,
        repo_url=repo_url,
    )

