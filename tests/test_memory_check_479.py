import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import isolation; isolation.isolate()  # noqa: E402,E401 (#310)
"""The read-only memory check of one project (#479). Every case runs on a temporary project with the real helpers."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from memory_variants import CATALOG_HELPER, ROOT, ROOT_HELPER, load_helper

SCRIPT = ROOT / 'scripts' / 'memory_check.py'
SECRET_WORDS = 'Unmistakable lesson wording that must never be printed.'
QUOTE = 'The release needs a passing smoke test.'
BACKTICK = chr(96)


def load_check():
    spec = importlib.util.spec_from_file_location('memory_check_under_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = load_check()


def tree_state(root):
    """Hash of every file and the modification time of every folder: a read-only run leaves all of it equal."""
    state = {}
    for path in sorted(Path(root).rglob('*')):
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            state[relative + '/'] = path.stat().st_mtime_ns
        else:
            state[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return state


class Project:
    """A temporary project with a role that has its own agent/ folder and a flat Manager, as installed projects have."""

    def __init__(self, folder, role=True, manager=True):
        self.root = Path(folder) / 'project'
        self.role_workspace = self.root / 'team' / 'Dev' / 'developer'
        self.now = datetime.now(timezone.utc)
        (self.root / '.bot-mode' / 'local').mkdir(parents=True)
        participants = [{'bot': 'retired', 'role': 'Retired', 'workspace': 'team/Dev/retired', 'status': 'retired'}]
        if role:
            participants.append({'bot': 'developer', 'role': 'Developer', 'workspace': 'team/Dev/developer', 'status': 'active'})
            self.write_profile(self.role_workspace / 'agent', 'developer', agent_yaml=True)
            (self.role_workspace / 'scripts').mkdir(parents=True)
            shutil.copyfile(CATALOG_HELPER, self.role_workspace / 'scripts' / 'bot_mode.py')
        if manager:
            participants.append({'bot': 'manager', 'role': 'Manager', 'workspace': 'agents/project-manager', 'bot_id': 'project-manager',
                                 'status': 'active'})
            self.write_profile(self.root / 'agents' / 'project-manager', 'project-manager')
            (self.root / 'scripts').mkdir()
            shutil.copyfile(ROOT_HELPER, self.root / 'scripts' / 'bot_mode.py')
        self.write_roster(participants)

    def write_roster(self, participants):
        (self.root / '.bot-mode' / 'roster.json').write_text(json.dumps({'participants': participants}), encoding='utf-8')

    @staticmethod
    def write_profile(folder, bot_id, agent_yaml=False):
        (folder / 'memory').mkdir(parents=True)
        (folder / 'SOUL.md').write_text('Soul.\n', encoding='utf-8')
        (folder / 'PROFILE.md').write_text(f'# Profile\n\n- Bot ID: {BACKTICK}{bot_id}{BACKTICK}\n', encoding='utf-8')
        (folder / 'memory' / 'README.md').write_text('Memory contract.\n', encoding='utf-8')
        if agent_yaml:
            (folder / 'agent.yaml').write_text(f'bot_id: {bot_id}\n', encoding='utf-8')

    def layout(self, bot):
        """(folder of the helper, bot ID, reports folder relative to it, state folder)."""
        if bot == 'developer':
            return self.role_workspace, 'developer', 'agent/reports', self.role_workspace / 'agent' / 'memory'
        return self.root, 'project-manager', 'agents/project-manager/reports', self.root / '.bot-mode' / 'agents' / 'project-manager'

    def helper(self, bot):
        folder = self.layout(bot)[0]
        return load_helper(folder / 'scripts' / 'bot_mode.py', f'helper_{bot}_{id(self)}')

    def save(self, bot, source=None, key='release-check', quote=QUOTE, answer='Checked the release rule.', age=None):
        """Save one lesson through the helper. The source defaults to a report in the reports folder of the role."""
        folder, bot_id, reports, state = self.layout(bot)
        source = source or f'{reports}/task.md'
        path = folder / source
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(f'Report. {quote}\n', encoding='utf-8')
        episode = self.helper(bot).save_result(folder, bot_id, {'answer': answer, 'lessons': [
            {'key': key, 'text': SECRET_WORDS, 'source': source, 'quote': quote}]})
        if age is not None:
            file = state / 'episodes' / (episode['run_id'] + '.json')
            data = json.loads(file.read_text(encoding='utf-8'))
            data['created_at'] = (self.now - age).isoformat()
            file.write_text(json.dumps(data), encoding='utf-8')
        return episode

    def read(self, bot, action='memory'):
        """One read receipt, written by the record_read function of the helper of the role."""
        folder, bot_id, _, _ = self.layout(bot)
        helper = self.helper(bot)
        helper.record_read(folder, bot_id, action, helper.recall_all(folder, bot_id))

    def receipts(self, bot, *moments, raw=()):
        """Replace the read record of a role by one receipt per moment, then the raw lines as they are."""
        pending = self.layout(bot)[3] / 'pending'
        pending.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps({'at': moment.isoformat(), 'action': 'memory', 'current': 1, 'stale': 0}) for moment in moments]
        (pending / 'reads.jsonl').write_text('\n'.join([*lines, *raw]) + '\n', encoding='utf-8')

    def ledger(self, *items):
        entries = [{'id': item[0], 'from': 'manager', 'to': item[1], 'summary': 'x', 'opened': item[2].isoformat(),
                    'state': 'answered', 'answered': item[3].isoformat(), 'outcome': 'done'} for item in items]
        (self.root / '.bot-mode' / 'local' / 'requests.json').write_text(json.dumps({'schema': 1, 'requests': entries}), encoding='utf-8')

    def run(self, *args, now=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = check.main(['--project', str(self.root), '--json', *args], now=now)
            except SystemExit as stop:
                code = stop.code
        return code, (json.loads(out.getvalue()) if out.getvalue().strip().startswith('{') else None), err.getvalue()

    def text(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check.main(['--project', str(self.root), *args])
        return code, out.getvalue()


class MemoryCheckTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.project = Project(self._tmp.name)

    def role(self, report, bot):
        return next(role for role in report['roles'] if role['bot'] == bot)

    def kinds(self, role, level='problems'):
        return sorted(item['kind'] for item in role[level])

    def healthy(self):
        for bot in ('developer', 'manager'):
            self.project.save(bot)
            self.project.read(bot)

    def test_a_healthy_project_has_no_problem_and_its_unknown_checks_are_counted(self):
        self.healthy()
        code, report, _ = self.project.run()
        self.assertEqual(code, 0)
        self.assertEqual([role['bot'] for role in report['roles']], ['developer', 'manager'])
        for role in report['roles']:
            self.assertEqual((role['problems'], role['warnings'], role['stale'], role['episodes'], role['lessons_saved']), ([], [], 0, 1, 1))
            self.assertEqual(role['current'], 1)
            self.assertEqual((role['reads']['status'], role['reads']['count']), ('recorded', 1))
            self.assertTrue(any(text.startswith('closed requests') for text in role['unknown']))
        self.assertEqual(report['summary']['problems'], 0)
        self.assertEqual(report['summary']['unknown'], 2)  # the missing ledger of both roles
        code, text = self.project.text()
        self.assertIn('summary: no problems found, 2 checks UNKNOWN', text)
        self.assertIn('reads: 1 read recorded in the last 7 days', text)
        self.assertNotIn('healthy', text.lower())

    def test_no_lesson_text_or_quote_is_ever_printed(self):
        self.healthy()
        self.project.save('developer', key='another-key', source='agent/notes.md', quote='A quote of the notes file.')
        (self.project.role_workspace / 'agent' / 'notes.md').write_text('A quote of the notes file. changed', encoding='utf-8')
        raw = self.project.text()[1] + json.dumps(self.project.run()[1])
        self.assertIn('another-key', raw)
        for secret in (SECRET_WORDS, QUOTE, 'A quote of the notes file.'):
            self.assertNotIn(secret, raw)

    def test_a_stale_lesson_with_the_quote_still_in_the_source_gets_the_revalidate_command(self):
        self.project.save('developer')
        report = self.project.role_workspace / 'agent' / 'reports' / 'task.md'
        report.write_text(f'Report edited. {QUOTE}\n', encoding='utf-8')
        code, result, _ = self.project.run()
        role = self.role(result, 'developer')
        self.assertEqual((code, role['stale'], role['current']), (1, 1, 0))
        problem = role['problems'][0]
        self.assertEqual((problem['kind'], problem['key']), ('stale-lesson', 'release-check'))
        self.assertIn('the quote is still in the source', problem['detail'])
        self.assertIn(' revalidate --key release-check', problem['next'])

    def test_a_stale_lesson_whose_quote_or_source_is_gone_is_to_be_rewritten(self):
        self.project.save('developer')
        self.project.save('manager')
        (self.project.role_workspace / 'agent' / 'reports' / 'task.md').write_text('Nothing of it is left.\n', encoding='utf-8')
        (self.project.root / 'agents' / 'project-manager' / 'reports' / 'task.md').unlink()
        _, result, _ = self.project.run()
        details = {role['bot']: role['problems'][0] for role in result['roles']}
        self.assertIn('quote no longer in source', details['developer']['detail'])
        self.assertIn('source missing', details['manager']['detail'])
        for problem in details.values():
            self.assertIn('save a rewritten lesson with the key release-check', problem['next'])
            self.assertIn(' save --result-file ', problem['next'])

    def test_a_source_outside_the_reports_folder_is_a_warning_and_only_strict_makes_it_an_exit_code(self):
        self.project.save('developer', source='evidence.md', quote='Evidence text of the task.')
        self.project.read('developer')
        self.project.read('manager')
        code, result, _ = self.project.run()
        role = self.role(result, 'developer')
        self.assertEqual((code, self.kinds(role), self.kinds(role, 'warnings')), (0, [], ['source-outside-reports']))
        self.assertEqual(result['summary']['warnings'], 1)
        self.assertEqual(self.project.run('--strict')[0], 1)

    def test_a_lesson_of_the_period_that_cites_a_role_profile_is_a_problem(self):
        episode = self.project.save('developer')
        self.project.read('developer')
        folder, _, _, state = self.project.layout('developer')
        playbook = folder / 'agent' / 'PLAYBOOK.md'
        playbook.write_text('A line of the profile.\n', encoding='utf-8')
        file = state / 'episodes' / (episode['run_id'] + '.json')
        data = json.loads(file.read_text(encoding='utf-8'))
        data['lessons'][0].update(source='agent/PLAYBOOK.md', quote='A line of the profile.',
                                  source_sha256=hashlib.sha256(playbook.read_bytes()).hexdigest())
        file.write_text(json.dumps(data), encoding='utf-8')
        _, result, _ = self.project.run()
        role = self.role(result, 'developer')
        self.assertEqual(self.kinds(role), ['profile-source'])
        self.assertEqual(self.kinds(role, 'warnings'), ['source-outside-reports'])

    def test_an_answered_request_without_an_episode_is_a_problem_until_an_episode_follows_it(self):
        now = self.project.now
        self.project.ledger(('req-1', 'developer', now - timedelta(hours=2), now - timedelta(hours=1)),
                            ('req-2', 'manager', now - timedelta(hours=2), now - timedelta(hours=1)),
                            ('req-old', 'developer', now - timedelta(days=30), now - timedelta(days=29)))
        _, result, _ = self.project.run()
        developer = self.role(result, 'developer')
        self.assertEqual([item['requests'] for item in developer['problems']], [['req-1']])
        self.assertIn('1 answered request has no episode saved since it was opened: req-1', developer['problems'][0]['detail'])
        self.assertIn('agent/reports/req-1.md', developer['problems'][0]['next'].replace('\\', '/'))
        self.assertEqual([item['requests'] for item in self.role(result, 'manager')['problems']], [['req-2']])
        self.project.save('developer')
        result = self.project.run()[1]
        self.assertEqual(self.role(result, 'developer')['problems'], [])
        self.assertEqual(len(self.role(result, 'manager')['problems']), 1)

    def test_many_answered_requests_without_an_episode_are_one_line_with_the_first_ids_and_json_has_all(self):
        now = self.project.now
        ids = [f'req-{number}' for number in range(1, 9)]
        self.project.ledger(*[(request, 'developer', now - timedelta(hours=2), now - timedelta(hours=1)) for request in ids])
        code, result, _ = self.project.run()
        problems = self.role(result, 'developer')['problems']
        self.assertEqual((code, len(problems)), (1, 1))
        self.assertEqual(problems[0]['requests'], ids)
        self.assertIn('8 answered requests have no episode saved since they were opened: req-1, req-2, req-3, req-4, req-5 and 3 more',
                      problems[0]['detail'])
        self.assertNotIn('req-6', problems[0]['detail'])
        self.assertEqual(self.project.text()[1].count('PROBLEM'), 1)

    def test_a_missing_or_unreadable_ledger_is_unknown_and_never_a_clean_result(self):
        self.healthy()
        _, result, _ = self.project.run()
        for role in result['roles']:
            self.assertIn('closed requests without an episode: not evaluated (no request ledger)', role['unknown'])
        (self.project.root / '.bot-mode' / 'local' / 'requests.json').write_text('{ broken', encoding='utf-8')
        code, result, _ = self.project.run('--strict')
        self.assertEqual(code, 1)
        for role in result['roles']:
            self.assertIn('closed requests without an episode: not evaluated (the request ledger cannot be read)', role['unknown'])

    def test_a_result_file_that_was_never_saved_is_found_with_the_reason_and_young_or_saved_ones_are_not(self):
        self.project.save('developer')
        pending = self.project.layout('developer')[3] / 'pending'
        pending.mkdir(exist_ok=True)

        def put(name, data, age_minutes):
            path = pending / name
            path.write_text(json.dumps(data), encoding='utf-8')
            old = (self.project.now - timedelta(minutes=age_minutes)).timestamp()
            os.utime(path, (old, old))

        put('strings.json', {'answer': 'An answer.', 'lessons': ['a lesson as plain text']}, 120)
        put('missing.json', {'answer': 'An answer.', 'lessons': [{'key': 'k', 'text': 't', 'source': 's'}]}, 120)
        put('valid-unsaved.json', {'answer': 'Never saved answer.', 'lessons': []}, 120)
        put('saved.json', {'answer': 'Checked the release rule.', 'lessons': [{'key': 'release-check', 'text': 't', 'source': 's', 'quote': 'q'}]}, 120)
        put('young.json', {'answer': 'Fresh.', 'lessons': ['text']}, 5)
        put('outside-the-period.json', {'answer': 'Old.', 'lessons': ['text']}, 60 * 24 * 30)
        (pending / 'reads.jsonl').write_text('{}\n', encoding='utf-8')
        _, result, _ = self.project.run()
        found = {item['file']: item['detail'] for item in self.role(result, 'developer')['problems'] if item['kind'] == 'unsaved-result'}
        self.assertEqual(sorted(found), ['missing.json', 'strings.json', 'valid-unsaved.json'])
        self.assertIn('lesson 1 is a text, not an object', found['strings.json'])
        self.assertIn('lesson 1 misses quote', found['missing.json'])
        self.assertIn('no episode has its answer and keys', found['valid-unsaved.json'])
        self.assertNotIn('plain text', json.dumps(result))

    def test_a_missing_old_or_partial_helper_is_a_visible_gap_and_the_helperless_checks_still_run(self):
        now = self.project.now
        self.project.ledger(('req-1', 'developer', now - timedelta(hours=2), now - timedelta(hours=1)),
                            ('req-2', 'manager', now - timedelta(hours=2), now - timedelta(hours=1)))
        (self.project.root / 'scripts' / 'bot_mode.py').unlink()
        developer_helper = self.project.role_workspace / 'scripts' / 'bot_mode.py'
        developer_helper.write_text('def recall(project, bot_id):\n    return []\n', encoding='utf-8')
        _, result, _ = self.project.run()
        manager, developer = self.role(result, 'manager'), self.role(result, 'developer')
        self.assertEqual([item['detail'] for item in manager['problems'] if item['kind'] == 'helper'], ['helper missing'])
        self.assertEqual([item['detail'] for item in developer['problems'] if item['kind'] == 'helper'], ['helper before #464'])
        for role, request in ((manager, 'req-2'), (developer, 'req-1')):
            self.assertEqual([item['requests'] for item in role['problems'] if item['kind'] == 'closed-request-without-episode'], [[request]])
            self.assertTrue(any(text.startswith('lesson state: not evaluated') for text in role['unknown']))
        developer_helper.write_text('\n'.join(f'def {name}(*args):\n    return []' for name in check.CORE_FUNCTIONS) + '\n', encoding='utf-8')
        _, result, _ = self.project.run()
        self.assertEqual([item['detail'] for item in self.role(result, 'developer')['problems'] if item['kind'] == 'helper'],
                         ['helper before #472, profile-source not checked'])

    def test_a_workspace_with_its_own_helper_but_no_role_profile_is_a_layout_problem(self):
        (self.project.role_workspace / 'agent' / 'agent.yaml').unlink()
        (self.project.role_workspace / 'agent' / 'PROFILE.md').unlink()
        _, result, _ = self.project.run()
        developer = self.role(result, 'developer')
        self.assertIn('layout', [item['kind'] for item in developer['problems']])
        self.assertEqual(developer['layout'], 'flat')

    def test_a_damaged_episode_is_a_problem_of_its_role_and_the_other_roles_are_still_checked(self):
        self.healthy()
        (self.project.role_workspace / 'agent' / 'memory' / 'episodes' / 'broken.json').write_text('{ not json', encoding='utf-8')
        code, result, _ = self.project.run()
        self.assertEqual(self.kinds(self.role(result, 'developer')), ['damaged-episode', 'memory'])  # the helper cannot read it either
        self.assertEqual(self.role(result, 'manager')['problems'], [])
        self.assertEqual(code, 1)

    def test_an_invalid_key_in_a_hand_edited_episode_is_not_printed(self):
        episode = self.project.save('developer', source='evidence.md', quote='Evidence text of the task.')
        file = self.project.role_workspace / 'agent' / 'memory' / 'episodes' / (episode['run_id'] + '.json')
        data = json.loads(file.read_text(encoding='utf-8'))
        data['lessons'][0]['key'] = 'A free text that is not a key'
        file.write_text(json.dumps(data), encoding='utf-8')
        self.assertNotIn('A free text', json.dumps(self.project.run()[1]))

    def test_the_period_filters_episodes_and_the_days_option_is_validated(self):
        self.project.save('developer', age=timedelta(days=10))
        self.project.save('developer', key='newer', age=timedelta(days=1))
        role = self.role(self.project.run()[1], 'developer')
        self.assertEqual((role['episodes'], role['lessons_saved']), (1, 1))
        role = self.role(self.project.run('--days', '30')[1], 'developer')
        self.assertEqual((role['episodes'], role['lessons_saved']), (2, 2))
        self.assertEqual(self.project.run('--days', '0')[0], 2)
        self.assertEqual(self.project.run('--days', str(check.MAX_DAYS))[0], 0)
        code, _, error = self.project.run('--days', str(check.MAX_DAYS + 1))
        self.assertEqual(code, 2)
        self.assertIn(f'--days must be between 1 and {check.MAX_DAYS}', error)

    def test_a_roster_without_an_active_role_is_unknown_and_an_unreadable_roster_or_project_is_exit_two(self):
        self.project.write_roster([{'bot': 'retired', 'role': 'Retired', 'workspace': 'team/Dev/retired', 'status': 'retired'}])
        code, result, _ = self.project.run()
        self.assertEqual((code, result['roles'], result['summary']['unknown']), (0, [], 1))
        self.assertEqual(self.project.run('--strict')[0], 1)
        (self.project.root / '.bot-mode' / 'roster.json').write_text('not json', encoding='utf-8')
        code, report, error = self.project.run()
        self.assertEqual((code, report), (2, None))
        self.assertIn('roster', error)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check.main(['--project', str(self.project.root / 'missing')]), 2)

    def test_the_text_output_has_the_next_action_under_every_finding(self):
        self.project.save('developer')
        self.project.read('developer')
        self.project.read('manager')
        (self.project.role_workspace / 'agent' / 'reports' / 'task.md').write_text(f'Edited. {QUOTE}\n', encoding='utf-8')
        code, text = self.project.text()
        lines = text.splitlines()
        self.assertEqual(code, 1)
        for index, line in enumerate(lines):
            if line.lstrip().startswith(('PROBLEM', 'WARNING')):
                self.assertTrue(lines[index + 1].lstrip().startswith('next: '))
        self.assertRegex(text, r'summary: 1 problems in 1 roles, \d+ checks UNKNOWN')

    def without_receipts(self, bot):
        """Replace the helper of the role by the current one with the receipt function renamed, as a helper before #479 is."""
        path = self.project.layout(bot)[0] / 'scripts' / 'bot_mode.py'
        path.write_text(path.read_text(encoding='utf-8').replace('def record_read(', 'def record_read_disabled('), encoding='utf-8')

    def test_a_helper_without_receipts_leaves_the_read_evidence_unknown_with_the_last_memory_command_of_summary_md(self):
        self.healthy()
        self.without_receipts('developer')
        state = self.project.layout('developer')[3]
        (state / 'summary.md').write_text('Sources checked at 2026-12-01T09:12:00+00:00. The memory command checks them again.\n', encoding='utf-8')
        role = self.role(self.project.run()[1], 'developer')
        self.assertEqual(role['reads'], {'status': 'unknown', 'detail': 'the helper writes no read record (helper before #479)',
                                         'last_memory_command': '2026-12-01T09:12:00+00:00'})
        self.assertIn('read evidence: the helper writes no read record (helper before #479), '
                      'the last memory command in summary.md was at 2026-12-01T09:12:00+00:00', role['unknown'])
        self.assertEqual(role['warnings'], [])
        (state / 'summary.md').unlink()
        role = self.role(self.project.run()[1], 'developer')
        self.assertTrue(any('summary.md shows no memory command run' in text for text in role['unknown']))

    def test_no_read_recorded_is_a_warning_with_the_command_to_run_and_never_the_words_does_not_read(self):
        self.project.save('developer')
        code, result, _ = self.project.run()
        role = self.role(result, 'developer')
        self.assertEqual((code, role['reads']['status'], self.kinds(role, 'warnings')), (0, 'none', ['no-read-recorded']))
        self.assertIn('no read recorded in the last 7 days', role['warnings'][0]['detail'])
        self.assertTrue(role['warnings'][0]['next'].endswith(' memory'))
        self.assertIn('developer', role['warnings'][0]['next'])
        self.assertNotIn('does not read', json.dumps(result))
        self.assertEqual(self.project.run('--strict')[0], 1)

    def test_reads_outside_the_period_do_not_count_and_a_damaged_line_is_skipped(self):
        now = self.project.now
        self.project.receipts('developer', now - timedelta(days=20), now - timedelta(days=2), now - timedelta(hours=1),
                              raw=('not json', '[]', '{"at": "yesterday", "action": "memory"}', '{"at": 5, "action": "memory"}',
                                   json.dumps({'at': now.isoformat(), 'action': 'save'})))
        role = self.role(self.project.run()[1], 'developer')
        self.assertEqual((role['reads']['status'], role['reads']['count'], role['reads']['at_least']), ('recorded', 2, False))
        self.assertEqual(role['reads']['last'], (now - timedelta(hours=1)).isoformat(timespec='seconds'))
        self.assertEqual(self.kinds(role, 'warnings'), [])

    def test_a_full_read_record_whose_oldest_receipt_is_inside_the_period_says_at_least(self):
        now = self.project.now
        cap = self.project.helper('developer').READS_CAP
        self.project.receipts('developer', *[now - timedelta(minutes=cap - number) for number in range(cap)])
        role = self.role(self.project.run()[1], 'developer')
        self.assertEqual((role['reads']['count'], role['reads']['at_least']), (cap, True))
        self.assertTrue(role['reads']['detail'].startswith(f'at least {cap} reads recorded'))
        self.project.receipts('developer', *[now - timedelta(days=30, hours=cap - number) for number in range(cap - 1)], now)
        self.assertEqual(self.role(self.project.run()[1], 'developer')['reads']['at_least'], False)

    def test_a_byte_that_is_not_utf8_spoils_only_its_line(self):
        now = self.project.now
        self.project.receipts('developer', now - timedelta(hours=2), now - timedelta(hours=1))
        record = self.project.layout('developer')[3] / 'pending' / 'reads.jsonl'
        record.write_bytes(record.read_bytes() + b'\xff\xfe\x00 not utf-8\n')
        reads = self.role(self.project.run()[1], 'developer')['reads']
        self.assertEqual((reads['status'], reads['count']), ('recorded', 2))

    def test_one_read_is_said_in_the_singular(self):
        self.project.receipts('developer', self.project.now - timedelta(hours=1))
        reads = self.role(self.project.run()[1], 'developer')['reads']
        self.assertTrue(reads['detail'].startswith('1 read recorded in the last 7 days'))

    def test_at_least_looks_at_the_oldest_receipt_wherever_it_is_in_the_file(self):
        now = self.project.now
        cap = self.project.helper('developer').READS_CAP
        self.project.receipts('developer', now, *[now - timedelta(minutes=number) for number in range(1, cap - 1)], now - timedelta(days=30))
        self.assertEqual(self.role(self.project.run()[1], 'developer')['reads']['at_least'], False)

    def test_an_unreadable_read_record_is_unknown(self):
        self.project.receipts('developer')
        record = self.project.layout('developer')[3] / 'pending' / 'reads.jsonl'
        record.unlink()
        record.mkdir()  # a folder where the file should be cannot be read
        role = self.role(self.project.run()[1], 'developer')
        self.assertEqual(role['reads']['status'], 'unknown')
        self.assertIn('read evidence: the read record cannot be read', role['unknown'])

    def test_a_lesson_with_a_profile_source_is_not_counted_as_current(self):
        episode = self.project.save('developer')
        folder, _, _, state = self.project.layout('developer')
        playbook = folder / 'agent' / 'PLAYBOOK.md'
        playbook.write_text('A line of the profile.\n', encoding='utf-8')
        file = state / 'episodes' / (episode['run_id'] + '.json')
        data = json.loads(file.read_text(encoding='utf-8'))
        data['lessons'][0].update(source='agent/PLAYBOOK.md', quote='A line of the profile.',
                                  source_sha256=hashlib.sha256(playbook.read_bytes()).hexdigest())
        file.write_text(json.dumps(data), encoding='utf-8')
        role = self.role(self.project.run()[1], 'developer')
        self.assertEqual((role['current'], role['stale']), (0, 0))

    def test_a_helper_that_prints_or_exits_when_it_is_loaded_is_a_finding_and_does_not_spoil_the_json(self):
        self.healthy()
        loud = self.project.role_workspace / 'scripts' / 'bot_mode.py'
        loud.write_text('print("{not the report}")\nraise SystemExit(7)\n', encoding='utf-8')
        code, result, error = self.project.run()
        developer = self.role(result, 'developer')
        self.assertEqual(code, 1)
        self.assertEqual([item['detail'] for item in developer['problems'] if item['kind'] == 'helper'],
                         ['helper cannot be loaded (SystemExit)'])
        self.assertEqual(self.role(result, 'manager')['problems'], [])
        loud.write_text('import sys\nprint("{not the report}")\nprint("noise", file=sys.stderr)\n', encoding='utf-8')
        code, result, error = self.project.run()
        self.assertEqual(error, '')
        self.assertIsNotNone(result)

