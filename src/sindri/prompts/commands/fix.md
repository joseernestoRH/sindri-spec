# Repair an in-scope defect

The text after the command is a finding id such as `F-001`, `--all`, or `--resume`. Modes are mutually exclusive. If it is empty, plan every open repair.

A repair corrects a confirmed defect against an already approved requirement. It does not add a requirement, a task or a Work Unit. A scope, contract, dependency or risk change belongs to `/sindri.amend`.

1. Run `sindri fix plan --json` with the same selection. If it is paused, show `convergence.md` and stop.
2. Classify each finding before changing code:
   - `in_scope`: a confirmed bug or test gap against an approved requirement or acceptance criterion.
   - `scope_change`: a new requirement, contract, dependency, file or risk.
   - `non_blocking`: an improvement or an unverified risk.
3. Record the classification with `sindri fix record`. Include the existing Work Unit, requirement, acceptance criterion and approved files. If a file is outside that unit, stop and ask.
4. For `scope_change`, stop and use `/sindri.amend`. For `non_blocking`, record it and do not change code.
5. If the risk is unproved, reproduce it before calling it confirmed.
6. Run `sindri fix start <id>` only when the repair is `open`. If it is already in progress, resume it.
7. Add or update a failing regression test when that is possible. Then change only the approved files.
8. Run `sindri fix verify <id>` and read the real exit status. Then review the change. If the finding remains, run `sindri fix fail <id>`.
9. Run `sindri fix done <id>` only after verify passed and the finding is gone.
10. Run `sindri validate` and `/sindri.review`. Do not restore an old approval by editing `review.md` or `validation.md`.

Do not reset a completed Work Unit, do not approve scope, and do not commit or push unless the user asks. Never weaken or delete a test to make it pass.

Finish with: findings repaired, evidence, remaining blockers, and the next step.
