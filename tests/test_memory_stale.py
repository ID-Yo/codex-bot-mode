import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import isolation; isolation.isolate()  # noqa: E402,E401 (#310)
import inspect
import json
import unittest

from memory_variants import CATALOG_HELPER, ROOT_HELPER, CatalogVariant, MemoryCases, RootVariant, load_helper

SHARED_FUNCTIONS = ('digest', 'write_text', 'write_json', 'writer_lock', 'is_known_non_secret', 'allowed_citations',
                    'looks_like_secret_value', 'secret_kinds', 'refuse_secrets', 'save_result', 'latest_lessons',
                    'stale_reason', 'recall', 'recall_all', 'memory_listing', 'write_episode', 'rebind_lesson',
                    'revalidate', 'refresh_summary', 'is_profile_file', 'profile_texts', 'profile_reason', 'refuse_profile_evidence',
                    'record_read')
SHARED_PATTERNS = ('AUTH_HEADER', 'URL_CREDENTIALS', 'ASSIGNMENT', 'EVIDENCE_HASH', 'PLACEHOLDER', 'UUID_VALUE',
                   'PATH_VALUE', 'VERSION_VALUE')


def code_of(function):
    """Function source without comment lines, so that a comment in one variant does not matter."""
    return [line for line in inspect.getsource(function).splitlines() if not line.strip().startswith('#')]


class HelperParityTests(unittest.TestCase):
    """The two helper variants keep the same memory logic, so that a fix cannot reach only one of them."""

    def test_shared_memory_functions_and_patterns_are_identical(self):
        catalog = load_helper(CATALOG_HELPER, 'parity_catalog')
        root = load_helper(ROOT_HELPER, 'parity_root')
        for name in SHARED_FUNCTIONS:
            with self.subTest(function=name):
                self.assertEqual(code_of(getattr(catalog, name)), code_of(getattr(root, name)))
        for name in SHARED_PATTERNS:
            with self.subTest(pattern=name):
                self.assertEqual(getattr(catalog, name).pattern, getattr(root, name).pattern)
        self.assertEqual([(kind, pattern.pattern) for kind, pattern in catalog.SECRET_PATTERNS],
                         [(kind, pattern.pattern) for kind, pattern in root.SECRET_PATTERNS])
        for name in ('PROFILE_FILES', 'SOURCE_IS_PROFILE', 'QUOTE_IS_IN_PROFILE', 'QUOTE_MIN_LENGTH', 'READS_FILE', 'READS_CAP'):
            with self.subTest(constant=name):
                self.assertEqual(getattr(catalog, name), getattr(root, name))


