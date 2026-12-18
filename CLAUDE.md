# uavrt_sim: instructions for any agent working here

Radio propagation simulator for UAV-RT. `DESIGN.md` says what it is for and how it is built.

**The propagation model itself is a separate package, rf_prop** (public repository
dynamic-and-active-systems-lab/rf_prop, split out on 2026-12-15): terrain, two-ray, ITU-R P.1812,
antennas, the link, maps, signal files and the viewer. uavrt_sim depends on it, pinned in
`pyproject.toml`, and keeps what is UAV-RT's own: the tag scenario format, tag signals, the SITL
injector, validation against field data, and the plans and reports. Everything in rf_prop is
read-only to a uavrt_sim task (rule 1); `docs/INTERFACES.md` section 12 says how the two meet.
This file says how to work in this repository. It applies to Claude Code, Codex, Copilot,
Cursor or a person.

## How the work is organized

Several sessions build this in parallel, each owning a separate piece, each on its own branch.
They cannot see each other and they do not share a conversation. What keeps them compatible is
the **interface contract**, `docs/INTERFACES.md`: units, frames, signs, function signatures and
file formats. `tests/test_contract.py` enforces the signatures, and GitHub runs the tests on
every pull request.

The **coordinator** is a Claude chat session that Michael Shafer (the PI) talks to. It owns the
contract, `DESIGN.md`, `docs/PLAN.md`, the shared code (`models/scenario.py`, `models/link_fields.py`, `cli.py`) and the rf_prop pin
(rf_prop itself has its own coordinator since 2026-12-18), the task briefs, and the CI workflow. It reviews every task's report and pull request, merges the work into `main` and decides what
happens next. Michael pushes.

**Coordinator changes** (the contract, the plan, the briefs, shared code, this file) are committed
straight to `main` in Michael's checkout, with no pull request and no branch (decided 2026-12-15).
The coordinator's cloud session cannot push over his remotes, so it commits through the device
shell and says when `main` is ready; Michael pushes. Push before starting a task, because tasks
branch from `origin/main`. Tasks still work on their own branch and worktree and end with a
draft pull request, as under "Finishing".

A **task** is one Claude Code run. Michael starts it by opening Claude Code in
`~/Developer/uavrt_sim` and typing its short command, such as `/w1-2`, or by saying
`Do the task in docs/tasks/<task id>.md`. Each task starts with no memory of any other
conversation. The task id is the brief's file name without `.md`. The brief in `docs/tasks/` is
the only copy of the instructions; the command in `.claude/commands/` just points at it.

This setup is meant to move into a Claude Code project (one coordinator conversation that starts
parallel threads, each on its own branch) when that feature reaches Michael's account. The rules
below are written so they carry over unchanged.

## Your branch and folder

Never work in `~/Developer/uavrt_sim` itself: other tasks start from there at the same time.
First thing, make your own worktree (a second checkout of the repository on its own branch):

```bash
cd ~/Developer/uavrt_sim
git fetch origin
git worktree add ~/Developer/uavrt_sim_worktrees/<task id> -b <task id> origin/main
cd ~/Developer/uavrt_sim_worktrees/<task id>
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e '.[test]'      # also installs rf_prop at the pinned version, from GitHub
python -m pytest -m "not network"
```

Use Python 3.10 or later. On Michael's Mac plain `python3` is Apple's 3.9, so use `python3.12`
(Homebrew) as above. If that worktree already exists, an earlier run of your task made it:
continue there instead.
Give the venv its own folder per worktree, as above. Sharing one would make your tests import
another checkout's code.

## Rules

1. **Touch only the files your brief says you own,** plus your report and the one exception in
   rule 6. Everything else is read-only to you, including the contract, the shared code, other
   tasks' modules and their tests. If something outside your files needs to change, say so
   under "For the coordinator" in your report and work around it.
2. **Follow `docs/INTERFACES.md` exactly.** Every number carries its unit in its name. If the
   contract is wrong or silent on something you need, say so in your report; do not decide it
   yourself in a way the other modules cannot see.
3. **Keep `python -m pytest -m "not network"` passing**, including `tests/test_contract.py`.
4. **Use established models and published reference data.** This project deliberately does not
   invent propagation physics. Every formula in your code cites its source (document, edition,
   equation number) in a comment.
5. **Never claim something was checked unless a test checks it.** Say how each result was
   verified, and say plainly when it was not.
6. **Packages:** add only those your brief pre-approves, by adding them to `dependencies` in
   `pyproject.toml` (the one shared file you may edit, and only that list), so the checks on
   GitHub install them too. List them in your report.
7. **Git:** commit only your own files, with `git add <your paths>`, never `git add -A` or
   `git add .`. Never push to `main`, never merge, never force-push.

## Finishing

1. Run the offline tests and make sure they pass.
2. Write your report, `docs/reports/<task id>.md`, in the format in `docs/reports/README.md`.
   Write one even if the task is blocked or has nothing to ask.
3. Commit, then push your branch: `git push -u origin <task id>`.
4. Open a draft pull request:
   `gh pr create --draft --base main --title "<task id>: <one line>" --body-file docs/reports/<task id>.md`.
   If `gh` is missing or not signed in, stop after pushing and say so in your last message.

## Writing

Everything written for a person to read (reports, comments, docstrings, commit messages,
pull requests) follows the UAV-RT hub's writing rules:
`~/Developer/uavrt/docs/WRITING_RULES.md`. The short version: lead with the result, define any
shorthand, never use an identifier on its own, say how a claim was verified, American spelling.
