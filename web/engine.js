"use strict";
/* The rules and the computer players, for games on this device without a server. This is game.py
   line for line, down to the field names: change both together. tests/test_engine.py plays the
   same games through each and compares every step. */
const Engine = (() => {
  const COLORS = 10, HORNS = 10, SETS = { 6: 3, 9: 5, 12: 7, 15: 9 }, OVERTIME = 10;
  const DEFAULT_RULES = {
    maxPip: 12, rounds: 0, firstDouble: -1, handSize: 0, splits: "none", mexicanOpens: "lap", ownTrainFirst: false,
    longFirstTurn: false, coverDoubles: true, chainDoubles: false, finishOnDouble: false, mustPlay: true,
    drawUntil: false, showMoves: false, autoArrange: false, doubleBlank: 0, clock: "none", turnSeconds: 60, gameMinutes: 10,
  };
  const CHOICES = {
    maxPip: [6, 9, 12, 15], splits: ["none", "mexican", "all"], mexicanOpens: ["start", "lap", "round2"], doubleBlank: [0, 25, 50], clock: ["none", "turn", "game"],
    turnSeconds: [15, 30, 60, 90, 120], gameMinutes: [3, 5, 10, 15, 20, 30, 45],
  };
  const HANDS = {
    6: { 2: 8, 3: 7, 4: 5 },
    9: { 2: 13, 3: 13, 4: 10, 5: 8, 6: 7 },
    12: { 2: 15, 3: 15, 4: 15, 5: 12, 6: 12, 7: 10, 8: 10 },
    15: { 2: 17, 3: 17, 4: 17, 5: 15, 6: 15, 7: 13, 8: 13, 9: 11, 10: 11 },
  };
  const env = { now: () => Date.now() / 1000, random: Math.random };       // replaced by the tests
  class RuleError extends Error { }

  const tile = (a, b) => Math.min(a, b) * 16 + Math.max(a, b);
  const ends = t => [t >> 4, t & 15];
  const isDouble = t => t >> 4 === (t & 15);
  const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
  const fullSet = top => {
    const out = [];
    for (let a = 0; a <= top; a++) for (let b = a; b <= top; b++) out.push(tile(a, b));
    return out;
  };
  const clamp = (low, high, v) => Math.max(low, Math.min(high, v));

  function cleanRules(raw) {
    const rules = { ...DEFAULT_RULES };
    if (raw && typeof raw === "object" && "noSplits" in raw && !("splits" in raw)) raw = { ...raw, splits: raw.noSplits === false ? "all" : "none" };   // saved by an earlier version
    for (const [key, standard] of Object.entries(DEFAULT_RULES)) {
      if (!raw || typeof raw !== "object" || !(key in raw)) continue;
      const value = raw[key];
      if (typeof value !== typeof standard || typeof value === "number" && !Number.isInteger(value)
        || CHOICES[key] && !CHOICES[key].includes(value)) throw new RuleError("Bad value for rule " + key);
      rules[key] = value;
    }
    rules.rounds = clamp(0, rules.maxPip + 1, rules.rounds);
    rules.handSize = clamp(0, 30, rules.handSize);
    if (rules.firstDouble < -2 || rules.firstDouble > rules.maxPip) rules.firstDouble = -1;       // not in this set
    return rules;
  }

  class Game {
    constructor(code, host, rules) {
      Object.assign(this, {
        code, host, rules: cleanRules(rules), big: false, status: "lobby", players: [], round: 0, engine: 0, engines: [], boneyard: [],
        trains: [], turn: 0, turn_no: 0, drawn: false, plays: 0, extra: false, long_run: false, doubles: [],
        passes: 0, last_play: null, round_winner: null, next_code: null, log: [], version: 1, turn_left: 0,
      });
      this.turn_at = this.updated = this.clock_at = env.now();
    }
    static from(data) {
      const g = Object.assign(new Game(data.code, data.host, data.rules), data, { rules: cleanRules(data.rules) });
      for (const p of g.players) if (p.horn == null) p.horn = g.freeHorn();      // saved before there was a choice
      return g;
    }

    /* ---- lobby ---- */
    touch() { this.version++; this.updated = env.now(); }
    index(pid) { return this.players.findIndex(p => p.id === pid); }
    freeColor() {
      const used = this.players.map(p => p.color);
      for (let c = 0; c < COLORS; c++) if (!used.includes(c)) return c;
    }
    freeHorn() {
      const used = this.players.map(p => p.horn), free = Array.from({ length: HORNS }, (_, n) => n).filter(n => !used.includes(n));
      return free[Math.floor(env.random() * free.length)];
    }
    setColor(pid, color) { this.choose(pid, "color", color, COLORS); }
    setHorn(pid, horn) { this.choose(pid, "horn", horn, HORNS); }
    choose(pid, what, value, count) {
      if (this.status !== "lobby") throw new RuleError(`${what[0].toUpperCase() + what.slice(1)}s are chosen before the game starts`);
      if (!Number.isInteger(value) || value < 0 || value >= count) throw new RuleError(`No such ${what}`);
      const me = this.players[this.index(pid)], owner = this.players.find(p => p[what] === value && p !== me);
      if (owner && !owner.bot) throw new RuleError(`${owner.name} already has that ${what}`);
      if (owner) owner[what] = me[what];
      me[what] = value;
      this.touch();
    }
    freeName(name, but) {
      const taken = this.players.filter(p => p !== but).map(p => p.name.toLowerCase());
      let unique = name;
      for (let k = 2; taken.includes(unique.toLowerCase()); k++) unique = `${name} ${k}`;
      return unique;
    }
    rename(pid, name) {
      const p = this.players[this.index(pid)];
      if (p) { p.name = this.freeName(name, p); this.touch(); }
    }
    addPlayer(pid, name, bot = false, color = null, horn = null) {
      if (this.status !== "lobby") throw new RuleError("That game has already started");
      if (this.index(pid) >= 0) return;
      if (this.players.length >= SETS[this.rules.maxPip]) throw new RuleError("That game is full");
      this.players.push({ id: pid, name: this.freeName(name), bot, auto: false, color: this.freeColor(), horn: this.freeHorn(), hand: [], scores: [], bank: 0, roundsWon: 0, ready: false });
      if (color != null) try { this.setColor(pid, color); } catch { /* taken: keep the free one */ }
      if (horn != null) try { this.setHorn(pid, horn); } catch { /* the same */ }
      this.touch();
    }
    removePlayer(pid) { this.players = this.players.filter(p => p.id !== pid); this.touch(); }
    setRules(raw) {
      const rules = cleanRules(raw);
      if (this.players.length > SETS[rules.maxPip]) throw new RuleError(`A double-${rules.maxPip} set takes ${SETS[rules.maxPip]} players and the Mexican Train. Remove ${this.players.length - SETS[rules.maxPip]} first.`);
      this.rules = rules;
      this.touch();
    }
    start() {
      if (this.status !== "lobby") throw new RuleError("The game has already started");
      if (this.players.length < 2) throw new RuleError("You need at least 2 players. Add a computer player?");
      this.round = 0; this.engines = [];
      for (const p of this.players) p.bank = this.rules.gameMinutes * 60;
      this.deal();
    }

    /* ---- rounds ---- */
    get totalRounds() { return this.rules.rounds || this.rules.maxPip + 1; }
    get mexican() { return this.players.length; }
    get me() { return this.players[this.turn]; }
    deal() {
      const n = this.players.length, top = this.rules.maxPip;
      const first = this.rules.firstDouble;
      if (first === -2) {
        const free = Array.from({ length: top + 1 }, (_, d) => d).filter(d => !this.engines.includes(d));
        this.engine = free[Math.floor(env.random() * free.length)];
      } else this.engine = ((first < 0 ? top : first) - this.round + top + 1) % (top + 1);
      this.engines = [...this.engines, this.engine];
      const tiles = fullSet(top).filter(t => t !== tile(this.engine, this.engine));
      for (let i = tiles.length - 1; i > 0; i--) {
        const j = Math.floor(env.random() * (i + 1));
        [tiles[i], tiles[j]] = [tiles[j], tiles[i]];
      }
      const size = Math.min(this.rules.handSize || HANDS[top][n], Math.floor(tiles.length / n));
      for (const p of this.players) {
        p.hand = tiles.splice(-size).reverse();
        p.ready = false;
      }
      this.boneyard = tiles;
      this.trains = Array.from({ length: n + 1 }, (_, i) => ({ open: i === n, nodes: [] }));
      this.doubles = []; this.passes = this.turn_no = 0;
      this.last_play = this.round_winner = null;
      this.status = "playing";
      this.turn = Math.floor(env.random() * n);
      this.say(`Stop ${this.round + 1}: the engine is the double ${this.engine}. ${this.me.name} goes first.`);
      this.beginTurn();
      this.touch();
    }
    endRound(winner) {
      this.players.forEach((p, i) => {
        p.scores.push(p.hand.reduce((sum, t) => sum + this.pips(t), 0));
        p.ready = false;
        if (i === winner) p.roundsWon++;
      });
      this.round_winner = winner;
      this.doubles = [];
      this.say(winner != null ? `${this.players[winner].name} emptied their hand and wins the round!`
        : (this.rules.mustPlay ? "Nobody can move." : "Everyone passed.") + " The round is blocked.");
      this.status = this.round + 1 >= this.totalRounds ? "finished" : "roundEnd";
    }
    pips(t) { return t === 0 ? this.rules.doubleBlank : ends(t)[0] + ends(t)[1]; }
    nextRound() {
      if (this.status !== "roundEnd") throw new RuleError("The round is still going");
      this.round++;
      this.deal();
    }
    total(p) { return p.scores.reduce((a, b) => a + b, 0); }
    winners() {
      const best = Math.min(...this.players.map(p => this.total(p)));
      return this.players.flatMap((p, i) => this.total(p) === best ? [i] : []);
    }

    /* ---- what is legal ---- */
    splits(ti) { return this.rules.splits === "all" || this.rules.splits === "mexican" && ti === this.mexican; }
    openEnds(ti) {
      const nodes = this.trains[ti].nodes;
      if (!nodes.length) return [[-1, this.engine]];
      const kids = nodes.map(() => 0);
      for (const n of nodes) if (n.parent >= 0) kids[n.parent]++;
      return nodes.flatMap((n, i) => kids[i] === 0 || this.splits(ti) && kids[i] === 1 && isDouble(n.tile) ? [[i, n.out]] : []);
    }
    mexicanOpen() {
      const mode = this.rules.mexicanOpens;
      return mode === "start" || mode === "lap" && this.turn_no >= this.players.length || mode === "round2" && this.round >= 1;
    }
    accessible(ti) {
      if (ti === this.turn) return true;
      if (this.rules.ownTrainFirst && !this.trains[this.turn].nodes.length) return false;
      return ti === this.mexican ? this.mexicanOpen() : this.trains[ti].open;
    }
    runCanStop() { return this.long_run && this.plays > 0 && !this.extra; }
    legal() {
      if (this.status !== "playing") return [];
      const hand = this.me.hand, moves = [];
      const fit = (ti, node, value, onlyDoubles) => {
        for (const t of hand) if (ends(t).includes(value) && (!onlyDoubles || isDouble(t))) moves.push([t, ti, node]);
      };
      const everywhere = onlyDoubles => this.trains.forEach((_, ti) => {
        if (this.accessible(ti) && !(this.runCanStop() && ti !== this.turn)) for (const [node, value] of this.openEnds(ti)) fit(ti, node, value, onlyDoubles);
      });
      if (this.doubles.length) {
        const [ti, node] = this.doubles[0];
        fit(ti, node, this.trains[ti].nodes[node].out, false);
        if (this.rules.chainDoubles && this.extra) everywhere(true);
      } else everywhere(false);
      return moves;
    }
    canDraw(moves) {
      if (this.status !== "playing" || !this.boneyard.length || this.runCanStop()) return false;
      if (moves.length && this.rules.mustPlay) return false;
      return !this.drawn || this.rules.drawUntil && !moves.length;
    }
    canPass(moves) {
      if (this.status !== "playing") return false;
      if (this.runCanStop()) return true;
      if (moves.length && this.rules.mustPlay) return false;
      if (!this.boneyard.length) return true;
      return this.drawn && !(this.rules.drawUntil && !moves.length);
    }

    /* ---- actions ---- */
    checkTurn(pi) {
      if (this.status !== "playing") throw new RuleError("The round is not in progress");
      if (pi !== this.turn) throw new RuleError("It is not your turn");
      this.runClock();
    }
    play(pi, t, ti, node) {
      this.checkTurn(pi);
      if (!this.legal().some(m => same(m, [t, ti, node]))) throw new RuleError(this.whyNot(t));
      const p = this.me, train = this.trains[ti], value = node < 0 ? this.engine : train.nodes[node].out, [a, b] = ends(t);
      p.hand.splice(p.hand.indexOf(t), 1);
      train.nodes.push({ tile: t, in: value, out: a === value ? b : a, parent: node });
      const here = [ti, train.nodes.length - 1];
      this.last_play = here;
      this.doubles = this.doubles.filter(d => !same(d, [ti, node]));
      this.passes = 0; this.plays++;
      this.say(`${p.name} played [${a}|${b}] on ${this.trainName(ti)}.`);
      if (ti === this.turn && train.open) {
        train.open = false;
        this.say(`${p.name}'s train is closed again.`);
      }
      const dbl = isDouble(t);
      if (dbl && this.rules.coverDoubles) this.doubles.push(here);
      if (!p.hand.length && (!dbl || this.rules.finishOnDouble || !this.boneyard.length)) {
        this.endRound(this.turn);
        this.touch();
        return;
      }
      if (p.hand.length === 1) this.say(`${p.name} has one tile left!`);
      this.dropDeadDoubles();
      this.extra = dbl; this.drawn = false;
      if (ti !== this.turn) this.long_run = false;
      if (!dbl && !(this.long_run && this.legal().length)) this.endTurn(); else this.settle();
      this.turn_at = env.now();
      this.touch();
    }
    draw(pi) {
      this.checkTurn(pi);
      const moves = this.legal();
      if (!this.canDraw(moves)) throw new RuleError(moves.length && this.rules.mustPlay ? "You have a tile you can play" : "You can't draw right now");
      this.me.hand.push(this.boneyard.pop());
      this.drawn = true; this.passes = 0;
      this.say(`${this.me.name} drew a tile.`);
      this.settle();
      this.turn_at = env.now();
      this.touch();
    }
    skip(pi) {
      this.checkTurn(pi);
      if (!this.canPass(this.legal())) throw new RuleError("You can't pass right now");
      this.doPass();
      this.turn_at = env.now();
      this.touch();
    }

    /* ---- turn flow ---- */
    doPass() {
      if (this.runCanStop()) return this.endTurn();
      const train = this.trains[this.turn];
      this.say(`${this.me.name} ${this.legal().length ? "passes." : "can't play and passes."}`);
      if (train.open) this.passes++;
      else {
        train.open = true;
        this.passes = 0;
        this.say(`${this.me.name}'s train is now open to everyone.`);
      }
      if (this.passes >= this.players.length) this.endRound(null); else this.endTurn();
    }
    endTurn() {
      this.turn = (this.turn + 1) % this.players.length;
      this.turn_no++;
      this.beginTurn();
    }
    beginTurn() {
      this.drawn = this.extra = false;
      this.plays = 0;
      this.long_run = this.rules.longFirstTurn && !this.trains[this.turn].nodes.length;
      this.turn_at = this.clock_at = env.now();
      this.turn_left = this.rules.clock === "turn" ? this.rules.turnSeconds : OVERTIME;
      this.settle();
    }
    settle() {
      if (this.status !== "playing") return;
      const moves = this.legal();
      if (!moves.length && !this.canDraw(moves)) this.doPass();
    }
    dropDeadDoubles() {
      if (!this.doubles.length) return;
      const seen = Array(16).fill(0);
      seen[this.engine]++;
      for (const train of this.trains) for (const n of train.nodes) for (const v of new Set(ends(n.tile))) seen[v]++;
      this.doubles = this.doubles.filter(([ti, node]) => seen[this.trains[ti].nodes[node].out] < this.rules.maxPip + 1);
    }

    /* ---- clocks ---- */
    runClock(now = env.now(), paused = false) {
      let spent = Math.max(0, now - this.clock_at);
      this.clock_at = now;
      if (paused || this.status !== "playing" || this.rules.clock === "none" || this.me.bot || this.me.auto) return;
      if (this.rules.clock === "game") {
        const banked = Math.min(spent, this.me.bank);
        this.me.bank -= banked;
        spent -= banked;
      }
      this.turn_left -= spent;
    }
    outOfTime() { return this.rules.clock !== "none" && this.turn_left < -.7 && (this.rules.clock === "turn" || this.me.bank <= 0); }
    secondsLeft() {
      if (this.status !== "playing" || this.rules.clock === "none" || this.me.bot || this.me.auto) return null;
      this.runClock();
      return this.rules.clock === "game" && this.me.bank > 0 ? this.me.bank : Math.max(0, this.turn_left);
    }

    /* ---- words ---- */
    trainName(ti) { return ti === this.mexican ? "the Mexican Train" : ti === this.turn ? "their own train" : this.players[ti].name + "'s train"; }
    whyNot(t) {
      if (!this.me.hand.includes(t)) return "You don't have that tile";
      if (this.doubles.length) {
        const [ti, node] = this.doubles[0];
        return `The double ${this.trains[ti].nodes[node].out} must be covered first`;
      }
      return "That tile can't go there";
    }
    say(text) { this.log = [...this.log, text].slice(-60); }

    /* ---- what the player may see: the same as Game.view in game.py ---- */
    view(pid) {
      const pi = this.index(pid), reveal = this.status === "roundEnd" || this.status === "finished";
      const mine = this.status === "playing" && pi === this.turn, moves = mine ? this.legal() : [];
      return JSON.parse(JSON.stringify({             // a copy, as if it had come from a server
        code: this.code, version: this.version, status: this.status, rules: this.rules, you: pi, host: this.index(this.host),
        canEnd: this.status !== "finished", canStart: this.status === "lobby" && this.players.length >= 2,
        big: this.big, isHost: this.host === pid, maxPlayers: SETS[this.rules.maxPip],
        round: this.round, rounds: this.totalRounds, engine: this.engine, boneyard: this.boneyard.length, trains: this.trains,
        mexicanOpen: this.trains.length > 0 && this.mexicanOpen(), turn: this.turn, turnNo: this.turn_no, doubles: this.doubles,
        lastPlay: this.last_play, roundWinner: this.round_winner, nextCode: this.next_code,
        winners: this.status === "finished" ? this.winners() : [], log: this.log.slice(-25), secondsLeft: this.secondsLeft(),
        overtime: this.players.length > 0 && this.rules.clock === "game" && this.me.bank <= 0,
        hand: pi >= 0 ? this.players[pi].hand : [], legal: moves, canDraw: mine && this.canDraw(moves),
        canPass: mine && this.canPass(moves), canStop: mine && this.runCanStop(),
        players: this.players.map(p => ({
          name: p.name, color: p.color, horn: p.horn, bot: p.bot, auto: p.auto, ready: p.ready, online: true, count: p.hand.length,
          scores: p.scores, total: this.total(p), roundsWon: p.roundsWon,
          bank: this.rules.clock === "game" && !p.bot ? p.bank : null, hand: reveal ? p.hand : null,
        })),
      }));
    }
  }

  /* ---- computer player ---- */
  // The heaviest chain of tiles from the hand starting at a value, within a search budget.
  function longestRun(hand, value, budget = 3000) {
    let best = 0, plan = [], left = budget;
    const walk = (rest, v, chain, weight) => {
      if (weight > best) { best = weight; plan = chain.slice(); }
      for (const t of rest) {
        const [a, b] = ends(t);
        if ((a === v || b === v) && left > 0) {
          left--;
          chain.push(t);
          walk(rest.filter(x => x !== t), a === v ? b : a, chain, weight + 6 + a + b);
          chain.pop();
        }
      }
    };
    walk(hand.slice().sort((x, y) => y - x), value, [], 0);
    return plan;
  }
  // One action for whoever's turn it is, using only what they can see.
  function botStep(g) {
    const pi = g.turn, moves = g.legal();
    if (!moves.length) return g.canDraw(moves) ? g.draw(pi) : g.skip(pi);
    const hand = g.me.hand, tails = g.openEnds(pi), plan = longestRun(hand, tails[tails.length - 1][1]);
    let best = null, top = -Infinity;
    for (const move of moves) {
      const [t, ti] = move, [a, b] = ends(t);
      let s = a + b + env.random();
      if (ti === pi) {
        s += plan.length && t === plan[0] ? 40 : -10;
        if (g.trains[pi].open) s += 25;
      } else if (!plan.includes(t)) s += 45;
      if (isDouble(t)) s += hand.length === 1 || hand.some(x => x !== t && ends(x).includes(a)) ? 15 : -30;
      if (s > top) { top = s; best = move; }
    }
    g.play(pi, ...best);
  }
  return { Game, RuleError, botStep, env, DEFAULT_RULES };
})();