class StaleCases(MemoryCases):
    def save_two_lessons(self):
        (self.project / 'other.md').write_text('Every change needs a linked issue.', encoding='utf-8')
        result = self.result()
        result['lessons'].append({'key': 'issue-link', 'text': 'Link an issue first.', 'source': 'other.md',
                                  'quote': 'Every change needs a linked issue.'})
        self.bot.save_result(self.project, 'project-manager', result)

    def lessons_by_key(self):
        done = self.run_helper('memory')
        self.assertEqual(done.returncode, 0, done.stderr)
        return {lesson['key']: lesson for lesson in json.loads(done.stdout)}

    def test_changed_source_is_listed_as_stale_with_the_reason(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').write_text('Changed release rule.', encoding='utf-8')
        self.assertEqual(self.bot.recall(self.project, 'project-manager'), [])
        lesson = self.lessons_by_key()['release-check']
        self.assertEqual((lesson['status'], lesson['stale_reason']), ('stale', 'source changed'))

    def test_stale_lesson_shows_key_and_reason_only_unless_full_is_asked_for(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').write_text('Changed release rule.', encoding='utf-8')
        default = self.lessons_by_key()['release-check']
        self.assertEqual(sorted(default), ['episode', 'key', 'source', 'stale_reason', 'status'])
        self.assertNotIn('Run a smoke test before release.', self.run_helper('memory').stdout)
        full = {lesson['key']: lesson for lesson in json.loads(self.run_helper('memory', '--full').stdout)}['release-check']
        self.assertEqual(full['text'], 'Run a smoke test before release.')
        self.assertEqual(full['quote'], self.source_text)

    def test_help_describes_stale_lessons(self):
        done = self.run_helper('memory', '--help')
        self.assertIn('stale', done.stdout)
        self.assertIn('--full', done.stdout)

    def test_missing_source_is_listed_as_stale_with_the_reason(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').unlink()
        lesson = self.lessons_by_key()['release-check']
        self.assertEqual((lesson['status'], lesson['stale_reason']), ('stale', 'source missing'))

    def test_current_lesson_is_listed_as_current(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        lesson = self.lessons_by_key()['release-check']
        self.assertEqual(lesson['status'], 'current')
        self.assertNotIn('stale_reason', lesson)

    def test_summary_shows_stale_lessons_apart_from_current_ones(self):
        self.save_two_lessons()
        (self.project / 'evidence.md').write_text('Changed release rule.', encoding='utf-8')
        summary = self.state / 'summary.md'
        self.assertIn('Run a smoke test before release.', summary.read_text(encoding='utf-8'))
        self.lessons_by_key()
        text = summary.read_text(encoding='utf-8')
        current, _, stale = text.partition('## Stale lessons (not current)')
        self.assertIn('Total current lessons: 1.', current)
        self.assertIn('issue-link: Link an issue first.', current)
        self.assertNotIn('release-check', current)
        self.assertIn('release-check: source changed', stale)
        self.assertNotIn('Run a smoke test before release.', text)

    def test_memory_without_any_episode_writes_nothing(self):
        done = self.run_helper('memory')
        self.assertEqual(json.loads(done.stdout), [])
        self.assertFalse((self.state / 'summary.md').exists())

    def test_revalidate_binds_the_new_sha_as_a_new_episode_and_keeps_history(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        old_episode = self.episodes()[0]
        (self.project / 'evidence.md').write_text('Intro line.\n' + self.source_text + '\n', encoding='utf-8')
        done = self.run_helper('revalidate')
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual((report['revalidated'], report['still_stale']), (['release-check'], []))
        self.assertEqual(len(self.episodes()), 2)
        self.assertTrue(old_episode.exists())
        lesson = self.lessons_by_key()['release-check']
        self.assertEqual(lesson['status'], 'current')
        self.assertEqual(lesson['source_sha256'], self.bot.digest(self.project / 'evidence.md'))
        self.assertEqual(lesson['revalidated_from'], old_episode.name)
        self.assertEqual(lesson['episode'], report['run_id'] + '.json')
        self.assertIn('Total current lessons: 1.', (self.state / 'summary.md').read_text(encoding='utf-8'))

    def test_revalidate_keeps_a_lesson_stale_when_the_quote_is_gone(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').write_text('Changed release rule.', encoding='utf-8')
        report = json.loads(self.run_helper('revalidate').stdout)
        self.assertEqual(report['revalidated'], [])
        self.assertEqual(report['still_stale'], [{'key': 'release-check', 'stale_reason': 'quote no longer in source'}])
        self.assertIsNone(report['run_id'])
        self.assertEqual(len(self.episodes()), 1)

    def test_a_source_that_became_binary_does_not_block_the_other_lessons(self):
        self.save_two_lessons()
        (self.project / 'evidence.md').write_bytes(b'\\xff\\xfe\\x00binary')
        (self.project / 'other.md').write_text('Every change needs a linked issue. Extra.', encoding='utf-8')
        done = self.run_helper('revalidate')
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual(report['revalidated'], ['issue-link'])
        self.assertEqual(report['still_stale'], [{'key': 'release-check', 'stale_reason': 'quote no longer in source'}])
        lessons = self.lessons_by_key()
        self.assertEqual((lessons['issue-link']['status'], lessons['release-check']['status']), ('current', 'stale'))

    def test_revalidate_keeps_a_lesson_stale_when_the_source_is_missing(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').unlink()
        report = json.loads(self.run_helper('revalidate').stdout)
        self.assertEqual(report['still_stale'], [{'key': 'release-check', 'stale_reason': 'source missing'}])
        self.assertEqual(len(self.episodes()), 1)

    def test_revalidate_with_a_key_touches_only_that_lesson(self):
        self.save_two_lessons()
        (self.project / 'evidence.md').write_text(self.source_text + ' Extra.', encoding='utf-8')
        (self.project / 'other.md').write_text('Every change needs a linked issue. Extra.', encoding='utf-8')
        report = json.loads(self.run_helper('revalidate', '--key', 'issue-link').stdout)
        self.assertEqual(report['revalidated'], ['issue-link'])
        lessons = self.lessons_by_key()
        self.assertEqual((lessons['issue-link']['status'], lessons['release-check']['status']), ('current', 'stale'))

    def test_revalidate_rejects_an_unknown_or_current_key(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        for key in ('no-such-lesson', 'release-check'):
            with self.subTest(key=key):
                done = self.run_helper('revalidate', '--key', key)
                self.assertEqual(done.returncode, 1)
                self.assertTrue(done.stderr.startswith('bot-mode: '))
        self.assertEqual(len(self.episodes()), 1)

    def test_revalidate_does_not_rebind_a_credential_lesson(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        episode = self.episodes()[0]
        data = json.loads(episode.read_text(encoding='utf-8'))
        data['lessons'][0]['text'] = 'Use password = ' + 'Winter2024!' + ' for the box.'
        episode.write_text(json.dumps(data), encoding='utf-8')
        (self.project / 'evidence.md').write_text(self.source_text + ' Extra.', encoding='utf-8')
        report = json.loads(self.run_helper('revalidate').stdout)
        self.assertEqual(report['still_stale'], [{'key': 'release-check', 'stale_reason': 'refused: credential-looking text'}])
        self.assertEqual(len(self.episodes()), 1)

    def test_revalidate_respects_the_writer_lock(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').write_text(self.source_text + ' Extra.', encoding='utf-8')
        with self.bot.writer_lock(self.project, 'project-manager'):
            done = self.run_helper('revalidate')
        self.assertEqual(done.returncode, 1)
        self.assertIn('already has a writer', done.stderr)
        self.assertEqual(len(self.episodes()), 1)

    def test_a_rewritten_lesson_with_the_same_key_replaces_the_stale_one(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').write_text('Changed release rule.', encoding='utf-8')
        self.bot.save_result(self.project, 'project-manager', self.result(
            text='Follow the changed rule.', quote='Changed release rule.'))
        lessons = self.lessons_by_key()
        self.assertEqual((lessons['release-check']['status'], lessons['release-check']['text']),
                         ('current', 'Follow the changed rule.'))
        self.assertEqual(len(self.episodes()), 2)


class CatalogHelperStaleTests(StaleCases, CatalogVariant, unittest.TestCase):
    pass


class RootHelperStaleTests(StaleCases, RootVariant, unittest.TestCase):
    def test_prompt_lists_stale_lessons_as_not_current(self):
        self.bot.save_result(self.project, 'project-manager', self.result())
        (self.project / 'evidence.md').write_text('Changed release rule.', encoding='utf-8')
        prompt = self.bot.build_prompt(self.project, 'project-manager', 'Assess next steps.')
        self.assertIn('## Stale lessons (not current; revalidate or rewrite)', prompt)
        self.assertIn('source changed', prompt)
        self.assertNotIn('Run a smoke test before release.', prompt)


if __name__ == '__main__':
    unittest.main()
