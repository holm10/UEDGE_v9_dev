# Pull Request Checklist

- [ ] Feature branch name includes v8 or v9
- [ ] Correct develop-* base
- [ ] Backport label applied (v8 only)
- [ ] Tests updated or N/A

## Declarations (read by the required checks; one per line, `CLAUDE.md` → Hard rules)

<!-- The yldot reference guard reads the Default results, Impact, Coverage and Test criteria lines CLAUDE.md lists. -->
Default results: unchanged

<!-- Version compatibility (.claude/context/testing.md → Version-compatibility declarations and change-log entries).
     The "Models removed" line is needed for any change to *.m, *.F90, *.f, *.v or src/uedge/*.py: none, or the ids
     of the new model-removed entries in src/uedge/compat/data/changes.json. The "Compat criteria" line says changed,
     with a justification, for a change to src/uedge/compat/snapshot.py, src/uedge/compat/schema.py,
     src/uedge/compat/data/exclusions.json, the build check's test or workflow, or the data check
     (tools/compat/check_defaults.py, .github/workflows/compat-guard.yml); else unchanged. No line of this comment
     starts with a keyword, so no check reads it as a declaration. -->
Models removed: none
Compat criteria: unchanged

<!-- New change-log entries (id, kind, subject), each id also appended to dev.json's entries. -->
