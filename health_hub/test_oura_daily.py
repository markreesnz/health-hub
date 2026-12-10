import unittest
from datetime import date, datetime
from unittest import mock

import server

OURA = {"source": "Oura API"}


def night(hrv=None, rhr=None, score=None, ready=None, hours=None, at="2026-12-03T07:15:00+13:00", source="Oura API"):
    d = {}
    if hrv is not None:
        d["hrv"] = {"value": hrv, "unit": "ms", "source": source, "synced_at": at}
    if rhr is not None:
        d["resting_hr"] = {"value": rhr, "unit": "count/min", "source": source, "synced_at": at}
    if score is not None:
        d["sleep_score"] = {"value": score, "source": source, "synced_at": at}
    if ready is not None:
        d["readiness_score"] = {"value": ready, "source": source, "synced_at": at}
    if hours is not None:
        d["sleep"] = {"asleep_hours": hours, "source": source, "synced_at": at}
    return d


class OuraDailyTests(unittest.TestCase):
    def test_rows_are_oura_only_ascending_with_nulls_for_gaps(self):
        m = {"2026-12-01": night(41, 52, 80, 78, 7.25, at="2026-12-01T07:10:00+13:00"),
             "2026-12-02": night(hrv=55, rhr=49, source="Health"),     # Apple-only night: SDNN, never shown
             "2026-12-03": {**night(38, 54, 71, 66, 6.5), "weight": {"value": 101, "source": "Withings"}}}
        r = server.oura_daily("2026-12-01", "2026-12-04", m)
        self.assertEqual([x["date"] for x in r["rows"]], ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"])
        first, apple, third, empty = r["rows"]
        self.assertEqual(first, {"date": "2026-12-01", "hrv_ms": 41, "hrv_metric": "rmssd", "resting_hr_bpm": 52,
                                 "resting_hr_definition": "lowest_sleeping_hr", "sleep_score": 80, "readiness": 78,
                                 "total_sleep_min": 435, "source": "oura", "updated_at": "2026-12-01T07:10:00+13:00"})
        for row in (apple, empty):                                       # nulls, never 0 or Apple values
            self.assertEqual([row[k] for k in ("hrv_ms", "resting_hr_bpm", "sleep_score", "readiness",
                                               "total_sleep_min", "updated_at")], [None] * 6)
        self.assertEqual(third["total_sleep_min"], 390)
        self.assertEqual((r["days"], r["days_with_data"], r["timezone"]), (4, 2, "Pacific/Auckland"))

    def test_partial_night_keeps_what_oura_has(self):
        r = server.oura_daily("2026-12-05", "2026-12-05", {"2026-12-05": night(ready=70)})
        row = r["rows"][0]
        self.assertEqual((row["readiness"], row["hrv_ms"], row["total_sleep_min"]), (70, None, None))

    def test_default_range_and_limits(self):
        r = server.oura_daily(metrics={}, today=date(2026, 12, 4))
        self.assertEqual((r["start_date"], r["end_date"], r["days"]), ("2026-11-05", "2026-12-04", 30))
        with self.assertRaises(ValueError):
            server.oura_daily("2026-12-05", "2026-12-01", {})
        with self.assertRaises(ValueError):
            server.oura_daily("2025-01-01", "2026-12-04", {})
        with self.assertRaises(ValueError):
            server.oura_daily("4 Dec", None, {})

    def test_sync_stamps_values_and_stores_average_sleeping_hr(self):
        store = {}
        sleep = [{"day": "2026-12-04", "total_sleep_duration": 25200, "average_hrv": 40, "lowest_heart_rate": 51,
                  "average_heart_rate": 57.34, "bedtime_start": "2026-12-03T22:30:00+13:00",
                  "bedtime_end": "2026-12-04T06:30:00+13:00"}]
        with mock.patch.object(server, "_oura_get", lambda path, params: sleep if path == "sleep" else []), \
                mock.patch.object(server, "_load_metrics_store", lambda: store), \
                mock.patch.object(server, "_save_metrics_store", lambda st: None), \
                mock.patch.object(server, "_oura_tokens_load", lambda: {}), \
                mock.patch.object(server, "_oura_tokens_save", lambda t: None), \
                mock.patch.object(server, "sync_oura_workouts", lambda days: 0), \
                mock.patch.object(server, "_nz_now", lambda: datetime(2026, 12, 4, 7, 5)):
            server.oura_sync(2)
        day = store["2026-12-04"]
        self.assertEqual(day["hrv"]["synced_at"], "2026-12-04T07:05:00")
        self.assertEqual(day["sleep_hr_avg"]["value"], 57.3)
        row = server.oura_daily("2026-12-04", "2026-12-04", store)["rows"][0]
        self.assertEqual((row["hrv_ms"], row["resting_hr_bpm"], row["total_sleep_min"], row["updated_at"]),
                         (40, 51, 420, "2026-12-04T07:05:00"))


if __name__ == "__main__":
    unittest.main()
