"""Mexican Train rules engine. No I/O, no networking, no clocks except timestamps.

A tile is one int, low*16+high. A train is a tree of nodes, because the "splits"
house rule lets a double fork. Without splits it is always a simple chain.
"""
import random
import time

HORNS = 10          # horns on offer (web/snd-horn*.mp3), also more than there are seats
COLORS = 10         # train colors on offer, more than there are seats; the Mexican Train has its own
SETS = {6: 3, 9: 5, 12: 7, 15: 9}           # highest pip -> most players; the Mexican Train takes the last place

DEFAULT_RULES = {
    "maxPip": 12,            # 6, 9, 12, 15
    "rounds": 0,             # 0 = one round per double in the set
    "firstDouble": -1,       # the first engine: -1 = highest double, -2 = random every round, or 0 to maxPip
    "handSize": 0,           # 0 = automatic from player count
    "splits": "none",        # where a covered double may take a second branch: "none" | "mexican" | "all"
    "mexicanOpens": "lap",   # "start" | "lap" (after everyone's first turn) | "round2"
    "ownTrainFirst": False,  # must start your own train before playing elsewhere
    "longFirstTurn": False,  # lay as many tiles as you can when starting your train
    "coverDoubles": True,    # an open double must be covered before anything else
    "chainDoubles": False,   # may play further doubles before covering the first
    "finishOnDouble": False, # may go out on an uncovered double
    "mustPlay": True,        # may not draw while holding a playable tile
    "drawUntil": False,      # keep drawing until something is playable
    "showMoves": False,      # the page highlights playable tiles in your hand
    "autoArrange": False,    # the page offers the Arrange button
    "doubleBlank": 0,        # penalty for being caught with 0|0: 0, 25, 50
    "clock": "none",         # "none" | "turn" (limit per turn) | "game" (chess clock)
    "turnSeconds": 60,       # used by "turn"
    "gameMinutes": 10,       # used by "game": each player's thinking time, all rounds
}
CHOICES = {
    "maxPip": tuple(SETS), "splits": ("none", "mexican", "all"), "mexicanOpens": ("start", "lap", "round2"),
    "doubleBlank": (0, 25, 50), "clock": ("none", "turn", "game"),
    "turnSeconds": (15, 30, 60, 90, 120), "gameMinutes": (3, 5, 10, 15, 20, 30, 45),
}
OVERTIME = 10       # seconds per turn once a player's chess clock is empty


class RuleError(Exception):
    """An action the rules do not allow. The message is shown to the player."""


def clean_rules(raw):
    rules = dict(DEFAULT_RULES)
    if isinstance(raw, dict) and "noSplits" in raw and "splits" not in raw:     # saved by an earlier version
        raw = dict(raw, splits="all" if raw["noSplits"] is False else "none")
    for key, default in DEFAULT_RULES.items():
        if not isinstance(raw, dict) or key not in raw:
            continue
        value = raw[key]
        if type(value) is not type(default):
            raise RuleError("Bad value for rule %s" % key)
        if key in CHOICES and value not in CHOICES[key]:
            raise RuleError("Bad value for rule %s" % key)
        rules[key] = value
    rules["rounds"] = max(0, min(rules["maxPip"] + 1, rules["rounds"]))
    rules["handSize"] = max(0, min(30, rules["handSize"]))
    if not -2 <= rules["firstDouble"] <= rules["maxPip"]:      # not in this set
        rules["firstDouble"] = -1
    return rules


def tile(a, b):
    return min(a, b) * 16 + max(a, b)


def ends(t):
    return t >> 4, t & 15


def is_double(t):
    return t >> 4 == t & 15


def full_set(max_pip):
    return [tile(a, b) for a in range(max_pip + 1) for b in range(a, max_pip + 1)]


def auto_hand(max_pip, n):
    table = {
        6: {2: 8, 3: 7, 4: 5},
        9: {2: 13, 3: 13, 4: 10, 5: 8, 6: 7},
        12: {2: 15, 3: 15, 4: 15, 5: 12, 6: 12, 7: 10, 8: 10},
        15: {2: 17, 3: 17, 4: 17, 5: 15, 6: 15, 7: 13, 8: 13, 9: 11, 10: 11},
    }
    return table[max_pip][n]


