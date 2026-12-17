# Pesadao playground

Run these commands from this directory in an interactive Zsh with the plugin loaded. The local `pesadao.json` tracks the `playground.py run` commands as one task, so the report can compare short, slow, and failed runs.

```zsh
python3 playground.py seed              # load a baseline on a fresh setup
pesadao report playground

python3 playground.py run               # pick a delay from 1 to 15 seconds
python3 playground.py run --seconds 5   # trigger the alert on the seeded baseline
python3 playground.py run --seconds 1   # finish below the seeded threshold
python3 playground.py run --seconds 1 --fail

pesadao report playground
```

The seed command fills the gap up to 30 successful runs using synthetic durations from 0.8 to 1.8 seconds. On a fresh history, that gives a p95 of 1.8 seconds and an alert threshold of 2.25 seconds. Later commands record their actual elapsed time and exit status, and the alert threshold adapts to the resulting history.

The example uses the plugin's normal local database, under this directory's project key. Its seed records stay with the playground. You can preview the selected sound with `pesadao test sound` or enable automatic playback with `pesadao sound on`.
