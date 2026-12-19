import os
import tempfile
import time
import unittest
from unittest import mock

import server


def grp(ts, kg=None, fat=None, cat=1):
    ms = []
    if kg is not None:
        ms.append({"type": 1, "value": int(kg * 1000), "unit": -3})
    if fat is not None:
        ms.append({"type": 6, "value": int(fat * 10), "unit": -1})
    return {"date": ts, "category": cat, "measures": ms}


# 2026-11-09 06:30 and 19:00 NZDT (UTC+13) → both the 9th locally, though 06:30 is the 8th in UTC
MORNING, EVENING = 1794159000, 1794204000


class DailyTests(unittest.TestCase):
    def test_lowest_weigh_in_of_the_local_day_wins(self):
        d = server.withings_daily([grp(EVENING, 101.9), grp(MORNING, 101.2, 24.5), grp(MORNING - 86400, 101.6)])
        self.assertEqual(d["2026-11-09"]["weight"], 101.2)
        self.assertEqual(d["2026-11-09"]["weight_time"], "06:30")
        self.assertEqual(d["2026-11-09"]["body_fat"], 24.5)
        self.assertEqual(d["2026-11-08"]["weight"], 101.6)

    def test_second_lower_weigh_in_replaces_the_first(self):
        # 106.74 at 06:30, then 106.5 ten minutes later: 106.5 counts, with its own time and body fat
        d = server.withings_daily([grp(MORNING, 106.74, 25.0), grp(MORNING + 600, 106.5, 24.8)])
        self.assertEqual(d["2026-11-09"]["weight"], 106.5)
        self.assertEqual(d["2026-11-09"]["weight_time"], "06:40")
        self.assertEqual(d["2026-11-09"]["body_fat"], 24.8)

    def test_lower_evening_reading_counts_and_body_fat_falls_back(self):
        d = server.withings_daily([grp(MORNING, 101.2, 24.5), grp(EVENING, 100.9)])
        self.assertEqual(d["2026-11-09"]["weight"], 100.9)
        self.assertEqual(d["2026-11-09"]["weight_time"], "19:00")
        self.assertEqual(d["2026-11-09"]["body_fat"], 24.5)     # evening had none, morning's kept

    def test_objectives_are_not_measurements(self):
        self.assertEqual(server.withings_daily([grp(MORNING, 95.0, cat=2)]), {})


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = {}
        p = lambda n: os.path.join(self.tmp.name, n)
        self.patches = [mock.patch.object(server, "WITHINGS_FILE", p("withings.json")),
                        mock.patch.object(server, "_load_metrics_store", lambda: self.store),
                        mock.patch.object(server, "_save_metrics_store", lambda st: None),
                        mock.patch.object(server.threading, "Thread", mock.MagicMock())]
        for x in self.patches:
            x.start()

    def tearDown(self):
        for x in self.patches:
            x.stop()
        self.tmp.cleanup()

    def test_setup_connect_refresh_and_sync(self):
        with self.assertRaises(ValueError):
            server.withings_save_creds("id", "secret", "http://insecure")
        st = server.withings_save_creds("id", "secret", "https://localhost/withings")
        self.assertIn("redirect_uri=https%3A%2F%2Flocalhost%2Fwithings", st["authorize_url"])
        self.assertIn("scope=user.metrics", st["authorize_url"])
        calls = []

        def post(url, params, token=None):
            calls.append((url, params.get("action"), params.get("grant_type"), token))
            if params.get("action") == "requesttoken":
                return {"access_token": "a2" if params["grant_type"] == "refresh_token" else "a1",
                        "refresh_token": "r2" if params["grant_type"] == "refresh_token" else "r1", "expires_in": 10800}
            return {"measuregrps": [grp(MORNING, 101.2, 24.5)], "more": 0}
        with mock.patch.object(server, "_withings_post", post):
            server.withings_exchange_code("https://localhost/withings?code=abc123&state=health-hub")
            self.assertEqual(calls[0][1:3], ("requesttoken", "authorization_code"))
            w = server._withings_load()
            w["expires_at"] = time.time() + 60                     # about to expire → refresh first
            server._withings_save(w)
            server.withings_sync(14)
        self.assertEqual(calls[1][2], "refresh_token")
        self.assertEqual(calls[2][3], "a2")                        # measures fetched with the new token
        self.assertEqual(server._withings_load()["refresh_token"], "r2")   # rotated refresh token kept
        self.assertEqual(self.store["2026-11-09"]["weight"], {"value": 101.2, "unit": "kg", "source": "Withings", "time": "06:30"})
        self.assertEqual(server.withings_status()["last_weight"], {"date": "2026-11-09", "kg": 101.2})

    def test_withings_weight_is_not_overwritten_by_apple(self):
        self.store["2026-11-09"] = {"weight": {"value": 101.2, "unit": "kg", "source": "Withings"}}
        payload = {"data": {"metrics": [{"name": "body_mass", "units": "kg",
                                         "data": [{"date": "2026-11-09 08:00:00 +1300", "qty": 103.0, "source": "Health"}]}]}}
        server.ingest_payload(payload)
        self.assertEqual(self.store["2026-11-09"]["weight"]["value"], 101.2)
        self.assertTrue(server._device_owned("weight", {"source": "Withings"}))
        self.assertFalse(server._device_owned("weight", {"source": "Health"}))


