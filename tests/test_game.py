import json
import os
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from game import (CHOICES, COLORS, DEFAULT_RULES, SETS, Game, RuleError, auto_hand, bot_step,
                  clean_rules, ends, full_set, is_double, tile)


def rigged(rules=None, hands=(), engine=12, boneyard=(), round_no=0, lay=None):
    g = Game("TEST", "p0", dict(rules or {}))
    for i in range(len(hands)):
        g.add_player("p%d" % i, "P%d" % i)
    g.start()
    g.round, g.engine = round_no, engine
    g.turn = g.turn_no = 0
    for p, h in zip(g.players, hands):
        p["hand"] = [tile(*t) for t in h]
    g.boneyard = [tile(*t) for t in boneyard]
    for ti, chain in (lay or {}).items():
        put(g, ti, *chain)
    g.begin_turn()
    return g


def put(g, ti, *tiles):
    """Lay a chain directly on a train."""
    for a, b in tiles:
        nodes = g.trains[ti]["nodes"]
        nodes.append({"tile": tile(a, b), "in": a, "out": b, "parent": len(nodes) - 1})


def targets(g):
    return {(ends(t), ti) for t, ti, _ in g.legal()}


class Rules(unittest.TestCase):
    def test_must_match_and_turn_order(self):
        g = rigged({}, [[(12, 3), (4, 5)], [(12, 1), (0, 1)]], boneyard=[(7, 7)])
        with self.assertRaises(RuleError):
            g.play(1, tile(12, 1), 1, -1)
        with self.assertRaises(RuleError):
            g.play(0, tile(4, 5), 0, -1)
        with self.assertRaises(RuleError):
            g.draw(0)                               # holds a playable tile
        g.play(0, tile(12, 3), 0, -1)
        self.assertEqual(g.turn, 1)

    def test_mexican_opening_modes(self):
        for mode, first_lap, second_lap, round2 in (
                ("start", True, True, True), ("lap", False, True, False),
                ("round2", False, False, True)):
            g = rigged({"mexicanOpens": mode}, [[(12, 3), (4, 5)], [(12, 1), (0, 1)]])
            self.assertEqual(g.mexican_open(), first_lap, mode)
            g.turn_no = 2
            self.assertEqual(g.mexican_open(), second_lap, mode)
            g.turn_no, g.round = 0, 1
            self.assertEqual(g.mexican_open(), round2, mode)

    def test_failed_draw_opens_train_and_own_play_closes_it(self):
        g = rigged({}, [[(1, 2), (4, 5)], [(12, 1), (0, 1)]], boneyard=[(12, 6), (3, 3)])
        g.draw(0)
        self.assertTrue(g.trains[0]["open"])
        self.assertEqual(g.turn, 1)
        self.assertIn(((1, 12), 0), targets(g))     # rival may now use train 0
        g.play(1, tile(12, 1), 1, -1)
        g.draw(0)
        g.play(0, tile(12, 6), 0, -1)
        self.assertFalse(g.trains[0]["open"])

    def test_double_must_be_covered_even_on_a_closed_train(self):
        g = rigged({}, [[(5, 5), (0, 1), (0, 2)], [(5, 7), (12, 1), (0, 3)]],
                   boneyard=[(8, 8), (3, 4)])
        put(g, 0, (12, 5))
        g.play(0, tile(5, 5), 0, 0)
        self.assertEqual(g.turn, 0)                 # owes another tile
        g.draw(0)
        self.assertEqual(g.turn, 1)
        self.assertEqual(targets(g), {((5, 7), 0)})
        g.play(1, tile(5, 7), 0, 1)
        self.assertEqual(g.doubles, [])

    def test_doubles_need_not_be_covered(self):
        g = rigged({"coverDoubles": False}, [[(5, 5), (6, 7)], [(12, 1), (0, 3)]],
                   lay={0: [(12, 5)], 2: [(12, 6)]})
        g.turn_no = 2
        g.play(0, tile(5, 5), 0, 0)
        self.assertEqual(targets(g), {((6, 7), 2)})

    def test_chain_doubles(self):
        for chain in (False, True):
            g = rigged({"chainDoubles": chain, "mexicanOpens": "start"},
                       [[(5, 5), (12, 12), (5, 1), (0, 1)], [(3, 4), (0, 3)]], engine=6,
                       lay={0: [(6, 5)], 2: [(6, 12)]})
            g.play(0, tile(5, 5), 0, 0)
            self.assertEqual(((12, 12), 2) in targets(g), chain)

    def test_splits(self):
        for mode, where in (("none", ()), ("mexican", (2,)), ("all", (0, 2))):
            for ti in (0, 2):                           # their own train, then the Mexican Train
                g = rigged({"splits": mode, "mexicanOpens": "start"}, [[(5, 9), (0, 1)], [(3, 4), (0, 3)]],
                           lay={ti: [(12, 5), (5, 5), (5, 8)]}, boneyard=[(1, 1)])
                self.assertEqual(targets(g), {((5, 9), ti)} if ti in where else set())
                if ti in where:
                    g.play(0, tile(5, 9), ti, 1)
                    self.assertEqual({v for _, v in g.open_ends(ti)}, {8, 9})   # two branches at most

    def test_rules_saved_before_splits_had_three_choices(self):
        for old, new in ((True, "none"), (False, "all")):
            self.assertEqual(clean_rules({"noSplits": old})["splits"], new)
            data = rigged({}, [[(0, 1)], [(0, 3)]]).to_dict()
            data = json.loads(json.dumps(dict(data, rules=dict(data["rules"], noSplits=old))))
            del data["rules"]["splits"]
            g = Game.from_dict(data)
            self.assertEqual(g.rules["splits"], new)
            self.assertNotIn("noSplits", g.rules)
            g.legal()

    def test_long_first_turn(self):
        g = rigged({"longFirstTurn": True}, [[(12, 3), (3, 4), (4, 9), (1, 1)], [(12, 1), (0, 1)]])
        g.play(0, tile(12, 3), 0, -1)
        self.assertEqual(g.turn, 0)
        self.assertTrue(g.can_pass(g.legal()))
        g.play(0, tile(3, 4), 0, 0)
        g.skip(0)
        self.assertEqual(g.turn, 1)
        self.assertFalse(g.trains[0]["open"])       # stopping early is not a pass

    def test_own_train_first(self):
        g = rigged({"ownTrainFirst": True, "mexicanOpens": "start"},
                   [[(12, 3), (0, 1)], [(12, 1), (0, 3)]])
        self.assertEqual(targets(g), {((3, 12), 0)})

    def test_finish_on_double(self):
        for allowed in (True, False):
            g = rigged({"finishOnDouble": allowed}, [[(12, 5), (5, 5)], [(1, 2), (0, 0)]],
                       boneyard=[(8, 9), (5, 6)])
            put(g, 0, (12, 5))
            g.players[0]["hand"] = [tile(5, 5)]
            g.play(0, tile(5, 5), 0, 0)
            self.assertEqual(g.status, "roundEnd" if allowed else "playing")
            if not allowed:
                g.draw(0)
                g.play(0, tile(5, 6), 0, 1)
                self.assertEqual(g.status, "roundEnd")

    def test_last_double_wins_when_it_could_never_be_covered(self):
        g = rigged({"finishOnDouble": False}, [[(12, 5), (5, 5)], [(1, 2), (0, 0)]], boneyard=[(8, 9)])
        put(g, 0, (12, 5))
        g.players[0]["hand"], g.boneyard = [tile(5, 5)], []
        g.play(0, tile(5, 5), 0, 0)
        self.assertEqual((g.status, g.round_winner), ("roundEnd", 0))

    def test_optional_draw_and_draw_until(self):
        g = rigged({"mustPlay": False}, [[(12, 3), (0, 1)], [(12, 1), (0, 3)]], boneyard=[(7, 7), (8, 8)])
        self.assertTrue(g.can_draw(g.legal()))
        self.assertFalse(g.can_pass(g.legal()))
        g = rigged({"drawUntil": True}, [[(1, 3), (0, 1)], [(12, 1), (0, 3)]],
                   boneyard=[(2, 2), (12, 7), (8, 8), (9, 9)])
        g.draw(0)
        g.draw(0)
        self.assertEqual(g.turn, 0)
        g.draw(0)
        self.assertEqual(targets(g), {((7, 12), 0)})

    def test_blank_penalty_and_blocked_round(self):
        g = rigged({"doubleBlank": 50}, [[(0, 0), (1, 2)], [(3, 4)]])
        self.assertEqual(g.status, "roundEnd")      # nobody can move, empty boneyard
        self.assertIsNone(g.round_winner)
        self.assertEqual([p["scores"][-1] for p in g.players], [53, 7])

    def test_dead_double_stops_blocking(self):
        g = rigged({"maxPip": 6}, [[(0, 0), (1, 2)], [(3, 4), (5, 6)]], engine=6, boneyard=[(3, 3)])
        put(g, 0, (6, 0))
        put(g, 1, (0, 1), (2, 0), (0, 3), (4, 0), (0, 5))
        g.play(0, 0, 0, 0)
        self.assertEqual(g.doubles, [])

    def test_opponents_hands_are_hidden(self):
        g = rigged({}, [[(12, 3), (4, 5)], [(12, 1), (0, 1)]])
        v = g.view("p0")
        self.assertIsNone(v["players"][1]["hand"])
        self.assertEqual(v["players"][1]["count"], 2)
        self.assertEqual(g.view("p1")["legal"], [])

    def test_turn_clock(self):
        g = rigged({"clock": "turn", "turnSeconds": 30}, [[(12, 3), (4, 5)], [(12, 1), (0, 1)]])
        start = g.clock_at
        g.run_clock(start + 29)
        self.assertFalse(g.out_of_time())
        g.run_clock(start + 500, paused=True)       # pauses are free
        self.assertFalse(g.out_of_time())
        g.run_clock(start + 502)
        self.assertTrue(g.out_of_time())
        g.clock_at = start
        g.play(0, tile(12, 3), 0, -1)
        self.assertGreater(g.turn_left, 29)         # next player starts fresh

    def test_chess_clock_accumulates_then_overtime(self):
        g = rigged({"clock": "game", "gameMinutes": 3}, [[(12, 3), (3, 5), (0, 0)], [(12, 1), (1, 4), (0, 2)]])
        g.run_clock(g.clock_at + 100)
        g.clock_at = __import__("time").time()
        g.play(0, tile(12, 3), 0, -1)
        self.assertAlmostEqual(g.players[0]["bank"], 80, delta=1)
        self.assertEqual(g.players[1]["bank"], 180)
        g.play(1, tile(12, 1), 1, -1)
        g.run_clock(g.clock_at + 85)                # 80 left, then 5s into overtime
        self.assertEqual(g.players[0]["bank"], 0)
        self.assertFalse(g.out_of_time())
        g.run_clock(g.clock_at + 6)
        self.assertTrue(g.out_of_time())

    def test_player_aids_are_off_by_default_and_draw_explains_itself(self):
        g = rigged({}, [[(12, 3), (4, 5)], [(12, 1), (0, 1)]], boneyard=[(7, 7)])
        self.assertFalse(g.rules["showMoves"])
        self.assertFalse(g.rules["autoArrange"])
        with self.assertRaisesRegex(RuleError, "tile you can play"):
            g.draw(0)

    def test_train_colors(self):
        g = Game("C", "a", {"maxPip": 15})
        g.add_player("a", "Ann", color=3)
        g.add_player("b", "Bob", color=3)               # taken: gets a free one instead
        g.add_player("x", "Bot", bot=True)
        ann, bob, bot = g.players
        self.assertEqual(ann["color"], 3)
        self.assertNotEqual(bob["color"], 3)
        with self.assertRaisesRegex(RuleError, "Ann already has"):
            g.set_color("b", 3)
        want = bot["color"]
        g.set_color("b", want)                          # a computer player gives way
        self.assertEqual(bob["color"], want)
        for bad in (-1, COLORS, "3", None, True, 1.0):
            with self.assertRaises(RuleError):
                g.set_color("a", bad)
        for i in range(6):
            g.add_player(str(i), "P", bot=True)
        self.assertEqual(len({p["color"] for p in g.players}), 9)
        g.set_color("a", g.players[-1]["color"])        # still works with every seat full
        self.assertEqual(len({p["color"] for p in g.players}), 9)
        old = json.loads(json.dumps(g.to_dict()))
        for p in old["players"]:
            del p["color"]                              # saved by an earlier version
        self.assertEqual(len({p["color"] for p in Game.from_dict(old).players}), 9)

    def test_the_mexican_train_takes_a_place(self):
        for top, most in {6: 3, 9: 5, 12: 7, 15: 9}.items():
            g = Game("C", "0", {"maxPip": top})
            for i in range(most):
                g.add_player(str(i), "P", bot=True)
            with self.assertRaisesRegex(RuleError, "full"):
                g.add_player("x", "P")
        with self.assertRaisesRegex(RuleError, "takes 7 players and the Mexican Train. Remove 2 first"):
            g.set_rules({"maxPip": 12})

    def test_games_begun_with_more_players_can_finish(self):
        with mock.patch.dict(SETS, {12: 8}):
            g = Game("C", "0", {"rounds": 2})
            for i in range(8):
                g.add_player(str(i), "P", bot=True)
            g.start()
        g = Game.from_dict(json.loads(json.dumps(g.to_dict())))
        for _ in range(5000):
            if g.status == "finished":
                break
            g.next_round() if g.status == "roundEnd" else bot_step(g)
        self.assertEqual((g.status, len(g.players)), ("finished", 8))

    def test_auto_hands_fit(self):
        for top, most in SETS.items():
            for n in range(2, most + 1):
                self.assertLess(auto_hand(top, n) * n + 1, len(full_set(top)))


