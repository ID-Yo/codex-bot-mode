---
name: manager-heartbeat
description: Start, refresh or stop a recurring heartbeat that wakes this Manager chat on a fixed interval to pull the request ledger, check the project's agent chats, nudge stalled agents and keep its own status prompt current. Use only when the owner asks for it ("start monitoring", "start the heartbeat", "$manager-heartbeat") or says yes to a proposal you made once, or asks to stop it. Never start it on your own initiative, every wake-up is a turn of this chat that spends model usage. Codex Desktop only.
---

# Manager heartbeat

A heartbeat automation wakes this Manager chat every N minutes. Each wake-up pulls the request ledger first, then looks at the team's chats, and tells the owner only when something matters. The Manager rewrites the heartbeat prompt when the project state changes, so a wake-up starts from the current picture. The records stay the truth (the request ledger, the issues and `agent/STATE.md`). The prompt is only a short summary of them.

This skill needs the Codex Desktop tools `automation_update` and `wait_threads`. If either is missing, say so and stop. Do not build a replacement scheduler (a Windows task, a loop, a cron job). Codex Bot Mode runs no background scheduler for the Manager.

## Start

1. **Interval and consent.** Tell the owner the interval in words and what it costs in turns, for example: "every 20 minutes is up to 72 wake-ups a day, each one a turn of this chat; every 60 minutes is up to 24". Offer 20 minutes for a day of active work and 60 minutes for a quiet project, and wait for the answer unless the owner already named an interval. Never show an RRULE string to the owner, say "every N minutes". Do not quote a price, none is measured. The heartbeat runs on the model of this chat. Never set or change a model.
2. **Find the team chats.** Run `python -B <root>/.bot-mode/roster.py --project <root> links` (the project root is the folder that holds `.bot-mode/`). It prints JSON with `bot`, `role`, `team` and `thread_id`. Leave out this chat. Ask the owner only for a role whose chat cannot be found. When one project has several teams, each team Manager has its own heartbeat.
3. **Collect the state.** Run `python -B <root>/.bot-mode/requests.py --project <root> pending` (read-only, no model tokens), read `agent/STATE.md` and the open issues, and note what is in production, what is in flight and with whom, and what waits for the owner.
4. **Look for an existing heartbeat.** Search `$CODEX_HOME/automations/*/automation.toml` for one that targets this chat. Update it instead of creating a second one.
5. **Create it** with `automation_update`: mode `create`, kind `heartbeat`, name = the project slug (add the team when one Manager serves several teams), status `ACTIVE`, the rrule for the interval, `targetThreadId` = this chat. Fill the prompt from the template below.
6. **Tell the owner** in one or two sentences that monitoring runs, how often ("every 20 minutes"), what it writes about, and how to stop it.

## What a wake-up reads

In this order, and only these sources:

1. `requests.py pending` of the project. Handle every entry in the same turn, as the Manager playbook says: start the next stage or record a blocker. `UNKNOWN` is never "nothing waits".
2. `python -B <root>/.bot-mode/outbox.py --project <root> status`, never with `--heal` (that starts a pump). It shows the relay, the pump and undelivered rows. A row that needs a decision is decided with `outbox.py resolve`. The command exits with code 5 when something needs attention, so read the JSON it prints and do not treat the exit code as a failure of the command.
3. The supervisor files `relay-health.json` and `supervisor-status.json` only when this Manager runs in the Codex Bot Mode checkout that holds them (the supervisor writes them to the `.bot-mode/` of that checkout, not into other projects), or when the owner names their path. A file that is missing, unreadable or older than three times its `interval_seconds` is **UNKNOWN**. A plain JSON read does not apply that rule, so apply it yourself. Never describe these files as part of the project.
4. The team chats, with `wait_threads` and `timeoutMs: 0`. One call takes up to 8 chats, so a team of more than 8 needs a second call.

The heartbeat reads, it does not repair. It never restarts the relay, a pump or the supervisor, never probes a process and never changes the Office registry. A problem there is reported to the owner.

## Nudge

A chat that stopped with 429, a usage limit or a provider error gets the message "continue from where you stopped". It continues on its current model. The heartbeat creates no chat, opens no request for a nudge, reassigns nothing and changes no model. An agent that finished and waits for its next step gets it in the order of work. A stop that has a cause (a blocker, a decision, a quota) gets a blocker issue as the blocker rules require. An agent that is still running is left alone.

## Prompt template

Write the prompt in the owner's language, short, as state and not history.

```text
<Project> Manager heartbeat.
State: <production version and since when>. In flight: <each work item, who holds it, the next step>. Waits for the owner: <decisions or "nothing">.
Records are the truth: the request ledger, the issues and agent/STATE.md. This text is only a summary.
Chats of this project (hostId local): <Role> <threadId>; ...
Empty wake-ups in a row: 0.
Each wake-up: run requests.py pending and outbox.py status (no --heal) of <root> and handle every entry. UNKNOWN is never "nothing waits". Check the listed chats with wait_threads, timeoutMs 0, up to 8 per call. Nudge a stopped chat as the skill says. Do not restart or repair anything. After two empty wake-ups in a row pause this heartbeat (status PAUSED, all fields) and tell the owner once.
Notify the owner only when: a decision or approval is needed, a release shipped, something failed, a blocker appeared. Otherwise stay quiet.
```

Never put in the prompt a thread ID of another project, a token or key, a path to a secret, or the text of a report.

## Ending a wake-up and notifications

The Codex app gives every heartbeat run its own instructions and reads the answer. Each wake-up ends with exactly one heartbeat block that carries the automation id, a decision and one short message. The decision is NOTIFY for the events the prompt lists (a decision or approval is needed, a release shipped, something failed, a blocker appeared) and DONT_NOTIFY for everything else, with a short quiet-status message and no other text. An unchanged, pending or healthy state is DONT_NOTIFY. This is what makes the heartbeat write only on important events. A quiet wake-up is still a turn of this chat, so it costs the same as a loud one.

Do not write notification preferences into the prompt. When the owner asks to mute the heartbeat, set the field `notificationPolicy` to `failed_runs_only` with `automation_update` and set it to null to unmute.

## Idle pause

An **empty wake-up** is one in which all four hold: nothing is in flight in the prompt state, `requests.py pending` is empty, nothing waits for the owner, and no source came back UNKNOWN. An UNKNOWN source is never an empty wake-up.

A wake-up does not remember the previous one, so the count lives in the line "Empty wake-ups in a row: N" of the prompt. After an empty wake-up, rewrite the prompt with N + 1 through `automation_update` (mode `update`, the same id and **all** fields: name, kind, status, rrule, targetThreadId and the prompt). Any wake-up that is not empty sets N back to 0 the same way. When N reaches 2, pause: call `automation_update` with mode `update`, status `PAUSED` and all fields, then send the owner one message that monitoring paused because nothing was in flight and how to resume it.

## Keep it current

After every meaningful change (release shipped, new work started, verdict received, owner decision) rewrite the prompt with `automation_update`, mode `update`, the same id and **all** fields. A missing name or status makes the call fail.

## Stop

When the owner says the work is done or asks to stop, call `automation_update` with mode `delete` and the id and say that monitoring stopped. Use status `PAUSED` with all fields instead when the owner wants to resume later.
