"""Heart & sleep cards: missing / zero readings are gaps, not values (heart_series)."""
import unittest
from datetime import date, timedelta

import server

TODAY = date(2026, 12, 1)


def d(n):
    """n days before TODAY."""
    return (TODAY - timedelta(days=n)).isoformat()


def night(hrv=None, rhr=None, sleep=None, score=None):
    rec = {}
    if hrv is not None:
        rec["hrv"] = {"value": hrv, "source": "Oura API"}
    if rhr is not None:
        rec["resting_hr"] = {"value": rhr, "source": "Oura API"}
    if sleep is not None:
        rec["sleep"] = {"asleep_hours": sleep, "source": "Oura API"}
    if score is not None:
        rec["sleep_score"] = {"value": score, "source": "Oura API"}
    return rec


def run(store, days=90):
    return server.heart_series(days, store=store, today=TODAY)


class ZeroNightsAreGaps(unittest.TestCase):
    def test_zero_tiny_and_null_sleep_are_missing_not_values(self):
        store = {d(n): night(sleep=7.0, score=80) for n in range(1, 31)}
        store[d(3)] = night(sleep=0, score=0)          # ring not worn
        store[d(4)] = night(sleep=0.4, score=12)       # under an hour
        store[d(5)] = {"sleep": {"asleep_hours": None}}
        s = run(store)["sleep"]
        by_t = {p["t"]: p["v"] for p in s["series"]}
        self.assertIsNone(by_t[d(3)])
        self.assertIsNone(by_t[d(4)])
        self.assertIsNone(by_t[d(5)])
        self.assertEqual(s["avg30"], 7.0)                 # not dragged down by the zeros
        self.assertEqual((s["n30"], s["missing30"]), (27, 3))

    def test_sleep_score_left_out_on_nights_without_valid_sleep(self):
        store = {d(1): night(sleep=7.5, score=84), d(2): night(sleep=0, score=0), d(3): night(sleep=0.2, score=10)}
        sc = run(store)["sleep_score"]
        self.assertEqual({p["t"]: p["v"] for p in sc["series"] if p["v"] is not None}, {d(1): 84})
        self.assertEqual(sc["avg30"], 84)

    def test_zero_hrv_and_resting_hr_are_gaps(self):
        store = {d(n): night(hrv=40, rhr=56) for n in range(1, 11)}
        store[d(2)] = night(hrv=0, rhr=0)
        out = run(store)
        self.assertEqual(out["hrv"]["avg30"], 40)
        self.assertEqual(out["resting_hr"]["avg30"], 56)
        self.assertEqual(out["hrv"]["missing30"], 1)
        self.assertIsNone({p["t"]: p["v"] for p in out["hrv"]["series"]}[d(2)])

    def test_missing_count_starts_at_the_first_reading(self):
        store = {d(n): night(hrv=40) for n in range(1, 11)}   # only 10 days of history
        self.assertEqual(run(store)["hrv"]["missing30"], 0)    # not "20 nights missing"


class SevenDayAverage(unittest.TestCase):
    def test_needs_four_valid_nights_in_the_window(self):
        # valid on d(0), d(2), d(4): three nights in the 7 days ending today → gap, not an average
        store = {d(0): night(hrv=30), d(2): night(hrv=40), d(4): night(hrv=50), d(1): night(hrv=0)}
        roll = {p["t"]: p["v"] for p in run(store, days=7)["hrv"]["roll7"]}
        self.assertIsNone(roll[d(0)])
        store[d(6)] = night(hrv=60)                         # fourth valid night → an average of the four
        roll = {p["t"]: p["v"] for p in run(store, days=7)["hrv"]["roll7"]}
        self.assertEqual(roll[d(0)], 45)

    def test_window_is_calendar_days_not_the_last_seven_readings(self):
        store = {d(n): night(hrv=40) for n in range(10, 20)}  # nothing in the last 9 days
        roll = {p["t"]: p["v"] for p in run(store, days=30)["hrv"]["roll7"]}
        self.assertIsNone(roll[d(0)])
        self.assertEqual(roll[d(10)], 40)


class NinetyDayBaseline(unittest.TestCase):
    def test_median_needs_sixty_valid_nights(self):
        store = {d(n): night(rhr=55 + (n % 3)) for n in range(1, 60)}       # 59 nights
        self.assertIsNone(run(store)["resting_hr"]["median90"])
        store[d(60)] = night(rhr=56)                                       # 60th
        out = run(store)["resting_hr"]
        self.assertEqual(out["n90"], 60)
        self.assertEqual(out["median90"], 56)

    def test_median_ignores_zeros_and_today(self):
        store = {d(n): night(hrv=30) for n in range(1, 61)}
        for n in range(61, 91):
            store[d(n)] = night(hrv=0)                    # zeros never count towards the 60
        store[d(0)] = night(hrv=99)                       # today is compared with the baseline, not in it
        out = run(store)["hrv"]
        self.assertEqual((out["n90"], out["median90"]), (60, 30))
        self.assertEqual(out["latest"], {"t": d(0), "v": 99})


if __name__ == "__main__":
    unittest.main()
