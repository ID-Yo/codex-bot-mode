# Role memory check

`scripts/memory_check.py` checks the learned memory of the roles of one project. It is read-only and meant for the project Manager or the owner, for example once a day.

```text
python -B scripts/memory_check.py --project ROOT [--days N] [--json] [--strict]
```

ROOT is the project root with `.bot-mode/roster.json`. The period is the last N days (default 7).

## What it checks

For every active role of the roster (retired participants are skipped):

- Episodes and lessons saved in the period, and the lessons that are current or stale now. A lesson whose source is a role profile file is neither, it is counted in the profile-source check.
- Stale lessons. A lesson whose source file changed and whose exact quote is still in it gets the `revalidate --key KEY` command. A lesson whose source is gone, whose quote is no longer in the source or that cites a role profile gets the instruction to read the source and save a rewritten lesson with the same key.
- Lessons saved in the period that cite a role profile file (a problem) or a source outside the reports folder next to the profile, `agent/reports/` for a role and `agents/<bot ID>/reports/` for a Manager without `agent/` (a warning, it is legal since #472). Older lessons are not judged by this rule.
- Requests that the role answered in the period with no episode saved since they were opened, as one line per role that names the first five request IDs ("N answered requests have no episode saved since they were opened: ..."). `--json` lists all of them in `requests`. The rule is the one of the close-out reminder of `requests.py reply`, so one episode saved after a request was opened hides every earlier request that was still open at that time.
- Result files in `memory/pending/` that were never saved, because their shape is wrong (a lesson that is plain text, a missing field) or no episode has their answer and lesson keys. Files younger than 30 minutes are skipped, so a role between writing the file and running `save` is not reported. The shape error is named, the text is not shown.
- Evidence of reading, from the read record of the helper (see below). "N reads recorded" or "at least N reads recorded" (the record holds the last 200 reads, so "at least" is said when its oldest receipt is inside the period) is shown for the role. "No read recorded in the last N days" is a warning. The wording does not claim that the role does not read, because a role can read `summary.md` as a file. A helper before #479 writes no record, so the evidence stays UNKNOWN, with the time of the last `memory` command from the "Sources checked at" line of `summary.md` when that file exists (the helper writes it only when the role has lessons).
- The helper. A missing helper, one before #464 (no `recall_all`) or one before #472 (profile sources not checked) is a problem of the role. The checks that need no helper still run for that role.
- A layout surprise. A workspace that has its own `scripts/bot_mode.py` but an `agent/` folder without `agent.yaml` or `PROFILE.md` is read with the root helper and the flat memory folder, and that is reported.

Each finding is one line and the next action is on the line below it. The output has keys, request IDs, file names and reasons. It never has the text or the quote of a lesson or of a result file.

## UNKNOWN, warnings and exit codes

A check that cannot be evaluated is UNKNOWN: no request ledger or an unreadable one, an unreadable episode or pending folder, a helper without the needed functions, a roster without an active role, an unreadable read record and the read evidence of a helper that writes no read record. UNKNOWN is never counted as success. The summary reads "no problems found, N checks UNKNOWN" and never "ok".

| Exit code | Meaning |
| --- | --- |
| 0 | No problem was found. Warnings and UNKNOWN checks are listed. |
| 1 | At least one problem was found. With `--strict` a warning or an UNKNOWN check also gives 1. |
| 2 | A wrong command line (`--days` is between 1 and 365), or a project or roster that cannot be read (the same numbers as `doctor.py`). |

`--json` prints one object with `schema`, `project`, `checked_at`, `days`, a list of roles (each with counts, `problems`, `warnings`, `unknown` and `reads`), the project-level `unknown` list and a `summary`. Every finding has `kind`, `detail` and `next`.

## Read-only and what it runs

Nothing is written. The `memory` command of the helpers is not run, because it rewrites `summary.md`. No lock is taken and no bytecode file is created in the checked project.

The check does import and run the code of the `bot_mode.py` helper of the project it checks (only the file that the layout of each role names, inside the project), and it calls the lesson functions of that helper. Run it only on a project whose helpers you trust. Whatever a helper prints while it loads is dropped, and a helper that exits while it loads is reported as "helper cannot be loaded" for its role.

## The read record

Since #479 the `memory` command (both helper variants) and the `prepare` command (the root helper) append one line to `pending/reads.jsonl` of the memory folder after they listed the lessons successfully. A role has `agent/memory/pending/reads.jsonl`, a Manager without `agent/` has `.bot-mode/agents/<bot ID>/pending/reads.jsonl`. Both folders are already ignored by git and `save` and the unsaved-results check read only `*.json` there, so no template change and no distribution of ignore lines is needed.

A line has four fields and no key, text or path, for example `{"at": "2026-12-01T09:12:00+00:00", "action": "memory", "current": 3, "stale": 0}` (about 80 bytes). Writing it never changes the output or the exit code of the command, and any `OSError` is swallowed. When the file has more than 200 lines the oldest are cut away through a temporary file and `os.replace`, only when no writer holds `writer.lock` (the cut never waits and is retried by the next read, and a left-over lock does not stop it once the file has more than 400 lines). Several reads at the same moment can lose receipts. A record without a final new line does not glue the next receipt to its last line. Readers skip a damaged line, and a byte that is not UTF-8 spoils only the line it is in. The check reads the record of the memory folder and does not write it.

## Limits

It cannot see whether a role read its memory through a file, and it checks one project per run. A role that never ran the `memory` or `prepare` command of a helper with receipts has no read recorded, and a helper that was not rolled out has no record at all. A request is matched to its role by the roster bot name of the ledger entry.
