# MPPL Fortran — writing `.m` source that survives conversion

`.m` files are fixed-form Fortran with MPPL extensions. They are **converted by text substitution**
(`M2F.subrules`, `setup.py:648-674`) into `.F`, then preprocessed with `-cpp`. Understand the rules — they
are not a parser.

## File skeleton (copy from `bbb/pandf_plasma_continuity.m:1-21`)

```fortran
c!include "bbb.h"
c!include "../com/com.h"
c!include "../mppl.h"
c!include "../sptodp.h"

      SUBROUTINE my_routine(xc, yc)
      IMPLICIT NONE
      integer xc, yc, ix, iy, ifld
      real tmp
      Use(Dim)          # nx, ny, nisp ...
      Use(Compla)       # ni, up, te, ti ...
      Use(Selec)        # i1..i8, j1..j8 loop ranges

c     Full-line comment: 'c' in column 1
      do iy = j2, j5
         do ix = i2, i5
            tmp = ni(ixp1(ix,iy),iy,1)   # inline comment with '#'
         enddo
      enddo
      END SUBROUTINE my_routine
```

- `Use(Group)` → `use Group` (`Use2use`, `setup.py:174`). Groups are defined in `.v` files.
- Declarations may be written before or after `Use(...)`; `MoveDecs` (`setup.py:231`) reorders them. A new local's
  name is grepped in the `.v` groups the routine `Use`s (its `Use(...)` lines name them; a group is the block from
  `***** <Group>:` to the next `*****` line of its package's `.v`): a module variable of the same name is a compile
  error (T299: a local `ixs` in `calc_fniycbo` met `Selec`'s `ixs`, "Symbol 'ixs' at (1) conflicts with symbol from
  module 'selec'"; T312).
- Continuation: non-blank char (convention `.`) in column 6 (`bbb/pandf.m:573-575`).
- Preprocessor: `c!ifdef`/`c!else`/`c!endif`/`c!include` → `#ifdef`/… (`setup.py:651,657,658,667`).
- Conditional lines: `c!omp …` enabled only when building with OpenMP (`Omp`, `setup.py:223-229`);
  `cpetsc`/`cunipetsc` for PETSc; `c!nopdb` when no PACT.

## Substitution hazards (`setup.py:648-674`)

| Written | Becomes | Consequence |
|---|---|---|
| `#` anywhere | `!` | `#` inside a string literal or format is corrupted |
| `float`, `dfloat` (substring) | `real` | An identifier like `floatx` becomes `realx` |
| ` break ` / ` break\n` | ` exit ` | MPPL loop exit |
| `while (` / `endwhile` | `do while (` / `end do` | |
| `elseif (...)` without `then` | `then` appended (`Elseifthen`) | Still write `then` explicitly |
| `call allot("x", n)` | `allocate(x(n))` | Legacy — prefer `gchange` |
| `(Size4)` | `(kind=4)::` | |

## Build errors and review checks

The skills point here for anything that depends on the MPPL source form (T78), so a change of form updates this
module, not them.

- **A build error** is reported at a line of the generated `.F`: find the routine in its `.m` and fix it there,
  never in the `.F`, which every build overwrites (`CLAUDE.md` → Hard rules). The free-form sources (below) compile
  as written, so their errors point at the source itself.
- **Review checks for a changed `.m`:** `#` inside a string or format, and identifiers containing `float`, `break` or
  `while (` (Substitution hazards, above); a new local named like a variable of a `Use`d group (File skeleton,
  above); a new `.m` registered in both lists of `Makefile.Forthon` and in the
  package's `Package` (`CLAUDE.md` → Gotchas); a new `.f` or `.c` file force-added (gitignored patterns); no edits
  to generated `.F` files.

## Errors and output

- Fatal: `call xerrab('Error in subroutine <name>: <text>')` (`Error in function <name>:` in a function), which
  returns control to the Python/BASIS prompt; do not `stop`. A number or file name that identifies the cause is
  composed in, through a plain local `character*<n>` buffer or a concatenated argument (`api/fimp.m:166-168`
  `mcrates`; AIUE-239, owner D3). Size the buffer for the fixed text plus each value's widest form, with margin:
  `i0` of a default integer is 11 characters (`-2147483648`), a string its declared length (a file name is
  `character*256`, `api/fimp.m:269`), a real its edit descriptor's width. Then `call xerrab(trim(buf))`. An internal
  write past the buffer stops with "Fortran runtime error: End of record" and ends the process instead of raising the
  message (gfortran probe, 2026-11-28; T226's plan review found a 245-character message in a `character*256`; T233).
  An element of a Forthon string array (`Filename`, e.g. `mcfilename`) set from
  Python is NUL-padded, which `trim` keeps and which ends the message: cut it at `index(s//char(0), char(0)) - 1`
  first (`api/fimp.m` `readmc`; scalars are blank-padded, probed; the Python side is in `uedge-gotchas.md` → Running
  UEDGE from Python). Older stops read `'*** message ***'` (`bbb/pandf_plasma_continuity.m:29`); new
  ones use the form above.
- Never a bare `call xerrab("")`: the message is the Python `RuntimeError`'s text (Forthon `kaboom`) and a yldot
  INVALID reason. `tests/yldot/test_inventory.py` refuses a bare one outside `grd/` and `flx/`.
- Message: `call remark('...')` (`bbb/convert.m:345`). Gate chatty output on `com.iprint` (`com/com.v:709`).
- Interrupt points already exist in `pandf` (`check_kaboom`, `ruthere`, `bbb/pandf.m:548-552`); do not add more.

## Numerics conventions

- `real` is 8-byte (Forthon `--realsize 8`, gfortran `-fdefault-real-8`). Write `real`, never `real*8`/`double precision`.
- Literals: `1.`, `0.5`, `1.e-10` (no `d0` needed). `Pi` macro from `mppl.h`.
- `-fimplicit-none` and `-Wconversion` are on (`setup.py:80-87`): declare everything, watch int↔real mixing.
- Grid neighbours: `ixm1(ix,iy)` / `ixp1(ix,iy)` (handles cuts & X-points); radial neighbours `iy±1`.
- Guard cells: arrays span `0:nx+1, 0:ny+1`; interior is `1:nx, 1:ny`.

## Hand-written free-form sources

`ppp/*.F90`, `svr/petsc-uedge.F90`, `com/petscMod.F90` are free-form F90 and are **not** run through `M2F`
— use standard `USE Group, ONLY: …`, `!` comments, `&` continuation (`ppp/omp_parallel.F90:957-985`).
