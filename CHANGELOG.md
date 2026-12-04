# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/). Versions follow [SemVer](https://semver.org/).

## [Unreleased]

### Changed

- At close-out, clear unused recoverable task dependencies, caches, and builds within scope. Record large retained items with a path, reason, owner, and review or cleanup date.
- Relay supervisor: `scripts/relay_watchdog.py --all-projects --restart` restarts the Desktop relay without the Manager chat (the relay finds the Desktop tool pipe by name and takes the Manager from the roster), replaces a stuck outbox pump only when the process is proven to be that project's pump, and writes `.bot-mode/relay-health.json`; the `Codex Bot Mode Supervisor` task (`scripts/supervisor_task.ps1`) runs it without a model. See docs/operations/handoff-outbox.md.
- Outbox reconciliation (#422): an ambiguous delivery is checked automatically against the destination chat (a stable marker proves delivery; only a complete, well formed read can prove non-delivery), unresolved rows become `needs-attention` after 30 minutes and hold nothing, `outbox.py list/status` show them, `resolve` closes them by hand, and `prune` expires old rows with a database backup. Other recipients are no longer held behind one unconfirmed row.
- Outbox visibility and alarms (#424): `outbox.py send` prints the relay and pump state, queue depth, oldest age, last delivery and, when undeliverable, the three fallbacks; `status` reports `last_delivered_at`. The supervisor writes `.bot-mode/supervisor-status.json` (schema 1; a missing, damaged or stale file reads as Unknown, never as healthy) and keeps one incident per stable problem key in `.bot-mode/local/incidents.json`: one alert per incident (an outbox row to the Manager with a dedupe key, a Windows message only for faults that need the owner), closed after 15 minutes and 3 clean passes. The Office dashboard has a read-only Delivery panel (`GET /api/outbox-health`, token and same origin).
- Manager pull and fallbacks (#425): `requests.py pending` lists open and overdue requests, requests answered in the last 24 hours or partial and not accepted, and undelivered outbox rows, and says UNKNOWN, never "nothing waiting", when a source cannot be read. BASE and the Manager playbook explain the pull and the agent fallbacks when the relay is down. Existing installs receive the text with the next profile update.
- Outbox proof by test (#426): a chaos suite runs the real `outbox.py` pump and send as separate processes against a scripted fake Desktop and relay (killed relay or pump mid-delivery, a restarted relay with a new port and token, Desktop restarts, three agents at once, a busy Manager, chats that are not loaded or cannot be read) and checks that a report is delivered once, never twice and never lost; it found that one recipient whose chat the relay cannot read held every other recipient, now fixed. `outbox.py canary` is a zero-token probe of the delivery path (queue, pump, relay token, roster, Desktop answer) with a measured latency; an answer the pump would not deliver into is not a success. The supervisor runs it per project, a stuck canary is one `outbox-canary:<project>` incident for the Manager without a Windows message, and the Office Delivery panel shows it (Unknown when there is none). The outbox, relay and supervisor test modules now run in the public Windows CI.
- Retry and skip from Office (#424): the Delivery panel can decide an `ambiguous` or `needs-attention` row with two buttons, each with an inline confirmation (Retry warns that a duplicate with the same marker is possible and that the row can wait behind other unconfirmed rows of the same recipient; Skip asks to confirm). Office only calls the project's own `outbox.py resolve` (`POST /api/outbox-resolve`, same origin and Office token, one project and row, those two states only; the rows come from `GET /api/outbox-rows`) and sends nothing to Desktop. The server answer decides what the panel shows, a 503, a timeout or an old project `outbox.py` without `resolve` reads as Unknown or a refusal, never as success, and the panel says when the list is cut at the newest 20 per state. Every decision and refusal is written to `.bot-mode/delivery-actions.jsonl` (who, when, project, row, action, outcome and reason, without the report text or paths). Labels exist in English and Bulgarian.
- Delivery to a project that is not registered in Office (#454): the relay answers a chat that is not appointed with HTTP 400 and the text `Unappointed Desktop recipient refused` (after a relay restart; every other invalid request keeps the generic text), `outbox.py` records such a refusal per recipient in `.bot-mode/outbox/route-status.json`, shows it in `status` and as a `send` warning with the remedy (a plain HTTP 400 from an older relay is reported as probable, never as a certain cause), and clears it at the next answered read. `doctor.py` checks per project whether the Office registry names it and whether the relay lets the Manager chat through (one read-only `read_thread`). `team.py install-team` prints, and `team.py setup-status` shows, which setup steps are finished (roster, outbox, relay route, Office registration, delivery proof) and says "delivery not proven" until a canary was processed or a report was delivered. Registering a project stays the owner's explicit step: the doctor, `--fix`, `outbox.py`, the supervisor and the install never write the Office registry. An unregistered project is not watched by the supervisor until it is registered.
- Setup status (#454): a row that a person marked delivered by hand with `outbox.py resolve` (its error text starts with `resolved by operator`) no longer counts as delivery proof; a row decided `retry` and then delivered by the pump still does.
- Infrastructure Engineer catalog role (#461): `catalog/agents/infrastructure-engineer` provisions, deploys and maintains cloud machines, containers, networking, DNS and TLS, with monitoring and backups, and reports evidence of the real state. Spend, account, production, DNS, credential, destructive and network-exposure changes need an owner approval recorded in the task (permission keys `cloud_spend`, `account_changes`, `production_changes`, `dns_changes`, `credential_changes`, `destructive_changes`, `network_exposure_changes`), and no secret is printed or stored. It is an individual role for `plan-agent`/`add-agent` (25 templates), not in a bundle and not a Starter choice. `docs/operations/teams.md` describes how to replace a temporary hand-made agent of the same role: plan first, then retire the temporary entry, add, hand over memory, bind.
- Agent memory no longer loses lessons silently (#464): `requests.py reply` and `verdict` print a read-only reminder on stderr (stdout and exit code unchanged) with the exact `save` command, unless the agent saved to its memory after the request was opened (an empty lessons list records that there is nothing to save). A lesson whose source changed or is missing is listed by `memory` as stale with the reason, never as current (key and reason only, the text with `memory --full`), `summary.md` keeps stale lessons apart, and `revalidate [--key KEY]` binds one to the new SHA-256 as a new episode when its exact quote is still in the source. `save` refuses a result whose answer or lessons look like a credential (private key blocks, API tokens, Bearer and basic-auth strings, URLs with passwords, password and secret assignments) with exit code 3 and a message that never shows the value; git SHAs, SHA-256 values, UUIDs, paths and versions cited as evidence stay allowed. The check is a safety net with documented limits, not a guarantee. BASE and every catalog role playbook carry a memory close-out step. Existing installs receive the text with the next profile update and the helper with a rollout of `bot_mode.py`.
- Lessons cite task evidence, not the role profile (#472): `bot_mode.py save` refuses with exit code 3, writes nothing and never prints the text, a lesson whose source is a role profile file (BASE, SOUL, PROFILE, PLAYBOOK, STATE or agent.yaml in `agent/` or `agents/<bot>/`, any AGENTS.md, any file in the memory folder of a profile) or whose quote of 30 characters or more occurs verbatim in a profile file of the project, and says to cite a review, PR, report or task document, or to save an empty lessons list. `revalidate` leaves such a lesson stale with the reason, and `memory` marks lessons saved earlier with a profile source as `profile-source` without changing them. The role helper and the Manager helper carry the same code.
- Task report as the lesson source (#475): the Close-out paragraph of BASE and the Memory close-out section of the 25 catalog PLAYBOOKs tell a role to write a short report of the task to the `reports` folder next to its profile files (`agent/reports/<request or task id>.md`, or `agents/<bot ID>/reports/<request or task id>.md` for a Manager without `agent/`), one per request, without credentials, and to cite one line of it as the lesson source. The close-out reminder of `requests.py reply` and `verdict` names that report path by the layout of the participant and uses the request ID only when it is a plain name (stdout and exit codes are unchanged). A report in `reports/` is a valid source in both helper variants.
- Role memory check (#479): `scripts/memory_check.py --project ROOT [--days N] [--json] [--strict]` is a read-only check of the learned memory of every active role: episodes and lessons of the period, stale lessons with the next command (`revalidate` or a rewritten lesson), lessons that cite a role profile or a source outside the reports folder, answered requests without an episode, result files that were never saved, and evidence that the role read its memory. It prints keys, IDs and reasons and never a lesson text or quote, treats everything it cannot evaluate as UNKNOWN and never as success (exit 0 nothing failed, 1 a problem or, with `--strict`, a warning or UNKNOWN, 2 a wrong command line or an unreadable project), and imports the project's own `bot_mode.py` without writing a file. The `memory` command (both helper variants) and the `prepare` command of the root helper append one receipt (time, command, number of current and stale lessons, no key or text) to `pending/reads.jsonl` of the memory folder after a successful listing. A failed write never changes the output, the file keeps the last 200 receipts, and the check reports "N reads recorded" or "no read recorded" and leaves the evidence UNKNOWN for a helper without receipts. Existing installs receive the helpers with the next helper update. See docs/operations/memory-check.md.
- `scripts/doctor.py`: one command that checks Python (3.12+), Git, GitHub CLI, Codex Desktop, the relay, the supervisor task and every project's outbox and relay route; `--fix` repairs what is safe (never overwrites an installed outbox.py), `--canary` delivers one real test message to a Manager.
- Python 3.12 or newer is required (path-safety checks use `Path.is_junction`); the test workflow runs on 3.12 and 3.13 and installs `requirements-updates.txt`.
- Office 0.1.10 (patch over 0.1.9): truthful agent status (working, idle, waiting from a fresh runtime read; unknown only without one), a concise project summary from the report or its own counts, owner inbox reads request ledgers up to 2 MiB, atomic request ledger writes with a lock and route_stage updates, Monitor triage and ready-work findings with auditable start approval, and one retry on a GitHub HTTP 5xx.
- Every team, Director or agent install now also installs `.bot-mode/outbox.py` and, when an Office relay folder is known (`CODEX_RELAY_ROOT` or `.bot-mode/desktop-relay` of the tooling checkout), `.bot-mode/outbox-config.json`; both are tracked as tool components and removed again when the install is rolled back. Closing a request in a project without an outbox now prints a warning, the relay watchdog reports registered projects that have `requests.py` but no `outbox.py`, BASE "Reporting back and delivery" gives the `outbox.py send` command, and the pump delivers to a Manager chat that Desktop has not loaded (failing closed on unreadable thread data).
- The Desktop relay now accepts outbox reports for every chat bound in a registered project's roster (Directors, sub-Managers, workers), not only the one registry Manager; unbound threads and standalone registry entries are still refused, and waiting and reading keep their stricter rules. The relay also writes a proof-of-life file for the watchdog.

### Added
- Manager heartbeat skill (#482): the plugin (now 0.1.6) carries the `manager-heartbeat` skill. When the owner asks for it, the Manager creates one recurring heartbeat on its own chat that pulls the request ledger (`requests.py pending`), reads `outbox.py status` without `--heal`, looks at the team chats with `wait_threads` and nudges a stopped chat on its own model. The app reads the end of each wake-up as NOTIFY or DONT_NOTIFY, so the owner hears only about a decision, a release, a failure or a blocker. It is never started on the Manager's own initiative, shows the interval and the number of wake-ups a day first (every one is a turn of the chat), pauses itself after two empty wake-ups (an UNKNOWN source never counts as empty), and reads the supervisor files only where the checkout holds them (a missing or stale file is UNKNOWN). No file is written into a project. Rebuild the plugin with `scripts/build_plugin.py` and restart Codex to get it. See docs/operations/teams.md.
- BASE "Working with others": the roster is the only directory of chats and `list_threads` is only a window of recently updated chats, so absence from it proves nothing about a chat; both roster command forms (role workspace and project root) are documented. Existing installs receive it with the next profile update.
- BASE rules for cross-chat assignments: the message names the requester chat, thread ID and direct reply channel, and a report counts as delivered only after a verified send; a missing or ambiguous address is never guessed.
- Zero-token handoff outbox: an agent queues its report to the project Manager with one local command and ends its turn; a local pump delivers the reports one at a time, quarantines ambiguous deliveries, expires old rows and reports health with `outbox.py status [--heal]`.
- Relay watchdog (`scripts/relay_watchdog.py`): zero-token check of the Desktop relay, project outboxes and Office, with optional restart, a health file and a notification when work waits.
- Owner inbox shows open GitHub issues labelled `state:needs-owner` from a cache refreshed in the background, and `requests.py owner` / `owner-done` let a Manager record and close owner items.
- Shared BASE rules: end-of-turn pickup of own open requests, Manager assignments through the request ledger, and recording of owner decisions with `state:needs-owner`.
- Chief of Staff playbook limits message bursts to agents: at most 3 messages in a row, mass changes wait at least 20 seconds between messages, and one configuration-level change preferred over many messages.
- Windows x64 Codex Office controller with tray, external Chrome workflow and bundled service; scoped signed component updates, inventory, preview, recovery and separate activation evidence.
- Evidence-aware LinkedIn editorial handbook, drafting/review checklist and post-audit template, discoverable by team and standalone Strategist, Content Writer and Content Reviewer roles.
- One canonical SVG working-structure diagram in the public README and website, with four unified tiers (Human owner, Chief of Staff, Project Director, Teams A/B/C), Project grouping and scoped two-way communication.
- Empty Chief of Staff personal knowledge scaffold, selective owner-confirmed knowledge guidance, manual preservation instructions and complete template-package privacy checks.
- Task Ownership and Follow-through procedure, reusable task record and role guidance for active execution, current-version gates and explicit waiting states.
- Populated documentation drafts with public sources, explicit hypotheses and platform/cost/privacy limits; citation validation covers spaced paths and dotfiles.
- Documentation index, marketing and status drafts, seven MIT-attributed knowledge templates, and a fixed public intake scaffold with export privacy checks.
- Repository Hygiene procedure and role guidance for verified task closeout, configurable daily inspection, protected work preservation and narrowly authorized cleanup.
- Agent Monitor profile and setup guide: metadata-only, task-aware and pause-aware checks, authorized Chief of Staff routing, durable alert checkpoints and configurable model/cadence defaults.
- Ten specialist profiles and nine additional core teams: twelve main teams in total, plus a Manager-and-selected-specialist Starter.
- Synthetic deliverable and boundary exercises for each new specialist, with explicit tool requirements and template/live-verification limits.
- Explicit GitHub, local or combined team work tracking, with one authority for combined tracking and mandatory implementation records.
- Catalog request and contribution form, profile acceptance exercises, MIT provenance guidance and identity-preserving update instructions.

### Fixed
- Chief of Staff updates now identify the project, including multi-project, cross-project and personal operations.
- Installation examples now pass the selected tracking mode or the reviewed answers file.

## [Office 0.1.9] - unreleased

Windows x64 preview of the Codex Office desktop controller (signed with self-signed certificate `CN=Codex Office (ID-Yo)`, thumbprint `2C4510778788894A8CAA3C891FE3BCB899A0C0F0`; compare the published SHA-256). Includes everything in 0.1.8.

### Fixed
- Office status polling no longer waits on a slow or cold Codex Desktop: it answers at once with an explicit unknown ("still checking") while one background check runs. A stale safe result is never reported, and stopping still reads live state.
- The Agents view answers promptly while Desktop evidence loads, shows the valid roster cards with execution Unknown and a "Loading Desktop evidence" note, and refreshes itself, including an open agent detail with its focused profile editor and unsaved draft.
- Retained agent records after a failed refresh read stale/Unknown instead of working, and no exception text is shown.

### Notes
- Installer `Codex Office_0.1.9_x64-setup.exe`: 17,637,776 bytes, SHA-256 `1FD00561667CDE28A8F1F227ED4AEC96DEF69FA5C6EBA97ACB15E831DB1A87F7`.
- Office 0.1.8 was not published; its installer (17,632,968 bytes, SHA-256 `01D768E9E91351E178D5632AEEA7EC0A5E5C27BAAB80CCDA2B3858E34B17F3E1`) was a frozen candidate installed for acceptance and is superseded by 0.1.9.

## [Office 0.1.8] - unreleased

Windows x64 preview of the Codex Office desktop controller (signed with self-signed certificate `CN=Codex Office (ID-Yo)`, thumbprint `2C4510778788894A8CAA3C891FE3BCB899A0C0F0`; compare the published SHA-256).

### Added
- Avatar picker: customize an agent's avatar directly from their card using the pencil button, with an accessible palette, keyboard navigation, and persistent selection across page reloads.
- Multi-project profiles: view and edit agent Profile and Soul, and view validated Memory across all registered projects in the Office UI.

### Fixed
- Multi-project profiles security: strict pre-validation of memory helper paths and parents against registered project roots, rejecting symlinks and junctions before import or execution.
- Disambiguation and consistency: reject contradictory qualified bot keys and explicit project selectors with an explicit error, and report unavailable memory helpers instead of masking them as empty memory.
- Profile contrast: Office profile text meets readable contrast in the atelier theme.
- Agent Monitor: overdue tasks are re-escalated on later runs instead of being reported once.

### Notes
- Installer `Codex Office_0.1.8_x64-setup.exe`: 17,632,968 bytes, SHA-256 `01D768E9E91351E178D5632AEEA7EC0A5E5C27BAAB80CCDA2B3858E34B17F3E1`.

## [Office 0.1.7] - 2026-10-25

Release: https://github.com/ID-Yo/codex-bot-mode/releases/tag/office-v0.1.7

Windows x64 preview of the Codex Office desktop controller (signed with self-signed certificate `CN=Codex Office (ID-Yo)`, thumbprint `2C4510778788894A8CAA3C891FE3BCB899A0C0F0`; compare the published SHA-256).

### Added
- Agents grid with avatars in the Office UI.

### Fixed
- Office Start no longer grows `owned-threads.json`: entries that no current participant, language binding, delivery or work step references are pruned at Start and logged to `owned-threads-pruned.log`; the map is read and validated before memory is touched. No Desktop thread is deleted.

### Notes
- Installer `Codex Office_0.1.7_x64-setup.exe`: 17,620,760 bytes, SHA-256 `7D107EDCC37787DF61164E49F9B77F23308CEA2C34BD05EFBA7A9449A17C3F41`.

## [Office 0.1.6] - 2026-10-25

Release: https://github.com/ID-Yo/codex-bot-mode/releases/tag/office-v0.1.6

Windows x64 preview of the Codex Office desktop controller (signed with self-signed certificate `CN=Codex Office (ID-Yo)`, thumbprint `2C4510778788894A8CAA3C891FE3BCB899A0C0F0`; compare the published SHA-256).

### Added
- Cross-project rooms, a named room queue with explicit release, room discussion with replies returned to the journal, and an outcomes panel with confirmed approvals.
- Owner inbox with typed items, including blockers that have no linked issue yet.
- Guided New project setup, project visibility controls, dashboard counters and fresher read models.
- Speech status, label and contrast fixes, and a shared language layer in the Office UI.
- Compact single-column controller layout.
- Agent Monitor reports reviews that were never started (listed alerts, relay reads and checkpoints are bounded and degrade into findings), delivers Manager messages from the automation prompt, installs the Manager registry closure in its rollout and reports stage signals that could not be delivered.

### Fixed
- Upgrade stops the previous Office gracefully, archives a stale service descriptor and aborts on any unsuccessful stop instead of forcing it.
- Quit closes the controller while setup is still needed.
- Draining and stop handling in `/desktop/shutdown` return 202 if already in progress or 409 busy on timeout, avoiding spurious cancellation errors.
- A draining Office closes its event streams so the service exits during a graceful stop.
- The installer shows a Retry/Cancel dialog (English and Bulgarian) when it cannot stop the previous Office; silent installs exit with code 2 without prompting.
- The service no longer spins the CPU while the controller polls its status: the project registry scan behind the Desktop relay allow-list is built once, kept while the registry and rosters are unchanged, and native thread checks are reused between status polls.
- The Desktop relay is addressed on 127.0.0.1 instead of localhost, which avoided a slow refused IPv6 attempt on every call; relay addresses from older descriptors are still accepted and are validated the same way everywhere.
- Shutdown inspection reads no turn history, falls back when Desktop refuses a large answer, and names every busy or unknown cause; chats that are not loaded are treated as not running.
- Office sends are recorded durably (intent and outcome) so an interrupted launch or escalation stays unresolved until its request is closed, and shutdown inspection reads those records.
- Shutdown inspection opens its databases read-only with a valid URI for Windows extended-length and UNC paths, so a controller that stores such paths no longer reports an unknown shutdown state ("invalid uri authority").
- The Desktop relay restarts its Desktop bridge by itself, gives up cleanly after two minutes without an answer, and `scripts/start_codex_office.ps1 -RelayOnly` replaces a relay that no longer answers (after several failed checks) while Office keeps running; the Monitor names this remedy. The starter reports success on stdout and errors on stderr.
- The registry overview is cached between polls, and relay and overview fingerprints tolerate invalid project values.

### Changed
- The test suite runs against a throw-away config and home (`tests/isolation.py`, for pytest and unittest), so running it never writes to a real Chief of Staff project list.

### Notes
- Executables are signed with self-signed certificate `desktop/Codex-Office-ID-Yo.cer` (`2C4510778788894A8CAA3C891FE3BCB899A0C0F0`). Import the certificate into Trusted Root / Trusted Publisher to trust it.
- Installer `Codex Office_0.1.6_x64-setup.exe`: 17,612,992 bytes, SHA-256 `D2B370F7F1CD59FEC42A01A502A21972BB967545C7988602A8A55D10C93FECBC`.

## [0.1.0] - 2026-10-13

### Added
- Catalog of agent and team templates: Development (Manager, Developer, Code Reviewer, Designer, Verifier), Marketing, Sales, Project Director and a blank template for custom roles.
- Team launcher with setup questions or defaults, dry-run plans, one-time and standing approvals.
- Project roster with shared team data and local chat links; chat replacement keeps history.
- Request ledger with reminders and escalation for unanswered requests.
- Portable, Git-shared agent memory.
- Codex Office: team rooms, Leadership room, personal chats, settings, launching a team.
- Chief of Staff template for a personal agent across projects.
- Codex plugin build and the codex-team-launch and codex-replace-chat skills.
