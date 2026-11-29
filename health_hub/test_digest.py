import unittest
from datetime import date

import digest


def oc(key, label, unit, yes, no, effect, n=5):
    return {"key": key, "label": label, "unit": unit, "yes": yes, "no": no, "effect": effect,
            "n_yes": n, "n_no": n, "enough": True}


FS = {"exposures": [
    {"key": "drinks", "label": "Drinks", "enough": True, "outcomes": [
        oc("sleep_score", "Sleep score", "", 74, 82, -0.9), oc("hrv", "HRV", "ms", 28, 30, -0.1)]},
    {"key": "high_carb", "label": "Carbs over target", "enough": True, "outcomes": [
        oc("sleep_score", "Sleep score", "", 70, 82, -1.5)]},
    {"key": "late_meal", "label": "Ate within 3 h of bed", "enough": True, "outcomes": [
        oc("deep", "Deep sleep", "h", 0.9, 1.3, -0.6)]},
    {"key": "processed", "label": "Processed", "enough": False, "outcomes": [
        oc("hrv", "HRV", "ms", 20, 35, -2.0)]},
]}


class FoodSleepLinesTests(unittest.TestCase):
    def test_keeps_clear_links_biggest_first_and_skips_carbs_small_and_thin(self):
        lines = digest.food_sleep_lines(FS)
        self.assertEqual([x["exposure"] for x in lines], ["Drinks", "Ate within 3 h of bed"])
        self.assertIn("sleep score 74 vs 82 without (worse; 5 vs 5 nights)", lines[0]["text"])
        self.assertIn("0.9 h vs 1.3 h", lines[1]["text"])

    def test_section_renders_with_and_without_links(self):
        e = {"week_cost": 10, "week_kwh": 50, "night_pct": 40}
        m = {"accounts": [], "week_in": 0, "week_out": 0, "txn_count": 0, "top_spends": []}
        html = digest.build_html(date(2026, 12, 7), [], {}, dict(e), m, {"links": digest.food_sleep_lines(FS)})
        self.assertIn("Food &amp; drink vs sleep", html)
        self.assertIn("Drinks: sleep score", html)
        self.assertIn("No clear links yet", digest.build_html(date(2026, 12, 7), [], {}, dict(e), m, None))


if __name__ == "__main__":
    unittest.main()
