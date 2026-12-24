import unittest

import hw


class SmiTest(unittest.TestCase):
    def test_reads_card_and_power(self):
        g = hw.parse_smi("NVIDIA GeForce RTX 5090 Laptop GPU, 16303, 1240, 175.00")
        self.assertEqual(g["gpu"], "RTX 5090 Laptop")
        self.assertEqual(g["vram_gib"], 15.9)
        self.assertEqual(g["vram_used_gib"], 1.2)
        self.assertEqual(g["watt"], 175)
        self.assertEqual(hw.parse_smi("NVIDIA GeForce X, 16303, 1240, 175.00, 621.47")["driver"], "621.47")

    def test_unknown_power_is_none_not_zero(self):
        self.assertIsNone(hw.parse_smi("NVIDIA GeForce X, 16303, 1240, [N/A]")["watt"])

    def test_no_card(self):
        for text in ("", "NVIDIA-SMI has failed", "a, b, c, d"):
            self.assertEqual(hw.parse_smi(text), {"gpu": None, "vram_gib": None, "vram_used_gib": None, "watt": None, "driver": None}, text)

    def test_first_card_wins(self):
        self.assertEqual(hw.parse_smi("A, 16303, 0, 100\nB, 8192, 0, 50")["vram_gib"], 15.9)


class LiveTest(unittest.TestCase):
    def test_this_pc(self):
        h = hw.read()
        self.assertGreater(h["ram_gib"], 1)
        self.assertGreaterEqual(h["ram_gib"], h["ram_used_gib"])
        self.assertIn("C:", h["disks"])
        self.assertGreater(h["disks"]["C:"]["total_gib"], h["disks"]["C:"]["free_gib"])


if __name__ == "__main__":
    unittest.main()
