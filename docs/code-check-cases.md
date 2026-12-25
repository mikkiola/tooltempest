# Code check cases

The file that requirement R-12 of `SPEC.md` names. `codecheck/run trial` reads the case table.

## Cases

| Case | Date | Kind | Cause | Owner decision | Reason |
|---|---|---|---|---|---|
| Trial case in a disposable copy: `f()` for `def f(a)` passes the check and raises TypeError | 2026-12-25 | missed breakage | no rule | Keep the rules; recorded limit (OD-24) | Ruff 0.17.7 has no rule for it; type checking is out of the goal's scope |
| 20261224T200222Z-d885c1 (disposable copy): a name made by `globals()` is reported as undefined | 2026-12-25 | false block | F821 | Keep F821 (OD-11, OD-24) | Without F821 an unknown name (R-01) passes |

## Proposal decisions

| Rule | Date | Proposal | Owner decision | Reason |
|---|---|---|---|---|