class ReadOnlyTests(unittest.TestCase):
    """The script runs as a subprocess without -B and without PYTHONDONTWRITEBYTECODE: loading a helper by path would
    otherwise leave a __pycache__ folder in the checked project."""

    def run_script(self, root, *args):
        env = {name: value for name, value in os.environ.items() if name != 'PYTHONDONTWRITEBYTECODE'}
        return subprocess.run([sys.executable, str(SCRIPT), '--project', str(root), *args], capture_output=True, text=True,
                              encoding='utf-8', env=env)

    def test_a_run_changes_no_file_and_no_folder_of_the_project_for_each_layout(self):
        for name, options in (('role', {'manager': False}), ('flat manager', {'role': False}), ('both', {})):
            with self.subTest(layout=name), tempfile.TemporaryDirectory() as folder:
                project = Project(folder, **options)
                for bot in ('developer', 'manager'):
                    if (bot == 'developer' and options.get('role', True)) or (bot == 'manager' and options.get('manager', True)):
                        project.save(bot)
                        bot_folder, _, reports, _ = project.layout(bot)
                        project.save(bot, key='stale-one', source=f'{reports}/second.md', quote='Second quote.')
                        for report in ('task.md', 'second.md'):
                            (bot_folder / reports / report).write_text('Changed so that both lessons are stale.\n', encoding='utf-8')
                before = tree_state(project.root)
                for args in ((), ('--json',), ('--strict',)):
                    done = self.run_script(project.root, *args)
                    self.assertIn(done.returncode, (0, 1), done.stderr)
                    self.assertEqual(done.stderr, '')
                self.assertEqual(tree_state(project.root), before)
                self.assertEqual(list(project.root.rglob('__pycache__')), [])


class RequestsReuseTests(unittest.TestCase):
    def test_the_save_command_of_the_check_is_the_one_of_the_close_out_reminder(self):
        from scripts.team_room import requests
        with tempfile.TemporaryDirectory() as folder:
            project = Project(folder)
            location = requests._memory_location(project.root, 'developer')
            item = {'id': 'req-9', 'opened': (project.now - timedelta(hours=1)).isoformat()}
            self.assertIn(requests.memory_save_command(location), requests.memory_reminder(project.root, item, 'developer'))


if __name__ == '__main__':
    unittest.main()

