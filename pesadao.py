import fnmatch
import json
import math
import os
import select
import shutil
import signal
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path


HISTORY_WINDOW = 100
MINIMUM_SUCCESSES = 30
SLOWDOWN_FACTOR = 1.25


def read_tasks(config):
    data = json.loads(Path(config).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("watch"), dict):
        raise ValueError('expected a "watch" object in pesadao.json')

    tasks = {}
    for task, rule in data["watch"].items():
        if not task or not task.isprintable() or task != task.strip():
            raise ValueError(f"invalid task name: {task!r}")
        patterns = rule.get("match") if isinstance(rule, dict) else None
        if not isinstance(patterns, list) or not patterns or any(
            not isinstance(pattern, str) or not pattern for pattern in patterns
        ):
            raise ValueError(f"{task!r} must have a 'match' list of command patterns")
        tasks[task] = patterns
    return tasks


def database_path():
    state_home = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return state_home.resolve() / "pesadao" / "history.sqlite3"


def project_path(config):
    return str(Path(config).parent.resolve())


def recent_runs(config, task):
    database = database_path()
    if not database.is_file():
        return []

    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=0.5)) as connection:
        return connection.execute(
            """SELECT duration, status FROM runs
               WHERE project = ? AND task = ? ORDER BY id DESC LIMIT ?""",
            (project_path(config), task, HISTORY_WINDOW),
        ).fetchall()


def record(config, task, started, finished, status):
    finished = float(finished)
    duration = max(0.0, finished - float(started))
    database = database_path()
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=0.5)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY,
                project TEXT NOT NULL,
                task TEXT NOT NULL,
                finished_at REAL NOT NULL,
                duration REAL NOT NULL,
                status INTEGER NOT NULL
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS runs_by_task ON runs(project, task, id)")
        connection.execute(
            "INSERT INTO runs(project, task, finished_at, duration, status) VALUES (?, ?, ?, ?, ?)",
            (project_path(config), task, finished, duration, int(status)),
        )


def successful_durations(runs):
    return sorted(duration for duration, status in runs if status == 0)


def percentile(sorted_durations, fraction):
    return sorted_durations[math.ceil(len(sorted_durations) * fraction) - 1]


def seconds(value):
    precision = 3 if value < 1 else 2
    return f"{value:.{precision}f}".rstrip("0").rstrip(".") + " s"


def match(config, command_line):
    for task, patterns in read_tasks(config).items():
        if any(fnmatch.fnmatchcase(command_line, pattern) for pattern in patterns):
            print(task)
            try:
                durations = successful_durations(recent_runs(config, task))
            except (OSError, sqlite3.Error):
                return
            if len(durations) >= MINIMUM_SUCCESSES:
                p95 = percentile(durations, 0.95)
                print(p95)
                print(p95 * SLOWDOWN_FACTOR)
            return


def play(sound_file):
    path = Path(sound_file)
    if not path.is_file():
        raise ValueError(f"sound file not found: {path}")

    for player, options in (
        ("afplay", ()),
        ("pw-play", ()),
        ("paplay", ()),
        ("aplay", ("-q",)),
        ("ffplay", ("-nodisp", "-autoexit", "-loglevel", "error")),
    ):
        executable = shutil.which(player)
        if executable is None:
            continue
        result = subprocess.run(
            [executable, *options, str(path.resolve())],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        if result.returncode == 0:
            return

    raise ValueError(f"could not play {path}. Check the file and audio player")


def warn(task, p95, threshold, started, visual, sound_file):
    threshold = float(threshold)
    started = float(started)
    remaining = max(0.0, started + threshold - time.time())
    if select.select([sys.stdin], [], [], remaining)[0]:
        return

    if visual == "on":
        signal.signal(signal.SIGTTOU, signal.SIG_IGN)
        try:
            with open("/dev/tty", "w", encoding="utf-8") as terminal:
                if select.select([sys.stdin], [], [], 0)[0]:
                    return
                elapsed = max(threshold, time.time() - started)
                terminal.write(
                    f"\n[pesadao] {task} still running after {seconds(elapsed)}"
                    f" · recent p95 {seconds(float(p95))}\n"
                )
        except OSError:
            pass
    if sound_file:
        play(sound_file)


def report(config, requested_task=None):
    tasks = read_tasks(config)
    if requested_task is not None:
        if requested_task not in tasks:
            raise ValueError(f"unknown task: {requested_task!r}")
        tasks = [requested_task]
    if not tasks:
        print("No tasks configured.")
        return

    for index, task in enumerate(tasks):
        if index:
            print()
        runs = recent_runs(config, task)
        durations = successful_durations(runs)
        print(task)
        if not runs:
            print("No runs recorded.")
            continue

        period = "Last run" if len(runs) == 1 else f"Last {len(runs)} runs"
        failures = len(runs) - len(durations)
        failure_count = "1 failure" if failures == 1 else f"{failures} failures"
        print(f"{period} · {len(durations)} successful · {failure_count}")
        if durations:
            for label, value in (
                ("Fastest", durations[0]),
                ("Median", statistics.median(durations)),
                ("Mean", statistics.mean(durations)),
                ("p90", percentile(durations, 0.90)),
                ("p95", percentile(durations, 0.95)),
                ("Slowest", durations[-1]),
            ):
                print(f"  {label:<14} {seconds(value)}")

        if len(durations) < MINIMUM_SUCCESSES:
            print(f"Alert warm-up · {len(durations)}/{MINIMUM_SUCCESSES} successful runs")
        else:
            threshold = percentile(durations, 0.95) * SLOWDOWN_FACTOR
            print(f"Slow-run alert after {seconds(threshold)}")


if __name__ == "__main__":
    actions = {"match": match, "record": record, "report": report, "warn": warn, "play": play}
    try:
        actions[sys.argv[1]](*sys.argv[2:])
    except (OSError, ValueError, sqlite3.Error) as error:
        sys.exit(f"[pesadao] {error}")
