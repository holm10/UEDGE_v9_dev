# Variables & Forthon `.v` files

Every Fortran module variable and every Python-callable routine is declared in `<pkg>/<pkg>.v`. Forthon generates
the Fortran modules (one per `***** Group:`) and the Python bindings (`bbb.<var>`, `bbb.<routine>()`).

## File structure (`bbb/bbb.v`)

```
bbb                                  # package name, line 1
{                                    # compile-time parameters (also #define'd in bbb/bbb.h — keep in sync)
nispmx = 31  # maximum number of ion species
}
***** UEpar:                         # group → Fortran module UEpar, used as Use(UEpar)
#  free comment lines
name   type  [units]  /default/  +attrs  # doc string (shown in Python help)
```

`com.v`'s dims (`nx`, `ny`, `nisp`, `ngsp`, `nxpt` …) are available to `bbb.v` via `--macros com/com.v`
(`Makefile.Forthon:28`).

## Declaration forms (real examples)

| Kind | Example | Ref |
|---|---|---|
| Scalar input w/ default | `isteon integer /1/ +input #user:turns on (=1) electron energy eqn.` | `bbb/bbb.v:276` |
| Fixed-size array | `isnion(nispmx) integer /nispmx*1/ +input #...` | `bbb/bbb.v:271` |
| Coefficient | `cfneut real /1./ +input #Coef for fluid neutrals contrib's to resid's` | `bbb/bbb.v:340` |
| Dynamic array (note `_`) | `ni(0:nx+1,0:ny+1,1:nisp) _real [m^-3] +threadprivate #ion density...` | `bbb/bbb.v:1772` |
| Dynamic, computed | `isnionxy(0:nx+1,0:ny+1,nisp) _integer #calc:=1 for ni eqn on` | `bbb/bbb.v:290` |
| Subroutine | `convsr_vo(i,j,yl:real) subroutine` (+ `# in i` arg doc lines) | `bbb/bbb.v:3474` |
| Function | `ebindz(za:integer, zn:integer) real function` | `bbb/bbb.v:3671` |

Routines live in `***** Subs:` (`bbb/bbb.v:3465`). Untyped args default to integer; annotate reals `x:real`.

## Attributes in use (lines of `bbb.v` that carry them)

`+input` (860) user-settable switch/parameter · `+threadprivate` (541) per-thread copy for OpenMP ·
`+maybeinput` (108) · `+mcinput` (33) MC-neutrals inputs · `+work`, `+hyd`, `+solver`, `+neut`, `+setup` (rare).
These are grep counts of lines, not of variables. To count variables, use Forthon's own parser
(`Forthon.interfaceparser.processfile`, with the `--macros` of `Makefile.Forthon`) or the built module's
`getvarattr`: grep also counts `#` comment lines, `$` private remarks (`bbb/bbb.v:468`) and a `+attr` on a
continuation line, which Forthon attaches to the variable above (`bbb/bbb.v:1573`). Over all packages, 987 variables
carry `+input` or `+maybeinput` (`getvarattr`, YOLO T464-18 / T495; 985 in T464-17, 978 in T239, 968 by Forthon's parser and `getvarattr` in AIUE-93), where a
line grep for either tag (`git ls-files '*.v' | xargs grep -hE '\+(input|maybeinput)\b' | wc -l`) finds 992.
Extra words in a group header become an attribute on every variable in that group (Forthon `interfaceparser.py`; only `hidden` is special-cased).
Seven `bbb` groups carry `restart`: `Model_choice`, `Coefeq`, `Bcond`, `Err_msg_out`, `Comtra`, `Variable_perturbation`, `Jacobian_clipping` (`bbb/bbb.v:329,333,517,1261,1468,3412,3419`).
Nothing in UEDGE's Python or in Forthon reads this attribute (Forthon's `pydump` selects on `dump`), so it is inert in the Python build. Put new input variables in these groups as usual; the tag has no effect.

## Adding a variable — checklist

1. Put it in the group whose routines use it (search `Use(Group)` sites). New group only for a coherent new model.
2. Units in `[...]`, default in `/.../`, doc after `#`. Mark switches `+input`.
3. Pick a default that reproduces existing behaviour (e.g. `cf* = 0.` for a new term, `is*on = 0` for a new model), unless the change is an intended physics change to the defaults. In that case, document it in the PR (see CLAUDE.md hard rules).
4. If it is written anywhere inside the `pandf` call tree → `+threadprivate` (see `openmp-jacobian.md` rule 1: or written only on change; never for values set outside `pandf`). A new threadprivate **scalar** goes in `bbb`: no package loading before `bbb` may have one, and no later package's block may exceed `bbb`'s (rule 5 there: the shared `/ompcommonscalarcopy/` block; `api` has 12).
5. Dynamic arrays (`_real`) are allocated by `call gchange("Group",0)` — make sure the group is (re)allocated in
   `odesetup.m` after dims are known (`bbb/odesetup.m:90` pattern).
6. If it must be saved/restored, add to the save list in `src/uedge/hdf5.py` (`hdf5_save` `varlist`, `src/uedge/hdf5.py:82`).
7. Parameters in `{}` must be mirrored in `<pkg>.h` `#define`s (`bbb/bbb.h`).
