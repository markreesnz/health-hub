"""Weight from Home Assistant counts only when it was taken today (1.31.0)."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import server


def state(value, last_changed, **attrs):
    return {"entity_id": "hae.ha_weight_body_mass", "state": str(value),
            "attributes": {"unit_of_measurement": "kg", **attrs}, "last_changed": last_changed}


class HaWeightTests(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(server, "_weight_plausible", lambda *a, **k: True)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_reading_from_today_is_kept_with_its_time(self):
        now = datetime.now().astimezone().replace(hour=6, minute=12, second=0, microsecond=0)
        out = server.metrics_from_ha([state(106.5, now.isoformat())])
        self.assertEqual(out["weight"]["value"], 106.5)
        self.assertEqual(out["weight"]["time"], "06:12")

    def test_yesterdays_reading_still_on_the_sensor_is_not_todays_weight(self):
        y = (datetime.now().astimezone() - timedelta(days=1)).isoformat()
        self.assertNotIn("weight", server.metrics_from_ha([state(108.7, y)]))

    def test_sample_date_attribute_wins_over_last_changed(self):
        today = datetime.now().astimezone().isoformat()
        old = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d 06:30:00 +1300")
        self.assertNotIn("weight", server.metrics_from_ha([state(108.7, today, date=old)]))

    def test_no_time_at_all_is_not_kept(self):
        self.assertNotIn("weight", server.metrics_from_ha([state(108.7, None)]))


class CarriedWeightRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = [mock.patch.object(server, "METRICS_FILE", os.path.join(self.tmp.name, "metrics.json")),
                  mock.patch.object(server, "WEIGHT_ASIDE_FILE", os.path.join(self.tmp.name, "aside.json"))]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def test_untimed_ha_weights_are_set_aside_and_real_ones_kept(self):
        server._save_metrics_store({
            "2026-12-11": {"weight": {"value": 108.69, "source": "Withings", "time": "05:32"}},
            "2026-12-12": {"weight": {"value": 108.7, "source": "HA"}, "steps": {"value": 9000}},
            "2026-12-13": {"weight": {"value": 108.7, "source": "HA", "time": "06:01"}},
        })
        self.assertEqual(server.purge_carried_weights(), ["2026-12-12"])
        store = server._load_metrics_store()
        self.assertNotIn("weight", store["2026-12-12"])
        self.assertEqual(store["2026-12-12"]["steps"]["value"], 9000)
        self.assertEqual(store["2026-12-11"]["weight"]["value"], 108.69)
        self.assertEqual(store["2026-12-13"]["weight"]["value"], 108.7)
        with open(server.WEIGHT_ASIDE_FILE) as f:
            self.assertEqual(json.load(f)["2026-12-12"]["value"], 108.7)
        self.assertEqual(server.purge_carried_weights(), [])      # second boot changes nothing


if __name__ == "__main__":
    unittest.main()
