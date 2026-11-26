from datetime import date, datetime
import unittest

from tools.commit_budget import count_commits


class CommitBudgetTests(unittest.TestCase):
    def test_uses_los_angeles_midnight_and_deduplicates_refs(self):
        before = int(datetime.fromisoformat("2026-11-26T07:59:59+00:00").timestamp())
        after = int(datetime.fromisoformat("2026-11-26T08:00:00+00:00").timestamp())
        log = f"old {before}\nfirst {after}\nfirst {after}\nsecond {after + 1}\n"
        self.assertEqual(count_commits(log, date(2026, 11, 26)), 2)
        self.assertEqual(count_commits(log, date(2026, 11, 25)), 1)

    def test_counts_the_third_commit_without_counting_another_day(self):
        now = int(datetime.fromisoformat("2026-11-26T10:00:00-08:00").timestamp())
        log = "\n".join(f"sha{i} {now + i}" for i in range(3))
        self.assertEqual(count_commits(log, date(2026, 11, 26)), 3)
        self.assertEqual(count_commits(log, date(2026, 11, 27)), 0)
        self.assertEqual(count_commits("", date(2026, 11, 26)), 0)


if __name__ == "__main__":
    unittest.main()
