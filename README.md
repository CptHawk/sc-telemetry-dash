# Ship dashboard for Star Citizen telemetry

A second-screen ship dashboard and a phone button panel for Star Citizen, built on the game's own local telemetry feed (Alpha 4.10 and 5.0).

## Features

- **Flight instruments:** speed, altitude, g-load, heading compass, master mode, gear and lights.
- **Ship status:** the ship from above with each shield face as an arc on its side and the hull as its colour, plus hydrogen, quantum fuel and boost, with estimates of time or jumps left.
- **Warning lamps:** power, weapons, thrusters, shields, coolers, quantum drive, radar lock, proximity, hits and missiles.
- **Landing profile:** a side-on view of ship and ground below 10 km, with spoken height callouts and SINK RATE, PULL UP and CHECK GEAR warnings.
- **Spoken announcements:** shields falling, countermeasures low, quantum arrival, contract time left, atmosphere and armistice zones.
- **NAV page with system map:** Stanton, Pyro and Nyx laid out from measured distances, your ship at the body you are at, and a marker that moves along the route during a quantum jump.
- **On-foot page:** vitals, the tracked contract in full, wallet changes, and trade suggestions from UEX prices.
- **Phone button panel:** power, engines, gear, lights and more from a phone or tablet on your network.
- **Five themes:** a hologram look, three CRT terminal looks, and the Cold War panel: worn steel, lamp buttons, nixie tubes, segment displays, needle meters and green CRT screens.
- **Fits your screen:** drawn for 21:9 ultrawide, with options for 16:9, 32:9 and other shapes; a standard page covers ordinary monitors.
- **Starts with the game:** an optional watcher opens the dashboard when the game starts and closes it when the game exits.
- **Runs on your own PC:** reads the game's local telemetry feed; the only outside requests are downloads of UEX's public price and map lists.

