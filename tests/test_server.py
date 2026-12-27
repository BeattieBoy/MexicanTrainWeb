"""Runs a real server on a spare port and talks to it over HTTP."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import game
import server


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = server.POLL_SECONDS, server.OFFLINE_AFTER, server.BOT_DELAY, game.OVERTIME
        server.POLL_SECONDS, server.OFFLINE_AFTER, server.BOT_DELAY = 0.3, 0.3, 0.0
        self.boot()

    def boot(self):
        self.store = server.Store(os.path.join(self.dir.name, "t.db"))
        self.app = server.App(self.store)
        handler = type("H", (server.Handler,), {"app": self.app, "invite_base": "http://x"})
        self.http = server.Server(("127.0.0.1", 0), handler)
        self.url = "http://127.0.0.1:%d" % self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def halt(self):
        self.http.shutdown()
        self.http.server_close()
        self.app.save()
        with self.app.lock:
            self.store.db.close()

    def tearDown(self):
        self.halt()
        (server.POLL_SECONDS, server.OFFLINE_AFTER, server.BOT_DELAY, game.OVERTIME) = self.saved
        self.dir.cleanup()

    def call(self, path, body=None, token=None, status=200):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode() if body is not None else None)
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                code, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                code, raw = e.code, e.read()
        self.assertEqual(code, status, raw[:200])
        return json.loads(raw) if path.startswith("/api") else raw

    def guest(self, name):
        return self.call("/api/guest", {"name": name})["token"]

    def table(self, rules=None, names=("Ann", "Bob"), start=True):
        tokens = [self.guest(n) for n in names]
        code = self.call("/api/games", {"rules": rules or {}}, tokens[0])["code"]
        for t in tokens[1:]:
            self.call("/api/games/" + code, {"type": "join"}, t)
        if start:
            self.call("/api/games/" + code, {"type": "start"}, tokens[0])
        return code, tokens

    def see(self, code, token, v=0, **kw):
        return self.call("/api/games/%s?v=%d" % (code, v), token=token, **kw)

    def test_accounts(self):
        a = self.call("/api/register", {"name": "Ann", "password": "abcd"})
        self.call("/api/register", {"name": "ANN", "password": "abcd"}, status=409)
        self.call("/api/guest", {"name": "ann"}, status=409)
        self.call("/api/register", {"name": "Zed", "password": "abc"}, status=400)
        self.call("/api/login", {"name": "Ann", "password": "nope"}, status=401)
        self.call("/api/login", {"name": "ann", "password": "abcd"})
        self.call("/api/logout", {}, a["token"])
        self.call("/api/me", token=a["token"], status=401)
        for _ in range(8):
            self.call("/api/login", {"name": "Ann", "password": "nope"}, status=401)
        self.call("/api/login", {"name": "Ann", "password": "abcd"}, status=429)
        stored = self.store.one("SELECT password FROM users WHERE name_key='ann'")[0]
        self.assertNotIn("abcd", stored)

    def test_static_files_and_bad_requests(self):
        self.assertIn(b"Mexican Train", self.call("/"))
        for path in ("/../server.py", "/%2e%2e/server.py", "/data/t.db", "/..%5cserver.py", "/server.py"):
            self.call(path, status=404)
        self.call("/api/me", status=401)
        self.call("/api/guest", [1], status=400)
        self.call("/api/guest", {"name": "x" * 30000}, status=413)
        t = self.guest("Ann")
        self.call("/api/games", {"rules": {"maxPip": 99}}, t, status=400)
        self.call("/api/games/ZZZZZ?v=0", token=t, status=404)

    def test_lobby_permissions_and_privacy(self):
        code, (a, b) = self.table(start=False)
        self.call("/api/games/" + code, {"type": "start"}, b, status=403)
        self.call("/api/games/" + code, {"type": "rules", "rules": {"noSplits": False}}, a)
        self.assertFalse(self.see(code, b)["rules"]["noSplits"])
        self.call("/api/games/" + code, {"type": "start"}, a)
        stranger = self.guest("Eve")
        self.see(code, stranger, status=403)
        self.call("/api/games/" + code, {"type": "draw"}, stranger, status=403)
        views = [self.see(code, t) for t in (a, b)]
        for i, v in enumerate(views):
            self.assertIsNone(v["players"][1 - i]["hand"])
            self.assertFalse(set(v["hand"]) & set(views[1 - i]["hand"]))
        late = [a, b][1 - views[0]["turn"]]
        self.call("/api/games/" + code, {"type": "draw"}, late, status=400)

    def test_kick_and_host_leaving(self):
        code, (a, b) = self.table(start=False)
        self.call("/api/games/" + code, {"type": "kick", "seat": 1}, a)
        self.see(code, b, status=409)
        self.call("/api/games/" + code, {"type": "join"}, b)
        self.call("/api/games/" + code, {"type": "leave"}, a)
        self.assertEqual(self.see(code, b)["host"], 0)
        self.call("/api/games/" + code, {"type": "leave"}, b)
        self.see(code, b, status=404)

    def play_out(self, code, tokens):
        for _ in range(600):
            v = self.see(code, tokens[0])
            if v["status"] == "finished":
                return v
            if v["status"] == "roundEnd":
                for t in tokens:
                    self.call("/api/games/" + code, {"type": "ready"}, t)
                continue
            t = tokens[v["turn"]]
            v = self.see(code, t)
            if v["legal"]:
                m = v["legal"][0]
                body = {"type": "play", "tile": m[0], "train": m[1], "node": m[2]}
            else:
                body = {"type": "draw" if v["canDraw"] else "pass"}
            self.call("/api/games/" + code, body, t)
        self.fail("game never finished")

    def test_full_game_restart_history_and_upgrade(self):
        code, (a, b) = self.table({"maxPip": 6, "rounds": 2})
        before = self.see(code, a)
        self.halt()
        self.boot()                                     # hands and turn survive a restart
        after = self.see(code, a)
        for key in ("hand", "turn", "trains", "boneyard"):
            self.assertEqual(before[key], after[key])
        end = self.play_out(code, [a, b])
        self.assertEqual([len(p["scores"]) for p in end["players"]], [2, 2])
        self.assertEqual(self.call("/api/stats", token=a)["leaderboard"], [])
        self.call("/api/register", {"name": "Annie", "password": "abcd"}, a)
        s = self.call("/api/stats?people=1", token=a)
        self.assertEqual([(p["name"], p["games"]) for p in s["leaderboard"]], [("Annie", 1)])
        self.assertEqual(s["leaderboard"][0]["points"], end["players"][0]["total"])
        self.assertEqual(len(s["history"]), 1)
        new = self.call("/api/games/" + code, {"type": "rematch"}, b)["code"]
        self.assertEqual(self.call("/api/games/" + code, {"type": "rematch"}, a)["code"], new)
        self.assertEqual(len(self.see(new, a)["players"]), 2)

    def test_time_limits_hand_the_turn_over(self):
        for kind in ("turn", "game"):
            code, (a, b) = self.table({"clock": kind}, names=("Ann " + kind, "Bob " + kind))
            g = self.app.games[code]
            self.see(code, a)
            self.app.tick()
            turn = g.turn_no
            self.assertEqual(self.see(code, a)["overtime"], False)
            with self.app.lock:
                g.clock_at -= 5000
            self.app.tick()
            self.assertGreater(g.turn_no, turn, kind)

    def test_clock_stops_when_everyone_is_gone(self):
        code, _ = self.table({"clock": "turn"})
        g = self.app.games[code]
        time.sleep(0.4)
        g.clock_at -= 5000
        self.app.tick()
        self.assertEqual(g.turn_no, 0)

    def test_autopilot_and_return(self):
        code, (a, b) = self.table()
        self.see(code, a)
        self.see(code, b)
        self.app.tick()
        self.call("/api/games/" + code, {"type": "autopilot", "seat": 1}, a, status=400)
        time.sleep(0.4)
        self.see(code, a)
        self.app.tick()
        self.call("/api/games/" + code, {"type": "autopilot", "seat": 1}, a)
        self.assertTrue(self.see(code, a)["players"][1]["auto"])
        self.assertFalse(self.see(code, b)["players"][1]["auto"])


if __name__ == "__main__":
    unittest.main()
