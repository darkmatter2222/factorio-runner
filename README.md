# Standalone Qwen Factorio player

The preferred launcher is now **`play.cmd`** (Windows) or **`python runner.py play`**.
OpenCode, MasterGoal, Node and MCP are optional for this path. Qwen4-35B-A3B chooses
objectives; a persistent controller handles navigation, executable skills and recovery
while the model is thinking. Steam remains the visible follower client.

Stop the old goal loop before switching. If a server is already running an older bridge,
close the Factorio viewer and run `python runner.py restart` after pulling; this checkpoints
and restarts only the verified repo server. Then launch the player:

```cmd
git pull --ff-only origin main
python runner.py play --check
play.cmd
```

Defaults: `http://databrick:8110/v1`, model `qwen4-35b-a3b`. Override with `--base-url`
and `--model`, or copy `agent.example.json` to `agent.local.json`. The check verifies a
real structured model response without starting the game. The launcher then discovers
Steam, starts/resumes the isolated world and opens the follower viewer.

## Start, resume and audit

| Windows command | Behavior |
| --- | --- |
| `play.cmd` | Resume this runner world and open the Steam follower |
| `play.cmd --new-world` | Archive the old runner world, generate a new seed, and play |
| `python runner.py start --new-world --watch` | Start a fresh server and viewer without the player loop |
| `python runner.py audit` | Inspect remaining technology and recipe demand on the running server |
| `python tools/run_report.py` | Summarize actual actions and output in the current run |

Stop the previous controller and close the old viewer before switching worlds. The runner
checkpoints and stops only a verified owned server. It preserves the old server saves,
configuration and controller state under `runtime/worlds/`. Omit the flag on later starts.
Each play/start archives old player and bridge logs in `runtime/runs/`. A running server
keeps its own log until the next server process begins. Archives have no automatic expiry.

See the [campaign audit](docs/CAMPAIGN_AUDIT.md) for tested coverage and outstanding work.

## Factory production

The standalone rocket goal builds drill-fed furnaces and powered assemblers.
Watch for **BUILT** and **PRODUCED**. Run `python tools/run_report.py` to compare
handcrafting with collected machine output. See [Factory-first production](docs/FACTORY_FIRST.md)
for the overnight analysis, current scope and headless checks.

## Livestream view

Run **`play.cmd`** in Windows Terminal for a color-coded play-by-play.
Green marks results, amber marks thinking and work in progress, and red flags
failures or blockers. The Factorio AI bar spans the bottom of the follower
window. It wraps text and grows upward for longer messages, then shrinks again.
Exceptionally long messages scroll within the bottom 40% of the window.

Use `play.cmd --verbose` for detailed events, `--no-color` for plain text or
`--json-logs` for machine output. Full diagnostics stay in `runtime/player.log`
and `runtime/player.jsonl`. Model schema errors go to `runtime/last-model-error.json`.

Use another terminal for `python runner.py control status|pause|resume|cancel|stop`
(select one command). Ctrl+C requests a checkpoint and exits; the game server stays up.
Keep runtime and saves. Bridge 16 searches for a complete steam layout and a
safe construction position, then checks whether the lab actually draws power.
For one lab craft, an eligible non-admin follower can stay linked to the
runner with game controls temporarily disabled. The controller checks the actual
technology afterward. A playerless craft can produce a lab without unlocking science.
The Steam viewer launches windowed with audio disabled.
To upgrade, stop the player with Ctrl+C, close the viewer, pull main, run
`python runner.py restart` and launch `play.cmd`.

See [standalone setup, skills, recovery and validation](docs/STANDALONE_PLAYER.md).
Run the [isolated headless tests](docs/VALIDATION.md) to exercise the game
engine, RCON, production and save recovery. A connected Steam follower, live
Qwen and the full rocket run require separate validation.

---

The sections below document earlier OpenCode-based releases. Standalone instructions
above take precedence for `play`; legacy OpenCode remains available when it is stopped.

## More responsive gameplay (bridge revision 6)

32-step player turns replace eight-step forced summaries. The repeated goal is 74%
shorter. Work orders return compact results and wait for running jobs without repeated
model polling; game_wait_for_change returns meaningful live changes at a 0.5-second
polling interval, bounded to 10 seconds. Full order history stays on disk.