Shields, hull, master mode, location, the contract, the NAV and on-foot pages and the button panel need Alpha 5.0. See [In detail](#in-detail) for what each part shows and what the game does not send.

This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games. Ship names, ship designs, ship data and all other game content shown by the dashboard are the property of Cloud Imperium Games and are used here under fair use, in a free, non-commercial fan project.

![Wide layout, hologram look](previews/holo.jpg)

| Amber CRT | Green CRT | IBM 3278 |
| --- | --- | --- |
| ![](previews/crt-amber.jpg) | ![](previews/crt-green.jpg) | ![](previews/crt-3278.jpg) |

The Cold War panel look, on the NAV page and on foot:

| NAV page | On foot |
| --- | --- |
| ![](previews/panel.jpg) | ![](previews/panel-foot.jpg) |

The NAV page during a quantum jump, with the system map:

![NAV page with the system map, hologram look](previews/nav.jpg)

The on-foot page, shown when you leave the seat:

![On-foot page with vitals, contract, wallet and trade, hologram look](previews/foot.jpg)

The pictures show test data from `fake_game.py`, not a real flight.

## In detail

A small Python program reads the telemetry stream the game opens on your own PC (`127.0.0.1:2942`) and serves three web pages:

| Page | Address | Made for |
| --- | --- | --- |
| Standard dashboard | `http://127.0.0.1:8750/` | Any spare monitor or tablet |
| Wide dashboard | `http://127.0.0.1:8750/wide` | An ultrawide monitor above or below the main one |
| Button panel | `http://<your PC>:8750/panel#<key>` | A phone or tablet |

The wide dashboard shows:

- Speed, altitude, g-load, heading compass, master mode, gear and lights.
- Shields per face, hull, hydrogen, quantum fuel and boost, with estimates of time or jumps left.
- An annunciator row for power, weapons, thrusters, shields, coolers, quantum drive, radar lock, proximity, hits and missiles.
- A side-on landing profile below 10 km, with spoken height callouts and SINK RATE, PULL UP and CHECK GEAR warnings.
- Quantum trip progress, current location and the tracked contract (5.0).
- Spoken announcements, also shown as a line at the top:
  - shields at 30%, 15% and down;
  - decoys or noise low and depleted;
  - gear left down above 120 m/s;
  - 30 and 10 seconds to quantum arrival;
  - tracked contract at 10, 5 and 1 minute left;
  - entering and leaving atmosphere and armistice zones;
  - "engines still running" when you leave the seat.

When you are not in a vehicle seat the three ship bands give way to an **on-foot page**:

- **Vitals:** health, oxygen, hunger, thirst, body temperature, heart rate, and the air, gravity, pressure and radiation around you.
- **Contract:** the tracked contract in full, with its objective text, steps done and time left.
- **Wallet:** your aUEC balance, what you gained or lost this session and per hour, and each change with where it happened. The game sends only the balance, so a "transaction" is a change in it; what was bought or sold is not known.
- **Trade:** the best things to buy where you are and where to sell them, ranked by what one trip earns in the ship you are flying (or last flew): its cargo hold comes from UEX's ship list, cut down to what the seller has and the buyer takes. Without a known hold it ranks by profit per SCU. If the place has nothing worth buying it shows the nearest terminals on the same moon, planet or system.

Trade prices come from [UEX](https://uexcorp.space)'s public price lists, which players report, so treat a route as something to check. The dashboard downloads four bulk lists from UEX (terminals, commodities, prices, ships) the first time the on-foot page shows and every 30 minutes after; it sends nothing about you or your game. The lists are kept in `.cache`.

In **NAV mode** the weapons and landing panels give way to a **NAV page**, and the speed, flight-system and power panels shrink into one narrow column:

- **System map:** the planets, Lagrange points and jump gateways of the system you are in, with your ship at the body you are at. The moons and stations of that planet are drawn as a ring around it.
- **Quantum jump marker:** the destination is bracketed as soon as the drive aligns, and during the jump the ship moves along the route line by the share of the distance covered.
- **Travel panel:** destination, time to arrival, distance left, quantum fuel and jumps left. With no destination set it lists the nearest bodies and how far they are.
- **Daylight:** at a planet or moon, or with one as the destination, whether it is day or night at the place you are at, at the place you are going to and at the body's landing zone, and how long until sunset or sunrise. It is worked out from how the body turns and this PC's clock; the heading says how far off it may be (30 minutes for most bodies).

Press **N** to switch the NAV page between automatic (in NAV mode), always (whenever you are seated) and never; `?nav=on` in the address does the same.

The game names where you are but sends no coordinates, so the map can show which body you are at, not where you are around it or in open space. The layout is worked out from [UEX](https://uexcorp.space)'s table of distances between orbits and is right to about half a gigametre; the ring of moons and stations is not to scale. Each system is turned to match the game's own map. A world UEX has no distances for yet is placed from the `KNOWN` table in `starmap.py` (Nyx I, read off the game's map: 7.5 Gm at −30.39°); one that is not in the table either goes inside the innermost known orbit on a dashed line, as a stand-in with no distances shown. Places UEX does not list at all (the QV Breaker stations and Glaciem transit points in Nyx) come from the `EXTRA` table in the same file, measured off a screenshot of the game's map and good to a few degrees. The map lists are downloaded from UEX once a week into `.cache`. The built map is redone when `starmap.py` is edited, without restarting the server.

The game does not send radar contacts, ammunition counts, throttle position or VTOL state on every ship, so the dashboard cannot show them.

## Set up

You need Windows, Python 3.10 or newer, and Microsoft Edge for the wide launcher.

```powershell
git clone <this repository>
cd <folder>
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Then turn telemetry on in the game:

- **5.0:** Options > Comms, FOIP, VR & Head Tracking > **Game Telemetry**. The game makes a passphrase, and the dashboard reads it from your game folder by itself. Turn on **Game Telemetry Actions** too if you want the button panel.
- **4.10:** add `server.game.telemetry.enabled=1` to `user.cfg` in the channel folder (for example `LIVE`).

The dashboard looks for the game in the usual install folders on every drive. If yours is somewhere else, set the `SC_ROOT` environment variable or pass `--sc-root` with the folder that holds `LIVE` and `PTU`.

## Run

| Launcher | What it starts |
| --- | --- |
| `Start-Dashboard.cmd` | The server, and the standard page in your browser |
| `Start-Dashboard-Wide.cmd` | The server, and the wide page full screen on a second monitor |

On the wide page, **M** turns spoken callouts on or off, and **S** changes the theme (see [Themes](#themes)). Both are remembered.

### Start with the game

`Watch-Game.ps1` waits in the background, opens the wide dashboard when `StarCitizen.exe` starts, and closes it again when the game exits. It runs with no window of its own, and only closes a dashboard it opened itself. To have it start when you sign in to Windows, run this once in PowerShell from the project folder:

```powershell
Register-ScheduledTask -TaskName "Ship dashboard watcher" -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME) -Action (New-ScheduledTaskAction -Execute "conhost.exe" -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$PWD\Watch-Game.ps1`"") -Settings (New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0 -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1))
```

To remove it again:

```powershell
Unregister-ScheduledTask -TaskName "Ship dashboard watcher" -Confirm:$false
```

To try it without the game:

```powershell
.venv\Scripts\python fake_game.py --port 2952 --descent
```

```powershell
.venv\Scripts\python server.py --game 127.0.0.1:2952 --wide
```

`fake_game.py` has more options: `--foot 30` alternates 30 seconds in the seat and 30 on foot (`--foot 0` stays on foot), `--contract 640` sets the contract's time left, `--no-gear` leaves the gear up on the descent, and `--nav` stays in NAV mode and flies a round of quantum trips for the system map (add `--nyx` for a round in Nyx).

## Themes

The wide dashboard has five themes. The standard page and the button panel have one look each.

| Theme | Name to use | Look |
| --- | --- | --- |
| Hologram | `holo` | Cyan lines and soft glow on a dark background. The default. |
| CRT amber | `crt-amber` | Amber phosphor with scan lines, flicker and a pixel font |
| CRT green | `crt-green` | Green phosphor with scan lines, flicker and a pixel font |
| CRT IBM 3278 | `crt-3278` | Steady green terminal with the 3270 font, no flicker |
| Cold War panel | `panel` | A derelict cold-war control panel: rusted, worn painted steel with real screw heads and part numbers; speed on four nixie tubes and altitude on five, each in its own cut-out; colour segment displays for units and small readouts; framed aircraft-style annunciators; jewel lamps for power and flight systems; round black-faced gauges in screwed-down housings for shields and hull; an eight-line segment display for weapons; fuel on bars of lamp segments with LOW lamps; black-faced needle meters for the on-foot vitals and surroundings with a red/green air lamp; and hard-driven green CRT screens (scan lines, bloom, flicker, a rolling bar) for the compass, landing profile, map, contract, wallet and trade |

Three ways to choose one:

- **S key.** Click the dashboard window once so it has the keyboard, then press **S** to step to the next theme. A label at the top names it. The choice is remembered for next time.
- **Launcher.** Set `STYLE` in `Start-Dashboard-Wide.cmd` or `settings.local.cmd`, for example `set STYLE=crt-amber`. The dashboard then opens in that theme every time, whatever was chosen with S before. Leave it empty to keep the remembered one.
- **Address.** Add `?style=` and the name to the page address, for example `http://127.0.0.1:8750/wide?style=crt-3278`.

The hologram and Cold War panel themes use amber for cautions and red for warnings. The CRT themes have one colour, so they show cautions and warnings as filled or blinking blocks instead.

To change a theme's colour, edit its line in the `<style>` block of `wide.html`: `--p` is the colour as three numbers (red, green, blue), in `:root` for the hologram and in `body[data-style="crt-..."]` for each CRT theme. The CRT lines also set the strength of the glow (`--bloom`), scan lines (`--scan`), flicker (`--flicker`) and noise (`--noise`), each from 0 to 1.

### Your own ship outlines

The shield display draws the ship from above. Out of the box it uses one of five plain shapes (fighter, medium, large, capital, ground vehicle), picked by the ship's length and stretched to its real proportions from UEX's ship list.

To show the real shape of a ship, put a top-down drawing of it, nose up, in a folder named `outlines` beside `server.py`. SVG or PNG; only the shape matters, the dashboard colours it by hull strength. The file is found by the ship's class (`drak_cutter.svg`), its model (`Cutter.svg`) or the start of it (`Cutlass.svg` for a Cutlass Black). An optional `outlines/outlines.json` can name them outright: `{"ships": [{"variant": "Cutlass Black", "outline": "Cutlass"}]}`.

The folder is git-ignored and no ship art comes with this project. Ship designs are the property of Cloud Imperium Games; showing them on your own dashboard is personal fair use, and a drawing of one may also carry the rights of whoever drew it.

## Your own name and badge

The dashboard can carry your name or your organisation's, with a small badge. Put a file called `brand.json` beside `server.py`:

```json
{"name": "My Org", "logo": "brand.png"}
```

`logo` is optional: a PNG, JPG, WebP or SVG file in the same folder; a PNG with a transparent background looks best. The Cold War panel theme shows it on a name strip along the bottom edge, with the ship and link state. The other themes show it as one more cell at the end of the top strip, with the badge tinted to the theme's colour. The standard page and the button panel show the badge at the start of their header. Restart the server after adding the file. `brand.json` and `brand.*` pictures are ignored by git, so they stay on your PC.

## Fitting your screen

### Putting the wide page on the right monitor

`Start-Dashboard-Wide.cmd` has four numbers near the top. Change them there, or put your own `set` lines in a file called `settings.local.cmd` beside it, which git ignores.

| Setting | Meaning |
| --- | --- |
| `WIDE_X`, `WIDE_Y` | Where the second monitor's top-left corner is, counted in pixels from the main monitor's top-left corner |
| `WIDE_W`, `WIDE_H` | That monitor's resolution |

This PowerShell command lists every monitor with its position (`X`, `Y`) and size:

```powershell
Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Screen]::AllScreens | Format-Table DeviceName, Bounds
```

Typical values, for a main monitor that is `MW` pixels wide and a second monitor that is `W` by `H`:

| Second monitor is | `WIDE_X` | `WIDE_Y` |
| --- | --- | --- |
| Above, centred | `(MW - W) / 2` | `-H` |
| Below, centred | `(MW - W) / 2` | height of the main monitor |
| To the left | `-W` | `0` |
| To the right | `MW` | `0` |

For example, a 2560x1080 monitor centred above a 7680x2160 one is `WIDE_X=2560`, `WIDE_Y=-1080`.

If the window still opens on the wrong monitor, drag it to the right one and press F11. Windows display scaling can shift the numbers when the monitors use different scale settings.

### Other resolutions and shapes

The wide page is drawn for a 21:9 screen (2560x1080). Every size in it is a share of the screen, so nothing needs changing for a different resolution of the same shape, such as 3440x1440.

| Your screen | What happens | Checked at |
| --- | --- | --- |
| 21:9 | Fills the screen | 2560x1080, 3440x1440 |
| Wider (32:9) | Fills the screen; panels get wider, text stays the same height | 3840x1080 |
| Less wide (16:9, 16:10) | Keeps its 21:9 shape as a band along the bottom edge, with empty space above | 1920x1080, 1280x800 |
| Small (about 1024 wide) | As above; two secondary captions in the top strip are cut short | 1024x600 |

Two address options change this. Add them to the page address, or to the `--app=` address in the launcher:

| Option | Effect |
| --- | --- |
| `?fill=1` | Stretch over the whole screen whatever its shape. On 16:9 and narrower some text is crowded or cut. |
| `?shape=16:9` | Draw the layout for another shape (any `W:H`). The band then has that shape instead of 21:9. |

Join options with `&`, for example `/wide?style=crt-amber&shape=2:1`.

### Changing the proportions

To give a panel more or less room, edit the grid lines in the `<style>` block of `wide.html`. The page reloads itself when the file is saved.

| Rule | Controls |
| --- | --- |
| `#app { grid-template-rows: ... }` | Heights of the four bands: top strip, main panels, annunciator, bottom |
| `#top { grid-template-columns: ... }` | Ship, location, quantum, contract and status cells |
| `#mid { grid-template-columns: ... }` | Weapons, speed, altitude and systems panels |
| `#ann { grid-template-columns: ... }` | Ten warning lamps, a gap, then mode, gear, VTOL and lights |
| `#bottom { grid-template-columns: ... }` | Shields and hull, compass, fuel and boost |

Sizes are written in `cqh` and `cqw`: hundredths of the layout's height and width. Raise or lower a `font-size` in `cqh` to change one item's text size. The large speed and altitude numbers and the ship name shrink by themselves when a value is too long.

The standard page (`index.html`) and the button panel always fill the screen. The standard page suits 16:9 and 16:10 screens. The button panel lays its buttons out in a grid that follows the phone's or tablet's shape.

## Button panel

Start the server with `--host 0.0.0.0` (or `LAN=1` in the wide launcher) and it prints the panel's address, which ends in a key. Open that address on a phone or tablet on the same network.

- The game must have **Game Telemetry Actions** on.
- Requests without the key are refused. The key is saved in `panel.key`; delete that file to make a new one.
- Self-destruct, eject, emergency exit and jettison cargo are blocked in the server, whatever the page asks for.
- Anyone on your network who has the address with its key can press the buttons, so only use it on a network you trust.

## Files

| File | Purpose |
| --- | --- |
| `server.py` | Reads the game's stream and serves the pages |
| `passphrase.py` | Finds the game folder and the 5.0 passphrase |
| `index.html`, `wide.html`, `panel.html` | The three pages |
| `ships.json` | Ship display names and short names |
| `textures/` | Artwork for the Cold War panel theme: steel plate, unlit nixie tube, jewel lamps, screws |
| `trade.py` | Trade suggestions from UEX's public price lists |
| `starmap.py` | System maps for the NAV page, laid out from UEX's orbit distances |
| `daylight.json` | How each planet and moon turns and where its ground places are, for the daylight lines |
| `schema_5.0.desc`, `schema_5.0.txt` | The telemetry message definitions for 5.0, as data and as readable text |
| `extract_schema.py` | Rebuilds the definitions from your own game install after a game update |
| `Watch-Game.ps1` | Opens and closes the wide dashboard with the game |
| `fake_game.py` | A stand-in feed for testing without the game |
| `scan.py`, `watch.py` | Tools for looking at the raw stream |

## Licence

The code is under the MIT licence (see `LICENSE`). The fonts and the telemetry message definitions keep their owners' terms, listed below.

## Credits

- Telemetry interface and message definitions: Cloud Imperium Games, shared under the [Star Citizen Developer Terms and Licence](https://github.com/cig-oss/starcitizen-sdk) for free, non-commercial Star Citizen projects.
- CRT looks and fonts: modelled on [cool-retro-term](https://github.com/Swordfish90/cool-retro-term). The fonts in `fonts/` (Terminess, Departure Mono, 3270) keep their own licences, which sit beside them.
- Daylight data (`daylight.json`): rotation periods, sun directions and place positions read from the game files by [starcitizen-moza-hotas](https://github.com/bshehram/starcitizen-moza-hotas) by Basit Shehram (MIT), trimmed for this dashboard; the start angles come from [VerseTime](https://github.com/dydrmr/VerseTime) by dydrmr.
- Cold War panel look: inspired by the STAR·PIT panel by Red Falcon Syndicate, shown on [r/starcitizen](https://www.reddit.com/r/starcitizen/s/j98oaQPECS). No artwork or code from it is used.
- Artwork of the Cold War panel theme in `textures/`: the painted-steel plate was generated with Google's Gemini image model; the unlit nixie tube, jewel lamps and screw heads were generated on a local PC with Z-Image Turbo in ComfyUI. Everything that lights or moves is drawn live over them: the glowing numerals, segment displays, lamp bars, scales and needles.
- Ship names and short names: [Erkul Games](https://www.erkul.games/).
- Trade prices and system map data: [UEX](https://uexcorp.space), fetched live from its public API and not stored in this repository.
- Several warning-lamp readings and announcement thresholds follow findings published by other community telemetry projects, notably [SC-FFB](https://github.com/Subs-Curated-Bindings/SC-FFB).

Star Citizen, Roberts Space Industries and Cloud Imperium are trademarks of Cloud Imperium Games.
