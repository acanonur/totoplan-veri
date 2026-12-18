import unittest
from datetime import datetime, timedelta, timezone

from totoplan_data import schedule
from totoplan_data.timeutil import iso_z

CLOSE = datetime(2026, 12, 18, 16, 55, tzinfo=timezone.utc)


def state(last, closes=(CLOSE,)):
    return {"last_publish_at": iso_z(last) if last else None, "closes": [iso_z(c) for c in closes]}


class ScheduleTest(unittest.TestCase):
    def test_hot_window_is_fifteen_minutes(self):
        now = CLOSE - timedelta(hours=30)
        self.assertEqual(schedule.interval_seconds(now, [CLOSE]), 900)
        self.assertEqual(schedule.interval_seconds(CLOSE + timedelta(hours=2), [CLOSE]), 900)

    def test_cold_is_two_hours(self):
        self.assertEqual(schedule.interval_seconds(CLOSE - timedelta(hours=40), [CLOSE]), 7200)
        self.assertEqual(schedule.interval_seconds(CLOSE + timedelta(hours=4), [CLOSE]), 7200)
        self.assertEqual(schedule.interval_seconds(CLOSE, []), 7200)

    def test_skip_when_last_publish_is_recent(self):
        now = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
        ok, why, iv = schedule.should_run(now, state(now - timedelta(minutes=10)))
        self.assertFalse(ok)
        self.assertEqual(iv, 900)

    def test_runs_when_interval_is_due_with_two_minutes_slack(self):
        now = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
        ok, _, _ = schedule.should_run(now, state(now - timedelta(minutes=13)))
        self.assertTrue(ok)
        ok, _, _ = schedule.should_run(now, state(now - timedelta(minutes=12)))
        self.assertFalse(ok)

    def test_cold_period_waits_two_hours(self):
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        ok, _, iv = schedule.should_run(now, state(now - timedelta(minutes=30)))
        self.assertFalse(ok)
        self.assertEqual(iv, 7200)
        ok, _, _ = schedule.should_run(now, state(now - timedelta(minutes=119)))
        self.assertTrue(ok)

    def test_force_and_first_run(self):
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(schedule.should_run(now, state(now), force=True)[0])
        self.assertTrue(schedule.should_run(now, state(None))[0])

    def test_daily_run_after_0700_utc(self):
        now = datetime(2026, 12, 15, 7, 7, tzinfo=timezone.utc)
        ok, why, _ = schedule.should_run(now, state(now - timedelta(minutes=20), closes=[]))
        self.assertTrue(ok)
        self.assertEqual(why, "daily run")
        # Already ran after 07:00 today: no second forced run.
        ok, _, _ = schedule.should_run(now + timedelta(minutes=15),
                                       state(now - timedelta(minutes=1), closes=[]))
        self.assertFalse(ok)

    def test_odds_due_every_three_hours_or_twelve_when_quota_is_low(self):
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(schedule.odds_due(now, None))
        self.assertFalse(schedule.odds_due(now, iso_z(now - timedelta(hours=2))))
        self.assertTrue(schedule.odds_due(now, iso_z(now - timedelta(hours=3))))
        self.assertFalse(schedule.odds_due(now, iso_z(now - timedelta(hours=5)), low_quota=True))
        self.assertTrue(schedule.odds_due(now, iso_z(now - timedelta(hours=12)), low_quota=True))


if __name__ == "__main__":
    unittest.main()