This also fixes furnace lookup by unit ID and false repeated-abandon rejections.
After checkpointing and safely stopping the repo server, pull main, restart OpenCode
and the existing world, then reload `/goal forever goal.md`. Keep runtime and saves.
See [feedback details and limits](docs/PLAYER_HARNESS.md#revision-6-feedback-and-context-pressure).

## Setup failure hotfix

If setup previously stopped with "Node.js 24 or newer is required", pull main and run
`python runner.py setup` again. That premature gate is removed. Setup now verifies the
Python MCP tool catalog and writes configuration before attempting npm installation.
Confirm `opencode mcp list` shows factorio connected, then restart OpenCode. No Factorio
world/server restart or Python package reinstall is required for this configuration fix.

# Factorio player harness (bridge revision 5)

Use `/goal forever goal.md` after the one-time upgrade below. The player now has typed
game tools, persistent work orders with measured completion checks, material planning,
bounded placement/approach helpers, OpenCode investigation budgets and a spectator
status panel. Your uploaded session notes and existing world are preserved.

See [installation, architecture and validation limits](docs/PLAYER_HARNESS.md).
With the goal and repository server safely stopped after a confirmed checkpoint:

```cmd
git pull --ff-only origin main
python -m pip install -e ".[mcp]"
python runner.py setup
```

Restart OpenCode 2.6.7, then `/goal forever goal.md`. Setup verifies and configures the Python MCP server before installing optional plugin
dependencies; Node 24 is no longer required to register game tools. Other providers,
MCP servers and MasterGoal configuration are preserved. Confirm `opencode mcp list`
shows factorio connected before starting the goal. The agent starts
the world and opens the follower viewer. `python runner.py follow --zoom 2` zooms in.

The generation watchdog pauses overdue model requests for reconciliation; it does
not restart a stopped goal. Real Steam rendering, OpenCode host behavior and a full
rocket run remain live validation gates. This is not a guaranteed autonomous victory.

The sections below record earlier revisions; revision 5 instructions take precedence.

## Adjustable follower zoom (bridge revision 3)

After loading revision 3, change the live camera without restarting again:

```cmd
python runner.py follow --zoom 2
```

Higher values zoom closer: 1 is the original view, 1.5 moderately closer, 2 closer,
and 0.5 wider. Supported range: 0.25 through 4. With multiple connected viewers,
add `--player darkmatter2222`. Omitting --zoom preserves that viewer's saved setting.
Zoom persists in the world save, across reconnects and automatic follow renewal.
`python runner.py call viewers` reports each viewer's zoom. The cutscene controller
still owns the camera; the mouse wheel is not the zoom control.

For this upgrade only: pause gameplay, cancel the active job, request a checkpoint
and verify the save completed before stopping this repo's server. Preserve local
changes, pull main, close the repo viewer, then run `python runner.py start` and
`python runner.py watch`. Apply the desired zoom and checkpoint again. Do not reset
the world or delete runtime/configuration. Revision 2 servers need this restart.
Validation: 66 local Python/Lua tests passed and compilation passed. Actual rendered
zoom still needs confirmation in Steam.

## December 26 reliability update (bridge revision 2)

With the old agent and this repo's server stopped, run `git pull`, restart OpenCode,
and enter `/goal forever goal.md`. Stop/restart an already active goal to reload its
saved prompt. Keep runtime/ and runner.local.json: they identify your existing world.
The goal explicitly runs `python runner.py start` followed by `python runner.py watch`.
Watch now confirms a connected spectator following the AI; it no longer reports success
merely because Steam was launched. All connected viewers automatically follow on join.
`python runner.py unfollow` leaves a free spectator, never a playable human controller.

Revision 2 fixes 2.1 fluid/technology inspection, separates committed builds from
optional metadata failures, and adds named inventories, ground pickup, charted-resource
summaries, recipe discovery and `step` (action + bounded wait + observation).
Startup uses an OS lock that releases on crash and rejects incompatible running bridges
with a restart instruction. No save reset is required.

The repeated goal prompt is shorter. The HomeAILab OpenCode launcher configures providers
and token budgets, not the backend Jinja template. The checked-in Qwen4 3090 256K profile
already includes `--jinja --reasoning off`; that does not establish which profile is
running or that model-internal reasoning is disabled. No shared model template was
changed blindly. Use the gameplay tools/short goal first; select the low reasoning
variant if your current provider supports it. Compare time to a measured milestone.
See docs/RELIABILITY.md for validation limits and live checks.

# Factorio Runner

Tell OpenCode:

```text
/goal forever goal.md
```

The agent starts an isolated local Factorio world using your **Steam installation**,
opens the Steam client, attaches to its own character through a guarded Lua API, and
works toward a rocket. After launching, the prompt directs it to keep expanding and
improving the factory. You can watch without steering the character.

**Status: initial implementation, not a proven autonomous rocket player.** Python unit
and Lua-mock tests cover mechanics and failure handling. A real Steam startup, in-game
smoke test, restart recovery and a full rocket run must still be validated on a machine
with Factorio. No design or prompt can guarantee that an LLM will finish the game.
See [validation](docs/VALIDATION.md) for exact evidence and remaining gates.

## Your normal workflow

Requires Steam Factorio installed, Python 3.11+, OpenCode 2.x and your existing
[MasterGoal plugin](https://github.com/darkmatter2222/opencode_mastergoal).
Windows and Linux startup paths are implemented; macOS is not supported yet.

```sh
git clone https://github.com/darkmatter2222/factorio-runner.git
cd factorio-runner
```

Open your existing OpenCode harness **in this repository**, then type:

```text
/goal forever goal.md
```

The prompt uses MCP when configured, otherwise it uses the standard-library Python CLI
through OpenCode's shell tool. **No separate world creation, server command, attach step,
MCP installation, or goal construction is required for normal use.** The agent performs
startup. Your harness must permit local command execution. A launcher that changes the
working directory to HomeAILab must be configured to keep this project's directory.

Steam should be installed and signed in; the game can be closed. The viewer launch is
requested automatically, but UI/network issues can still prevent it from joining. This
repo does not automate Steam login dialogs. The world can run while the viewer is closed.

### Optional MCP setup

For discoverable typed tools rather than shell calls, run once:

```sh
python -m pip install -e ".[mcp]"
python runner.py setup
```

`setup` writes a project MCP entry using your actual Python executable and absolute
checkout path, preserving other JSON settings. For an existing `opencode.jsonc`, merge
[opencode.example.json](opencode.example.json) manually; setup refuses to remove comments.
It does not change your model/provider configuration. Restart OpenCode after MCP changes.

If MasterGoal is already globally installed, do not install it a second time. Otherwise:

```sh
npx --yes --package=github:darkmatter2222/opencode_mastergoal mastergoal install --local
```

Restart OpenCode after plugin changes. MasterGoal's installation is a prerequisite, not
something the Factorio agent can add to an already-running `/goal` command.

## What starts automatically

1. Discover the Steam library (including additional `libraryfolders.vdf` locations).
2. Record the executable and exact game version; generate a local RCON password.
3. Install the runner mod in `runtime/mods`, separate from your regular mod directory.
4. Create a seeded, base-game, peaceful world with enemy bases disabled, if no save exists.
5. Start a private server with UDP 34197 and RCON TCP 27015 bound to `127.0.0.1`.
6. Bootstrap exactly one AI character with an explicit starter kit; verify world/protocol/version.
7. Open Steam app 427520 with `--mp-connect 127.0.0.1:34197` and the isolated mod/config paths.
8. Let OpenCode operate the game through MCP. MasterGoal alone owns continuation.

The Steam installation provides both server and graphical client binaries. The local
server runs separately so the API remains available if the viewer closes. The game world
lives in `runtime/server/saves`. The viewer has a separate `runtime/viewer` user directory.
**Your normal saves and mods are not modified.** The server has no public listing and
local authentication is intentionally configured for a loopback-only world.

Discovery supports Factorio 2.0/2.1 and pins the detected patch version. The API implementation
was checked against 2.0.72 documentation, not live-tested across every patch. Startup and
smoke tests must pass on your installed version. Steam updates cause a version mismatch
instead of silently migrating saves. Select the matching version in Steam's Betas settings,
or back up the run and deliberately test a migration. Space Age/quality/elevated rails are
disabled in the isolated mod list even if installed; the first milestone is a base-game rocket.

If discovery fails, configure the executable once (use Steam > Manage > Browse local files):

```powershell
python runner.py init --binary "D:\SteamLibrary\steamapps\common\Factorio\bin\x64\factorio.exe"
```

`init` never overwrites existing configuration. `runner.local.json` and secrets stay ignored.
Do not change world_id to attach to a different save. No game binaries are redistributed.

## Watch first, then start the agent

The normal prompt handles both, but this optional workflow is also supported:

```sh
python runner.py start --watch
```

Then open OpenCode here and enter `/goal forever goal.md`. It attaches to the same world.
If the viewer is already open, start the goal with an instruction to attach without reopening
Steam, or use the read/attach tools directly. Steam cannot inject new startup arguments into
an already-running ordinary single-player client: close that client before `start --watch`.
You can also join the local server from the multiplayer menu after loading the runner mod.
The human has a separate character; find the AI's coordinates with `python runner.py observe`.
A viewer entering the world is not required for the AI to simulate actions.

## Tools and factory memory

- **Observations:** inventory, entities, terrain water, production, recipes, technologies,
  fluid contents, belt contents, module registry and charted-map schematic.
- **Actions:** bounded walking/mining, timed crafting, inventory-backed construction,
  transfers, recipes, research, rotation, launch and checkpoint requests.
- **Recovery:** world binding, action IDs/receipts, asynchronous job status, no-progress
  detection, persistent module metadata, world-scoped SQLite intent memory and autosaves.
- **Planning:** live recipe rate arithmetic, starter placement templates, named module
  bounds/dependencies/ports. The LLM plans the larger factory and routes its connections.

See [.opencode/skills/factorio/SKILL.md](.opencode/skills/factorio/SKILL.md) for exact calls.
The registry is a declared module graph, not a fully inferred belt/power graph. Production
health is verified through observations and measured deltas. Advanced blueprints, automatic
factory optimization, trains, combat, circuit logic and module replacement are not implemented.

Registered modules are conservatively protected from mining, rotation, recipe changes,
and new builds within their bounds. Do not register until connections are complete. Expand
beside them. Inventory transfers remain possible for maintenance; guards do not prove that
arbitrary agent decisions preserve every supply chain. JSON memory is never launch evidence.

## Finite, host-verified rocket goal (optional)

Forever mode repeats the prompt; it does not enforce finite verifier checks and will not stop
at a rocket. For a separately requested finite goal, start the world, then:

```sh
python runner.py prepare-goal
```

In OpenCode:

```text
/goal start goals/active.md
```

This binds a fresh launch baseline and pins a verifier that independently queries the live
bridge over RCON. It rejects offline worlds, mismatched world/version/bridge identities,
rollbacks before the baseline, old launches, and launch orders without a completion event.
Only launches from runner-built silos count. A human can still help supply that silo, so it
does not prove unaided play if the human intervenes. A same-user process with raw RCON/save
access can bypass controls; this is an engineering guard, not an adversarial sandbox.

## Pause, stop, save and resume

`/goal pause` pauses continuation. `/goal stop` ends it. Neither closes Factorio or cancels
an in-flight tool. Interrupt in-flight OpenCode work and ask the agent to cancel the character
job and checkpoint when stopping. The server/factory can continue while the agent is paused.
The game autosaves every two minutes; crashes may lose progress since the last finished save.
On restart the runner selects the latest save in its own save directory. It never silently
falls back from a corrupt save or resets the world. A checkpoint reply means requested,
not durably saved: check the server log for completion before shutting down the server.
MasterGoal itself requires `/goal resume` after an OpenCode restart, per its behavior.

## Diagnostics and testing

```sh
python runner.py doctor
python runner.py attach
python runner.py observe
python -m pip install -e ".[test,mcp]"
python -m unittest discover -s tests -v
python tools/live_smoke.py
python tools/live_smoke.py --exercise
```

Read `runtime/create.log` or `runtime/server.log` on startup failures. If a startup process
crashed, the OS lock releases automatically. Dead legacy PID locks are migrated; live or
unknown legacy owners are rejected. Do not delete locks belonging to a live process.
Do not repeatedly kill/restart servers to clear an error. An occupied RCON port with a wrong
world or password is rejected. Change ports in config deliberately before starting a new run.

Implementation references: [Factorio command line](https://wiki.factorio.com/Command_line_parameters),
[2.0.72 runtime API](https://lua-api.factorio.com/2.0.72/index-runtime.html),
[MasterGoal](https://github.com/darkmatter2222/opencode_mastergoal).

## Follow the AI with the camera

With the Steam viewer connected, run `python runner.py follow`. If multiple viewers
are connected, use `python runner.py follow --player darkmatter2222`.
The bridge automatically places connected viewers in spectator-follow mode and renews
tracking after expiry. `python runner.py unfollow` leaves a free spectator; `follow`
resumes tracking. No playable human controller is restored. The AI is never teleported
or assigned to a human. Pulling revision 2 requires a server restart to reload the mod.
The Lua tests cover controller requests; rendered camera behavior needs live confirmation.
