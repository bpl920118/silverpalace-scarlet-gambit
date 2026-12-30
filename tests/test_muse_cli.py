import io
import json
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import scorer
import muse_cli


class TestSSOTAndMuseCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_path = str(pathlib.Path(self.tmp.name) / "run_state.json")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv: list[str]) -> str:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = muse_cli.main(["--state", self.state_path] + argv)
        self.assertEqual(rc, 0)
        return buf.getvalue().strip()

    # 1. SSOT: 奇巧之冠 +31 傳聞 & 威懾 in seals
    def test_qiqiao_and_weishe_ssot(self):
        cards = [scorer.parse_card(x) for x in ["AR", "9F", "7S", "5M", "3R"]]
        res = scorer.score_hand(cards, "散證", 1, ["奇巧之冠"], discards_left=0)
        self.assertTrue(res["confirmed"])
        self.assertEqual(res["warnings"], [])
        # base 10 + (11+9+7+5+3=35) + 5*31(155) = 200, mult=1 -> 200
        self.assertEqual(res["score"], 200)

        items = json.loads((REPO / "data" / "items.json").read_text(encoding="utf-8"))
        self.assertFalse(any(x["name"] == "威懾" for x in items["informants"]))
        self.assertTrue(any(x["name"] == "威懾" and x["price"] == 5 for x in items["seals"]))

    # 2. Name normalization & unknown item warning
    def test_name_normalization_and_unknown_warn(self):
        self.assertEqual(muse_cli.normalize_name("双射之冠"), "雙射之冠")
        self.assertEqual(muse_cli.normalize_name("街尾"), "銜尾之冠")
        self.assertEqual(muse_cli.normalize_name("好细"), "奸細")
        buf = io.StringIO()
        with redirect_stdout(buf):
            muse_cli.normalize_name("不存在的神秘卡")
        self.assertIn("WARN: UNKNOWN_ITEM 不存在的神秘卡", buf.getvalue())

    # 3. hand: lethal priority
    def test_hand_lethal_priority(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        out = self.run_cli(["hand", "--cards", "AR KR QR 10R 9R 2M 3S 4F", "--need", "400", "--plays", "4", "--disc", "3"])
        self.assertIn("ACTION: PLAY [1, 2, 3, 4, 5]", out)
        self.assertIn("同族", out)

    # 4. hand: 最後一戰 2-play scheduling
    def test_hand_last_stand_two_play(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        self.run_cli(["update", "--buy-knower", "最後一戰:9"])
        # Two disjoint pairs: KK (100) + AA (104*3=312) = 412 >= 350, whereas single best is < 350
        out = self.run_cli(["hand", "--cards", "AR AF KR KF 2M 4S 6R 8F", "--need", "350", "--plays", "2", "--disc", "0"])
        self.assertIn("ACTION: PLAY", out)

    # 5. hand: pair + junk singleton filtering (pads up to 5 cards, avoids K/Q with 加冕)
    def test_hand_pair_junk_filter(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        self.run_cli(["update", "--buy-knower", "加冕:8"])
        # Pair of 8s (pos 1,2), junk singletons 2M(3), 3S(4), 4F(5), and KM(6), QM(7)
        # Need=120, plays=2 -> pace=60, pair 88 gives (30+16)*2=92 >= 0.85*60 -> PLAY padded with 2M,3S,4F (pos 3,4,5), avoiding KM/QM
        out = self.run_cli(["hand", "--cards", "8R 8F 2M 3S 4F KM QM 10S", "--need", "120", "--plays", "2", "--disc", "2"])
        self.assertIn("ACTION: PLAY [1, 2, 3, 4, 5]", out)

    # 6. hand: 窮途之冠 / 苦修 discard reserve & plays==1 emergency override
    def test_hand_discard_reserve_and_emergency(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        self.run_cli(["update", "--buy-knower", "窮途之冠:5"])
        # With disc=2 and plays=2, 窮途之冠 reserves 2 discards -> must PLAY, not DISCARD
        out_res = self.run_cli(["hand", "--cards", "2R 4F 6S 8M 10R 3F 5S 7M", "--need", "5000", "--plays", "2", "--disc", "2"])
        self.assertIn("ACTION: PLAY", out_res)
        # Emergency: plays=1 overrides reserve -> DISCARD
        out_emg = self.run_cli(["hand", "--cards", "2R 4F 6S 8M 10R 3F 5S 7M", "--need", "5000", "--plays", "1", "--disc", "2"])
        self.assertIn("ACTION: DISCARD", out_emg)

    # 7. shop: 2-lager cap blocks 3rd-5th lager types
    def test_shop_two_lager_cap(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        self.run_cli(["update", "--buy-lager", "雙料拉格"])
        self.run_cli(["update", "--buy-lager", "三花拉格"])
        # Now locked_lagers = [雙發, 三方]; 3rd/4th/5th lager types must be rejected
        out = self.run_cli(["shop", "--money", "12", "--round", "5", "--rerolls", "0", "--items", "同心拉格:3,煙熏拉格:3,琥珀拉格:3,-"])
        self.assertNotIn("ACTION: BUY", out)

    # 8. shop: fated ban rejects non-core fated knower
    def test_shop_fated_ban(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        out = self.run_cli(["shop", "--money", "12", "--round", "4", "--rerolls", "0", "--items", "挑剔:4:宿命,-,-,-"])
        self.assertNotIn("ACTION: BUY", out)

    # 9. shop: 輻射 + 棄子之冠 conflict triggers SELL
    def test_shop_radiate_conflict_sell(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        self.run_cli(["update", "--buy-knower", "輻射:6"])
        self.run_cli(["update", "--buy-knower", "棄子之冠:3"])
        out = self.run_cli(["shop", "--money", "12", "--round", "5", "--rerolls", "0", "--items", "同心拉格:3,-,-,-"])
        self.assertIn("ACTION: SELL 2", out)

    # 10. shop: R13 final shop All-in swap
    def test_shop_r13_all_in_swap(self):
        self.run_cli(["init", "--diff", "VIII", "--slots", "5", "--money", "15", "--rounds", "14"])
        for k in ["挑剔:4", "特權:4", "奇巧之冠:4", "偶合之冠:4", "窮途之冠:5"]:
            self.run_cli(["update", "--buy-knower", k])
        # Full 5/5 slots, money=6, R13 reserve=0, selling 挑剔(paid=4 -> refund 2) gives 8 >= 8 to buy 加冕
        out = self.run_cli(["shop", "--money", "6", "--round", "13", "--rerolls", "0", "--items", "加冕:8,-,-,-"])
        self.assertIn("ACTION: SWAP 1 1", out)
        self.assertIn("ORDER_HINT:", out)


if __name__ == "__main__":
    unittest.main()
