#!/usr/bin/env python3
"""Mexican Train server. Needs only Python 3.8+, no packages.

    python3 server.py [--port 8080] [--public-url https://trains.example.com]
"""
import argparse
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import socket
import sqlite3
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from game import DEFAULT_RULES, Game, RuleError, bot_step

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".webmanifest": "application/manifest+json", ".webp": "image/webp", ".woff2": "font/woff2",
         ".mp3": "audio/mpeg"}
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"     # no 0/O, 1/I/L
BOT_NAMES = (
    "Casey Jones|Boxcar Betty|Steamy Pete|Caboose Lou|Diesel Dot|Whistle Walt|Signal Sue|Trestle Ted|"
    "Junction June|Ballast Bill|Piston Pam|Coaly Cole|Smokestack Sam|Throttle Theo|Tunnel Tess|"
    "Boiler Bob|Cinder Ella|Switchback Zack|Flatcar Fred|Hopper Hank|Depot Dan|Sleeper Sid|Platform Pat|"
    "Ticket Tina|Conductor Cass|Fireman Finn|Brakeman Brad|Porter Paul|Semaphore Seth|Lantern Lucy|"
    "Gandy Dancer|Railyard Ray|Roundhouse Rita|Turntable Tim|Coupler Kate|Tender Tony|Express Essie|"
    "Freight Frank|Local Lola|Limited Lenny|Mainline Mae|Siding Sadie|Spur Spencer|Tie Tyler|"
    "Spike Mulligan|Gauge Gabe|Axle Alex|Bogie Bo|Buffer Buffy|Cowcatcher Cal|Headlight Hal|Bell Belinda|"
    "Chugger Chuck|Choo Choo Chip|Clickety Clark|Clack Clara|Puffing Polly|Sooty Suki|Ember Emma|"
    "Ashpan Ash|Shovel Shelby|Coalbin Colin|Firebox Fiona|Valve Valerie|Gasket Gus|Rivet Rosie|"
    "Crank Craig|Flywheel Flo|Governor Gail|Injector Ike|Pullman Paula|Dining Car Dina|Parlor Pearl|"
    "Observation Obie|Mailcar Mel|Baggage Barry|Tanker Tanya|Gondola Glen|Roadbed Rob|Junkyard Joe|"
    "Hotshot Holly|Highball Harry|Redball Reggie|Milepost Milo|Crossing Chris|Gravel Greta|Viaduct Vic|"
    "Overpass Olive|Canyon Kenny|Prairie Penny|Sagebrush Sally|Cactus Jack|Dusty Rhodes|Desert Rosa|"
    "Mesa Maria|Rio Ricardo|Sierra Sofia|Laredo Leo|Tijuana Tomas|Oaxaca Ofelia|Pueblo Pablo|"
    "Durango Diego|Chihuahua Chela|Sonora Nora|Cancun Carmen|El Paso Elena|Santa Fe Sandy|Yuma Yolanda|"
    "Tucson Tucker|Reno Renee|Denver Dave|Omaha Oscar|Topeka Terry|Wabash Wanda|Erie Eric|Reading Reid|"
    "Lackawanna Lana|Chattanooga Al|Galveston Gil|Atchison Abby|Iron Horse Ivy|Cannonball Kay|Zephyr Zoe|"
    "Comet Connie|Rocket Roger|Flyer Phyllis|Midnight Marty|Sunset Sonny|Daylight Daisy|Starlight Stella|"
    "Steel Rail Stu|Narrow Gauge Ned|Broadgauge Bree|Downhill Dewey|Uphill Upton|Runaway Ruth|"
    "Full Steam Fay|All Aboard Abe|Last Stop Lars|On Time Tom|Late Again Nate|Double Six Dixie|"
    "Double Nine Nina|Domino Dominic|Boneyard Bonnie|Pips McGee|Blank Blake|Wild Tile Kyle|"
    "Train Wreck Rex|Loco Lorenzo"
).split("|")                             # web/solo.js has the same list
POLL_SECONDS = 10        # also how long someone who closes the page can still seem to be here
OFFLINE_AFTER = 8
BOT_DELAY = 0.75         # seconds per computer move: the time the page takes to roll a tile in
STALL = 2                # a longer gap than this between ticks means the PC slept or the server was down
KEEP_LOBBY, KEEP_GAME = 2 * 86400, 30 * 86400


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---- storage -------------------------------------------------------------
class Store:
    """All permanent data, in one SQLite file. Callers hold the app lock."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT NOT NULL,
                name_key TEXT UNIQUE, password TEXT, created REAL);   -- guests: name_key NULL
            CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, user_id TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, at REAL, data TEXT);
            CREATE TABLE IF NOT EXISTS games(code TEXT PRIMARY KEY, data TEXT);
        """)

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def run(self, sql, *args):
        with self.db:
            return self.db.execute(sql, args)


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return salt.hex() + ":" + digest.hex()


