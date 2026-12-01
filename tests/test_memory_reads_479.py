import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import isolation; isolation.isolate()  # noqa: E402,E401 (#310)
"""Read receipts of the memory and prepare commands (#479). Every case runs against both helper variants."""
import json
import unittest
from datetime import datetime, timedelta, timezone

from memory_variants import CatalogVariant, MemoryCases, RootVariant

MAX_RECEIPT_BYTES = 200


class ReadReceiptCases(MemoryCases):
    """Set-up for one helper variant. The variant mixin provides install() and the state folder."""

    def setUp(self):
        super().setUp()
        self.pending = self.state / 'pending'
        self.record = self.pending / 'reads.jsonl'

    def receipts(self):
        return [json.loads(line) for line in self.record.read_text(encoding='utf-8').splitlines()]

    def save(self):
        (self.project / 'result.json').write_text(json.dumps(self.result()), encoding='utf-8')
        self.assertEqual(self.run_helper('save', '--result-file', 'result.json').returncode, 0)

    def write_receipts(self, count):
        self.pending.mkdir(parents=True, exist_ok=True)
        moment = datetime.now(timezone.utc) - timedelta(days=1)
        lines = [json.dumps({'at': (moment + timedelta(seconds=number)).isoformat(timespec='seconds'), 'action': 'memory',
                             'current': 0, 'stale': number}) for number in range(count)]
        self.record.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def test_the_memory_command_appends_one_short_receipt_and_prints_what_it_printed_before(self):
        self.save()
        done = self.run_helper('memory')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), self.bot.memory_listing(self.bot.recall_all(self.project, 'project-manager')))
        (receipt,) = self.receipts()
        self.assertEqual(sorted(receipt), ['action', 'at', 'current', 'stale'])
        self.assertEqual((receipt['action'], receipt['current'], receipt['stale']), ('memory', 1, 0))
        self.assertLessEqual(len(self.record.read_bytes().splitlines()[0]), MAX_RECEIPT_BYTES)
        self.assertTrue(abs(datetime.fromisoformat(receipt['at']) - datetime.now(timezone.utc)) < timedelta(minutes=5))
        self.run_helper('memory')
        self.assertEqual(len(self.receipts()), 2)

    def test_a_receipt_holds_no_key_text_quote_or_path(self):
        self.save()
        self.run_helper('memory')
        raw = self.record.read_text(encoding='utf-8')
        for secret in ('release-check', 'smoke test', 'evidence.md', str(self.project)):
            self.assertNotIn(secret, raw)

    def test_a_memory_folder_without_lessons_still_records_the_read(self):
        self.assertEqual(self.run_helper('memory').returncode, 0)
        (receipt,) = self.receipts()
        self.assertEqual((receipt['current'], receipt['stale']), (0, 0))

    def test_stale_lessons_are_counted_as_stale(self):
        self.save()
        (self.project / 'evidence.md').write_text('Changed.', encoding='utf-8')
        self.run_helper('memory')
        (receipt,) = self.receipts()
        self.assertEqual((receipt['current'], receipt['stale']), (0, 1))

    def test_a_listing_that_fails_leaves_no_receipt_and_the_same_exit_code(self):
        self.save()
        episode = self.episodes()[0]
        episode.write_text('{ broken', encoding='utf-8')
        done = self.run_helper('memory')
        self.assertEqual(done.returncode, 1)
        self.assertFalse(self.record.exists())

    def test_a_receipt_that_cannot_be_written_changes_neither_the_output_nor_the_exit_code(self):
        self.save()
        expected = self.run_helper('memory')
        self.record.unlink()
        self.pending.rmdir()
        self.pending.write_text('a file where the folder should be', encoding='utf-8')
        done = self.run_helper('memory')
        self.assertEqual((done.returncode, done.stdout, done.stderr), (expected.returncode, expected.stdout, ''))

    def test_a_damaged_or_foreign_read_record_does_not_stop_the_read(self):
        self.save()
        self.pending.mkdir(parents=True, exist_ok=True)
        self.record.write_bytes(b'\xff\xfe\x00 not utf-8\n')
        expected = self.run_helper('memory')
        self.assertEqual((expected.returncode, expected.stderr), (0, ''))
        self.assertEqual(json.loads(expected.stdout)[0]['key'], 'release-check')

    def test_the_record_is_cut_to_the_cap_through_a_temporary_file_and_the_newest_receipts_stay(self):
        cap = self.bot.READS_CAP
        self.write_receipts(cap)
        self.run_helper('memory')
        receipts = self.receipts()
        self.assertEqual(len(receipts), cap)
        self.assertEqual([receipt['stale'] for receipt in receipts[:-1]], list(range(1, cap)))
        self.assertEqual(receipts[-1]['stale'], 0)
        self.assertEqual([path.name for path in self.pending.iterdir()], ['reads.jsonl'])

    def test_a_writer_lock_stops_the_cut_without_waiting_and_the_next_read_cuts(self):
        cap = self.bot.READS_CAP
        self.write_receipts(cap)
        (self.state / 'writer.lock').write_text('1', encoding='utf-8')
        done = self.run_helper('memory')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.receipts()), cap + 1)
        (self.state / 'writer.lock').unlink()
        self.run_helper('memory')
        self.assertEqual(len(self.receipts()), cap)

    def test_a_left_over_writer_lock_does_not_let_the_record_grow_past_twice_the_cap(self):
        cap = self.bot.READS_CAP
        self.write_receipts(2 * cap)
        (self.state / 'writer.lock').write_text('1', encoding='utf-8')
        self.assertEqual(self.run_helper('memory').returncode, 0)
        self.assertEqual(len(self.receipts()), cap)

    def test_a_record_without_a_final_new_line_does_not_glue_the_next_receipt(self):
        self.write_receipts(1)
        self.record.write_text(self.record.read_text(encoding='utf-8').rstrip('\n'), encoding='utf-8')
        self.run_helper('memory')
        self.assertEqual([receipt['action'] for receipt in self.receipts()], ['memory', 'memory'])

    def test_a_byte_that_is_not_utf8_spoils_only_its_line_when_the_record_is_cut(self):
        cap = self.bot.READS_CAP
        self.write_receipts(cap)
        self.record.write_bytes(b'\xff\xfe\x00 not utf-8\n' + self.record.read_bytes())
        self.run_helper('memory')
        lines = self.record.read_text(encoding='utf-8', errors='replace').splitlines()
        self.assertEqual(len(lines), cap)
        self.assertEqual(json.loads(lines[-1])['action'], 'memory')
        self.assertEqual(json.loads(lines[0])['stale'], 1)  # the damaged line and the oldest receipt were cut away

    def test_record_read_counts_the_lessons_it_is_given_and_reads_no_memory_itself(self):
        def refuse(*args):
            raise AssertionError('record_read must not read the lessons again')
        self.bot.recall_all, original = refuse, self.bot.recall_all
        self.addCleanup(setattr, self.bot, 'recall_all', original)
        self.bot.record_read(self.project, 'project-manager', 'memory',
                             [{'status': 'current'}, {'status': 'current'}, {'status': 'stale'}, {'status': 'profile-source'}])
        (receipt,) = self.receipts()
        self.assertEqual((receipt['current'], receipt['stale']), (2, 1))

    def test_the_read_record_is_not_a_result_file(self):
        self.run_helper('memory')
        self.assertEqual(list(self.pending.glob('*.json')), [])
        self.assertEqual(self.run_helper('memory').returncode, 0)


