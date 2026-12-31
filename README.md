# Mexican Train

The domino game, in a browser, for 2 to 10 people. One computer runs the server and
everyone plays from their own computer, tablet or phone.

It needs **Python 3.8 or newer and nothing else**: no packages, no build step, no
internet connection. Most Linux PCs already have Python.

## Run it

```sh
git clone https://github.com/BeattieBoy/MexicanTrainWeb.git
cd MexicanTrainWeb
python3 server.py            # on Windows: python server.py
```

Open http://localhost:8080. The server also prints the address for other devices on
your network. If they can't connect, allow the port through the firewall
(`sudo ufw allow 8080/tcp` on Ubuntu; on Windows, accept the prompt).

| Option | Meaning |
| --- | --- |
| `--port 8090` | Use another port |
| `--data /path` | Keep the database somewhere else (default: `data/`) |
| `--public-url https://…` | Address to put in invites |
| `--host 127.0.0.1` | Only accept connections from this PC, e.g. behind a proxy |
| `--reset-password NAME` | Set a new password for someone (stop the server first) |

To start it at boot on Linux, see `mexican-train.service`. Turn off automatic sleep on that PC:
while it sleeps, nobody can play.

## Invite people

Start a game, then send the link, read out the 5-letter code, or let phones scan the QR
code. Invites use your local network address, so by default they work for people on the
same network.

For players elsewhere, put the server behind something that provides HTTPS, such as a
Cloudflare Tunnel, Tailscale Funnel, or Caddy, and pass its address with `--public-url`.
Don't forward the port straight to the internet: passwords would travel unencrypted.

## Big Screen games

For a group in one room: on a TV or computer, choose **Big Screen game** on the home page. That
device shows all the trains, sized to fit the players. Everyone else scans the code with a phone,
which shows only their own dominoes and the number their own train needs next. Tap a domino to
choose a train for it, or **See all trains** to look around without leaving your seat. The screen isn't a player,
and nobody's dominoes appear on it until the round is over. In full screen, the mouse pointer hides when
it isn't being used.

The game starts once everyone has tapped **I'm ready** on their phone, and so does each round after
that: no one can do it for the others. Someone alone with computer players taps once to say so and again to
start, which leaves time for others to join. Changing the house rules means everyone says so again. If
someone has gone, remove them before the start, or let the computer play for them later.

## Install it on a phone or tablet

`web/` also works by itself, without `server.py`. Put on any HTTPS web host, it becomes an app that
plays against the computer, with no server and, once it has loaded, no internet connection. Games
and scores stay on the device.

`.github/workflows/app.yml` publishes it with GitHub Pages after each push, if the tests pass. To
turn that on, choose **Settings > Pages > Source: GitHub Actions**. The app is then at
https://beattieboy.github.io/MexicanTrainWeb/, and its home page explains how to add it to a home
screen.

- **iPhone and iPad:** the home screen version keeps its own games, separate from Safari's.
- **Games with other people** still need `server.py`: open its address in a browser. That page can
  go on a home screen too, but Android only installs it as a real app over HTTPS.

## Full screen

Turning a phone or tablet sideways during a game fills the screen, and turning it upright goes back.
Browsers that insist on a tap first do it at the next tap, and there is a button in the top bar. Safari on iPhones can't do
this for web pages; opening the game from the home screen hides its toolbars instead.

## Accounts

Guests can play with just a name. An account keeps history and appears in the overall
standings. A guest can create an account later, or sign in to one they already have, and their
games and results go with them. Everything is
in `data/mexican-train.db`; copy the `data` folder while the server is stopped to back
it up or move it. Games in progress survive a restart.

In the lobby, **Change name** lets anyone take another name before the game starts. A guest keeps
it for later games. For an account it lasts for that game and its rematches: the account keeps its
own name for signing in and in the standings.

## Train colors

Everyone picks one of ten colors in the lobby. Once the game starts it stays the same. Two people can't
have the same one; a computer player switches color if you want theirs. Your choice is
remembered on that device. Green belongs to the Mexican Train.

## Horns

Everyone gets one of ten horns by chance, and can pick another in the lobby. Once the game starts it stays the same. It sounds on
that player's device when their turn comes, and for everyone when their train leaves as the
winner. As with colors, no two people have the same one.

## House rules

The host sets these before the game starts.

