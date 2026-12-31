"""The app plays offline with web/engine.js, a copy of game.py. Play the same games through both and
compare everything after every step. Needs Node or Chrome to run the JavaScript, or it is skipped."""
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import game

GAMES = 60
CHROMES = ["google-chrome", "chromium", "chromium-browser", "chrome",
           r"C:\Program Files\Google\Chrome\Application\chrome.exe",
           "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
IGNORE = ("version", "updated")

REPLAY = """
const cases = %s;
let answer = "same";
try {
  let now = 0;
  Engine.env.now = () => now;
  Engine.env.random = () => 0;
  const flat = v => Array.isArray(v) ? v.map(flat) : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map(k => [k, flat(v[k])]))
    : typeof v === "number" ? Math.round(v * 1000) / 1000 : v;
  const text = v => JSON.stringify(flat(v));
  outer: for (const [n, c] of cases.entries()) {
    let g;
    for (const [k, s] of c.entries()) {
      now = s.now;
      let error = null;
      try {
        if (s.deal) g = Engine.Game.from(s.deal);
        else if (s.act === "bot") Engine.botStep(g);
        else if (s.act === "clock") g.runClock();
        else g[s.act](...s.args);
      } catch (e) { if (!(e instanceof Engine.RuleError)) throw e; error = e.message; }
      const got = { state: { ...g }, view: g.view("p0"), out: g.outOfTime(), error };
      for (const o of [got.state, got.view]) { delete o.version; delete o.updated; }
      for (const part of ["error", "out", "state", "view"]) for (const key of got[part] && part.length > 3 && part !== "error" ? new Set([...Object.keys(got[part]), ...Object.keys(s[part])]) : [null]) {
        const a = text(key ? got[part][key] : got[part]), b = text(key ? s[part][key] : s[part]);
        if (a !== b) { answer = `game ${n} step ${k} (${s.act || "deal"}) ${part}.${key}: js ${a} python ${b}`; break outer; }
      }
    }
  }
} catch (e) { answer = "crashed: " + e.stack; }
"""


def run_js(source):
    """Run a script and return its `answer`, or None if there is nothing here to run it."""
    node = shutil.which("node")
    chrome = next((p for p in map(shutil.which, CHROMES) if p), None)
    if not (node or chrome):
        return None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) \
            else tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "run.js" if node else "run.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source + "\nconsole.log(answer);" if node else
                    "<!DOCTYPE html><meta charset=utf-8><pre></pre><script>%s\ndocument.querySelector('pre').textContent = answer;"
                    "document.querySelector('script').remove();</script>" % source.replace("</", "<\\/"))
        if node:
            return subprocess.run([node, path], capture_output=True, encoding="utf-8", timeout=120).stdout.strip()
        page = subprocess.run([chrome, "--headless", "--disable-gpu", "--no-first-run", "--user-data-dir=" + os.path.join(d, "p"),
                               "--dump-dom", "file:///" + path.replace("\\", "/")],
                              capture_output=True, encoding="utf-8", timeout=120).stdout
        return unescape(page.split("<pre>")[1].split("</pre>")[0])


def random_rules(rnd):
    rules = {k: rnd.random() < .5 for k, v in game.DEFAULT_RULES.items() if isinstance(v, bool)}
    rules.update({k: rnd.choice(v) for k, v in game.CHOICES.items()})
    rules["firstDouble"] = rnd.randrange(-2, rules["maxPip"] + 1)
    rules["rounds"], rules["handSize"] = rnd.choice([1, 2, 3]), rnd.choice([0, 0, 5, 7, 30])
    return rules


def record(seed):
    """Play one game in Python, noting each action and everything that is true after it."""
    rnd, steps, now = random.Random(seed), [], [1000.0]
    with mock.patch.object(game, "time", mock.Mock(time=lambda: now[0])), \
            mock.patch.object(game.random, "random", lambda: 0.0):
        rules = random_rules(rnd)
        g = game.Game("TEST", "p0", rules)
        for i in range(rnd.randint(2, game.SETS[g.rules["maxPip"]])):
            g.add_player("p%d" % i, "P%d" % i, bot=i > 0 and rnd.random() < .7)
        g.start()

        def note(error=None, **step):
            state, view = g.to_dict(), g.view("p0", {p["id"] for p in g.players})
            steps.append(json.loads(json.dumps(dict(step, now=now[0], error=error, out=g.out_of_time(), view={
                k: v for k, v in view.items() if k not in IGNORE}, state={k: v for k, v in state.items() if k not in IGNORE}))))
        note(deal=json.loads(json.dumps(g.to_dict())))
        rounds = g.round
        while g.status != "finished" and len(steps) < 700:
            now[0] += rnd.choice([.1, .5, 3, 20])
            if g.status == "roundEnd":
                g.next_round()              # each side shuffles its own way, so hand over the deal
                note(deal=json.loads(json.dumps(g.to_dict())))
                continue
            moves, roll = g.legal(), rnd.random()
            if roll < .1:
                g.run_clock()
                note(act="clock")
                continue
            if roll < .55:
                game.bot_step(g)
                note(act="bot")
                continue
            if roll < .65:                  # something that may well not be allowed
                args = [rnd.randrange(len(g.players)), rnd.choice(game.full_set(g.rules["maxPip"])), rnd.randrange(len(g.trains)), -1]
                name = rnd.choice(["play", "draw", "skip"])
                args = args if name == "play" else args[:1]
            elif moves and roll < .97:
                name, args = "play", [g.turn] + rnd.choice(moves)
            else:
                name, args = rnd.choice(["draw", "skip"]), [g.turn]
            error = None
            try:
                getattr(g, name)(*args)
            except game.RuleError as e:
                error = str(e)
            note(error, act=name, args=args)
    return steps


class EngineTest(unittest.TestCase):
    def test_same_games_in_both_languages(self):
        with open(os.path.join(HERE, "..", "web", "engine.js"), encoding="utf-8") as f:
            engine = f.read()
        cases = [record(seed) for seed in range(GAMES)]
        self.assertTrue(any(s["error"] for c in cases for s in c))
        answer = run_js(engine + REPLAY % json.dumps(cases))
        if answer is None:
            self.skipTest("needs Node or Chrome")
        self.assertEqual(answer, "same")

    def test_same_defaults(self):
        with open(os.path.join(HERE, "..", "web", "engine.js"), encoding="utf-8") as f:
            answer = run_js(f.read() + "\nlet answer = JSON.stringify(Engine.DEFAULT_RULES);")
        if answer is None:
            self.skipTest("needs Node or Chrome")
        self.assertEqual(json.loads(answer), game.DEFAULT_RULES)


if __name__ == "__main__":
    unittest.main()
