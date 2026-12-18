"""Run: python -m unittest test_travel_toolbox"""

import unittest

from app_travel_toolbox import error_details, run_exchange
from travel_toolbox_server import create_packing_list, estimate_budget, find_destinations


class TravelToolboxTests(unittest.TestCase):
    def test_search_does_not_exceed_budget_when_no_matches(self):
        result = find_destinations("beach", 40)
        self.assertEqual(result["destinations"], [])
        self.assertEqual(result["count"], 0)
        result = find_destinations("beach", 45)
        self.assertEqual([item["name"] for item in result["destinations"]], ["Phuket"])

    def test_budget_scales_and_breakdown_balances(self):
        result = estimate_budget(" bali ", 7, 2)
        self.assertEqual(result["total"], 840)
        self.assertEqual(sum(result["breakdown"].values()), result["total"])
        with self.assertRaisesRegex(ValueError, "Unknown destination"):
            estimate_budget("Unknown city", 7)

    def test_packing_covers_style_climate_and_long_trips(self):
        short = create_packing_list("beach", "warm", 3)
        long = create_packing_list("adventure", "rainy", 14)
        self.assertEqual(short["clothing_sets"], 3)
        self.assertIn("Swimwear", short["style_items"])
        self.assertIn("Hiking shoes", long["style_items"])
        self.assertIn("Rain jacket", long["climate_items"])
        self.assertEqual(long["clothing_sets"], 7)
        self.assertIn("laundry", long["laundry_note"])

    def test_real_mcp_discovery_calls_and_validation(self):
        tools = run_exchange()["tools"]
        self.assertEqual(
            {tool["name"] for tool in tools},
            {"find_destinations", "estimate_budget", "create_packing_list"},
        )
        for name, arguments in [
            ("find_destinations", {"style": "beach", "max_daily_usd": 80}),
            ("estimate_budget", {"destination": "Bali", "days": 7}),
            ("create_packing_list", {"style": "culture", "climate": "cold", "days": 3}),
        ]:
            with self.subTest(tool=name):
                self.assertTrue(run_exchange(name, arguments)["content"])
        with self.assertRaises(ExceptionGroup) as raised:
            run_exchange("estimate_budget", {"destination": "Bali", "days": 0})
        self.assertIn("days", error_details(raised.exception))
        self.assertIn("greater than or equal to 1", error_details(raised.exception))


if __name__ == "__main__":
    unittest.main()
