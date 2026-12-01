"""Read-only check of the role memory of one project (#479).

  python scripts/memory_check.py --project ROOT [--days N] [--json] [--strict]

For every active role of ROOT/.bot-mode/roster.json it reports the episodes and lessons of the last N days (default 7),
lessons whose source changed or is gone, lessons of the period that cite a role profile or a source outside the
role's reports folder, answered requests without an episode, result files that were never saved, and the evidence that
the role read its memory. Every finding is one line with the next action below it. No lesson text or quote is printed,
only keys and reasons.

Nothing is written: the memory command of the helpers is not run (it rewrites summary.md), no lock is taken and no
bytecode file is created. The check does import and run the code of the bot_mode.py helper of the project it checks,
and the helper of the layout the roster names is the only file it loads.

A check that cannot be evaluated (no request ledger, an unreadable folder, a helper without the needed functions,
no active role, no read record) is UNKNOWN and is never counted as success.

Exit code: 0 nothing failed, 1 a problem was found (with --strict also a warning or an UNKNOWN check), 2 a wrong
command line or a project or roster that cannot be read (the same numbers as doctor.py).
"""
import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path, PurePosixPath
import re
import sys
from datetime import datetime, timedelta, timezone

DEFAULT_DAYS = 7
MAX_DAYS = 365
REQUEST_IDS_SHOWN = 5  # one line names this many answered requests, --json has all of them
READ_ACTIONS = ('memory', 'prepare')
YOUNG_RESULT = timedelta(minutes=30)  # a role between writing a result file and running save is not reported
CORE_FUNCTIONS = ('recall_all', 'latest_lessons', 'stale_reason', 'source_path')  # helpers since #464
LESSON_FIELDS = {'key', 'text', 'source', 'quote'}
CHECKED_AT = re.compile(r'Sources checked at (\S+?)\.(?:\s|$)')
SAFE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._ -]{0,79}\Z')
LESSON_KEY = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')


class CheckError(Exception):
    """The project or its roster cannot be read (exit code 2)."""


def load_module(path):
    """Load a Python file by path under a unique name without bytecode, sys.path or sys.modules changes. Whatever the file
    prints while it loads is dropped, so that it cannot spoil the report or the JSON."""
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        name = 'memory_check_' + hashlib.sha256(str(path).encode('utf-8')).hexdigest()[:16]
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            spec.loader.exec_module(module)
        return module
    finally:
        sys.dont_write_bytecode = previous


def finding(kind, detail, next_action, **extra):
    return {'kind': kind, 'detail': detail, **extra, 'next': next_action}


def safe_key(value):
    return value if isinstance(value, str) and LESSON_KEY.fullmatch(value) else '<invalid key>'


def parse_time(value):
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def read_roster(root):
    try:
        participants = json.loads((root / '.bot-mode' / 'roster.json').read_text(encoding='utf-8'))['participants']
    except (OSError, ValueError, KeyError, TypeError):
        raise CheckError('the roster .bot-mode/roster.json cannot be read') from None
    if not isinstance(participants, list):
        raise CheckError('the roster has no participants list')
    return [participant for participant in participants if isinstance(participant, dict)]


def read_ledger(requests, root):
    """(requests of the ledger, None) or (None, why the closed request check cannot be evaluated)."""
    ledger = requests.path(root)
    if not ledger.exists() and not (ledger.parent.parent / 'requests.json').exists():
        return None, 'no request ledger'
    try:
        items = requests.load(root)['requests']
        return [item for item in items if isinstance(item, dict)], None
    except (OSError, ValueError, KeyError, TypeError):
        return None, 'the request ledger cannot be read'


