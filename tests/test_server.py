"""Runs a real server on a spare port and talks to it over HTTP."""
import json
import os
import re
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

    def test_computer_names_are_random_but_kept_for_a_rematch(self):
        def names(code):
            return [p["name"] for p in self.app.games[code].players if p["bot"]]
        ann, seen = self.guest("Casey Jones"), set()
        for _ in range(5):
            code = self.call("/api/games", {}, ann)["code"]
            for _ in range(3):
                self.call("/api/games/" + code, {"type": "addBot"}, ann)
            self.assertEqual(len({n.lower() for n in names(code) + ["casey jones"]}), 4)
            seen.update(names(code))
        self.assertGreater(len(seen), 6)
        self.app.games[code].status = "finished"
        again = self.call("/api/games/" + code, {"type": "rematch"}, ann)["code"]
        self.assertEqual(names(again), names(code))

    def test_horns(self):
        ann, bob = self.guest("Ann"), self.guest("Bob")
        code = self.call("/api/games", {}, ann)["code"]
        path = "/api/games/" + code
        self.call(path, {"type": "join"}, bob)
        a, b = (p["horn"] for p in self.app.games[code].players)
        free = next(h for h in range(10) if h not in (a, b))
        self.call(path, {"type": "horn", "horn": free}, ann)
        self.call(path, {"type": "horn", "horn": free}, bob, status=400)
        self.call(path, {"type": "horn", "horn": "3"}, bob, status=400)
        self.assertEqual([p["horn"] for p in self.call(path, None, bob)["players"]], [free, b])
        self.app.games[code].status = "finished"
        again = self.call(path, {"type": "rematch"}, ann)["code"]
        self.assertEqual(self.app.games[again].players[0]["horn"], free)

    def test_changing_name_in_the_lobby(self):
        ann, bob = self.guest("Ann"), self.guest("Bob")
        cat = self.call("/api/register", {"name": "Catherine", "password": "abcd"})["token"]
        code = self.call("/api/games", {}, ann)["code"]
        path = "/api/games/" + code
        self.call(path, {"type": "join"}, bob)
        self.call(path, {"type": "join"}, cat)

        def names(c=code):
            return [p["name"] for p in self.app.games[c].players]
        self.call(path, {"type": "name", "name": "  Big   Annie "}, ann)
        self.call(path, {"type": "name", "name": "Cat"}, cat)
        self.assertEqual(names(), ["Big Annie", "Bob", "Cat"])
        self.assertEqual(self.call("/api/me", None, ann)["user"]["name"], "Big Annie")
        self.assertEqual(self.call("/api/me", None, cat)["user"]["name"], "Catherine")
        self.call("/api/login", {"name": "Catherine", "password": "abcd"})
        for bad, status in (("", 400), ("x" * 17, 400), ("catherine", 409)):
            self.call(path, {"type": "name", "name": bad}, bob, status=status)
        self.call(path, {"type": "name", "name": "Cat"}, bob)       # two alike are told apart
        self.assertEqual(names(), ["Big Annie", "Cat 2", "Cat"])
        self.call(path, {"type": "start"}, ann)
        self.call(path, {"type": "name", "name": "Late"}, bob, status=400)
        self.app.games[code].status = "finished"
        again = self.call(path, {"type": "rematch"}, cat)["code"]
        self.assertEqual(names(again), ["Cat"])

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
        for name, kind in (("fx-tile.webp", "image/webp"), ("font-alfa.woff2", "font/woff2")):
            with urllib.request.urlopen(self.url + "/" + name) as r:
                self.assertEqual(r.headers["Content-Type"], kind)
                etag = r.headers["ETag"]
            again = urllib.request.Request(self.url + "/" + name, headers={"If-None-Match": etag})
            with self.assertRaises(urllib.error.HTTPError) as e:        # unchanged: not sent twice
                urllib.request.urlopen(again)
            self.assertEqual((e.exception.code, e.exception.read()), (304, b""))
            e.exception.close()
        self.call("/api/me", status=401)
        self.call("/api/guest", [1], status=400)
        self.call("/api/guest", {"name": "x" * 30000}, status=413)
        t = self.guest("Ann")
        self.call("/api/games", {"rules": {"maxPip": 99}}, t, status=400)
        self.call("/api/games/ZZZZZ?v=0", token=t, status=404)

    def test_malformed_input_is_refused_politely(self):
        self.call("/api/login", {"name": "Ann", "password": "\ud800"}, status=400)
        self.call("/api/guest", {"name": "Ann\ud800"}, status=400)
        code, (a, b) = self.table()
        self.call("/api/games/%s?v=%%C2%%B2" % code, token=a)

    def test_all_artwork_the_page_asks_for_exists(self):
        web = os.path.join(os.path.dirname(os.path.abspath(server.__file__)), "web")
        text = ""
        for name in ("fancy.css", "app.js", "art.js"):
            with open(os.path.join(web, name), encoding="utf-8") as f:
                text += f.read()
        names = set(re.findall(r"(?:fx|font)-[a-z0-9]+\.(?:webp|woff2)", text))
        names |= {"fx-%s%d.webp" % (kind, i) for kind in ("loco", "carflat", "cartall") for i in range(11)} | {"fx-siding%d.webp" % i for i in range(1, 10)}
        self.assertGreater(len(names), 30)
        self.assertEqual([n for n in sorted(names) if not os.path.isfile(os.path.join(web, n))], [])

    def here(self, code, *tokens):
        for t in tokens:
            self.see(code, t)
        self.app.tick()

    def test_lobby_permissions_and_privacy(self):
        code, (a, b) = self.table(start=False)
        self.here(code, a)
        self.call("/api/games/" + code, {"type": "start"}, b, status=403)
        self.call("/api/games/" + code, {"type": "rules", "rules": {"splits": "mexican"}}, a)
        self.assertEqual(self.see(code, b)["rules"]["splits"], "mexican")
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

    def test_colors(self):
        a, b = self.guest("Ann"), self.guest("Bob")
        code = self.call("/api/games", {"color": 4}, a)["code"]
        self.call("/api/games/" + code, {"type": "join", "color": 4}, b)
        first = [p["color"] for p in self.see(code, a)["players"]]
        self.assertEqual(first[0], 4)
        self.assertNotEqual(first[1], 4)
        self.call("/api/games/" + code, {"type": "color", "color": 4}, b, status=400)
        self.call("/api/games/" + code, {"type": "color", "color": 99}, b, status=400)
        self.call("/api/games/" + code, {"type": "color", "color": "7"}, b, status=400)
        self.call("/api/games/" + code, {"type": "color", "color": 7}, b)
        self.assertEqual([p["color"] for p in self.see(code, a)["players"]], [4, 7])

    def test_ending_a_game(self):
        code, (a, b) = self.table()
        self.here(code, a)
        view = self.see(code, b)
        self.assertFalse(view["canEnd"])
        self.assertTrue(self.see(code, a)["canEnd"])
        self.call("/api/games/" + code, {"type": "end"}, b, status=403)
        self.call("/api/games/" + code, {"type": "end"}, self.guest("Eve"), status=403)
        self.call("/api/games/" + code, {"type": "end"}, a)
        self.assertIn("Ann ended", self.see(code, b, status=404)["error"])
        self.assertEqual(self.call("/api/me", token=a)["games"], [])
        self.app.save()
        self.assertIsNone(self.app.store.one("SELECT code FROM games WHERE code=?", code))
        self.assertEqual(self.call("/api/stats", token=a)["history"], [])
        code, (a, b) = self.table()                     # once the host has left, others may
        self.call("/api/games/" + code, {"type": "leave"}, a)
        self.call("/api/games/" + code, {"type": "end"}, b)
        code, (a, b) = self.table()                     # the same if they just closed the page
        self.call("/api/games/" + code, {"type": "end"}, b)

    def test_missing_host_does_not_strand_the_lobby(self):
        code, (a, b) = self.table(start=False)
        self.here(code, a)
        self.assertFalse(self.see(code, b)["canStart"])
        self.call("/api/games/" + code, {"type": "start"}, b, status=403)
        time.sleep(0.4)
        self.app.tick()
        self.assertTrue(self.see(code, b)["canStart"])
        self.call("/api/games/" + code, {"type": "rules", "rules": {}}, b, status=403)
        self.call("/api/games/" + code, {"type": "start"}, b)
        self.assertEqual(self.app.games[code].status, "playing")

    def test_guest_signing_in_keeps_seats_and_results(self):
        self.call("/api/register", {"name": "Annie", "password": "abcd"})
        code, (a, b) = self.table({"maxPip": 6, "rounds": 1})
        done, _ = code, self.play_out(code, [a, b])
        live = self.call("/api/games", {}, a)["code"]
        self.call("/api/login", {"name": "Annie", "password": "nope"}, a, status=401)
        self.assertEqual(self.see(live, a)["you"], 0)           # a failed try changes nothing
        me = self.call("/api/login", {"name": "Annie", "password": "abcd"}, a)["token"]
        view = self.see(live, me)
        self.assertEqual((view["you"], view["isHost"], view["players"][0]["name"]), (0, True, "Annie"))
        self.assertEqual(self.see(done, me)["you"], 0)
        s = self.call("/api/stats", token=me)
        self.assertEqual(([p["name"] for p in s["leaderboard"]], len(s["history"])), (["Annie"], 1))
        self.call("/api/me", token=a, status=401)

    def test_guest_signing_in_when_the_account_is_already_seated(self):
        me = self.call("/api/register", {"name": "Annie", "password": "abcd"})["token"]
        code, (a, b) = self.table(start=False)
        self.call("/api/games/" + code, {"type": "join"}, me)
        self.call("/api/login", {"name": "Annie", "password": "abcd"}, a)
        self.assertEqual([p["name"] for p in self.see(code, me)["players"]], ["Bob", "Annie"])
        self.assertTrue(self.see(code, me)["isHost"])

    def test_registering_renames_the_seat(self):
        code, (a, b) = self.table()
        self.call("/api/register", {"name": "Annie", "password": "abcd"}, a)
        self.assertEqual(self.see(code, b)["players"][0]["name"], "Annie")

    def test_game_is_recorded_once_even_after_a_crash(self):
        code, (a, b) = self.table({"maxPip": 6, "rounds": 1})
        self.app.save()
        self.play_out(code, [a, b])
        self.app.dirty.clear()                          # as if the power went before the next save
        self.halt()
        self.boot()
        self.assertEqual(self.app.games[code].status, "finished")
        self.assertEqual(self.app.store.one("SELECT COUNT(*) FROM history")[0], 1)

    def test_downtime_and_sleep_are_free(self):
        for kind in ("turn", "game"):
            code, (a, b) = self.table({"clock": kind}, names=("Ann " + kind, "Bob " + kind))
            self.here(code, a)
            g = self.app.games[code]
            before = self.see(code, a)["secondsLeft"]
            with self.app.lock:                         # the PC sleeps for an hour
                g.clock_at -= 3600
                self.app.last_tick -= 3600
            self.assertAlmostEqual(self.see(code, a)["secondsLeft"], before, delta=2)
            self.app.tick()
            self.assertEqual(g.turn_no, 0)
            with self.app.lock:                         # the server is down for an hour
                g.clock_at -= 3600
            self.halt()
            self.boot()
            self.assertAlmostEqual(self.see(code, a)["secondsLeft"], before, delta=2)

    def test_one_broken_game_does_not_stop_the_others(self):
        code, (a, b) = self.table({"clock": "turn"})
        broken, _ = self.table(names=("Cat", "Dan"))
        self.app.games = {broken: self.app.games[broken], code: self.app.games[code]}
        whole, server.traceback = server.traceback, type("quiet", (), {"print_exc": staticmethod(lambda: None)})
        tick = self.app.tick_game

        def fail(g, *rest):
            if g.code == broken:
                raise RuntimeError("broken")
            return tick(g, *rest)
        self.app.tick_game = fail
        try:
            self.here(code, a)
            with self.app.lock:
                self.app.games[code].clock_at -= 5000
            self.app.tick()
        finally:
            server.traceback = whole
        self.assertGreater(self.app.games[code].turn_no, 0)

    def test_invite_address_is_worked_out_when_asked(self):
        handler = self.http.RequestHandlerClass
        handler.invite_base, handler.port, real = None, 8123, server.lan_address
        try:
            for address in ("127.0.0.1", "192.168.1.9"):
                server.lan_address = lambda: address
                self.assertEqual(self.call("/api/info")["inviteBase"], "http://%s:8123" % address)
        finally:
            server.lan_address = real

    def test_big_screen(self):
        tv, a, b = self.guest("TV"), self.guest("Ann"), self.guest("Bob")
        code = self.call("/api/games", {"big": True}, tv)["code"]
        path = "/api/games/" + code
        look = lambda token, screen: self.call(path + "?v=0" + ("&screen=1" if screen else ""), token=token)
        self.assertEqual(look(tv, True)["players"], [])
        self.call(path, {"type": "join"}, a)
        self.call(path, {"type": "rules", "rules": {"rounds": 3}}, a, status=403)
        self.call(path, {"type": "rules", "rules": {"rounds": 3}, "screen": True}, tv)
        self.call(path, {"type": "join"}, b)
        self.call(path, {"type": "start"}, b, status=403)           # nobody starts it for the others
        self.call(path, {"type": "start", "screen": True}, tv, status=403)
        self.call(path, {"type": "ready", "screen": True}, tv, status=400)
        ready = lambda: [p["ready"] for p in self.app.games[code].players]
        self.call(path, {"type": "ready"}, a)
        self.call(path, {"type": "rules", "rules": {"rounds": 3}, "screen": True}, tv)
        self.assertEqual(ready(), [True, False])
        self.call(path, {"type": "rules", "rules": {"rounds": 3, "splits": "all"}, "screen": True}, tv)
        self.assertEqual(ready(), [False, False])                   # that was to other rules
        self.call(path, {"type": "ready"}, a)
        self.call(path, {"type": "ready", "ready": False}, a)       # changed their mind
        self.call(path, {"type": "ready"}, b)
        self.assertEqual((ready(), look(tv, True)["status"]), ([False, True], "lobby"))
        self.call(path, {"type": "ready"}, a)
        view = look(tv, True)
        self.assertEqual(view["status"], "playing")
        self.assertEqual((view["you"], view["hand"], view["legal"]), (-1, [], []))
        self.assertTrue(all(p["hand"] is None for p in view["players"]))
        self.assertTrue(view["isHost"] and view["canEnd"])
        self.assertEqual(look(a, True)["hand"], [])                 # a second screen shows no hand either
        self.assertTrue(look(a, False)["hand"])
        self.call(path, {"type": "draw", "screen": True}, tv, status=403)
        time.sleep(0.05)
        self.app.online[code] = {"screen:x"}                        # some other screen does not count
        self.assertTrue(self.app.games[code].can_end(self.app.games[code].players[0]["id"], self.app.online[code]))
        self.app.online[code] = {"screen:" + self.app.games[code].host}
        self.call(path, {"type": "end"}, a, status=403)
        g = self.app.games[code]
        with self.app.lock:
            while g.status == "playing":
                game.bot_step(g)
        self.call(path, {"type": "ready", "screen": True}, tv, status=403)      # nor the next round
        self.call(path, {"type": "ready"}, a)
        self.app.online[code] = {g.players[0]["id"]}
        with self.app.lock:
            self.app.tick_game(g, time.time(), {g.players[0]["id"]})    # someone away counts as not ready
        self.assertEqual(g.round, 0)
        self.call(path, {"type": "autopilot", "seat": 1}, a)
        with self.app.lock:
            self.app.tick_game(g, time.time(), {g.players[0]["id"]})    # until the computer plays for them
        self.assertEqual(g.round, 1)
        with self.app.lock:
            while g.status != "finished":
                game.bot_step(g) if g.status == "playing" else g.next_round()
            self.app.after(g)
        again = self.call(path, {"type": "rematch"}, a)["code"]
        fresh = self.app.games[again]
        self.assertTrue(fresh.big)
        self.assertEqual((fresh.host == g.host, [p["name"] for p in fresh.players]), (True, ["Ann"]))
        self.call(path, {"type": "rematch", "screen": True}, tv)
        self.assertEqual(len(fresh.players), 1)
        self.call("/api/games/" + again, {"type": "leave"}, a)
        self.assertIn(again, self.app.games)                        # still waiting on the screen
        small = self.call("/api/games", {}, a)["code"]
        self.call("/api/games/%s?v=0&screen=1" % small, token=b, status=403)

    def test_who_a_big_screen_game_waits_for(self):
        tv, a, b = self.guest("TV"), self.guest("Ann"), self.guest("Bob")
        path = "/api/games/" + self.call("/api/games", {"big": True}, tv)["code"]
        g = self.app.games[path[-5:]]
        screen = lambda **body: self.call(path, dict(body, screen=True), tv)
        self.call(path, {"type": "join"}, a)
        self.call(path, {"type": "ready"}, a, status=400)           # nobody to play with yet
        self.call(path, {"type": "join"}, b)
        self.call(path, {"type": "ready"}, a)
        self.call(path, {"type": "leave"}, b)
        self.assertEqual((g.status, g.players[0]["ready"]), ("lobby", False))
        screen(type="addBot")
        self.assertEqual(g.status, "lobby")
        self.call(path, {"type": "join"}, b)
        self.call(path, {"type": "ready"}, a)
        screen(type="kick", seat=2)                                 # the only one they were waiting for
        self.assertEqual((g.status, g.players[0]["ready"]), ("lobby", True))
        self.call(path, {"type": "ready"}, a)                       # alone with the computer: again to start
        self.assertEqual(g.status, "playing")
        path = "/api/games/" + self.call("/api/games", {"big": True}, tv)["code"]
        g = self.app.games[path[-5:]]
        self.call(path, {"type": "join"}, a)
        screen(type="addBot")
        self.call(path, {"type": "ready"}, a)
        self.assertEqual(g.status, "lobby")                         # once is not enough
        self.call(path, {"type": "join"}, b)
        self.call(path, {"type": "ready"}, a)
        self.assertEqual(g.status, "lobby")                         # nor twice, now that someone has joined
        self.call(path, {"type": "ready"}, b)
        self.assertEqual(g.status, "playing")
        path = "/api/games/" + self.call("/api/games", {"big": True}, tv)["code"]
        screen(type="addBot")
        screen(type="addBot")
        screen(type="start")                                        # only computers, so nobody to ask
        self.assertEqual(self.app.games[path[-5:]].status, "playing")
        small, (a, b) = self.table()
        self.call("/api/games/" + small, {"type": "ready"}, a)      # not over: changes nothing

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
        # Going back to the old results: join again even once it has started, and forget it once it is closed.
        self.call("/api/games/" + new, {"type": "start"}, b)
        self.assertEqual(self.call("/api/games/" + code, {"type": "rematch"}, a)["code"], new)
        self.assertEqual(self.see(code, a)["nextCode"], new)
        self.call("/api/games/" + new, {"type": "end"}, b)
        self.assertIsNone(self.see(code, a)["nextCode"])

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