class Simulation(unittest.TestCase):
    """Random rules, random seats, full games. No tile may ever appear or vanish."""

    def check(self, g):
        tiles = [tile(g.engine, g.engine)] + list(g.boneyard)
        for p in g.players:
            tiles += p["hand"]
        for ti, tr in enumerate(g.trains):
            kids = {}
            for i, nd in enumerate(tr["nodes"]):
                tiles.append(nd["tile"])
                want = g.engine if nd["parent"] < 0 else tr["nodes"][nd["parent"]]["out"]
                self.assertEqual(nd["in"], want)
                self.assertEqual(tile(nd["in"], nd["out"]), nd["tile"])
                self.assertLess(nd["parent"], i)
                kids.setdefault(nd["parent"], []).append(i)
            for parent, c in kids.items():
                fork = parent >= 0 and is_double(tr["nodes"][parent]["tile"]) and (
                    g.rules["splits"] == "all" or g.rules["splits"] == "mexican" and ti == len(g.players))
                self.assertLessEqual(len(c), 2 if fork else 1)
        self.assertEqual(sorted(tiles), full_set(g.rules["maxPip"]))

    def test_random_games(self):
        for seed in range(250):
            random.seed(seed)
            rules = {k: random.choice(CHOICES[k]) if k in CHOICES else random.random() < .5
                     for k, v in DEFAULT_RULES.items() if k in CHOICES or isinstance(v, bool)}
            rules["rounds"] = random.choice([1, 2, 3])
            rules["handSize"] = random.choice([0, 0, 3, 30])
            g = Game("S", "0", rules)
            for i in range(random.randint(2, SETS[rules["maxPip"]])):
                g.add_player(str(i), "Bot", True)
            g.start()
            steps = 0
            while g.status != "finished":
                steps += 1
                self.assertLess(steps, 5000, (seed, rules))
                if g.status == "roundEnd":
                    g.next_round()
                elif random.random() < .3 and g.legal():
                    g.play(g.turn, *random.choice(g.legal()))
                else:
                    bot_step(g)
                self.check(g)
                if steps % 25 == 0:
                    g = Game.from_dict(json.loads(json.dumps(g.to_dict())))
            self.assertTrue(all(len(p["scores"]) == g.total_rounds for p in g.players))


