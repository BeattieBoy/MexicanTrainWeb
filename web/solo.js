"use strict";
/* Games against the computer, played and saved on this device. Solo.api answers the same requests
   as server.py, so the rest of the page works the same with or without a server. */
const Solo = (() => {
  const { Game, RuleError, botStep } = Engine;
  const NAMES = `Casey Jones|Boxcar Betty|Steamy Pete|Caboose Lou|Diesel Dot|Whistle Walt|Signal Sue|Trestle Ted|
    Junction June|Ballast Bill|Piston Pam|Coaly Cole|Smokestack Sam|Throttle Theo|Tunnel Tess|
    Boiler Bob|Cinder Ella|Switchback Zack|Flatcar Fred|Hopper Hank|Depot Dan|Sleeper Sid|Platform Pat|
    Ticket Tina|Conductor Cass|Fireman Finn|Brakeman Brad|Porter Paul|Semaphore Seth|Lantern Lucy|
    Gandy Dancer|Railyard Ray|Roundhouse Rita|Turntable Tim|Coupler Kate|Tender Tony|Express Essie|
    Freight Frank|Local Lola|Limited Lenny|Mainline Mae|Siding Sadie|Spur Spencer|Tie Tyler|
    Spike Mulligan|Gauge Gabe|Axle Alex|Bogie Bo|Buffer Buffy|Cowcatcher Cal|Headlight Hal|Bell Belinda|
    Chugger Chuck|Choo Choo Chip|Clickety Clark|Clack Clara|Puffing Polly|Sooty Suki|Ember Emma|
    Ashpan Ash|Shovel Shelby|Coalbin Colin|Firebox Fiona|Valve Valerie|Gasket Gus|Rivet Rosie|
    Crank Craig|Flywheel Flo|Governor Gail|Injector Ike|Pullman Paula|Dining Car Dina|Parlor Pearl|
    Observation Obie|Mailcar Mel|Baggage Barry|Tanker Tanya|Gondola Glen|Roadbed Rob|Junkyard Joe|
    Hotshot Holly|Highball Harry|Redball Reggie|Milepost Milo|Crossing Chris|Gravel Greta|Viaduct Vic|
    Overpass Olive|Canyon Kenny|Prairie Penny|Sagebrush Sally|Cactus Jack|Dusty Rhodes|Desert Rosa|
    Mesa Maria|Rio Ricardo|Sierra Sofia|Laredo Leo|Tijuana Tomas|Oaxaca Ofelia|Pueblo Pablo|
    Durango Diego|Chihuahua Chela|Sonora Nora|Cancun Carmen|El Paso Elena|Santa Fe Sandy|Yuma Yolanda|
    Tucson Tucker|Reno Renee|Denver Dave|Omaha Oscar|Topeka Terry|Wabash Wanda|Erie Eric|Reading Reid|
    Lackawanna Lana|Chattanooga Al|Galveston Gil|Atchison Abby|Iron Horse Ivy|Cannonball Kay|Zephyr Zoe|
    Comet Connie|Rocket Roger|Flyer Phyllis|Midnight Marty|Sunset Sonny|Daylight Daisy|Starlight Stella|
    Steel Rail Stu|Narrow Gauge Ned|Broadgauge Bree|Downhill Dewey|Uphill Upton|Runaway Ruth|
    Full Steam Fay|All Aboard Abe|Last Stop Lars|On Time Tom|Late Again Nate|Double Six Dixie|
    Double Nine Nina|Domino Dominic|Boneyard Bonnie|Pips McGee|Blank Blake|Wild Tile Kyle|
    Train Wreck Rex|Loco Lorenzo`.split(/\|\s*/);              // server.py has the same list
  const LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789", ME = "me";
  const BOT_DELAY = .75, STALL = 2, KEEP_LOBBY = 2 * 86400, KEEP_GAME = 90 * 86400, KEEP_HISTORY = 300;
  const PREFIX = "mt.solo.", games = new Map(), waiting = new Set();
  let history = [], lastTick = 0, warned = false;
  const now = () => Date.now() / 1000;
  const fail = (status, message) => { throw Object.assign(new Error(message), { status }); };

  /* ---- storage ---- */
  const read = key => { try { return JSON.parse(localStorage.getItem(PREFIX + key)); } catch { return null; } };
  function write(key, value) {
    try {
      if (value == null) localStorage.removeItem(PREFIX + key); else localStorage.setItem(PREFIX + key, JSON.stringify(value));
    } catch {
      if (!warned) toast("This device is out of storage, so games can't be saved");
      warned = true;
    }
  }
  function load() {
    history = read("history") || [];
    let keys = [];
    try { keys = Object.keys(localStorage).filter(k => k.startsWith(PREFIX + "game.")); } catch { /* private mode */ }
    for (const key of keys) {
      const data = read(key.slice(PREFIX.length));
      const old = data && now() - data.updated > (data.status === "lobby" ? KEEP_LOBBY : data.status === "finished" ? 3600 : KEEP_GAME);
      if (!data || old) write(key.slice(PREFIX.length), null); else games.set(data.code, Game.from(data));
    }
    // Ask the browser not to clear saved games when space runs short.
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => { });
  }
  const user = () => { const name = read("name"); return name ? { id: ME, name, guest: false } : null; };

  /* ---- games ---- */
  function changed(game) {
    if (game.status === "finished" && !game.recorded) {
      game.recorded = true;
      history = read("history") || history;              // another tab may have added to it
      const won = game.winners();
      history.unshift({ at: now(), maxPip: game.rules.maxPip, players: game.players.map((p, i) => ({ name: p.name, scores: p.scores, total: game.total(p), roundsWon: p.roundsWon, won: won.includes(i), you: p.id === ME })) });
      history = history.slice(0, KEEP_HISTORY);
      write("history", history);
    }
    if (games.has(game.code)) write("game." + game.code, game);
    for (const check of [...waiting]) check();
  }
  const get = code => games.get(code.toUpperCase()) || fail(404, "That game isn't on this device");
  function addBot(game, name) {
    const taken = game.players.map(p => p.name.toLowerCase()), free = NAMES.filter(n => !taken.includes(n.toLowerCase()));
    if (!name || taken.includes(name.toLowerCase())) name = free[Math.floor(Math.random() * free.length)];
    game.addPlayer("bot-" + Math.random().toString(36).slice(2, 10), name, true);
  }
  function create(rules, color, bots, horn) {
    let code = "";
    while (!code || games.has(code)) code = Array.from({ length: 5 }, () => LETTERS[Math.floor(Math.random() * LETTERS.length)]).join("");
    const game = new Game(code, ME, rules);
    game.addPlayer(ME, user().name, false, color, horn);
    bots.slice(0, game.view(ME).maxPlayers - 1).forEach(name => addBot(game, name));
    games.set(code, game);
    changed(game);
    return game;
  }
  // The same games may be open in another tab. The latest move wins, and both show it.
  addEventListener("storage", e => {
    const code = (e.key || "").startsWith(PREFIX + "game.") && e.key.slice(PREFIX.length + 5), mine = games.get(code);
    if (!code) return;
    const data = read("game." + code);
    if (!data) games.delete(code);
    else if (!mine || data.updated >= mine.updated) games.set(code, Object.assign(Game.from(data), { version: Math.max(data.version, mine ? mine.version : 0) + 1 }));
    for (const check of [...waiting]) check();
  });
  // A reload must not hand back the time already used.
  addEventListener("pagehide", () => {
    for (const code of new Set([...waiting].map(w => w.code))) {
      const game = games.get(code);
      if (game && game.status === "playing" && game.rules.clock !== "none") { wake(); game.runClock(); write("game." + code, game); }
    }
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) for (const check of [...waiting]) check(true); });
  function remove(code) {
    games.delete(code);
    write("game." + code, null);
    for (const check of [...waiting]) check();
  }
  function act(game, body) {
    wake();
    const pi = game.index(ME), lobby = () => { if (game.status !== "lobby") fail(403, "The game has already started"); };
    switch (body.type) {
      case "join": return {};
      case "play": game.play(pi, body.tile, body.train, body.node); break;
      case "draw": game.draw(pi); break;
      case "pass": game.skip(pi); break;
      case "color": game.setColor(ME, body.color); break;
      case "horn": game.setHorn(ME, body.horn); break;
      case "name": lobby(); setName(body.name); break;
      case "ready": if (game.status === "roundEnd") game.nextRound(); break;
      case "rules": lobby(); game.setRules(body.rules); break;
      case "addBot": lobby(); addBot(game); break;
      case "kick": lobby(); if (game.players[body.seat] && body.seat !== pi) game.removePlayer(game.players[body.seat].id); break;
      case "start": game.start(); break;
      case "leave": if (game.status === "lobby") remove(game.code); return {};
      case "end": remove(game.code); return {};
      case "rematch": {
        if (game.status !== "finished") fail(400, "This game is not over");
        if (!games.has(game.next_code)) game.next_code = create(game.rules, game.players[pi].color, game.players.filter(p => p.bot).map(p => p.name), game.players[pi].horn).code;      // the same opponents again
        break;
      }
      default: fail(400, "Unknown action");
    }
    changed(game);
    return { code: game.next_code };
  }

  /* ---- the clock: it only runs while the game is on screen ---- */
  // Thinking time never pays for the phone being asleep or the app being closed.
  function wake() {
    const t = now();
    if (t - lastTick > STALL || t < lastTick) for (const g of games.values()) g.clock_at = g.turn_at = t;
    lastTick = t;
  }
  function tick() {
    if (document.hidden || !waiting.size) return;
    wake();
    for (const game of new Set([...waiting].map(w => games.get(w.code)))) {
      if (!game || game.status !== "playing") continue;
      if (game.me.bot) {
        if (now() - game.turn_at < BOT_DELAY) continue;
        botStep(game);
      } else {
        game.runClock();
        if (!game.outOfTime()) continue;
        game.say(`${game.me.name} ran out of time.`);
        for (const turn = game.turn_no; game.status === "playing" && game.turn_no === turn;) botStep(game);
      }
      changed(game);
    }
  }
  setInterval(tick, 100);

  // Answers when the game has moved on from `version`, like the server's long poll.
  const poll = (code, version, signal) => new Promise((resolve, reject) => {
    code = get(code).code;
    const finish = (settle, value) => { waiting.delete(check); clearTimeout(timer); settle(value); };
    const check = now => {
      const game = games.get(code);
      if (signal && signal.aborted) finish(reject, new Error("Stopped"));
      else if (!game) finish(reject, Object.assign(new Error("That game has ended"), { status: 404 }));
      else if (now === true || game.version !== version) { wake(); finish(resolve, game.view(ME)); }
    };
    check.code = code;
    const timer = setTimeout(check, 10000, true);
    waiting.add(check);
    if (signal) signal.addEventListener("abort", () => check(), { once: true });
    check();
  });

  function stats() {
    const mine = history.map(g => g.players.find(p => p.you)), sum = f => mine.reduce((n, p) => n + f(p), 0);
    const leaderboard = mine.length ? [{
      name: user().name, you: true, games: mine.length, wins: sum(p => p.won ? 1 : 0), rounds: sum(p => p.scores.length),
      roundsWon: sum(p => p.roundsWon), points: sum(p => p.total), best: Math.min(...mine.map(p => p.total)),
    }] : [];
    return { leaderboard, history: history.slice(0, 50) };
  }
  function setName(value) {
    const name = String(value || "").split(/\s+/).filter(Boolean).join(" ");
    if (name.length < 2 || name.length > 16) fail(400, "Names need 2 to 16 characters");
    write("name", name);
    for (const game of games.values()) { game.rename(ME, name); changed(game); }
    return { token: null, user: { id: ME, name, guest: false } };
  }
  const list = () => [...games.values()].filter(g => g.status !== "finished" || now() - g.updated < 3600).sort((a, b) => b.updated - a.updated).map(g => ({
    code: g.code, screen: false, status: g.status, round: g.round + 1, rounds: g.totalRounds, players: g.players.map(p => p.name),
    yourTurn: g.status === "playing" && g.players[g.turn].id === ME, canEnd: g.status !== "finished", at: g.updated,
  }));

  async function api(path, body, signal) {
    const [route, query] = path.split("?"), code = (route.match(/^games\/(\w+)$/) || [])[1];
    try {
      if (route === "guest") return setName(body.name);
      if (route === "me") return { user: user(), games: list() };
      if (route === "stats") return stats();
      if (route === "games" && body) return { code: create(body.rules, body.color, [null, null, null]).code };
      if (code && body) return act(get(code), body);
      if (code) return await poll(code, +new URLSearchParams(query).get("v"), signal);
    } catch (e) {
      throw e instanceof RuleError ? Object.assign(e, { status: 400 }) : e;
    }
    return fail(404, "Not found");
  }
  return { api, user, load };
})();