| Rule | Default |
| --- | --- |
| Domino set: double-6 (up to 3 players), 9 (5), 12 (7) or 15 (9). The Mexican Train counts as one more | Double-12 |
| Length: every double, or 1 to 10 rounds | Every double |
| Starting double: the highest, a double you pick, or a random one every round. After the first round each engine is one double lower, and the highest follows the double blank. Random never repeats one | Highest double |
| Mexican Train opens: right away / after everyone's first turn / from round 2 | After everyone's first turn |
| Splits: a covered double can take a second branch, forking the train. Not allowed / Mexican Train only / every train | Not allowed |
| Long first turn: lay as many tiles as you can when starting your train | Off |
| Own train first: start yours before playing elsewhere | Off |
| Doubles must be covered before anyone plays elsewhere | On |
| Several doubles in one turn | Off |
| Can go out on a double. Off: you must cover it first, unless the boneyard is empty | Off |
| Must play if you can. Off: you may draw instead, then pass | On |
| Draw until you can play | Off |
| Show available moves: highlight the dominoes in your hand that can be played | Off |
| Auto-Arrange: a button that sorts your dominoes into the longest train you can make | Off |
| Double blank penalty: none, 25 or 50 | None |
| Starting tiles | Standard for the group |
| Turn timer: none / time per turn / chess clock | None |

**Time per turn** has the computer finish your turn when time runs out. **Chess clock**
gives each player one total for the whole game that only runs on their own turns. Once
it is used up, they get 10 seconds a turn.

If someone drops out, anyone can hand their seat to the computer. They take it back by
reopening the game.

## Ending a game

The host can close a game for good from the game menu or the home page. If the host has left or
closed the page, anyone still in it can, and in the lobby anyone can start without them. A game ended early isn't added to the scores or history.

## Graphics

The artwork is all in `web/` (about 2 MB), so it travels with the project. The locomotives, wagons, track and scenery are 3D models rendered to images. `artwork/`
has the source; you only need it to change the artwork.

## Sounds

Short clips of real recordings from Wikimedia Commons, trimmed, filtered and set to one volume for
this game. The same credits are in the game, at the end of How to play.

| File | From | By | License |
| --- | --- | --- | --- |
| `snd-rails.mp3` | [Complete train ride](https://commons.wikimedia.org/wiki/File:Complete_train_ride_4_minutes.ogg) | stephan | Public domain |
| `snd-crossing.mp3` | [Level crossing bell](https://commons.wikimedia.org/wiki/File:Il_segnale_acustico_di_un_passaggio_a_livello_automatico.wav) | VincentLR | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), and so is this clip |
| `snd-depart.mp3` | [Steam engine](https://commons.wikimedia.org/wiki/File:Steam_engine.ogg) | aradlaw | Public domain |
| `snd-steam.mp3` | [Steam release, locomotive 06-018](https://commons.wikimedia.org/wiki/File:WWS_SteamlocomotiveS06-018Steamrelease.ogg) | Work With Sounds / Technical Museum of Slovenia | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `snd-horn0.mp3` | [Train sounds from Iowa](https://commons.wikimedia.org/wiki/File:Train_sounds_from_Iowa_-_Glaneur_de_sons.ogg) | Glaneur de sons | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| `snd-horn1.mp3` | [Steam whistle, locomotive P-8](https://commons.wikimedia.org/wiki/File:WWS_SteamWhistle.ogg) | Work With Sounds / Konrad Gutkowski | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `snd-horn2.mp3` | [Steam engine signal](https://commons.wikimedia.org/wiki/File:Parovoz_sound.ogg) | Alex Alex Lep | Public domain |
| `snd-horn3.mp3` | [AirChime K5LA](https://commons.wikimedia.org/wiki/File:AirChime_K5LA.ogg) | HarveyHenkelmann | Public domain (CC0) |
| `snd-horn4.mp3` | [Nathan P5](https://commons.wikimedia.org/wiki/File:Nathan_P5.ogg) | HarveyHenkelmann | Public domain (CC0) |
| `snd-horn5.mp3` | [Nathan M5](https://commons.wikimedia.org/wiki/File:Nathan_M5.ogg) | HarveyHenkelmann | Public domain (CC0) |
| `snd-horn6.mp3` | [Leslie S-3L](https://commons.wikimedia.org/wiki/File:Leslie_S-3L.ogg) | HarveyHenkelmann | Public domain (CC0) |
| `snd-horn7.mp3` | [Leslie A200-156](https://commons.wikimedia.org/wiki/File:Leslie_A200-156.ogg) | HarveyHenkelmann | Public domain (CC0) |
| `snd-horn8.mp3` | [Prime PM-920](https://commons.wikimedia.org/wiki/File:Prime_PM-920.ogg) | HarveyHenkelmann | Public domain (CC0) |
| `snd-horn9.mp3` | [Signal horn](https://commons.wikimedia.org/wiki/File:WWS_Signalhorn.ogg) | Work With Sounds / Konrad Gutkowski | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

## Code

`game.py` holds the rules and the computer player, `server.py` the web server, accounts
and storage, and `web/` the page. For the app, `web/engine.js` is a copy of `game.py`, `web/solo.js`
stands in for the server, and `web/sw.js` keeps the files on the device; list any new file in `web/`
there. A change to `game.py` belongs in `engine.js` too: `tests/test_engine.py` plays the same games
through both, using Node or Chrome, and fails if they ever differ. Run the tests with `python3 -m unittest discover tests`.
