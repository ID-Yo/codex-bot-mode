import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import isolation; isolation.isolate()  # noqa: E402,E401 (#310)
"""Lessons must cite a task artifact, not a role profile (#472). Every case runs against both helper variants."""
import json
import unittest

from memory_variants import CATALOG_HELPER, ROOT, CatalogVariant, MemoryCases, RootVariant

COPIES_OF_THE_CATALOG_HELPER = (
    'packages/chief-of-staff-v1/scripts/bot_mode.py',
    'packages/development-team-v1/team/Development/developer/scripts/bot_mode.py',
    'packages/development-team-v1/team/Development/verifier/scripts/bot_mode.py',
    'packages/project-manager-v1/scripts/bot_mode.py',
    'team/Development/developer/scripts/bot_mode.py',
    'team/Development/verifier/scripts/bot_mode.py',
)
SHARED_SENTENCE = 'Always reply to whoever assigned the task.'
PROFILE_FILES = (('agent/BASE.md', True), ('agent/SOUL.md', True), ('agent/PROFILE.md', True), ('agent/PLAYBOOK.md', True),
                 ('agent/STATE.md', True), ('agent/agent.yaml', True), ('agent/base.md', True),
                 ('team/Dev/dev/agent/BASE.md', True), ('agents/project-manager/BASE.md', True),
                 ('agents/project-manager/agent.yaml', True), ('AGENTS.md', True), ('sub/dir/AGENTS.md', True), ('agents.md', True),
                 ('agent/memory/README.md', True), ('agent/memory/episodes/x.json', True),
                 ('agents/project-manager/memory/summary.md', True), ('team/Dev/dev/agent/memory/pending/r.json', True),
                 ('evidence.md', False), ('BASE.md', False), ('catalog/base/BASE.md', False), ('docs/agent/README.md', False),
                 ('docs/agents/notes.md', False), ('docs/memory/README.md', False), ('memory/README.md', False),
                 ('agent/notes.md', False), ('agent/work/BASE.md', False), ('agents/BASE.md', False), ('agents/x/y/BASE.md', False))


