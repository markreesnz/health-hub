"""Saved foods and weekly weight (1.33.0)."""
import os
import tempfile
import unittest
from datetime import date
from unittest import mock

import server


class SavedFoodTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(server, "SAVED_FOODS_FILE", os.path.join(self.tmp.name, "saved.json"))
        self.p.start()
        server.save_food({"name": "Regal cold smoked salmon", "basis": "100g", "cal": 282, "protein": 20.1,
                          "fat": 22.4, "sodium_mg": 843, "nutrients": {"vitaminD": 11.0}, "notes": "Regal label"})
        server.save_food({"name": "Standard breakfast", "basis": "serving", "serving_label": "plate", "cal": 584,
                          "protein": 44.0, "fibre": 3.1, "fermented": 1, "plants": ["cabbage"]})
        server.save_food({"name": "Tío Pablo corn tortilla", "basis": "serving", "serving_g": 28, "cal": 50.6})

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_grams_on_a_100g_food(self):
        i = server.portion_saved_food("regal salmon", 150, "g")
        self.assertEqual((i["name"], i["cal"], i["sodium_mg"], i["grams"]), ("Regal cold smoked salmon (150 g)", 423.0, 1264.5, 150))
        self.assertAlmostEqual(i["nutrients"]["vitaminD"], 16.5)

    def test_servings_and_grams_on_a_serving_food(self):
        b = server.portion_saved_food("Standard breakfast", 1, "serving")
        self.assertEqual((b["name"], b["cal"], b["fermented"], b["plants"][0]["name"]), ("Standard breakfast (1 plate)", 584, 1, "cabbage"))
        t = server.portion_saved_food("tortilla", 3, "serving")
        self.assertEqual((t["cal"], t["grams"]), (151.8, 84))
        self.assertEqual(server.portion_saved_food("tortilla", 56, "g")["cal"], 101.2)
        with self.assertRaises(ValueError):
            server.portion_saved_food("Standard breakfast", 200, "g")      # no weight for a plate

    def test_bulk_save_checks_all_first(self):
        r = server.save_foods([{"name": "Kumara", "cal": 90, "fibre": 3.3}, {"name": "standard breakfast", "basis": "serving", "cal": 590}])
        self.assertEqual((r["added"], r["replaced"], r["count"]), (["Kumara"], ["standard breakfast"], 4))
        with self.assertRaises(ValueError):
            server.save_foods([{"name": "Avocado", "cal": 167}, {"name": "bad"}])
        self.assertEqual(server.saved_foods("avocado")["count"], 0)

    def test_lookup_replace_and_remove(self):
        with self.assertRaises(ValueError):
            server.portion_saved_food("chicken", 100, "g")
        r = server.save_food({"name": "standard breakfast", "basis": "serving", "cal": 590})
        self.assertEqual(r["replaced"]["cal"], 584)
        self.assertEqual(server.saved_foods("breakfast")["count"], 1)
        server.save_food({"name": "Standard breakfast"}, remove=True)
        self.assertEqual(server.saved_foods()["count"], 2)
        for bad in ({"name": "x"}, {"name": "x", "cal": -1}, {"name": "x", "cal": 1, "basis": "cup"}):
            with self.assertRaises(ValueError):
                server.save_food(bad)


class WeeklyWeightTests(unittest.TestCase):
    def test_week_averages_and_change(self):
        w = lambda v: {"weight": {"value": v, "unit": "kg", "source": "Withings", "time": "05:30"}}
        m = {"2026-12-08": w(107.7), "2026-12-11": w(108.7), "2026-12-15": w(107.0), "2026-12-17": w(106.9),
             "2026-12-19": w(106.5)}
        weeks = server.weekly_weights(3, today=date(2026, 12, 19), metrics=m)
        self.assertEqual([x["week_start"] for x in weeks], ["2026-11-30", "2026-12-07", "2026-12-14"])
        self.assertEqual((weeks[0]["avg_kg"], weeks[1]["avg_kg"], weeks[1]["weigh_ins"]), (None, 108.2, 2))
        self.assertEqual((weeks[2]["avg_kg"], weeks[2]["change_kg"], weeks[2]["complete"]), (106.8, -1.4, False))


if __name__ == "__main__":
    unittest.main()
