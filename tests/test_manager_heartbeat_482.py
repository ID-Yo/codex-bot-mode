import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import isolation; isolation.isolate()  # noqa: E402,E401 (#310)
"""The manager-heartbeat skill (#482): its conditions, the corrected CBM commands, the plugin build and no private data."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_plugin  # noqa: E402

SKILL = ROOT / '.agents' / 'skills' / 'manager-heartbeat' / 'SKILL.md'
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.IGNORECASE)
CYRILLIC = re.compile('[\u0400-\u04ff]')
PRIVATE_TEXT = ('C:\\Users', 'C:/Users', 'AppData', 'Linklet', 'RoutePort', 'Vanka', 'gpt-')


def front_matter(text):
    head = text.split('---')[1]
    return dict(line.split(': ', 1) for line in head.strip().splitlines())


class SkillTextTests(unittest.TestCase):
    def setUp(self):
        self.text = SKILL.read_text(encoding='utf-8')

    def test_the_description_carries_the_consent_condition(self):
        meta = front_matter(self.text)
        self.assertEqual(meta['name'], 'manager-heartbeat')
        self.assertIn('Use only when the owner asks', meta['description'])
        self.assertIn('Never start it on your own initiative', meta['description'])
        self.assertIn('Codex Desktop only', meta['description'])

    def test_the_commands_are_the_ones_of_a_codex_bot_mode_project(self):
        for required in ('roster.py --project <root> links', 'requests.py --project <root> pending',
                         'outbox.py --project <root> status', 'never with ' + chr(96) + '--heal' + chr(96), 'thread_id',
                         'up to 8 chats', 'timeoutMs: 0'):
            with self.subTest(required=required):
                self.assertIn(required, self.text)
        self.assertNotIn('python .bot-mode/roster.py links', self.text)

    def test_supervisor_files_are_read_only_where_they_exist_and_a_stale_one_is_unknown(self):
        self.assertIn('only when this Manager runs in the Codex Bot Mode checkout that holds them', self.text)
        self.assertIn('older than three times its ' + chr(96) + 'interval_seconds' + chr(96) + ' is **UNKNOWN**', self.text)
        self.assertIn('Never describe these files as part of the project', self.text)

    def test_the_idle_pause_has_a_definition_a_counter_and_a_pause_call(self):
        for required in ('An **empty wake-up**', 'no source came back UNKNOWN', 'Empty wake-ups in a row: N', 'all fields',
                         'status ' + chr(96) + 'PAUSED' + chr(96), 'one message'):
            with self.subTest(required=required):
                self.assertIn(required, self.text)

    def test_a_wake_up_ends_with_the_heartbeat_block_and_notifications_stay_out_of_the_prompt(self):
        for required in ('exactly one heartbeat block', 'DONT_NOTIFY', 'A quiet wake-up is still a turn of this chat',
                         'Do not write notification preferences into the prompt', 'failed_runs_only'):
            with self.subTest(required=required):
                self.assertIn(required, self.text)

    def test_the_status_exit_code_and_the_pause_are_in_the_text_and_in_the_template(self):
        self.assertIn('exits with code 5 when something needs attention, so read the JSON', self.text)
        template = self.text.split('Prompt template')[1].split('Never put in the prompt')[0]
        self.assertIn('After two empty wake-ups in a row pause this heartbeat', template)

    def test_cost_consent_and_the_interval_in_words(self):
        for required in ('up to 72 wake-ups a day', 'Never show an RRULE string', 'Never set or change a model',
                         'Do not build a replacement scheduler'):
            with self.subTest(required=required):
                self.assertIn(required, self.text)
        self.assertNotIn('FREQ=', self.text)

    def test_no_private_data_no_thread_id_and_no_bulgarian_text(self):
        self.assertIsNone(UUID.search(self.text))
        self.assertIsNone(CYRILLIC.search(self.text))
        for private in PRIVATE_TEXT:
            with self.subTest(private=private):
                self.assertNotIn(private, self.text)


class PluginTests(unittest.TestCase):
    def test_the_built_plugin_has_the_skill_the_version_and_no_private_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_plugin.build(Path(tmp) / 'codex-bot-mode')
            meta = json.loads((out / '.codex-plugin' / 'plugin.json').read_text(encoding='utf-8'))
            self.assertEqual(meta['version'], '0.1.6')
            self.assertIn('manager-heartbeat', build_plugin.SKILLS)
            built = out / 'skills' / 'manager-heartbeat' / 'SKILL.md'
            self.assertEqual(built.read_bytes(), SKILL.read_bytes())
            self.assertIn('manager-heartbeat', (out / 'README.md').read_text(encoding='utf-8'))
            text = built.read_text(encoding='utf-8')
            self.assertIsNone(UUID.search(text))
            self.assertIsNone(CYRILLIC.search(text))

    def test_the_skill_is_in_the_public_export_list(self):
        export = ROOT / 'scripts' / 'export_public.py'
        if not export.exists():  # the public repository has no exporter
            self.skipTest('no exporter in this checkout')
        self.assertIn("'.agents/skills/manager-heartbeat'", export.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
