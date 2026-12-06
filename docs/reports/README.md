# Task reports

Every task writes one report here, `docs/reports/<task id>.md`, on its own branch, committed with
its work. One file per task means branches running in parallel never touch the same file.

The task id is the brief's file name without `.md`, for example `w1-2-two-ray`.

## Format

```
# w1-2-two-ray: two-ray model

**Status:** Done | Partial | Blocked. **Date:** 2026-12-08. **Branch:** w1-2-two-ray.
**Commit:** <hash>. **Pull request:** <link, or "not opened" and why>.

## What was built
One or two sentences, and the files.

## How it was checked
Each test, and what reference it compares against. Anything not checked, said plainly.

## For the coordinator
Numbered. Questions, contract problems, packages added to pyproject.toml. Write "Nothing" in
that word if there is nothing, because an empty section looks like a skipped one.

## For Michael
Numbered. Anything only he can answer or do. "Nothing" if nothing.
```

`Partial` says where the work stopped. `Blocked` says what is missing, exactly.

If a task runs again later, it adds a new dated section at the top of its own file rather than
rewriting the old one.

## Replies

The coordinator reviews each report with the task's pull request and adds a
`## Coordinator's response` section at the end, on the same branch or after merging. It does not
rewrite the task's words. Decisions that every task needs go into `docs/INTERFACES.md` or
`docs/PLAN.md`, not here.

Write in plain English, following `~/Developer/uavrt/docs/WRITING_RULES.md`.