class ProfileSourceCases(MemoryCases):
    """Set-up for one helper variant. The variant mixin provides install() and profile_dir."""

    def write(self, relative, text):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def lesson(self, source, quote, key='a-lesson', text='Cite the evidence of the task.'):
        return {'key': key, 'text': text, 'source': source, 'quote': quote}

    def save(self, *lessons):
        (self.project / 'result.json').write_text(json.dumps({'answer': 'Checked.', 'lessons': list(lessons)}), encoding='utf-8')
        return self.run_helper('save', '--result-file', 'result.json')

    def listed(self):
        done = self.run_helper('memory')
        self.assertEqual(done.returncode, 0, done.stderr)
        return {lesson['key']: lesson for lesson in json.loads(done.stdout)}

    def refused(self, done, *findings):
        self.assertEqual((done.returncode, done.stdout), (3, ''), done.stderr)
        for finding in findings:
            self.assertIn(finding, done.stderr)
        self.assertIn('Cite a review comment, a PR, a report or a document written for the task', done.stderr)
        self.assertEqual(self.episodes(), [])

    def test_a_role_profile_file_is_refused_as_a_source(self):
        sources = ('BASE.md', 'SOUL.md', 'PROFILE.md', 'PLAYBOOK.md', 'STATE.md', 'agent.yaml', 'memory/README.md')
        for name in sources:
            with self.subTest(source=name):
                relative = f'{self.profile_dir}/{name}'
                if not (self.project / relative).exists():
                    self.write(relative, f'Boilerplate line of {name}.')
                quote = (self.project / relative).read_text(encoding='utf-8').splitlines()[0]
                done = self.save(self.lesson(relative, quote, text='Secret-free lesson text for the profile.'))
                self.refused(done, 'lesson 1 source is a role profile file')
                self.assertNotIn('Secret-free lesson text', done.stderr)
                self.assertNotIn(quote, done.stderr)
        self.write('AGENTS.md', 'Instructions of the workspace.')
        self.assertEqual(self.episodes(), [])
        self.refused(self.save(self.lesson('AGENTS.md', 'Instructions of the workspace.')), 'lesson 1 source is a role profile file')

    def test_a_task_report_in_the_reports_folder_next_to_the_profile_is_a_valid_source(self):
        # The report folder of #475: agent/reports/ for a role, agents/<bot ID>/reports/ for the flat layout.
        for number, name in enumerate(('REQ-1.md', 'REQ-1-2.md', 'BASE.md')):
            with self.subTest(report=name):
                relative = f'{self.profile_dir}/reports/{name}'
                self.write(relative, 'Report of the task.\nThe cache was stale after the rename.\n')
                done = self.save(self.lesson(relative, 'The cache was stale after the rename.', key=f'from-{number}'))
                self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.episodes()), 3)

    def test_other_memory_files_are_refused_as_sources_and_never_recalled_as_current(self):
        relative = f'{self.profile_dir}/memory/pending/r.json'
        self.write(relative, 'A pending result of an earlier run.')
        done = self.save(self.lesson(relative, 'A pending result of an earlier run.'))
        self.assertEqual((done.returncode, done.stdout), (self.memory_file_exit_code, ''), done.stderr)
        self.assertEqual(self.episodes(), [])

    def test_a_quote_that_is_a_line_of_a_role_profile_is_refused(self):
        self.write(f'{self.profile_dir}/PLAYBOOK.md', SHARED_SENTENCE + '\n')
        self.write('evidence.md', 'Review note. ' + SHARED_SENTENCE + ' More text.')
        done = self.save(self.lesson('evidence.md', SHARED_SENTENCE))
        self.refused(done, 'lesson 1 quote occurs verbatim in a role profile file')
        self.assertNotIn(SHARED_SENTENCE, done.stderr)

    def test_a_short_quote_of_a_task_document_is_saved_even_when_a_profile_contains_the_same_words(self):
        self.write(f'{self.profile_dir}/PLAYBOOK.md', 'Reply when the work is done, verified and has evidence. Save the main result.\n')
        for number, quote in enumerate(('done', 'verified', 'evidence', 'main', 'tests PASS', 'exit code 3', 'Save the main result.'), 1):
            with self.subTest(quote=quote):
                self.write('review.md', f'Review {number}: {quote} is what the reviewer wrote. Nothing else changed.')
                done = self.save(self.lesson('review.md', quote))
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_quote_rule_starts_at_the_minimum_length(self):
        sentence = 'Reply to whoever assigned the task.'
        self.write(f'{self.profile_dir}/PLAYBOOK.md', sentence + '\n')
        self.write('review.md', 'Review. ' + sentence)
        shortest = sentence[:self.bot.QUOTE_MIN_LENGTH]
        self.refused(self.save(self.lesson('review.md', shortest)), 'lesson 1 quote occurs verbatim in a role profile file',
                     f'Quotes of {self.bot.QUOTE_MIN_LENGTH} characters or more')
        self.assertEqual(self.save(self.lesson('review.md', shortest[:-1])).returncode, 0)

    def test_a_quote_in_the_agents_file_or_in_the_profile_of_a_participant_is_refused(self):
        self.write('evidence.md', 'Review note. ' + SHARED_SENTENCE)
        self.write('AGENTS.md', 'Rules. ' + SHARED_SENTENCE)
        self.refused(self.save(self.lesson('evidence.md', SHARED_SENTENCE)), 'lesson 1 quote occurs verbatim in a role profile file')
        (self.project / 'AGENTS.md').unlink()
        self.write('.bot-mode/roster.json', json.dumps({'participants': [{'bot': 'developer', 'workspace': 'team/Dev/developer'},
                                                                         {'bot': 'broken'}, 'not a participant']}))
        self.write('team/Dev/developer/agent/BASE.md', 'Shared rules. ' + SHARED_SENTENCE)
        self.refused(self.save(self.lesson('evidence.md', SHARED_SENTENCE)), 'lesson 1 quote occurs verbatim in a role profile file')

    def test_task_artifacts_and_files_that_only_share_a_name_are_accepted(self):
        sources = ('work/reports/review.md', 'catalog/base/BASE.md', 'BASE.md', 'docs/agent/README.md', 'docs/agents/notes.md',
                   'agent/work/BASE.md')
        for number, relative in enumerate(sources, 1):
            with self.subTest(source=relative):
                quote = f'Verdict {number} of the review: the change is safe to merge.'
                self.write(relative, quote)
                done = self.save(self.lesson(relative, quote))
                self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.episodes()), len(sources))

    def test_an_empty_lessons_list_is_still_saved_and_other_failures_keep_exit_code_one(self):
        done = self.save()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.episodes()), 1)
        missing = self.save(self.lesson('missing.md', 'Nothing.'))
        self.assertEqual(missing.returncode, 1)
        self.assertIn('Evidence file does not exist', missing.stderr)

    def test_one_profile_lesson_refuses_the_whole_result_and_names_it(self):
        done = self.save(self.lesson('evidence.md', self.source_text, key='good'),
                         self.lesson(f'{self.profile_dir}/PROFILE.md', '# Profile', key='bad'))
        self.refused(done, 'lesson 2 source is a role profile file')
        self.assertNotIn('lesson 1', done.stderr)

    def test_lessons_saved_before_the_rule_stay_and_memory_marks_them(self):
        playbook = self.project / self.profile_dir / 'PLAYBOOK.md'
        playbook.write_text('Boilerplate rule.\n', encoding='utf-8')
        old = {**self.lesson(f'{self.profile_dir}/PLAYBOOK.md', 'Boilerplate rule.', key='old-lesson', text='Saved before the rule.'),
               'source_sha256': self.bot.digest(playbook)}
        self.bot.write_episode(self.project, 'project-manager', 'Old answer.', [old])
        self.bot.save_result(self.project, 'project-manager', self.result())
        lessons = self.listed()
        self.assertEqual((lessons['old-lesson']['status'], lessons['old-lesson']['text']), ('profile-source', 'Saved before the rule.'))
        self.assertIn('role profile', lessons['old-lesson']['note'])
        self.assertEqual(lessons['release-check']['status'], 'current')
        summary = (self.state / 'summary.md').read_text(encoding='utf-8')
        self.assertIn('Saved before the rule. [episode](episodes/', summary)
        self.assertIn('[source is a role profile]', summary)
        self.assertEqual(len(self.episodes()), 2)
        playbook.write_text('Changed rule.\n', encoding='utf-8')
        self.assertEqual((self.listed()['old-lesson']['status'], self.listed()['old-lesson']['stale_reason']), ('stale', 'source changed'))

    def test_revalidate_leaves_profile_lessons_stale_and_rebinds_the_others(self):
        playbook = self.project / self.profile_dir / 'PLAYBOOK.md'
        playbook.write_text('Boilerplate rule.\n', encoding='utf-8')
        old = {**self.lesson(f'{self.profile_dir}/PLAYBOOK.md', 'Boilerplate rule.', key='old-lesson'), 'source_sha256': self.bot.digest(playbook)}
        self.bot.write_episode(self.project, 'project-manager', 'Old answer.', [old])
        self.write('other.md', 'Shared sentence from the task.')
        result = self.result()
        result['lessons'].append(self.lesson('other.md', 'Shared sentence from the task.', key='shared'))
        self.bot.save_result(self.project, 'project-manager', result)
        (self.project / 'evidence.md').write_text(self.source_text + ' Extra.', encoding='utf-8')
        self.write('other.md', 'Shared sentence from the task. Changed.')
        playbook.write_text('Boilerplate rule. Changed.\n', encoding='utf-8')
        self.write(f'{self.profile_dir}/STATE.md', 'Shared sentence from the task.\n')
        done = self.run_helper('revalidate')
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual(report['revalidated'], ['release-check'])
        self.assertEqual({item['key']: item['stale_reason'] for item in report['still_stale']},
                         {'old-lesson': 'source is a role profile file', 'shared': 'quote occurs verbatim in a role profile file'})

    def test_the_rule_by_folder_names(self):
        for relative, expected in PROFILE_FILES:
            with self.subTest(path=relative):
                self.assertEqual(self.bot.is_profile_file(self.project, self.project / relative), expected)


class CatalogHelperProfileSourceTests(ProfileSourceCases, CatalogVariant, unittest.TestCase):
    profile_dir = 'agent'
    memory_file_exit_code = 1  # source_path() has always refused learned memory as a source


class RootHelperProfileSourceTests(ProfileSourceCases, RootVariant, unittest.TestCase):
    profile_dir = 'agents/project-manager'
    memory_file_exit_code = 3


class CopiesTests(unittest.TestCase):
    def test_every_copy_of_the_catalog_helper_is_byte_identical(self):
        expected = CATALOG_HELPER.read_bytes()
        for relative in COPIES_OF_THE_CATALOG_HELPER:
            with self.subTest(copy=relative):
                if (ROOT / relative).exists():  # the public export holds only some of the copies
                    self.assertEqual((ROOT / relative).read_bytes(), expected)


if __name__ == '__main__':
    unittest.main()

