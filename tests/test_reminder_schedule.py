import unittest
from datetime import date, datetime, timedelta
from app.services.reminder_schedule import IST, scheduled_events


class ReminderScheduleTests(unittest.TestCase):
    def setUp(self):
        self.due = date(2026, 12, 1)
        self.early = datetime(2026, 11, 1, tzinfo=IST)

    def events(self, now, offsets=(-3, 0, 1), consent=None):
        return list(scheduled_events(self.due, offsets, "10:00", now, consent or self.early, self.early))

    def test_due_day(self):
        self.assertEqual(self.events(datetime(2026, 12, 1, 10, tzinfo=IST)), [self.due])

    def test_before_send_time(self):
        self.assertEqual(self.events(datetime(2026, 12, 1, 9, 59, tzinfo=IST)), [])

    def test_upcoming(self):
        self.assertEqual(self.events(datetime(2026, 11, 28, 10, tzinfo=IST)), [self.due-timedelta(days=3)])

    def test_catchup(self):
        self.assertEqual(self.events(datetime(2026, 12, 2, 10, tzinfo=IST), (0,)), [self.due])

    def test_no_old_backfill(self):
        self.assertEqual(self.events(datetime(2026, 12, 3, 10, tzinfo=IST), (0,)), [])

    def test_late_consent(self):
        now = datetime(2026, 12, 1, 11, tzinfo=IST)
        self.assertEqual(self.events(now, consent=now), [])