class CatalogReadReceiptTests(ReadReceiptCases, CatalogVariant, unittest.TestCase):
    def test_the_record_is_in_the_ignored_pending_folder_of_the_role_memory(self):
        self.run_helper('memory')
        self.assertEqual(self.record, self.project / 'agent' / 'memory' / 'pending' / 'reads.jsonl')
        self.assertTrue(self.record.is_file())


class RootReadReceiptTests(ReadReceiptCases, RootVariant, unittest.TestCase):
    def test_the_record_is_in_the_pending_folder_of_the_bot_in_bot_mode(self):
        self.run_helper('memory')
        self.assertEqual(self.record, self.project / '.bot-mode' / 'agents' / 'project-manager' / 'pending' / 'reads.jsonl')
        self.assertTrue(self.record.is_file())

    def test_the_prepare_command_records_its_read_and_prints_what_it_printed_before(self):
        self.save()
        done = self.run_helper('prepare', '--task', 'A task.')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, self.bot.build_prompt(self.project, 'project-manager', 'A task.') + '\n')
        (receipt,) = self.receipts()
        self.assertEqual((receipt['action'], receipt['current'], receipt['stale']), ('prepare', 1, 0))

    def test_a_prepare_that_fails_leaves_no_receipt(self):
        self.save()
        self.episodes()[0].write_text('{ broken', encoding='utf-8')
        done = self.run_helper('prepare', '--task', 'A task.')
        self.assertEqual(done.returncode, 1)
        self.assertFalse(self.record.exists())


if __name__ == '__main__':
    unittest.main()
