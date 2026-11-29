# Memory contract

This agent's learned memory lives in `agent/memory/` of its own workspace and is
committed with the project, so it travels to other computers and is shared by
everyone working in the repository. A new installation starts empty.

Each validated save adds one file to `episodes/` with a unique, time-ordered name,
so saves from different computers merge in Git without conflicts. `summary.md` is
derived and rebuilt locally; `pending/` and `writer.lock` stay local.

Lessons need a stable key, a relative source inside the workspace, an exact quote
and its SHA-256. A lesson whose source changed or is missing becomes stale. The
`memory` command lists it with the reason (its text with `--full`), `summary.md` shows it apart
from current lessons, and `revalidate` binds it to the new SHA-256 as a new episode when its
exact quote is still in the source. Reusing a key replaces the lesson and keeps older
episodes. Never store credentials or personal data: memory is visible to everyone
with access to the repository. `save` refuses text that looks like a credential, as a safety
net and not a guarantee.
Native Codex-generated memory is separate.
