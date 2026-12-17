import argparse
import math
from pathlib import Path
import random
import sys
import time


CONFIG = Path(__file__).resolve().with_name("pesadao.json")
TASK = "playground"
RANDOM_MAX_SECONDS = 15
BASELINE_SECONDS = (0.8, 1.0, 1.2, 1.4, 1.6, 1.8)


def seed():
    sys.path.insert(0, str(CONFIG.parents[2]))
    from pesadao import MINIMUM_SUCCESSES, recent_runs, record

    successes = sum(status == 0 for _, status in recent_runs(CONFIG, TASK))
    missing = max(0, MINIMUM_SUCCESSES - successes)
    now = time.time()

    for index in range(missing):
        duration = BASELINE_SECONDS[(successes + index) % len(BASELINE_SECONDS)]
        finished = now - (missing - index) * 10
        record(CONFIG, TASK, finished - duration, finished, 0)

    if missing:
        print(f"Added {missing} synthetic runs to the playground history.")
    else:
        print("The playground already has enough successful runs for alerts.")
    return 0


def delay_seconds(raw_value):
    value = float(raw_value)
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("choose a finite number of seconds greater than or equal to zero")
    return value


def run(seconds, fail):
    if seconds is None:
        seconds = random.randint(1, RANDOM_MAX_SECONDS)
    print(f"Simulating work for {seconds:g} s.", flush=True)
    time.sleep(seconds)
    if fail:
        print("Simulated failure.", file=sys.stderr)
        return 1
    print("Simulated work completed.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Demo tasks for the Pesadao Zsh plugin.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="Fill in a synthetic baseline for the alert")
    task = commands.add_parser("run", help="Simulate work")
    task.add_argument("--seconds", type=delay_seconds, help="Set the delay in seconds (default: random from 1 to 15)")
    task.add_argument("--fail", action="store_true", help="Exit with status 1 after the delay")
    args = parser.parse_args()

    if args.command == "seed":
        return seed()
    return run(args.seconds, args.fail)


if __name__ == "__main__":
    sys.exit(main())
