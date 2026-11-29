import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import warnings
from unittest.mock import patch

from scripts.team_room import requests

CANDIDATE = 'a' * 40
ROOT = Path(__file__).parents[1]


def run_main(args):
    """requests.main with stdout and stderr captured (main reconfigures stdout, so it needs a real text wrapper)."""
    out = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), warnings.catch_warnings():
        warnings.simplefilter('ignore', ResourceWarning)
        code = requests.main(args)
    out.flush()
    return code, out.buffer.getvalue().decode('utf-8'), err.getvalue()


class CloseoutMemoryReminderTests(unittest.TestCase):
    def setUp(self):
        # The outbox report has its own tests; here only the reminder is looked at on stderr.
        patcher = patch.object(requests, 'enqueue_outbox_report_after_closeout', return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def project(self, roster=True):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        project = Path(folder.name)
        if roster:
            (project / 'team/Development/developer/agent').mkdir(parents=True)
            (project / 'team/Development/developer/agent/PROFILE.md').write_text('- Bot ID: ' + chr(96) + 'developer' + chr(96) + '\n', encoding='utf-8')
            (project / 'agents/project-manager').mkdir(parents=True)
            participants = [
                {'bot': 'developer', 'role': 'Developer', 'workspace': 'team/Development/developer'},
                {'bot': 'manager', 'role': 'Manager', 'workspace': 'agents/project-manager', 'bot_id': 'project-manager'},
            ]
            (project / '.bot-mode').mkdir()
            (project / '.bot-mode/roster.json').write_text(json.dumps({'participants': participants}), encoding='utf-8')
        self.assertEqual(run_main(['--project', str(project), 'open', 'REQ-1', '--from', 'manager', '--to', 'developer',
                                   '--summary', 'Do the work'])[0], 0)
        self.assertEqual(run_main(['--project', str(project), 'open', 'REQ-2', '--from', 'developer', '--to', 'manager',
                                   '--summary', 'Decide'])[0], 0)
        return project

    def save_episode(self, folder, created_at):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'episode.json').write_text(json.dumps({'version': 1, 'created_at': created_at, 'lessons': []}), encoding='utf-8')

    def reply(self, project, key='REQ-1', by='developer'):
        return run_main(['--project', str(project), 'reply', key, '--by', by])

    def test_reply_prints_the_reminder_with_the_exact_command_on_stderr_only(self):
        project = self.project()
        code, out, err = self.reply(project)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['state'], 'answered')
        self.assertTrue(err.startswith('reminder: '))
        helper = project.resolve() / 'team/Development/developer/scripts/bot_mode.py'
        self.assertIn('--bot ' + requests._shell_quote('developer') + ' save --result-file', err)
        self.assertIn(str(helper), err)
        self.assertIn('--project ' + requests._shell_quote(str(project.resolve() / 'team/Development/developer')), err)
        self.assertIn('"lessons": []', err)
        self.assertNotIn('reminder', out)

    def test_stdout_and_exit_code_do_not_depend_on_the_reminder(self):
        with_roster, without_roster = self.project(), self.project(roster=False)
        code_a, out_a, err_a = self.reply(with_roster)
        code_b, out_b, err_b = self.reply(without_roster)
        self.assertEqual((code_a, code_b), (0, 0))
        self.assertIn('reminder:', err_a)
        self.assertNotIn('reminder:', err_b)
        keys = lambda text: sorted(json.loads(text))
        self.assertEqual(keys(out_a), keys(out_b))

    def test_manager_uses_the_root_helper_and_its_own_memory_folder(self):
        project = self.project()
        _, _, err = self.reply(project, 'REQ-2', 'manager')
        root = project.resolve()
        self.assertIn(str(root / 'scripts/bot_mode.py'), err)
        self.assertIn('--bot ' + requests._shell_quote('project-manager') + ' save', err)
        self.assertIn(str(root / '.bot-mode/pending'), err)

    def test_no_reminder_when_a_lesson_was_saved_after_the_request_was_opened(self):
        project = self.project()
        item = requests.load(project)['requests'][0]
        self.save_episode(project / 'team/Development/developer/agent/memory/episodes', '2999-01-01T00:00:00+00:00')
        code, _, err = self.reply(project)
        self.assertEqual((code, err), (0, ''))
        self.assertTrue(item['opened'])

    def test_an_episode_saved_before_the_request_was_opened_does_not_silence_it(self):
        project = self.project()
        self.save_episode(project / 'team/Development/developer/agent/memory/episodes', '2000-01-01T00:00:00+00:00')
        self.assertIn('reminder:', self.reply(project)[2])

    def test_manager_episode_after_opening_silences_the_manager_reminder(self):
        project = self.project()
        self.save_episode(project / '.bot-mode/agents/project-manager/episodes', '2999-01-01T00:00:00+00:00')
        self.assertEqual(self.reply(project, 'REQ-2', 'manager')[2], '')

    def test_unreadable_roster_or_episode_never_fails_the_closeout(self):
        project = self.project()
        (project / '.bot-mode/roster.json').write_text('not json', encoding='utf-8')
        self.assertEqual(self.reply(project)[::2], (0, ''))
        project = self.project()
        folder = project / 'team/Development/developer/agent/memory/episodes'
        folder.mkdir(parents=True)
        (folder / 'broken.json').write_text('{', encoding='utf-8')
        (folder / 'naive.json').write_text(json.dumps({'created_at': '2999-01-01T00:00:00'}), encoding='utf-8')
        code, _, err = self.reply(project)
        self.assertEqual(code, 0)
        self.assertIn('reminder:', err)

    def test_reminder_errors_are_swallowed(self):
        project = self.project()
        with patch.object(requests, 'memory_reminder', side_effect=RuntimeError('boom')):
            code, out, err = self.reply(project)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['state'], 'answered')

    def test_agent_without_a_roster_entry_gets_no_reminder(self):
        project = self.project()
        self.assertEqual(self.reply(project, 'REQ-2', 'manager')[0], 0)
        run_main(['--project', str(project), 'open', 'REQ-3', '--from', 'manager', '--to', 'stranger', '--summary', 'x'])
        self.assertEqual(self.reply(project, 'REQ-3', 'stranger')[::2], (0, ''))

    def test_verdict_closeout_prints_the_reminder_too(self):
        project = self.project()
        body = project / 'verdict.md'
        body.write_text('Looks fine.', encoding='utf-8')

        def close(*args, **kwargs):
            requests.update(project, lambda data: requests.reply(data, 'REQ-1', 'developer'))
            return 'https://github.com/o/r/pull/1#issuecomment-1'

        with patch.object(requests, 'post_verdict', side_effect=close):
            code, out, err = run_main(['--project', str(project), 'verdict', 'REQ-1', '--by', 'developer', '--verdict', 'approve',
                                       '--candidate', CANDIDATE, '--body-file', str(body)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['state'], 'answered')
        self.assertIn('reminder:', err)


class CloseoutTextTests(unittest.TestCase):
    def test_base_and_every_catalog_playbook_carry_the_memory_closeout(self):
        base = (ROOT / 'catalog/base/BASE.md').read_text(encoding='utf-8')
        self.assertIn('Close-out.', base)
        self.assertIn('revalidate', base)
        playbooks = sorted((ROOT / 'catalog/agents').glob('*/PLAYBOOK.md'))
        self.assertGreaterEqual(len(playbooks), 25)
        for playbook in playbooks:
            with self.subTest(role=playbook.parent.name):
                self.assertIn('## Memory close-out', playbook.read_text(encoding='utf-8'))

    @unittest.skipUnless((ROOT / 'agents/project-manager/BASE.md').is_file(), 'the Manager profile is not part of the public export')
    def test_manager_profile_carries_the_memory_closeout(self):
        base = (ROOT / 'agents/project-manager/BASE.md').read_text(encoding='utf-8')
        self.assertIn('bot_mode.py --project . --bot project-manager save', base)
        self.assertIn('## Memory close-out', (ROOT / 'agents/project-manager/PLAYBOOK.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