class Game:
    def __init__(self, code, host, rules):
        self.code = code
        self.host = host
        self.rules = clean_rules(rules)
        self.big = False                # the trains are on a shared screen; the host need not play
        self.status = "lobby"           # lobby | playing | roundEnd | finished
        self.players = []
        self.round = 0
        self.engine = 0
        self.engines = []               # the doubles used so far
        self.boneyard = []
        self.trains = []                # one per player, then the Mexican Train
        self.turn = 0
        self.turn_no = 0
        self.drawn = False              # has drawn since last playing a double
        self.plays = 0                  # tiles laid this turn
        self.extra = False              # owes a play after a double
        self.long_run = False
        self.doubles = []               # uncovered doubles, oldest first: [train, node]
        self.passes = 0
        self.last_play = None
        self.round_winner = None
        self.next_code = None
        self.log = []
        self.version = random.randrange(1, 1 << 30)
        self.turn_at = self.updated = time.time()
        self.clock_at = self.turn_at    # thinking time is charged up to this moment
        self.turn_left = 0.0            # seconds left this turn (or of overtime)

    # ---- saving -------------------------------------------------------
    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, data):
        g = cls(data["code"], data["host"], data["rules"])
        g.__dict__.update(data)
        g.rules = clean_rules(data["rules"])
        for p in g.players:                 # games saved before colors could be chosen
            if "color" not in p:
                p["color"] = g.free_color()
            if "horn" not in p:
                p["horn"] = g.free_horn()
        return g

    # ---- lobby --------------------------------------------------------
    def touch(self):
        self.version += 1
        self.updated = time.time()

    def index(self, pid):
        for i, p in enumerate(self.players):
            if p["id"] == pid:
                return i
        return -1

    def free_color(self):
        used = {p.get("color") for p in self.players}
        return next(c for c in range(COLORS) if c not in used)

    def free_horn(self):
        used = {p.get("horn") for p in self.players}
        return random.choice([h for h in range(HORNS) if h not in used])

    def set_color(self, pid, color):
        self.choose(pid, "color", color, COLORS)

    def set_horn(self, pid, horn):
        self.choose(pid, "horn", horn, HORNS)

    def choose(self, pid, what, value, count):
        """Give a person the color or horn they ask for. A computer player steps aside; a person does not."""
        if self.status != "lobby":
            raise RuleError("%ss are chosen before the game starts" % what.capitalize())
        if type(value) is not int or not 0 <= value < count:
            raise RuleError("No such %s" % what)
        me = self.players[self.index(pid)]
        owner = next((p for p in self.players if p[what] == value and p is not me), None)
        if owner and not owner["bot"]:
            raise RuleError("%s already has that %s" % (owner["name"], what))
        if owner:
            owner[what] = me[what]          # swap, which works even with every one in use
        me[what] = value
        self.touch()

    def add_player(self, pid, name, bot=False, color=None, horn=None):
        if self.status != "lobby":
            raise RuleError("That game has already started")
        if self.index(pid) >= 0:
            return
        if len(self.players) >= SETS[self.rules["maxPip"]]:
            raise RuleError("That game is full")
        self.players.append({"id": pid, "name": self.free_name(name), "bot": bot, "auto": False,
                             "color": self.free_color(), "horn": self.free_horn(), "hand": [], "scores": [], "bank": 0.0, "roundsWon": 0, "ready": False})
        for pick, value in ((self.set_color, color), (self.set_horn, horn)):
            if value is not None:
                try:
                    pick(pid, value)
                except RuleError:
                    pass                    # taken: keep the free one
        self.touch()

    def free_name(self, name, but=None):
        """The name, numbered if someone else at the table already has it."""
        taken = {p["name"].casefold() for p in self.players if p is not but}
        unique, k = name, 2
        while unique.casefold() in taken:
            unique, k = "%s %d" % (name, k), k + 1
        return unique

    def rename(self, pid, name):
        i = self.index(pid)
        if i >= 0:
            self.players[i]["name"] = self.free_name(name, self.players[i])
            self.touch()

    def remove_player(self, pid):
        self.players = [p for p in self.players if p["id"] != pid]
        if self.host == pid and not self.big:
            humans = [p for p in self.players if not p["bot"]]
            self.host = humans[0]["id"] if humans else None
        self.touch()

    def can_start(self, pid, online=()):
        """The host, or anyone if the host is gone. A Big Screen game starts by itself once everyone is
        ready, so there it takes a table of only computer players."""
        if self.status != "lobby" or len(self.players) < 2:
            return False
        if self.big:
            return pid == self.host and all(p["bot"] for p in self.players)
        return pid == self.host or (self.index(pid) >= 0 and self.host not in online)

    def all_ready(self):
        """Whether everyone aboard, apart from the computer, has said so."""
        people = [p for p in self.players if not p["bot"] and not p["auto"]]
        return bool(people) and all(p["ready"] for p in people)

    def unready(self):
        for p in self.players:
            p["ready"] = False

    def can_end(self, pid, online=()):
        """The host may close a game for good; so may anyone once the host has walked away."""
        if self.status == "finished":
            return False
        if self.big:
            return pid == self.host or (self.index(pid) >= 0 and "screen:%s" % self.host not in online)
        if self.index(pid) < 0:
            return False
        host = next((p for p in self.players if p["id"] == self.host), None)
        return host is None or host["id"] == pid or host["auto"] or host["id"] not in online

    def set_rules(self, raw):
        rules = clean_rules(raw)
        if len(self.players) > SETS[rules["maxPip"]]:
            most = SETS[rules["maxPip"]]
            raise RuleError("A double-%d set takes %d players and the Mexican Train. Remove %d first."
                            % (rules["maxPip"], most, len(self.players) - most))
        self.rules = rules
        self.touch()

    def start(self):
        if self.status != "lobby":
            raise RuleError("The game has already started")
        if len(self.players) < 2:
            raise RuleError("You need at least 2 players. Add a computer player?")
        self.round, self.engines = 0, []
        for p in self.players:
            p["bank"] = self.rules["gameMinutes"] * 60.0
        self.deal()

    # ---- rounds -------------------------------------------------------
    @property
    def total_rounds(self):
        return self.rules["rounds"] or self.rules["maxPip"] + 1

    @property
    def mexican(self):
        return len(self.players)

    def deal(self):
        n, top = len(self.players), self.rules["maxPip"]
        first = self.rules["firstDouble"]
        if first == -2:
            self.engine = random.choice([d for d in range(top + 1) if d not in self.engines])
        else:                               # one lower each round, and from the double blank back to the top
            self.engine = ((top if first < 0 else first) - self.round) % (top + 1)
        self.engines = self.engines + [self.engine]
        tiles = [t for t in full_set(top) if t != tile(self.engine, self.engine)]
        random.shuffle(tiles)
        size = self.rules["handSize"] or auto_hand(top, n)
        size = min(size, len(tiles) // n)
        for p in self.players:
            p["hand"] = [tiles.pop() for _ in range(size)]
            p["ready"] = False
        self.boneyard = tiles
        self.trains = [{"open": False, "nodes": []} for _ in range(n + 1)]
        self.trains[n]["open"] = True
        self.doubles, self.passes, self.turn_no = [], 0, 0
        self.last_play = self.round_winner = None
        self.status = "playing"
        self.turn = random.randrange(n)     # anyone may go first, every round
        self.say("Stop %d: the engine is the double %d. %s goes first."
                 % (self.round + 1, self.engine, self.me["name"]))
        self.begin_turn()
        self.touch()

    def end_round(self, winner):
        for i, p in enumerate(self.players):
            score = sum(self.pips(t) for t in p["hand"])
            p["scores"].append(score)
            p["ready"] = False
            if i == winner:
                p["roundsWon"] += 1
        self.round_winner = winner
        self.doubles = []
        stuck = "Nobody can move." if self.rules["mustPlay"] else "Everyone passed."
        self.say("%s emptied their hand and wins the round!" % self.players[winner]["name"]
                 if winner is not None else stuck + " The round is blocked.")
        self.status = "finished" if self.round + 1 >= self.total_rounds else "roundEnd"

    def pips(self, t):
        return self.rules["doubleBlank"] if t == 0 else sum(ends(t))

    def next_round(self):
        if self.status != "roundEnd":
            raise RuleError("The round is still going")
        self.round += 1
        self.deal()

    def winners(self):
        best = min(sum(p["scores"]) for p in self.players)
        return [i for i, p in enumerate(self.players) if sum(p["scores"]) == best]

    # ---- what is legal ------------------------------------------------
    @property
    def me(self):
        return self.players[self.turn]

    def splits(self, ti):
        """Whether the doubles on this train may take a second branch."""
        return self.rules["splits"] == "all" or (self.rules["splits"] == "mexican" and ti == self.mexican)

    def open_ends(self, ti):
        """[(node index, value)]; node -1 is the engine itself."""
        nodes = self.trains[ti]["nodes"]
        if not nodes:
            return [(-1, self.engine)]
        kids = [0] * len(nodes)
        for nd in nodes:
            if nd["parent"] >= 0:
                kids[nd["parent"]] += 1
        split = self.splits(ti)
        return [(i, nd["out"]) for i, nd in enumerate(nodes)
                if kids[i] == 0 or (split and kids[i] == 1 and is_double(nd["tile"]))]

    def mexican_open(self):
        mode = self.rules["mexicanOpens"]
        return (mode == "start" or (mode == "lap" and self.turn_no >= len(self.players))
                or (mode == "round2" and self.round >= 1))

    def accessible(self, ti):
        if ti == self.turn:
            return True
        if self.rules["ownTrainFirst"] and not self.trains[self.turn]["nodes"]:
            return False
        return self.mexican_open() if ti == self.mexican else self.trains[ti]["open"]

    def run_can_stop(self):
        return self.long_run and self.plays > 0 and not self.extra

    def legal(self):
        """Every legal [tile, train, node] for the player whose turn it is."""
        hand, moves = self.me["hand"], []

        def fit(ti, node, value, only_doubles=False):
            for t in hand:
                if value in ends(t) and (not only_doubles or is_double(t)):
                    moves.append([t, ti, node])

        def everywhere(only_doubles=False):
            for ti in range(len(self.trains)):
                if self.accessible(ti) and not (self.run_can_stop() and ti != self.turn):
                    for node, value in self.open_ends(ti):
                        fit(ti, node, value, only_doubles)

        if self.status != "playing":
            return []
        if self.doubles:
            ti, node = self.doubles[0]
            fit(ti, node, self.trains[ti]["nodes"][node]["out"])
            if self.rules["chainDoubles"] and self.extra:
                everywhere(only_doubles=True)
        else:
            everywhere()
        return moves

    def can_draw(self, moves):
        if self.status != "playing" or not self.boneyard or self.run_can_stop():
            return False
        if moves and self.rules["mustPlay"]:
            return False
        return not self.drawn or (self.rules["drawUntil"] and not moves)

    def can_pass(self, moves):
        if self.status != "playing":
            return False
        if self.run_can_stop():
            return True
        if moves and self.rules["mustPlay"]:
            return False
        if not self.boneyard:
            return True
        return self.drawn and not (self.rules["drawUntil"] and not moves)

    # ---- actions ------------------------------------------------------
    def check_turn(self, pi):
        if self.status != "playing":
            raise RuleError("The round is not in progress")
        if pi != self.turn:
            raise RuleError("It is not your turn")
        self.run_clock()

    def play(self, pi, t, ti, node):
        self.check_turn(pi)
        if [t, ti, node] not in self.legal():
            raise RuleError(self.why_not(t))
        p, train = self.me, self.trains[ti]
        value = self.engine if node < 0 else train["nodes"][node]["out"]
        a, b = ends(t)
        p["hand"].remove(t)
        train["nodes"].append({"tile": t, "in": value, "out": b if a == value else a,
                               "parent": node})
        here = [ti, len(train["nodes"]) - 1]
        self.last_play = here
        self.doubles = [d for d in self.doubles if d != [ti, node]]
        self.passes, self.plays = 0, self.plays + 1
        self.say("%s played [%d|%d] on %s." % (p["name"], a, b, self.train_name(ti)))
        if ti == self.turn and train["open"]:
            train["open"] = False
            self.say("%s's train is closed again." % p["name"])
        dbl = is_double(t)
        if dbl and self.rules["coverDoubles"]:
            self.doubles.append(here)
        # With no boneyard there is nothing left to draw and cover it with, so an empty hand always wins.
        if not p["hand"] and (not dbl or self.rules["finishOnDouble"] or not self.boneyard):
            self.end_round(self.turn)
            self.touch()
            return
        if len(p["hand"]) == 1:
            self.say("%s has one tile left!" % p["name"])
        self.drop_dead_doubles()
        self.extra, self.drawn = dbl, False
        if ti != self.turn:
            self.long_run = False
        if not dbl and not (self.long_run and self.legal()):
            self.end_turn()
        else:
            self.settle()
        self.turn_at = time.time()
        self.touch()

    def draw(self, pi):
        self.check_turn(pi)
        moves = self.legal()
        if not self.can_draw(moves):
            raise RuleError("You have a tile you can play" if moves and self.rules["mustPlay"]
                            else "You can't draw right now")
        self.me["hand"].append(self.boneyard.pop())
        self.drawn, self.passes = True, 0
        self.say("%s drew a tile." % self.me["name"])
        self.settle()
        self.turn_at = time.time()
        self.touch()

    def skip(self, pi):
        self.check_turn(pi)
        if not self.can_pass(self.legal()):
            raise RuleError("You can't pass right now")
        self.do_pass()
        self.turn_at = time.time()
        self.touch()

    # ---- turn flow ----------------------------------------------------
    def do_pass(self):
        if self.run_can_stop():
            self.end_turn()
            return
        train = self.trains[self.turn]
        self.say("%s can't play and passes." % self.me["name"] if not self.legal()
                 else "%s passes." % self.me["name"])
        if train["open"]:
            self.passes += 1
        else:                       # a newly opened train gives others new options
            train["open"] = True
            self.passes = 0
            self.say("%s's train is now open to everyone." % self.me["name"])
        if self.passes >= len(self.players):
            self.end_round(None)
        else:
            self.end_turn()

    def end_turn(self):
        self.turn = (self.turn + 1) % len(self.players)
        self.turn_no += 1
        self.begin_turn()

    def begin_turn(self):
        self.drawn = self.extra = False
        self.plays = 0
        self.long_run = self.rules["longFirstTurn"] and not self.trains[self.turn]["nodes"]
        self.turn_at = self.clock_at = time.time()
        self.turn_left = float(self.rules["turnSeconds"] if self.rules["clock"] == "turn" else OVERTIME)
        self.settle()

    # ---- clocks -------------------------------------------------------
    def run_clock(self, now=None, paused=False):
        """Charge the current player for time since the last call."""
        now = now or time.time()
        spent, self.clock_at = max(0.0, now - self.clock_at), now
        if (paused or self.status != "playing" or self.rules["clock"] == "none"
                or self.me["bot"] or self.me["auto"]):
            return
        if self.rules["clock"] == "game":
            from_bank = min(spent, self.me["bank"])
            self.me["bank"] -= from_bank
            spent -= from_bank
        self.turn_left -= spent

    def out_of_time(self):
        return (self.rules["clock"] != "none" and self.turn_left < -0.7   # allow for lag
                and (self.rules["clock"] == "turn" or self.me["bank"] <= 0))

    def seconds_left(self):
        if self.status != "playing" or self.rules["clock"] == "none" or self.me["bot"] or self.me["auto"]:
            return None
        self.run_clock()
        if self.rules["clock"] == "game" and self.me["bank"] > 0:
            return self.me["bank"]
        return max(0.0, self.turn_left)

    def settle(self):
        """Pass automatically when the player has no choice left."""
        if self.status == "playing":
            moves = self.legal()
            if not moves and not self.can_draw(moves):
                self.do_pass()

    def drop_dead_doubles(self):
        """A double nobody can ever cover (every such tile is down) stops blocking."""
        if not self.doubles:
            return
        seen = [0] * 16
        seen[self.engine] += 1
        for train in self.trains:
            for nd in train["nodes"]:
                for v in set(ends(nd["tile"])):
                    seen[v] += 1
        full = self.rules["maxPip"] + 1
        self.doubles = [d for d in self.doubles
                        if seen[self.trains[d[0]]["nodes"][d[1]]["out"]] < full]

    # ---- words --------------------------------------------------------
    def train_name(self, ti):
        if ti == self.mexican:
            return "the Mexican Train"
        return "their own train" if ti == self.turn else self.players[ti]["name"] + "'s train"

    def why_not(self, t):
        if t not in self.me["hand"]:
            return "You don't have that tile"
        if self.doubles:
            ti, node = self.doubles[0]
            return "The double %d must be covered first" % self.trains[ti]["nodes"][node]["out"]
        return "That tile can't go there"

    def say(self, text):
        self.log = (self.log + [text])[-60:]

    # ---- what one player may see ---------------------------------------
    def view(self, pid, online=(), screen=False):
        """What one person may see. A big screen gets no hand, even if its owner is also playing."""
        pi = -1 if screen else self.index(pid)
        reveal = self.status in ("roundEnd", "finished")
        mine = self.status == "playing" and pi == self.turn
        moves = self.legal() if mine else []
        return {
            "code": self.code, "version": self.version, "status": self.status,
            "rules": self.rules, "you": pi, "host": self.index(self.host), "canEnd": self.can_end(pid, online),
            "canStart": self.can_start(pid, online),
            "big": self.big, "isHost": self.host == pid,
            "maxPlayers": SETS[self.rules["maxPip"]],
            "round": self.round, "rounds": self.total_rounds, "engine": self.engine,
            "boneyard": len(self.boneyard), "trains": self.trains,
            "mexicanOpen": bool(self.trains) and self.mexican_open(),
            "turn": self.turn, "turnNo": self.turn_no, "doubles": self.doubles, "lastPlay": self.last_play,
            "roundWinner": self.round_winner, "nextCode": self.next_code,
            "winners": self.winners() if self.status == "finished" else [],
            "log": self.log[-25:],
            "secondsLeft": self.seconds_left(),
            "overtime": self.rules["clock"] == "game" and self.me["bank"] <= 0 if self.players else False,
            "hand": self.players[pi]["hand"] if pi >= 0 else [],
            "legal": moves, "canDraw": mine and self.can_draw(moves),
            "canPass": mine and self.can_pass(moves), "canStop": mine and self.run_can_stop(),
            "players": [{
                "name": p["name"], "color": p["color"], "horn": p["horn"], "bot": p["bot"], "auto": p["auto"], "ready": p["ready"],
                "online": p["bot"] or p["id"] in online, "count": len(p["hand"]),
                "scores": p["scores"], "total": sum(p["scores"]), "roundsWon": p["roundsWon"],
                "bank": p["bank"] if self.rules["clock"] == "game" and not p["bot"] else None,
                "hand": p["hand"] if reveal else None,
            } for p in self.players],
        }


# ---- computer player ----------------------------------------------------
def longest_run(hand, value, budget=3000):
    """Heaviest chain of tiles from `hand` starting at `value`, within a search budget."""
    best, left = [0, []], [budget]

    def walk(rest, v, chain, weight):
        if weight > best[0]:
            best[0], best[1] = weight, list(chain)
        for t in rest:
            a, b = ends(t)
            if v in (a, b) and left[0] > 0:
                left[0] -= 1
                chain.append(t)
                walk([x for x in rest if x != t], b if a == v else a, chain, weight + 6 + a + b)
                chain.pop()

    walk(sorted(hand, reverse=True), value, [], 0)
    return best[1]


def bot_step(g):
    """Take one action for whoever's turn it is, using only what they can see."""
    pi, moves = g.turn, g.legal()
    if not moves:
        return g.draw(pi) if g.can_draw(moves) else g.skip(pi)
    hand = g.me["hand"]
    tails = g.open_ends(pi)
    plan = longest_run(hand, tails[-1][1])

    def score(move):
        t, ti, _ = move
        s = sum(ends(t)) + random.random()
        if ti == pi:
            s += 40 if plan and t == plan[0] else -10
            if g.trains[pi]["open"]:
                s += 25
        elif t not in plan:
            s += 45                     # dump tiles our own train has no use for
        if is_double(t):
            covered = any(x != t and ends(t)[0] in ends(x) for x in hand)
            s += 15 if covered or len(hand) == 1 else -30
        return s

    g.play(pi, *max(moves, key=score))
