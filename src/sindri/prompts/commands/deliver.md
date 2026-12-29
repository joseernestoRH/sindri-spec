# Prepare the delivery

1. Run `sindri status`. If the review is not approved, stop and suggest `/sindri.review`. The only
   exception is a draft pull request that the user asks for, described below.
2. Run `sindri validate` again, because the code may have changed since the last time.
3. Update the documentation affected by the change (`/sindri.docs`).
4. Record the change:
   `sindri changelog add <Added|Changed|Deprecated|Removed|Fixed|Security> "<summary for users>" --feature <id>`.
   Run `sindri changelog compile` only if the project uses the generated `CHANGELOG.md`.
5. Run `sindri artifact delivery` and complete `delivery.md`, the pull request description: what
   changes and why, the matrix from `sindri trace`, how to test it, risks, migration and rollback.
6. Run `sindri check --stage deliver` and fix what it reports. For stale evidence of completed
   work, run `sindri fix verify --all` once.
7. Look at `git status` and the complete difference. Check that it has no secrets, generated files
   or unrelated changes.
8. Propose the commits with the convention in `git.commit_convention`, and the pull request against
   `git.base_branch`. Commit, push or open it only after the user confirms.

## Draft pull request

While local evidence, review or CI is pending, the user may ask for a draft pull request so that an
independent review can start. Inspect the difference as in step 7, open it only as a draft after
the user confirms, and list each gate as passed, failed or pending. A draft accepts nothing: the
gates above still apply before delivery, and it is never merged automatically.

Finish with: the state of each check, the proposed commits and title, and what is left for a person.