if __name__ == "__main__":
    unittest.main()


class BackgroundLoopTests(unittest.TestCase):
    def test_oura_syncs_every_15_minutes_without_home_assistant_and_queue_stays_off(self):
        st = {"ha": False}
        with mock.patch.object(server, "oura_status", lambda: {"connected": True}), \
                mock.patch.object(server, "oura_sync") as sync, \
                mock.patch.object(server, "apply_workouts") as queue:
            server.background_tick(st, now=10_000)
            server.background_tick(st, now=10_000 + 600)           # 10 minutes later: no sync
            server.background_tick(st, now=10_000 + 1000)          # over 15 minutes later: sync again
        self.assertEqual(sync.call_count, 2)
        queue.assert_not_called()

    def test_workouts_sent_via_home_assistant_are_ingested(self):
        st = {"ha": True, "last_oura": 10_000, "last_snap": server.date.today().isoformat()}
        states = [{"entity_id": "sensor.workout_inbox", "attributes": {"seq": 7, "raw": {"data": {"workouts": [{"name": "Cycling"}]}}}}]
        with mock.patch.object(server, "_ha_request", lambda *a, **k: states), \
                mock.patch.object(server, "accumulate_intraday"), mock.patch.object(server, "snapshot_behaviours"), \
                mock.patch.object(server, "push_ha_extras"), mock.patch.object(server, "apply_workouts") as queue, \
                mock.patch.object(server, "ingest_workouts", return_value=1) as ingest:
            server.background_tick(st, now=10_100)
            server.background_tick(st, now=10_120)                 # same seq: not ingested twice
        self.assertEqual(ingest.call_count, 1)
        queue.assert_not_called()


class LowestResyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = {}
        self.patches = [mock.patch.object(server, "WITHINGS_FILE", os.path.join(self.tmp.name, "withings.json")),
                        mock.patch.object(server, "_load_metrics_store", lambda: self.store),
                        mock.patch.object(server, "_save_metrics_store", lambda st: None)]
        for x in self.patches:
            x.start()

    def tearDown(self):
        for x in self.patches:
            x.stop()
        self.tmp.cleanup()

    def test_resync_runs_once_and_only_when_connected(self):
        self.assertIsNone(server.withings_lowest_resync())              # not connected: nothing
        server._withings_save({"client_id": "i", "client_secret": "s", "refresh_token": "r",
                               "access_token": "a", "expires_at": time.time() + 9999})
        self.store["2026-11-09"] = {"weight": {"value": 101.2, "unit": "kg", "source": "Withings", "time": "06:30"}}
        seen = []

        def post(url, params, token=None):
            seen.append(params["enddate"] - params["startdate"])
            return {"measuregrps": [grp(MORNING, 101.2), grp(MORNING + 900, 100.95)], "more": 0}
        with mock.patch.object(server, "_withings_post", post):
            self.assertIsNotNone(server.withings_lowest_resync())
            self.assertIsNone(server.withings_lowest_resync())          # marker set: no second pull
        self.assertEqual(seen, [365 * 86400])
        self.assertEqual(self.store["2026-11-09"]["weight"]["value"], 100.95)
        self.assertEqual(self.store["2026-11-09"]["weight"]["time"], "06:45")

    def test_partly_fetched_first_day_keeps_its_stored_weight(self):
        server._withings_save({"client_id": "i", "client_secret": "s", "refresh_token": "r",
                               "access_token": "a", "expires_at": time.time() + 9999})
        self.store["2026-11-09"] = {"weight": {"value": 100.5, "unit": "kg", "source": "Withings", "time": "06:00"}}

        def post(url, params, token=None):
            return {"measuregrps": [grp(EVENING, 101.9)], "more": 0}
        # window starts at 18:00 on the 9th, so only the evening reading was fetched
        with mock.patch.object(server, "_withings_post", post), \
                mock.patch.object(server.time, "time", lambda: EVENING - 3600 + 86400):
            server.withings_sync(1)
        self.assertEqual(self.store["2026-11-09"]["weight"]["value"], 100.5)


class AppleLowestTests(unittest.TestCase):
    def test_apple_health_keeps_the_lowest_of_the_day(self):
        store = {}
        pts = [{"date": "2026-11-09 06:30:00 +1300", "qty": 101.4, "source": "Health"},
               {"date": "2026-11-09 06:40:00 +1300", "qty": 101.1, "source": "Health"},
               {"date": "2026-11-09 19:00:00 +1300", "qty": 101.8, "source": "Health"}]
        with mock.patch.object(server, "_load_metrics_store", lambda: store), \
                mock.patch.object(server, "_save_metrics_store", lambda st: None), \
                mock.patch.object(server, "_weight_plausible", lambda *a, **k: True), \
                mock.patch.object(server, "ingest_workouts", lambda w: 0):
            server.ingest_payload({"data": {"metrics": [{"name": "weight_body_mass", "units": "kg", "data": pts}]}})
        self.assertEqual(store["2026-11-09"]["weight"]["value"], 101.1)