def read_episodes(folder):
    """([{name, created, answer, keys, lessons}], names of damaged files). A missing folder holds no episode.
    OSError on the folder itself is for the caller."""
    episodes, damaged = [], []
    if not folder.is_dir():
        return episodes, damaged
    for path in sorted(folder.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            created, lessons = parse_time(data['created_at']), data['lessons']
            if not isinstance(lessons, list):
                raise ValueError('lessons')
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            damaged.append(path.name)
            continue
        lessons = [lesson for lesson in lessons if isinstance(lesson, dict)]
        episodes.append({'name': path.name, 'created': created, 'answer': data.get('answer'),
                         'keys': tuple(sorted(safe_key(lesson.get('key')) for lesson in lessons)), 'lessons': lessons})
    return episodes, damaged


def result_shape_problem(data):
    """Why a result file is not a valid save input, or None. Names shapes only, never the text."""
    if not isinstance(data, dict) or set(data) != {'answer', 'lessons'}:
        return 'it is not an object with exactly answer and lessons'
    if not isinstance(data['answer'], str) or not data['answer'].strip():
        return 'the answer is not a nonempty text'
    if not isinstance(data['lessons'], list):
        return 'lessons is not a list'
    for number, lesson in enumerate(data['lessons'], 1):
        if isinstance(lesson, str):
            return f'lesson {number} is a text, not an object with key, text, source and quote'
        if not isinstance(lesson, dict):
            return f'lesson {number} is not an object'
        if set(lesson) != LESSON_FIELDS:
            missing = sorted(LESSON_FIELDS - set(lesson))
            return f'lesson {number} misses ' + ', '.join(missing) if missing else f'lesson {number} has unknown fields'
    return None


def helper_for(location, root, helpers):
    """(module or None, gap or None) of the helper the layout names, loaded once per run. A gap is a problem of the role:
    the helper cannot do what the checks need."""
    path = Path(location['helper'])
    if str(path) not in helpers:
        helpers[str(path)] = load_helper(path, root)
    return helpers[str(path)]


def load_helper(path, root):
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None, 'helper missing'
    if not resolved.is_relative_to(root.resolve()):
        return None, 'helper path leaves the project'
    try:
        module = load_module(resolved)
    except (Exception, SystemExit) as error:  # the helper is the project's own code, any failure (even an exit) is a finding
        return None, f'helper cannot be loaded ({type(error).__name__})'
    if not all(hasattr(module, name) for name in CORE_FUNCTIONS):
        return None, 'helper before #464'
    if not hasattr(module, 'is_profile_file'):
        return module, 'helper before #472, profile-source not checked'
    return module, None


def helper_command(location, requests, action):
    quote = requests._shell_quote
    return (f"python -B {quote(str(location['helper']))} --project {quote(str(location['project']))} "
            f"--bot {quote(location['bot_id'])} {action}")


def check_lessons(role, module, location, requests, save, period_names):
    project = location['project']
    try:
        lessons = module.recall_all(project, location['bot_id'])
    except Exception as error:  # a memory the helper cannot read is a problem of this role
        role['problems'].append(finding('memory', f'the helper cannot read the memory: {type(error).__name__}: {str(error)[:120]}',
                                        'repair the episode or profile file the message names, then run the check again'))
        role['unknown'].append('lesson state: not evaluated (the helper cannot read the memory)')
        return
    stale = [lesson for lesson in lessons if lesson['status'] == 'stale']
    role['current'], role['stale'] = sum(1 for lesson in lessons if lesson['status'] == 'current'), len(stale)
    exact = hasattr(module, 'profile_texts') and hasattr(module, 'rebind_lesson')  # helpers since #472 give revalidate's own reasons
    profiles = module.profile_texts(project) if exact else None
    for lesson in stale:
        key = safe_key(lesson.get('key'))
        reason = lesson.get('stale_reason')
        bound = None
        if exact:
            try:
                bound, reason = module.rebind_lesson(project, lesson, profiles)
            except Exception:  # the plain stale reason stays
                bound = None
        if bound:
            reason = 'source changed, the quote is still in the source'
        if bound or not exact:
            next_action = helper_command(location, requests, f'revalidate --key {key}')
        else:
            next_action = f'read the source, then save a rewritten lesson with the key {key}: {save}'
        role['problems'].append(finding('stale-lesson', f'lesson "{key}" is stale: {reason}', next_action, key=key))
    for lesson in lessons:
        if lesson['status'] == 'profile-source' and lesson.get('episode') in period_names:
            key = safe_key(lesson.get('key'))
            role['problems'].append(finding('profile-source', f'lesson "{key}" saved in the period cites a role profile file',
                                            f'save a lesson with the key {key} that cites a report of the task', key=key))


def check_sources(role, location, period_episodes):
    """Lessons saved in the period whose source is outside the reports folder next to the profile (a warning)."""
    reports = tuple(part.lower() for part in PurePosixPath(location['reports'].relative_to(location['project']).as_posix()).parts)
    for episode in period_episodes:
        for lesson in episode['lessons']:
            source = lesson.get('source')
            if not isinstance(source, str):
                continue
            parts = tuple(part.lower() for part in PurePosixPath(source.replace('\\', '/')).parts)
            if parts[:len(reports)] != reports:
                key = safe_key(lesson.get('key'))
                role['warnings'].append(finding('source-outside-reports', f'lesson "{key}" cites a source outside {"/".join(reports)}',
                                                f'write a report of the task to {location["reports"]} and cite it in the next lesson', key=key))


def check_closed_requests(role, bot, location, ledger, requests, save, cutoff, now):
    """One finding for the role that names the first answered requests without an episode. --json lists all of them."""
    missing = []
    for item in ledger:
        try:
            if item.get('to') != bot or item.get('state') != 'answered' or not cutoff <= parse_time(item['answered']) <= now:
                continue
            opened = item['opened']
            saved = requests._memory_saved_since(location['episodes'], opened)
        except (ValueError, KeyError, TypeError):
            continue
        if not saved:
            missing.append(item.get('id') if isinstance(item.get('id'), str) and requests.ID.fullmatch(item['id']) else '<invalid id>')
    if missing:
        shown = ', '.join(missing[:REQUEST_IDS_SHOWN])
        more = f' and {len(missing) - REQUEST_IDS_SHOWN} more' if len(missing) > REQUEST_IDS_SHOWN else ''
        noun = 'request has' if len(missing) == 1 else 'requests have'
        role['problems'].append(finding('closed-request-without-episode',
                                        f'{len(missing)} answered {noun} no episode saved since {"it was" if len(missing) == 1 else "they were"} opened: {shown}{more}',
                                        f'write a report of each task, for example {location["reports"] / (missing[0] + ".md")}, then run: {save}',
                                        requests=missing))


def check_results(role, location, save, episodes, cutoff, now):
    """Result files in pending/ that were never saved (older than 30 minutes, inside the period)."""
    saved = {(episode['answer'], episode['keys']) for episode in episodes}
    for path in sorted(Path(location['results']).glob('*.json')):
        modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        if modified < cutoff or now - modified < YOUNG_RESULT:
            continue
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            why = result_shape_problem(data)
        except (OSError, ValueError):
            data, why = None, 'it is not valid JSON'
        if why is None:
            keys = tuple(sorted(safe_key(lesson.get('key')) for lesson in data['lessons']))
            if (data['answer'], keys) in saved:
                continue
            why = 'its shape is valid but no episode has its answer and keys (save refused it or was never run)'
        name = path.name if SAFE_NAME.fullmatch(path.name) else '<file>'
        role['problems'].append(finding('unsaved-result', f'result file {name} was not saved: {why}',
                                        f'fix the file, then run: {save}', file=name))


def read_receipts(path):
    """([time of every valid receipt, oldest first], number of lines). A damaged line is skipped."""
    times, lines = [], 0
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():  # a damaged byte spoils only its line
        lines += 1
        try:
            receipt = json.loads(line)
            if receipt['action'] in READ_ACTIONS:
                times.append(parse_time(receipt['at']))
        except (ValueError, KeyError, TypeError):
            continue
    return times, lines


def check_reads(role, location, module, requests, cutoff, days):
    """Read evidence. A helper that writes read receipts (since #479) leaves one line per successful memory or prepare
    command, so the check can say that no read is recorded. Any other helper records nothing and the evidence stays
    UNKNOWN, with the time of the last memory command from summary.md when that file has one."""
    if module is None or not hasattr(module, 'record_read'):
        last = None
        try:
            match = CHECKED_AT.search((location['episodes'].parent / 'summary.md').read_text(encoding='utf-8'))
            last = match.group(1) if match else None
        except OSError:
            pass
        detail = 'the helper writes no read record (helper before #479)'
        role['reads'] = {'status': 'unknown', 'detail': detail, 'last_memory_command': last}
        evidence = (f'the last memory command in summary.md was at {last}' if last else
                    'summary.md shows no memory command run (that file is written only when the role has lessons)')
        role['unknown'].append(f'read evidence: {detail}, {evidence}')
        return
    try:
        times, lines = read_receipts(location['episodes'].parent / 'pending' / module.READS_FILE)
    except FileNotFoundError:
        times, lines = [], 0
    except (OSError, ValueError):
        role['reads'] = {'status': 'unknown', 'detail': 'the read record cannot be read'}
        role['unknown'].append('read evidence: the read record cannot be read')
        return
    recent = [moment for moment in times if moment >= cutoff]
    if not recent:
        detail = f'no read recorded in the last {days} days (a role can still have read summary.md as a file)'
        role['reads'] = {'status': 'none', 'detail': detail}
        role['warnings'].append(finding('no-read-recorded', detail,
                                        'run the memory command at the start of the work: ' + helper_command(location, requests, 'memory')))
        return
    at_least = lines >= module.READS_CAP and min(times) >= cutoff  # the oldest receipts may have been cut away
    last = max(recent).isoformat(timespec='seconds')
    role['reads'] = {'status': 'recorded', 'count': len(recent), 'at_least': at_least, 'last': last,
                     'detail': f'{"at least " if at_least else ""}{len(recent)} {"read" if len(recent) == 1 else "reads"} recorded in the last {days} days, the last at {last}'}


def check_role(requests, root, participant, ledger, ledger_gap, helpers, cutoff, now, days):
    bot = participant.get('bot')
    role = {'bot': bot, 'role': participant.get('role'), 'layout': None, 'episodes': 0, 'lessons_saved': 0, 'current': None,
            'stale': None, 'problems': [], 'warnings': [], 'unknown': [], 'reads': None}
    location = requests._memory_location(root, bot) if isinstance(bot, str) else None
    if location is None:
        role['problems'].append(finding('layout', 'the roster gives no usable workspace for this role',
                                        'fix the workspace of the participant in .bot-mode/roster.json'))
        return role
    role['layout'] = 'role' if location['episodes'] == location['project'] / 'agent' / 'memory' / 'episodes' else 'flat'
    workspace = root.resolve() / str(participant.get('workspace'))
    if role['layout'] == 'flat' and workspace != root.resolve() and (workspace / 'scripts' / 'bot_mode.py').is_file():
        role['problems'].append(finding('layout', 'the workspace has its own scripts/bot_mode.py but agent/ has no agent.yaml or PROFILE.md, '
                                        'so the root helper and the flat memory folder are read',
                                        f'add agent.yaml or PROFILE.md to {workspace / "agent"}, or remove the helper of the workspace'))
    save = requests.memory_save_command(location)
    try:
        episodes, damaged = read_episodes(location['episodes'])
    except OSError:
        episodes, damaged = None, []
        role['unknown'].append('episodes, lessons, closed requests and unsaved results: not evaluated (the episode folder cannot be read)')
    for name in damaged:
        role['problems'].append(finding('damaged-episode', f'episode file {name if SAFE_NAME.fullmatch(name) else "<file>"} cannot be read',
                                        'repair or move the file, it is not counted'))
    period = [episode for episode in episodes or [] if episode['created'] >= cutoff]
    role['episodes'] = len(period)
    role['lessons_saved'] = sum(len(episode['lessons']) for episode in period)
    module, gap = helper_for(location, root, helpers)
    if gap:
        role['problems'].append(finding('helper', gap, f'roll out the current scripts/bot_mode.py to {location["helper"]}'))
    if module is None:
        role['unknown'].append(f'lesson state: not evaluated ({gap})')
    elif episodes is not None:
        check_lessons(role, module, location, requests, save, {episode['name'] for episode in period})
    if episodes is not None:
        check_sources(role, location, period)
        if ledger is None:
            role['unknown'].append(f'closed requests without an episode: not evaluated ({ledger_gap})')
        else:
            check_closed_requests(role, bot, location, ledger, requests, save, cutoff, now)
        try:
            check_results(role, location, save, episodes, cutoff, now)
        except OSError:
            role['unknown'].append('unsaved results: not evaluated (the pending folder cannot be read)')
    check_reads(role, location, module, requests, cutoff, days)
    return role


def check_project(root, days=DEFAULT_DAYS, now=None):
    now = now or datetime.now(timezone.utc)
    requests = load_module(Path(__file__).resolve().parent / 'team_room' / 'requests.py')
    participants = read_roster(root)
    ledger, ledger_gap = read_ledger(requests, root)
    helpers, roles, unknown = {}, [], []
    cutoff = now - timedelta(days=days)
    active = [participant for participant in participants if participant.get('status') == 'active']
    if not active:
        unknown.append('no active role in the roster, nothing was checked')
    for participant in active:
        roles.append(check_role(requests, root, participant, ledger, ledger_gap, helpers, cutoff, now, days))
    problems = sum(len(role['problems']) for role in roles)
    warnings = sum(len(role['warnings']) for role in roles)
    unknown_count = len(unknown) + sum(len(role['unknown']) for role in roles)
    summary = {'roles': len(roles), 'roles_with_problems': sum(1 for role in roles if role['problems']), 'problems': problems,
               'warnings': warnings, 'unknown': unknown_count}
    return {'schema': 1, 'project': str(root), 'checked_at': now.isoformat(timespec='seconds'), 'days': days,
            'roles': roles, 'unknown': unknown, 'summary': summary}


def summary_line(summary):
    unknown = f'{summary["unknown"]} checks UNKNOWN'
    warnings = f', {summary["warnings"]} warnings' if summary['warnings'] else ''
    if summary['problems']:
        return f'summary: {summary["problems"]} problems in {summary["roles_with_problems"]} roles{warnings}, {unknown}'
    return f'summary: no problems found{warnings}, {unknown}' if summary['unknown'] else f'summary: no problems found{warnings}'


def render_text(report):
    lines = [f'project {report["project"]}  checked {report["checked_at"]}  period {report["days"]} d']
    for line in report['unknown']:
        lines.append(f'UNKNOWN {line}')
    for role in report['roles']:
        counts = (f'episodes {role["episodes"]}, lessons saved {role["lessons_saved"]}, current {role["current"] if role["current"] is not None else "?"}, '
                  f'stale {role["stale"] if role["stale"] is not None else "?"}')
        lines.append(f'role {role["bot"]} ({role["role"]}, {role["layout"] or "layout unknown"})  {counts}')
        for level, items in (('PROBLEM', role['problems']), ('WARNING', role['warnings'])):
            for item in items:
                lines += [f'  {level} {item["detail"]}', f'    next: {item["next"]}']
        if role['reads'] and role['reads']['status'] == 'recorded':
            lines.append(f'  reads: {role["reads"]["detail"]}')
        lines += [f'  UNKNOWN {text}' for text in role['unknown']]
    lines.append(summary_line(report['summary']))
    return '\n'.join(lines)


def exit_code(report, strict):
    summary = report['summary']
    if summary['problems'] or (strict and (summary['warnings'] or summary['unknown'])):
        return 1
    return 0


def main(argv=None, now=None):
    parser = argparse.ArgumentParser(description='Read-only check of the role memory of one project.')
    parser.add_argument('--project', required=True)
    parser.add_argument('--days', type=int, default=DEFAULT_DAYS)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--strict', action='store_true', help='Also exit 1 for a warning or an UNKNOWN check.')
    args = parser.parse_args(argv)
    if not 1 <= args.days <= MAX_DAYS:
        parser.error(f'--days must be between 1 and {MAX_DAYS}')
    try:
        root = Path(args.project).resolve(strict=True)
        if not root.is_dir():
            raise CheckError('the project is not a directory')
        report = check_project(root, args.days, now)
    except OSError:
        print('error: the project cannot be read', file=sys.stderr)
        return 2
    except CheckError as error:
        print(f'error: {error}', file=sys.stderr)
        return 2
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render_text(report))
    return exit_code(report, args.strict)


if __name__ == '__main__':
    sys.exit(main())
