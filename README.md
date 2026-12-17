# Pesadao Zsh Plugin

[![Tests](https://github.com/romajs/pesadao-zsh-plugin/actions/workflows/tests.yml/badge.svg)](https://github.com/romajs/pesadao-zsh-plugin/actions/workflows/tests.yml)
[![MIT License](https://img.shields.io/badge/license-MIT-f3a447)](LICENSE)

Pesadao learns how long your builds, tests, and other terminal commands usually take. If a run is unusually slow, it alerts you while the command is still running. Use the report to see recent timings and compare runs.

```text
$ npm run build
...
[pesadao] build still running after 40 s · recent p95 32 s
```

## Demo

[![Watch the Pesadao demo with sound. A slow playground run shows the pixelated alert before the timing report.](docs/demo-preview.png)](docs/demo.mp4)

The 11-second demo shows the pixelated alert and remix during a slow command, followed by the report. To reproduce it after installing the plugin, start in the repository root and run the [playground](examples/playground/README.md).

```zsh
cd examples/playground
python3 playground.py seed
pesadao sound use remix
pesadao sound on
python3 playground.py run --seconds 6
pesadao report playground
```

## Install

Requires Zsh 5.9+ and Python 3.9+. The sound feature uses a local audio player.

### Oh My Zsh

```zsh
git clone https://github.com/romajs/pesadao-zsh-plugin.git \
  "${ZSH_CUSTOM:-$HOME/.oh-my-zsh/custom}/plugins/pesadao"
```

Add `pesadao` to your existing `plugins=(...)` list in `~/.zshrc` and open a new terminal. If you already cloned the repository elsewhere, run `./install.sh --oh-my-zsh` to create a link in your custom plugins directory.

### Plain Zsh

```zsh
git clone https://github.com/romajs/pesadao-zsh-plugin.git "$HOME/.zsh/plugins/pesadao"
"$HOME/.zsh/plugins/pesadao/install.sh"
```

The installer respects `ZDOTDIR` and adds the following line to your `.zshrc` once. To install manually, add it yourself with the path to your clone.

```zsh
source "$HOME/.zsh/plugins/pesadao/pesadao.plugin.zsh"
```

Open a new terminal and run `pesadao status`. Run `pesadao test` to see the original terminal ASCII art.

## Choose what to track

Place a [`pesadao.json`](examples/pesadao.json) in the project root. Give each task a name and list the command patterns that should share its history.

```json
{
  "watch": {
    "build": { "match": ["npm run build", "make build"] },
    "tests": { "match": ["npm test", "npm test -- *", "make test"] },
    "release-export": { "match": ["godot --headless --export-release *"] }
  }
}
```

Pesadao searches the current directory and its parents up to the Git checkout root or the filesystem root. The nearest configuration opts that project into tracking.

- A pattern matches the entire line entered in Zsh. Use `*` for any sequence, `?` for one character, and `[abc]` for a character in the set.
- If several tasks match a line, the first one in the JSON file wins.
- Timing starts when the foreground command runs and stops when the prompt returns. A pipeline or command sequence counts as a single run. Lines ending in `&`, `&!`, or `&|` are skipped.

## Read reports and alerts

```zsh
pesadao report        # all tasks in the current project
pesadao report build  # one task
```

```text
Task   Runs  OK  Fail │ Min  Median  Mean  P90  P95  Max │ Alert
build   100  97     3 │ 12s     20s   22s  29s  32s  51s │   40s
```

Each task uses its last 100 runs. The report counts failures, and the timing statistics use successful runs. The report is available from the first recorded run.

Once the window contains 30 successful runs, Pesadao sends one alert when an active command passes **1.25 × its recent p95**. The Alert column shows the current threshold or how many successful runs are still needed.

## Commands

| Command | What it does |
| --- | --- |
| `pesadao status` | Shows monitoring, terminal alert, and sound settings, plus the active config and sound paths. |
| `pesadao on` / `pesadao off` | Enables or pauses monitoring. Reports remain available while monitoring is paused. |
| `pesadao alert on` / `pesadao alert off` | Controls the slow-run message in the terminal. |
| `pesadao sound on` / `pesadao sound off` | Controls audio alerts and their accompanying terminal art. |
| `pesadao sound` / `pesadao sound list` | Lists the available sound presets and shows which one is selected. |
| `pesadao sound use original` | Selects `default`, `original`, or `remix` for future alerts. |
| `pesadao test` | Prints the original ASCII art. |
| `pesadao test sound [preset]` | Previews the active sound or a named preset, even when automatic sound is off. |
| `pesadao help` | Lists available commands. |

Settings persist across terminal sessions and apply to the next run. Monitoring and terminal alerts start enabled. Audio alerts start disabled. You can collect timings with both alert channels off.

### Sound

Pesadao ships with three presets. `original` is the cleaned voice clip and starts selected. `remix` plays the first two calls from the remix with a fade. `default` is the short CC0 chime. You can preview any preset as soon as the plugin is installed.

When a slow run triggers the sound, Pesadao also prints the pixelated color art from the original package's `node index.js --color --pixelated` output.

```zsh
pesadao sound
pesadao test sound remix
pesadao sound use remix
pesadao sound on
```

The selected preset persists across sessions. To replace `original` or `remix` locally, save your clip as `original.wav` or `remix.wav` under `${XDG_DATA_HOME:-$HOME/.local/share}/pesadao/sounds/`. For a different file or format, set `PESADAO_SOUND_FILE` to override the selected preset. Put the variable in your `.zshrc` to keep that override across sessions.

```zsh
export PESADAO_SOUND_FILE="$HOME/Sounds/my-alert.wav"
pesadao test sound
pesadao sound on
```

Pesadao uses `afplay` on macOS and tries `pw-play`, `paplay`, `aplay`, or `ffplay` on Linux. WAV works with these players. Use `pesadao test sound` to check other formats.

## Local data

History lives in `${XDG_STATE_HOME:-$HOME/.local/state}/pesadao/history.sqlite3`. Each record stores the checkout path, task, finish time, duration, and exit status. Pesadao uses the command line to match a task and keeps the command itself out of the database. Metrics stay on your machine.

Preferences live in the same state directory. The project JSON contains task names and command patterns.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `pesadao: command not found` | Check the `source` line or the Oh My Zsh plugin list, then open a new Zsh session. |
| Empty report | Run `pesadao status` from the project and compare your command with a `watch.match` pattern. |
| A slow command gives no alert | Check the warm-up count, current threshold, and enabled alert channels. |
| Sound is missing | Run `pesadao test sound` and verify the selected file and audio player. |

To update, run `git pull --ff-only` in the plugin checkout and open a new terminal. To uninstall, remove the `source` line or remove `pesadao` from your Oh My Zsh plugin list. Then remove the checkout or plugin link. Keep the state directory if you want to retain the history.

## Development

The `preexec` and `precmd` hooks follow the model used by [FAH Zsh Plugin](https://github.com/romajs/fah-zsh-plugin). The first matches the task and starts the alert timer. The second closes the timer and records the result. Integration tests exercise an interactive Zsh through a real terminal device.

```sh
zsh -n pesadao.plugin.zsh
zsh -n install.sh
python3 -m unittest discover -s tests -v
```

When opening an [issue](https://github.com/romajs/pesadao-zsh-plugin/issues), include your OS, Zsh version, and steps to reproduce with example paths and task names.

## Credits and license

- Code under the [MIT License](LICENSE).
- ASCII art from the [original Pesadao package](https://github.com/romajs/pesadao), under MIT.
- [Alert/Notification Sound](https://opengameart.org/content/alertnotification-sound) by frosty ham, under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
- Edited [Pesadão voice clip](https://www.myinstants.com/en/instant/pesadao-27374/) and [Pesadão remix excerpt](https://www.myinstants.com/en/instant/pesadao-remix-ringtone-19179/) (remix by [Viradrop](https://www.youtube.com/watch?v=sQXvbpLVxZc)). Both clips are distributed with permission.