class HornsTest(unittest.TestCase):
    def table(self, n=4):
        g = Game("AAAAA", "p0", {})
        for i in range(n):
            g.add_player("p%d" % i, "P%d" % i, bot=i > 1)
        return g

    def test_starting_tile(self):
        def engines(rules):
            g = Game("TEST", "p0", dict(rules, maxPip=6))
            for i in range(2):
                g.add_player("p%d" % i, "P%d" % i)
            g.start()
            seen = [g.engine]
            while True:
                dealt = [t for p in g.players for t in p["hand"]] + g.boneyard
                self.assertEqual(sorted(dealt + [tile(g.engine, g.engine)]), sorted(full_set(6)))
                g.end_round(0)
                if g.status == "finished":
                    return seen
                g = Game.from_dict(json.loads(json.dumps(g.to_dict())))
                g.next_round()
                seen.append(g.engine)
        self.assertEqual(engines({}), [6, 5, 4, 3, 2, 1, 0])
        self.assertEqual(engines({"firstDouble": 2}), [2, 1, 0, 6, 5, 4, 3])
        self.assertEqual(engines({"firstDouble": 0, "rounds": 3}), [0, 6, 5])
        drawn = [engines({"firstDouble": -2}) for _ in range(20)]
        self.assertTrue(all(sorted(d) == list(range(7)) for d in drawn))    # every double once
        self.assertGreater(len({d[0] for d in drawn}), 1)
        self.assertEqual(clean_rules({"firstDouble": 9, "maxPip": 6})["firstDouble"], -1)
        self.assertEqual(clean_rules({"firstDouble": -7})["firstDouble"], -1)

    def test_everyone_gets_their_own_horn_by_chance(self):
        firsts = set()
        for _ in range(60):
            horns = [p["horn"] for p in self.table(7).players]
            self.assertEqual(len(set(horns)), 7)
            firsts.add(horns[0])
        self.assertGreater(len(firsts), 5)

    def test_choosing_a_horn(self):
        g = self.table()
        ann, bob, bot, _ = g.players
        with self.assertRaises(RuleError):
            g.set_horn("p0", bob["horn"])
        want, had = bot["horn"], ann["horn"]
        g.set_horn("p0", want)
        self.assertEqual((ann["horn"], bot["horn"]), (want, had))
        for bad in (-1, 10, True, "1", None):
            with self.assertRaises(RuleError):
                g.set_horn("p0", bad)
        g.start()
        with self.assertRaises(RuleError):          # it stays the same from here on
            g.set_horn("p0", had)
        with self.assertRaises(RuleError):
            g.set_color("p0", 9)
        self.assertEqual(ann["horn"], want)

    def test_games_saved_without_horns(self):
        data = self.table().to_dict()
        for p in data["players"]:
            del p["horn"]
        self.assertEqual(len({p["horn"] for p in Game.from_dict(data).players}), 4)

    def test_anyone_may_start_each_round(self):
        g, later = self.table(), set()
        g.start()
        for _ in range(12):
            g.end_round(0)
            g.next_round()
            later.add((g.round, g.turn))
        steps = {(turn - round_) % 4 for round_, turn in later}
        self.assertGreater(len(steps), 1)       # not simply taking turns


if __name__ == "__main__":
    unittest.main()