def password_ok(password, stored):
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split(":")[0])), stored)


def clean_name(value):
    name = " ".join(str(value or "").split())
    if not 2 <= len(name) <= 16 or not name.isprintable():
        raise Problem(400, "Names need 2 to 16 characters")
    return name


# ---- application -----------------------------------------------------------
class App:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Condition(threading.RLock())
        self.games = {}
        self.dirty = set()
        self.ended = {}                 # code -> who closed it, to tell the others
        self.presence = {}          # (code, user id) -> [open polls, last seen]
        self.online = {}            # code -> set of user ids
        self.failed = {}            # name key -> [failures, locked until]
        self.last_tick = 0.0
        self.faulty = set()         # games whose clock has failed, so the log says it once
        for code, data in store.db.execute("SELECT code, data FROM games"):
            self.games[code] = Game.from_dict(json.loads(data))

    # -- accounts --
    def sign_in(self, uid):
        token = secrets.token_urlsafe(32)
        self.store.run("INSERT INTO sessions VALUES(?,?,?)", self.token_hash(token), uid, time.time())
        return {"token": token, "user": self.user(uid)}

    @staticmethod
    def token_hash(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def user(self, uid):
        name, key = self.store.one("SELECT name, name_key FROM users WHERE id=?", uid)
        return {"id": uid, "name": name, "guest": key is None}

    def user_from_token(self, token):
        row = self.store.one("SELECT user_id FROM sessions WHERE hash=?", self.token_hash(token))
        return self.user(row[0]) if row else None

    def register(self, body, current):
        name, password = clean_name(body.get("name")), str(body.get("password") or "")
        if not 4 <= len(password) <= 200:
            raise Problem(400, "Passwords need at least 4 characters")
        hashed = hash_password(password)
        with self.lock:
            try:
                if current and current["guest"]:        # keep the guest's games and history
                    uid = current["id"]
                    self.store.run("UPDATE users SET name=?, name_key=?, password=? WHERE id=?",
                                   name, name.casefold(), hashed, uid)
                    for g in self.games.values():
                        if g.index(uid) >= 0:
                            g.rename(uid, name)
                            self.changed(g)
                    return {"token": None, "user": self.user(uid)}
                uid = secrets.token_hex(8)
                self.store.run("INSERT INTO users VALUES(?,?,?,?,?)", uid, name, name.casefold(),
                               hashed, time.time())
            except sqlite3.IntegrityError:
                raise Problem(409, "That name is taken. Is it you? Try signing in.")
            return self.sign_in(uid)

    def guest(self, body):
        name = clean_name(body.get("name"))
        with self.lock:
            if self.store.one("SELECT 1 FROM users WHERE name_key=?", name.casefold()):
                raise Problem(409, "That name belongs to an account. Sign in or pick another.")
            uid = secrets.token_hex(8)
            self.store.run("INSERT INTO users VALUES(?,?,NULL,NULL,?)", uid, name, time.time())
            return self.sign_in(uid)

    def login(self, body, current=None):
        key = " ".join(str(body.get("name") or "").split()).casefold()
        with self.lock:
            fails = self.failed.get(key, [0, 0])
            if fails[1] > time.time():
                raise Problem(429, "Too many tries. Wait a minute and try again.")
            row = self.store.one("SELECT id, password FROM users WHERE name_key=?", key)
        ok = bool(row) and password_ok(str(body.get("password") or ""), row[1])
        with self.lock:
            if not ok:
                if len(self.failed) > 5000:
                    self.failed.clear()
                fails = self.failed.setdefault(key, [0, 0])
                fails[0] += 1
                if fails[0] >= 8:
                    self.failed[key] = [0, time.time() + 60]
                raise Problem(401, "Wrong name or password")
            self.failed.pop(key, None)
            if current and current["guest"]:
                self.merge(current["id"], row[0])
            return self.sign_in(row[0])

    def merge(self, guest, uid):
        """A guest signs in to an account they already have: their seats and results go with them."""
        name = self.user(uid)["name"]
        for g in list(self.games.values()):
            i = g.index(guest)
            if i < 0 and g.host != guest:
                continue
            if g.host == guest:
                g.host = uid
            if i >= 0 and g.index(uid) < 0:
                g.players[i]["id"] = uid
                g.rename(uid, name)
            elif i >= 0 and g.status == "lobby":        # the account already has a seat here
                g.remove_player(guest)
            elif i >= 0:
                g.players[i]["auto"] = True
            g.touch()
            self.changed(g)
        with self.store.db as db:
            for row, data in db.execute("SELECT id, data FROM history WHERE instr(data, ?)", (guest,)).fetchall():
                game = json.loads(data)
                if not any(p["id"] == uid for p in game["players"]):
                    for p in game["players"]:
                        if p["id"] == guest:
                            p["id"] = uid
                    db.execute("UPDATE history SET data=? WHERE id=?", (json.dumps(game), row))
            db.execute("DELETE FROM sessions WHERE user_id=?", (guest,))
            db.execute("DELETE FROM users WHERE id=?", (guest,))

    def stats(self, uid, people_only):
        totals, mine = {}, []
        names = dict(self.store.db.execute("SELECT id, name FROM users WHERE name_key IS NOT NULL"))
        for gid, at, data in self.store.db.execute("SELECT id, at, data FROM history ORDER BY id DESC"):
            game = json.loads(data)
            seats = game["players"]
            if people_only and sum(not p["bot"] for p in seats) < 2:
                continue
            if any(p["id"] == uid for p in seats) and len(mine) < 50:
                mine.append({"at": at, "maxPip": game["maxPip"], "players": [
                    {"name": names.get(p["id"], p["name"]), "scores": p["scores"],
                     "total": p["total"], "won": p["won"], "you": p["id"] == uid} for p in seats]})
            for p in seats:
                if p["id"] not in names:
                    continue
                t = totals.setdefault(p["id"], {
                    "name": names[p["id"]], "you": p["id"] == uid, "games": 0, "wins": 0,
                    "rounds": 0, "roundsWon": 0, "points": 0, "best": None})
                t["games"] += 1
                t["wins"] += p["won"]
                t["rounds"] += len(p["scores"])
                t["roundsWon"] += p["roundsWon"]
                t["points"] += p["total"]
                t["best"] = p["total"] if t["best"] is None else min(t["best"], p["total"])
        board = sorted(totals.values(), key=lambda t: (-t["wins"], t["points"] / max(1, t["rounds"])))
        return {"leaderboard": board, "history": mine}

    # -- games --
    def get(self, code):
        game = self.games.get(code.upper())
        if not game:
            if code.upper() in self.ended:
                raise Problem(404, "%s ended that game" % self.ended[code.upper()])
            raise Problem(404, "No game has that code")
        return game

    def changed(self, game):
        self.dirty.add(game.code)
        self.lock.notify_all()

    def create(self, user, rules, color=None, big=False, horn=None):
        if sum(g.host == user["id"] and g.status == "lobby" for g in self.games.values()) >= 5:
            raise Problem(400, "You already have 5 games waiting to start. Close one first.")
        code = ""
        while not code or code in self.games:
            code = "".join(secrets.choice(CODE_LETTERS) for _ in range(5))
        game = self.games[code] = Game(code, user["id"], rules)
        game.big = big
        if not big:                     # a big screen only shows the trains; people join from their phones
            game.add_player(user["id"], user["name"], color=color, horn=horn)
        self.changed(game)
        return game

    def add_bot(self, game, name=None):
        taken = {p["name"].lower() for p in game.players}
        if not name or name.lower() in taken:
            name = secrets.choice([n for n in BOT_NAMES if n.lower() not in taken])
        game.add_player("bot-" + secrets.token_hex(4), name, bot=True)

    def my_games(self, uid):
        rows = []
        for g in self.games.values():
            i = g.index(uid)
            if g.status == "finished" and g.updated <= time.time() - 3600:
                continue
            for screen in [False] * (i >= 0) + [True] * (g.big and g.host == uid):
                rows.append({"code": g.code, "screen": screen, "status": g.status, "round": g.round + 1,
                             "rounds": g.total_rounds, "players": [p["name"] for p in g.players],
                             "yourTurn": g.status == "playing" and g.turn == i and not screen,
                             "canEnd": g.can_end(uid, self.online.get(g.code, ())), "at": g.updated})
        return sorted(rows, key=lambda r: -r["at"])

    def act(self, game, user, body):
        self.wake()
        kind, uid = body.get("type"), user["id"]
        if kind == "join":
            game.add_player(uid, user["name"], color=body.get("color"))
            self.changed(game)
            return {}
        pi = game.index(uid)
        host = game.host == uid
        if game.big and host and body.get("screen") is True:
            pi = -1                     # acting as the big screen, even if they also play on a phone
        if pi < 0 and not (game.big and host and kind not in ("play", "draw", "pass", "color", "horn", "name", "leave")):
            raise Problem(403, "You are not in this game")

        def number(key):
            value = body.get(key)
            if type(value) is not int:
                raise Problem(400, "Bad request")
            return value

        def lobby_host():
            if game.status != "lobby" or not host:
                raise Problem(403, "Only the host can do that, before the game starts")

        if kind == "play":
            game.play(pi, number("tile"), number("train"), number("node"))
        elif kind == "draw":
            game.draw(pi)
        elif kind == "pass":
            game.skip(pi)
        elif kind == "color":
            game.set_color(uid, number("color"))
        elif kind == "horn":
            game.set_horn(uid, number("horn"))
        elif kind == "name":                # a guest keeps the new name; an account signs in with its own
            if game.status != "lobby":
                raise Problem(400, "Names are chosen before the game starts")
            name = clean_name(body.get("name"))
            owner = self.store.one("SELECT id FROM users WHERE name_key=?", name.casefold())
            if owner and owner[0] != uid:
                raise Problem(409, "That name belongs to an account. Pick another.")
            if user["guest"]:
                self.store.run("UPDATE users SET name=? WHERE id=?", name, uid)
            game.rename(uid, name)
        elif kind == "ready":
            if game.status == "lobby":
                if not game.big or pi < 0:
                    raise Problem(400, "Only players in a Big Screen game say they're ready")
                if len(game.players) < 2:
                    raise Problem(400, "You need at least 2 players")
                was, now = game.players[pi]["ready"], body.get("ready") is not False
                game.players[pi]["ready"] = now
                game.touch()
                self.all_aboard(game, was and now)
            elif game.status == "roundEnd" and pi < 0:
                if any(not p["bot"] and not p["auto"] for p in game.players):
                    raise Problem(403, "The next round starts when everyone is ready")
                game.next_round()
            elif game.status == "roundEnd":
                game.players[pi]["ready"] = True
                game.touch()
                self.advance(game)
        elif kind == "rules":
            lobby_host()
            before = game.rules
            game.set_rules(body.get("rules"))
            if game.rules != before:
                game.unready()              # they said so to the old rules
        elif kind == "addBot":
            lobby_host()
            self.add_bot(game)
        elif kind == "kick":
            lobby_host()
            seat = number("seat")
            if not 0 <= seat < len(game.players) or seat == pi:
                raise Problem(400, "No such seat")
            game.remove_player(game.players[seat]["id"])
            self.all_aboard(game)           # the others may have been waiting for them
        elif kind == "start":
            if game.status == "lobby" and len(game.players) >= 2 and not game.can_start(
                    uid, self.online.get(game.code, ())):
                raise Problem(403, "The game starts when everyone is ready" if game.big else "Only the host can start the game")
            game.start()
        elif kind == "autopilot":           # let the computer play for someone who dropped out
            seat = number("seat")
            if not 0 <= seat < len(game.players):
                raise Problem(400, "No such seat")
            target = game.players[seat]
            if target["bot"] or target["id"] in self.online.get(game.code, ()):
                raise Problem(400, "%s is still here" % target["name"])
            target["auto"] = True
            game.touch()
        elif kind == "end":
            if not game.can_end(uid, self.online.get(game.code, ())):
                raise Problem(403, "Only the host can end this game")
            self.ended[game.code] = user["name"]
            while len(self.ended) > 200:
                del self.ended[next(iter(self.ended))]
            self.delete(game.code)
            self.lock.notify_all()
            return {}
        elif kind == "leave":
            self.presence.pop((game.code, uid), None)
            if game.status == "lobby":
                game.remove_player(uid)
                if game.host is None:
                    self.delete(game.code)
                self.all_aboard(game)
            elif game.status != "finished":
                game.players[pi]["auto"] = True
                game.touch()
        elif kind == "rematch":
            if game.status != "finished":
                raise Problem(400, "This game is not over")
            if game.next_code not in self.games:
                if game.big:
                    fresh = self.create({"id": game.host}, game.rules, big=True)
                    if pi >= 0:
                        fresh.add_player(uid, game.players[pi]["name"], color=game.players[pi]["color"], horn=game.players[pi]["horn"])
                else:
                    fresh = self.create({"id": uid, "name": game.players[pi]["name"]}, game.rules, game.players[pi]["color"], horn=game.players[pi]["horn"])
                for p in game.players:
                    if p["bot"]:
                        self.add_bot(fresh, p["name"])      # the same opponents again
                game.next_code = fresh.code
                game.touch()
            elif pi >= 0 and self.games[game.next_code].index(uid) < 0:
                self.games[game.next_code].add_player(
                    uid, game.players[pi]["name"], color=game.players[pi]["color"], horn=game.players[pi]["horn"])
                self.changed(self.games[game.next_code])
            self.changed(game)
            return {"code": game.next_code}
        else:
            raise Problem(400, "Unknown action")
        self.after(game)
        return {}

    def after(self, game):
        """Record a game the moment it finishes, then wake everyone watching."""
        if game.status == "finished" and game.code in self.games and not getattr(game, "recorded", False):
            game.recorded = True
            won = game.winners()
            data = {"maxPip": game.rules["maxPip"], "rules": game.rules, "players": [
                {"id": p["id"], "name": p["name"], "bot": p["bot"], "scores": p["scores"],
                 "total": sum(p["scores"]), "roundsWon": p["roundsWon"], "won": i in won}
                for i, p in enumerate(game.players)]}
            with self.store.db as db:       # both or neither, so a power cut can't record it twice
                db.execute("INSERT INTO history(at, data) VALUES(?,?)", (time.time(), json.dumps(data)))
                db.execute("REPLACE INTO games VALUES(?,?)", (game.code, json.dumps(game.to_dict())))
        self.changed(game)

    def delete(self, code):
        self.games.pop(code, None)
        self.online.pop(code, None)
        self.dirty.add(code)

    @staticmethod
    def all_aboard(game, again=False):
        """Start a Big Screen game once everyone aboard is ready. Nobody can do it for them. Someone alone
        with the computer players says it twice, so others get the chance to join first."""
        if game.big and game.status == "lobby":
            if len(game.players) < 2:
                game.unready()              # or the next to join would set it off
            elif game.all_ready() and (again or sum(not p["bot"] for p in game.players) > 1):
                game.start()

    def advance(self, game):
        """Deal the next round once everyone is ready: in a Big Screen game really everyone, otherwise
        those who are still here."""
        here = [p for p in game.players if not p["bot"] and not p["auto"]
                and (p["ready"] or p["id"] in self.online.get(game.code, ()))]
        if game.all_ready() if game.big else here and all(p["ready"] for p in here):
            game.next_round()
            self.after(game)

    def poll(self, code, user, version, screen=False):
        with self.lock:
            game = self.get(code)
            uid, i = user["id"], game.index(user["id"])
            if screen:
                if not game.big:
                    raise Problem(403, "That game has no big screen")
            elif i < 0:
                if game.status != "lobby":
                    raise Problem(403, "That game has already started")
                raise Problem(409, "Join first")
            if not screen and game.players[i]["auto"]:
                game.players[i]["auto"] = False      # welcome back
                game.touch()
                self.changed(game)
            seen = self.presence.setdefault((game.code, "screen:" + uid if screen else uid), [0, 0])
            seen[0] += 1
            try:
                self.lock.wait_for(lambda: game.version != version or game.code not in self.games,
                                   POLL_SECONDS)
            finally:
                seen[0] -= 1
                seen[1] = time.time()
            if game.code not in self.games:
                raise Problem(404, "%s ended this game" % self.ended.get(game.code, "The host"))
            if not screen and game.index(uid) < 0:
                raise Problem(410, "You were removed from this game")
            self.wake()
            view = game.view(uid, self.online.get(game.code, ()), screen)
            if game.next_code not in self.games:    # that rematch has been closed
                view["nextCode"] = None
            return view

    # -- the clock --
    def wake(self):
        """Nobody's thinking time should pay for the PC sleeping or the server being down."""
        now = time.time()
        if not 0 <= now - self.last_tick <= STALL:
            for g in self.games.values():
                g.clock_at = now
            self.last_tick = now

    def tick(self):
        now = time.time()
        with self.lock:
            self.wake()
            self.last_tick = now
            online = {}
            for (code, uid), (active, last) in list(self.presence.items()):
                if active or now - last < OFFLINE_AFTER:
                    online.setdefault(code, set()).add(uid)
                else:
                    del self.presence[(code, uid)]
            for g in list(self.games.values()):
                try:
                    self.tick_game(g, now, online.get(g.code, set()))
                except Exception:                   # one bad game must not stop the rest
                    if g.code not in self.faulty:
                        self.faulty.add(g.code)
                        traceback.print_exc()

    def tick_game(self, g, now, here):
        if here != self.online.get(g.code, set()):
            self.online[g.code] = here
            g.version += 1
            self.lock.notify_all()
        if now - g.updated > (KEEP_LOBBY if g.status in ("lobby", "finished") else KEEP_GAME):
            self.delete(g.code)
        elif g.status == "roundEnd" and here:
            self.advance(g)
        elif g.status == "playing":
            if not here:
                g.turn_at = now                     # nobody watching: everything waits
                g.run_clock(now, paused=True)
                return
            robot = g.me["bot"] or g.me["auto"]
            if robot and now - g.turn_at >= BOT_DELAY:
                bot_step(g)
                self.after(g)
                return
            g.run_clock(now)
            if g.out_of_time() and not robot:
                g.say("%s ran out of time." % g.me["name"])
                turn = g.turn_no
                while g.status == "playing" and g.turn_no == turn:
                    bot_step(g)
                self.after(g)

    def save(self):
        with self.lock:
            codes, self.dirty = self.dirty, set()
            if not codes:
                return
            try:
                with self.store.db as db:
                    for code in codes:
                        if code in self.games:
                            db.execute("REPLACE INTO games VALUES(?,?)",
                                       (code, json.dumps(self.games[code].to_dict())))
                        else:
                            db.execute("DELETE FROM games WHERE code=?", (code,))
            except Exception:                       # a full disk, say: try again next time
                self.dirty |= codes
                raise

    def clock(self):
        n = 0
        while True:
            time.sleep(0.1)
            n += 1
            try:
                self.tick()
                if n % 12 == 0:
                    self.save()
            except Exception:
                traceback.print_exc()


# ---- HTTP ------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "MexicanTrain", ""
    timeout = 60
    app = invite_base = None
    public_url = False
    port = 8080

    def log_message(self, *args):
        pass

    def reply(self, status, body, kind="application/json", etag=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache" if kind != "application/json" else "no-store")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                         "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_request(self):
        try:
            url = urlsplit(self.path)
            body = self.read_body()
            if url.path.startswith("/api/"):
                self.reply(200, self.api(url.path[5:], parse_qs(url.query), body))
            elif self.command == "POST":
                raise Problem(404, "Not found")
            else:
                self.static(url.path)
        except Problem as e:
            self.reply(e.status, {"error": str(e)})
        except RuleError as e:
            self.reply(400, {"error": str(e)})
        except (ConnectionError, socket.timeout):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self.reply(500, {"error": "Something broke on the server"})

    do_GET = do_HEAD = do_POST = handle_request

    def read_body(self):
        if self.command != "POST":
            return {}
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= 20000:
            self.close_connection = True
            # Closing with unread data resets the connection and can lose the reply.
            left = min(max(size, 0), 1 << 20)
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
            raise Problem(413, "Request too large")
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
            json.dumps(body, ensure_ascii=False).encode()       # half a character can't be stored
        except (ValueError, RecursionError):
            raise Problem(400, "Bad request")
        if not isinstance(body, dict):
            raise Problem(400, "Bad request")
        return body

    def static(self, path):
        name = "index.html" if path == "/" else path[1:]
        full = os.path.join(WEB, name)
        # Flat folder: a plain file name is the only thing ever served.
        if not re.fullmatch(r"[a-z0-9_-]+\.[a-z0-9]+", name) or not os.path.isfile(full):
            raise Problem(404, "Not found")
        kind = TYPES.get(os.path.splitext(name)[1], "application/octet-stream")
        info = os.stat(full)
        etag = '"%x-%x"' % (info.st_mtime_ns, info.st_size)     # unchanged files are not sent again
        if self.headers.get("If-None-Match") == etag:
            return self.reply(304, b"", kind, etag)
        with open(full, "rb") as f:
            self.reply(200, f.read(), kind, etag)

    def api(self, path, query, body):
        app, post = self.app, self.command == "POST"
        header = self.headers.get("Authorization") or ""
        token = header[7:] if header.startswith("Bearer ") else ""
        with app.lock:
            user = app.user_from_token(token) if token else None
        if path == "info":
            # Worked out each time: Wi-Fi may connect, or the address change, after the server starts.
            return {"app": "mexican-train", "inviteBase": self.invite_base or lan_url(self.port),
                    "publicUrl": self.public_url, "rules": DEFAULT_RULES}
        if post and path == "register":
            return app.register(body, user)
        if post and path == "login":
            return app.login(body, user)
        if post and path == "guest":
            return app.guest(body)
        if not user:
            raise Problem(401, "Please sign in")
        parts = path.split("/")
        if parts[0] == "games" and len(parts) == 2 and not post:
            version = query.get("v", ["0"])[0]
            return app.poll(parts[1], user, int(version) if re.fullmatch("[0-9]{1,18}", version) else 0,
                            query.get("screen") == ["1"])
        with app.lock:
            if post and path == "logout":
                app.store.run("DELETE FROM sessions WHERE hash=?", app.token_hash(token))
                return {}
            if path == "me":
                return {"user": user, "games": app.my_games(user["id"])}
            if path == "stats":
                return app.stats(user["id"], query.get("people") == ["1"])
            if post and path == "games":
                return {"code": app.create(user, body.get("rules"), body.get("color"), body.get("big") is True).code}
            if post and parts[0] == "games" and len(parts) == 2:
                return app.act(app.get(parts[1]), user, body)
        raise Problem(404, "Not found")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    # On Windows, address reuse would let two servers share one port.
    allow_reuse_address = os.name != "nt"

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, socket.timeout)):
            super().handle_error(request, client_address)


