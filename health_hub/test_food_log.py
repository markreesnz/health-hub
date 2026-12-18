"""Claude logging food straight into the hub with its own numbers, and the daily weight read."""
import os
import tempfile
import unittest
from datetime import date
from unittest import mock

import server

DAY = "2026-12-18"


def parse(desc):
    # the parser's own guess for macros must never replace the numbers Claude gave
    return [{"name": "x", "cal": 999, "protein": 1, "carbs": 1, "fat": 1, "fibre": 9.0, "grams": 50,
             "plants": [{"name": "cabbage", "kind": "plant"}], "fermented": 1, "nova": 3, "eir": 20,
             "sodium_mg": 999}]


class FoodLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(server, "FOOD_FILE", os.path.join(self.tmp.name, "food.json"))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_full_nutrient_panel_is_kept_and_totalled(self):
        panel = {"energy": 584, "protein": 46, "carbs": 18, "fat": 36, "fiber": 3.1, "sodium": 1400,
                 "vitaminD": 12.5, "iron": 3.2}
        r = server.add_food_items([{"name": "Standard breakfast", "nutrients": panel, "source": "claude",
                                    "notes": "staple: Standard breakfast", "plants": [], "fermented": 1}],
                                  "breakfast", DAY, at="07:30", entry_id="abcdef12")
        [i] = r["items"]
        self.assertEqual((i["cal"], i["protein"], i["fibre"], i["sodium_mg"]), (584, 46, 3.1, 1400))
        self.assertEqual((i["source"], i["at"], i["nutrients"]["vitaminD"]), ("claude", "07:30", 12.5))
        server.add_food_items([{"name": "Apple", "cal": 80, "protein": 0, "carbs": 20, "fat": 0, "fibre": 4,
                                "nutrients": {"iron": 0.2}}], "snack", DAY, at="10:00")
        t = server.get_food(DAY)["nutrient_totals"]
        self.assertEqual((t["fibre"], t["nutrients"]["iron"], t["items_with_nutrients"]), (7.1, 3.4, 2))
        self.assertEqual(server.get_food(DAY)["totals"]["cal"], 664)

    def test_flat_fields_beat_the_panel_and_bad_values_are_refused(self):
        r = server.add_food_items([{"name": "Tuna", "cal": 165, "nutrients": {"energy": 170}}], "lunch", DAY, at="12:00")
        self.assertEqual(r["items"][0]["cal"], 165)
        for bad in ({"energy": -1}, {"energy": True}, {"bad name": 1}, {"energy": "5"}):
            with self.assertRaises(ValueError):
                server.add_food_items([{"name": "X", "nutrients": bad}], "lunch", DAY, at="12:00")
        with self.assertRaises(ValueError):
            server.add_food_items([{"name": "X", "cal": 1, "source": "someone"}], "lunch", DAY, at="12:00")

    def test_retry_with_the_same_entry_lands_once(self):
        item = {"name": "Egg", "cal": 72, "source": "claude"}
        server.add_food_items([item], "breakfast", DAY, at="07:00", entry_id="abcdef12")
        r = server.add_food_items([item], "breakfast", DAY, at="07:00", entry_id="abcdef12")
        self.assertTrue(r["already_applied"])
        self.assertEqual(len(server.get_food(DAY)["items"]), 1)

    def test_enrich_fills_only_missing_zoe_inputs(self):
        [i] = server.enrich_food_items([{"name": "Sauerkraut", "grams": 40, "cal": 8, "protein": 0.4,
                                         "carbs": 1.2, "fat": 0, "fibre": 1.2, "sodium_mg": 260}], parse)
        self.assertEqual((i["cal"], i["fibre"], i["sodium_mg"], i["grams"]), (8, 1.2, 260, 40))
        self.assertEqual((i["fermented"], i["nova"], i["plants"][0]["name"]), (1, 3, "cabbage"))
        self.assertIn("processing", i)

    def test_enrich_skips_the_parser_when_inputs_are_given_and_survives_a_failed_parse(self):
        calls = []
        given = {"name": "Chicken thigh", "cal": 250, "plants": [], "fermented": 0, "nova": 1}
        self.assertEqual(server.enrich_food_items([given], lambda d: calls.append(d))[0]["cal"], 250)
        self.assertEqual(calls, [])

        def boom(d):
            raise RuntimeError("no key")
        [i] = server.enrich_food_items([{"name": "Salad", "cal": 50}], boom)
        self.assertNotIn("plants", i)                  # unknown, not "no plants"
        with self.assertRaises(ValueError):
            server.enrich_food_items([{"cal": 5}], parse)

    def test_zoe_scoring_reads_claude_items(self):
        server.add_food_items([{"name": "Kimchi", "cal": 20, "fibre": 30, "fermented": 3,
                                "plants": [{"name": "cabbage", "kind": "plant"}], "source": "claude"}],
                              "lunch", DAY, at="12:00")
        z = server.get_food(DAY)["zoe"]
        self.assertEqual((z["fibre"], z["ferments"]), (30, 3))


class FoodEditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(server, "FOOD_FILE", os.path.join(self.tmp.name, "food.json"))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_replace_keeps_place_meal_and_time_and_lands_once(self):
        day = "2026-12-19"
        server.add_food_items([{"name": "2 eggs, GF toast and chilli oil", "cal": 310, "source": "macrofactor"}], "breakfast", day, at="09:14")
        server.add_food_items([{"name": "Tuna", "cal": 396}], "lunch", day, at="11:55")
        store = server._load_food()
        store[day]["items"][0]["mf"] = "2 eggs gf toast"       # as the MacroFactor sync stores it
        server._save_food(store)
        old = server.get_food(day)["items"][0]["id"]
        new = [{"name": "Eggs, 2 large", "cal": 143, "protein": 12.6, "nutrients": {"iron": 1.8}, "source": "claude"},
               {"name": "Apostle chilli oil (10 g)", "cal": 69, "fat": 6.7, "source": "claude"}]
        r = server.replace_food_item(old, new, day, entry_id="abcdef12")
        names = [i["name"] for i in r["items"]]
        self.assertEqual(names, ["Eggs, 2 large", "Apostle chilli oil (10 g)", "Tuna"])
        self.assertEqual({(i["meal"], i["at"]) for i in r["items"][:2]}, {("breakfast", "09:14")})
        self.assertEqual(r["totals"]["cal"], 143 + 69 + 396)
        self.assertIn("2 eggs gf toast", server._load_food()[day]["mf_ignored"])
        again = server.replace_food_item(old, new, day, entry_id="abcdef12")
        self.assertTrue(again["already_applied"])
        self.assertEqual(len(again["items"]), 3)

    def test_replace_refuses_unknown_item_and_bad_items(self):
        server.add_food_items([{"name": "Tuna", "cal": 396}], "lunch", "2026-12-19", at="11:55")
        with self.assertRaises(ValueError):
            server.replace_food_item("nope", [{"name": "x", "cal": 1}], "2026-12-19")
        iid = server.get_food("2026-12-19")["items"][0]["id"]
        with self.assertRaises(ValueError):
            server.replace_food_item(iid, [], "2026-12-19")


class DryNightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = [mock.patch.object(server, "FOOD_FILE", os.path.join(self.tmp.name, "food.json")),
                  mock.patch.object(server, "BEHAV_FILE", os.path.join(self.tmp.name, "behaviours.json")),
                  mock.patch.object(server, "_sync_drink_toggle", lambda *a: None),
                  mock.patch.object(server, "_backup_behav_once", lambda: None)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def test_food_and_no_alcohol_is_a_dry_night(self):
        server.add_food_items([{"name": "Chicken thigh", "cal": 250, "source": "claude"}], "dinner", "2026-12-17", at="18:30")
        self.assertTrue(server.food_mark_dry("2026-12-17"))
        self.assertTrue(server._load_behav()["2026-12-17"]["dry_confirmed"])

    def test_wine_in_the_log_or_no_food_is_not(self):
        self.assertFalse(server.food_mark_dry("2026-12-16"))
        server.add_food_items([{"name": "Pinot noir 150 ml", "cal": 125}], "dinner", "2026-12-15", at="19:00")
        self.assertFalse(server.food_mark_dry("2026-12-15"))
        server.add_food_items([{"name": "Salad", "cal": 100}], "dinner", "2026-12-13", at="19:00")
        server.add_food_items([{"name": "Gin and tonic", "cal": 120}], "snack", "2026-12-14", at="00:30")
        self.assertFalse(server.food_mark_dry("2026-12-13"))     # after midnight counts for the evening


class WeightDailyTests(unittest.TestCase):
    def metrics(self):
        w = lambda v, src="Apple Health", t="06:40": {"weight": {"value": v, "unit": "kg", "source": src, "time": t}}
        return {"2026-12-15": w(106.98), "2026-12-16": w(106.99), "2026-12-17": w(106.69, "Withings", "06:35"),
                "2026-12-18": w(106.49), "2026-12-10": w(60.0)}   # 60 kg: someone else on the scale

    def test_rows_sources_trend_and_latest(self):
        r = server.weight_daily("2026-12-14", "2026-12-18", self.metrics(), date(2026, 12, 18))
        self.assertEqual([x["date"] for x in r["rows"]][0], "2026-12-14")
        self.assertEqual(r["rows"][0]["weight_kg"], None)
        self.assertEqual(r["rows"][0]["trend_kg"], None)
        self.assertEqual((r["rows"][3]["weight_kg"], r["rows"][3]["source"]), (106.69, "Withings"))
        self.assertEqual(r["latest"]["weight_kg"], 106.49)
        self.assertEqual(r["days_with_weight"], 4)
        self.assertTrue(106.49 < r["rows"][-1]["trend_kg"] < 106.99)

    def test_implausible_reading_is_dropped(self):
        r = server.weight_daily("2026-12-01", "2026-12-18", self.metrics(), date(2026, 12, 18))
        self.assertIsNone(next(x for x in r["rows"] if x["date"] == "2026-12-10")["weight_kg"])

    def test_limits(self):
        with self.assertRaises(ValueError):
            server.weight_daily("2026-12-18", "2026-12-01", {}, date(2026, 12, 18))
        with self.assertRaises(ValueError):
            server.weight_daily("2025-01-01", "2026-12-18", {}, date(2026, 12, 18))
        self.assertEqual(server.weight_daily(metrics={}, today=date(2026, 12, 18))["days"], 30)


if __name__ == "__main__":
    unittest.main()
