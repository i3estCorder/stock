import datetime as dt
import gzip
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))/'history'
        self.enterContext(patch.object(history, 'FOLDER', self.folder))
        self.snapshot = dict(complete=True, requested_session='2026-12-11', stocks=[dict(name='애플')])

    def test_round_trip_and_replacement(self):
        path = history.archive(self.snapshot)
        self.assertEqual(path, self.folder/'2026-12-11.json.gz')
        self.assertIn('애플', gzip.decompress(path.read_bytes()).decode('utf-8'))
        self.assertEqual(history.load(dt.date(2026, 12, 11)), self.snapshot)
        newer = dict(self.snapshot, stocks=[])
        self.assertEqual(history.archive(newer), path)
        self.assertEqual(history.load('2026-12-11'), newer)
        self.assertEqual(list(self.folder.iterdir()), [path])

    def test_ineligible(self):
        for snapshot in [None, {}, dict(complete=True), dict(self.snapshot, complete=False)]:
            self.assertIsNone(history.archive(snapshot))
        for value in [None, '20261211', '2026-02-29', '../2026-12-11', 42]:
            self.assertIsNone(history.ensure(dict(self.snapshot, requested_session=value)))
        self.assertFalse(self.folder.exists())
        self.assertEqual(history.summary(), dict(count=0, first=None, last=None, bytes=0))

    def test_ensure_and_summary(self):
        path = history.ensure(self.snapshot)
        self.assertIsNone(history.ensure(dict(self.snapshot, stocks=[])))
        self.assertEqual(history.load('2026-12-11'), self.snapshot)
        earlier = history.archive(dict(self.snapshot, requested_session='2026-12-10'))
        for name in ['2026-12-09.tmp', '2026-13-01.json.gz', 'test.json.gz', '20261212.json.gz']:
            (self.folder/name).touch()
        self.assertEqual(history.sessions(), [dt.date(2026, 12, 10), dt.date(2026, 12, 11)])
        self.assertEqual(history.summary(), dict(count=2, first='2026-12-10', last='2026-12-11',
                                                 bytes=path.stat().st_size+earlier.stat().st_size))

    def test_damaged_or_missing(self):
        self.assertIsNone(history.load('2026-12-11'))
        path = history.archive(self.snapshot)
        for content in [b'broken', gzip.compress(b'{'), gzip.compress(b'{}')[:-4]]:
            path.write_bytes(content)
            with self.assertRaisesRegex(ValueError, path.name):
                history.load('2026-12-11')

    def test_failed_write_preserves_previous_snapshot(self):
        path = history.archive(self.snapshot)
        with self.assertRaises(ValueError):
            history.archive(dict(self.snapshot, price=float('nan')))
        self.assertEqual(history.load('2026-12-11'), self.snapshot)
        self.assertEqual(list(self.folder.iterdir()), [path])