def lan_address():
    """This PC's address on the local network. Connecting UDP sends no traffic."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def lan_url(port):
    return "http://%s:%d" % (lan_address(), port)


def main():
    ap = argparse.ArgumentParser(description="Mexican Train game server")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="0.0.0.0", help="address to listen on (default: all)")
    ap.add_argument("--data", default=os.path.join(HERE, "data"), help="folder for the database")
    ap.add_argument("--public-url", help="address to put in invites, if not this PC's own")
    ap.add_argument("--reset-password", metavar="NAME", help="set a new password, then exit")
    args = ap.parse_args()

    os.makedirs(args.data, exist_ok=True)
    store = Store(os.path.join(args.data, "mexican-train.db"))
    if args.reset_password:
        key = " ".join(args.reset_password.split()).casefold()
        row = store.one("SELECT id FROM users WHERE name_key=?", key)
        if not row:
            sys.exit("No account has that name.")
        password = getpass.getpass("New password: ")
        if len(password) < 4:
            sys.exit("Passwords need at least 4 characters.")
        store.run("UPDATE users SET password=? WHERE id=?", hash_password(password), row[0])
        store.run("DELETE FROM sessions WHERE user_id=?", row[0])
        print("Done. They need to sign in again.")
        return

    app = Handler.app = App(store)
    Handler.port, Handler.public_url = args.port, bool(args.public_url)
    private = args.host in ("127.0.0.1", "localhost", "::1")
    if args.public_url or private:
        Handler.invite_base = (args.public_url or "http://localhost:%d" % args.port).rstrip("/")
    others = ("only this PC can connect, because of --host" if private and not args.public_url
              else Handler.invite_base or lan_url(args.port))
    try:
        server = Server((args.host, args.port), Handler)
    except OSError as e:
        sys.exit("Can't use port %d (%s). Try: python3 server.py --port 8090" % (args.port, e.strerror))

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    threading.Thread(target=app.clock, daemon=True).start()
    print("Mexican Train is running. Leave this window open.\n"
          "  On this PC:     http://localhost:%d\n  Everyone else:  %s\n"
          "Press Ctrl+C to stop. Games in progress are saved." % (args.port, others),
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    app.save()
    print("Saved. Goodbye.")


if __name__ == "__main__":
    main()
