from contextlib import contextmanager
import json
import os
from shutil import copyfile
from pathlib import Path
import pty
import select
import shlex
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import pesadao


PLUGIN = Path(__file__).resolve().parents[1] / "pesadao.plugin.zsh"
PROMPT = b"pesadao-test> "
WARNING = b"still running"


class Terminal:
    def __init__(self, fd):
        self.fd = fd
        self.buffer = bytearray()

    def send(self, command):
        os.write(self.fd, command.encode() + b"\n")

    def until(self, marker):
        deadline = time.monotonic() + 5
        while marker not in self.buffer:
            remaining = max(0, deadline - time.monotonic())
            if not select.select([self.fd], [], [], remaining)[0]:
                raise AssertionError(f"Terminal did not output {marker!r}: {self.buffer!r}")
            self.buffer.extend(os.read(self.fd, 8192))
        end = self.buffer.index(marker) + len(marker)
        before = bytes(self.buffer[:end])
        del self.buffer[:end]
        return before

    def run(self, command):
        self.send(command)
        return self.until(PROMPT)


@contextmanager
def interactive_shell(directory, plugin=PLUGIN):
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(directory)
        os.environ.update(PS1=PROMPT.decode(), TERM="dumb")
        os.execlp("zsh", "zsh", "-fi")

    terminal = Terminal(fd)
    try:
        terminal.until(PROMPT)
        terminal.run(f"source {shlex.quote(str(plugin))}")
        yield terminal
    finally:
        os.close(fd)
        os.waitpid(pid, 0)


class PesadaoTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        state_home = patch.dict(os.environ, {
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_DATA_HOME": str(self.root / "data"),
        })
        state_home.start()
        self.addCleanup(state_home.stop)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / ".git").mkdir()
        self.config = self.project / "pesadao.json"

    def watch(self, *patterns):
        self.config.write_text(json.dumps({"watch": {"build": {"match": patterns}}}), encoding="utf-8")

    def record(self, duration, status=0):
        pesadao.record(self.config, "build", 0, duration, status)

    def install_sound(self, name):
        sound = self.root / "data" / "pesadao" / "sounds" / f"{name}.wav"
        sound.parent.mkdir(parents=True, exist_ok=True)
        copyfile(PLUGIN.parent / "assets" / "alert.wav", sound)
        return sound.resolve()

    def copy_plugin(self, *bundled_presets):
        directory = self.root / "plugin"
        assets = directory / "assets"
        assets.mkdir(parents=True)
        copyfile(PLUGIN, directory / PLUGIN.name)
        copyfile(PLUGIN.with_name("pesadao.py"), directory / "pesadao.py")
        alert = PLUGIN.parent / "assets" / "alert.wav"
        for preset in ("alert", *bundled_presets):
            copyfile(alert, assets / f"{preset}.wav")
        return directory / PLUGIN.name

    def mock_audio(self):
        bin_directory = self.root / "bin"
        bin_directory.mkdir()
        player = bin_directory / "afplay"
        player.write_text('#!/bin/sh\nprintf "%s\\n" "$1" >> "$PESADAO_TEST_AUDIO_LOG"\n', encoding="utf-8")
        player.chmod(0o755)
        player_log = self.root / "played.log"
        environment = patch.dict(os.environ, {
            "PATH": f"{bin_directory}{os.pathsep}{os.environ['PATH']}",
            "PESADAO_TEST_AUDIO_LOG": str(player_log),
            "PESADAO_SOUND_FILE": "",
        })
        environment.start()
        self.addCleanup(environment.stop)
        return player_log

    def test_opt_in_and_preserves_foreground_command_status(self):
        (self.root / "pesadao.json").write_text('{"watch":{"other":{"match":["*"]}}}', encoding="utf-8")
        subdirectory = self.project / "nested"
        subdirectory.mkdir()
        with interactive_shell(subdirectory) as terminal:
            terminal.run("false")
            self.assertFalse(pesadao.database_path().exists())
            self.watch("false", "sleep *")
            terminal.run("false")
            status = terminal.run("printf 'STATUS_%d\\n' $?")
            self.assertIn(b"STATUS_1", status)
            terminal.run("sleep 0.1 &")
            self.assertEqual([status for _, status in pesadao.recent_runs(self.config, "build")], [1])
            output = terminal.run("pesadao report build").decode()
            row = next(line for line in output.splitlines() if line.startswith("build "))
            self.assertEqual(row.split(), "build 1 0 1 │ — — — — — — │ 0/30 OK".split())

    def test_report_statistics_use_the_recent_successful_runs(self):
        self.watch("true")
        self.record(500)
        self.record(499)
        for duration in range(1, 100):
            self.record(duration)
        self.record(600, status=1)

        with interactive_shell(self.project) as terminal:
            output = terminal.run("pesadao report build").decode()
        rows = [line.split() for line in output.splitlines() if line.startswith(("Task ", "build "))]
        self.assertEqual(rows, [
            "Task Runs OK Fail │ Min Median Mean P90 P95 Max │ Alert".split(),
            "build 100 99 1 │ 1s 50s 50s 90s 95s 99s │ 118.75s".split(),
        ])

    def test_report_uses_one_header_for_all_tasks_including_empty_ones(self):
        self.config.write_text(
            json.dumps({"watch": {"build": {"match": ["true"]}, "検証": {"match": ["make test"]}}}),
            encoding="utf-8",
        )
        self.record(2.5)

        with interactive_shell(self.project) as terminal:
            output = terminal.run("pesadao report").decode()
        rows = [line for line in output.splitlines() if line.startswith(("Task ", "build ", "検証 "))]
        self.assertEqual([row.split() for row in rows], [
            "Task Runs OK Fail │ Min Median Mean P90 P95 Max │ Alert".split(),
            "build 1 1 0 │ 2.5s 2.5s 2.5s 2.5s 2.5s 2.5s │ 1/30 OK".split(),
            "検証 0 0 0 │ — — — — — — │ 0/30 OK".split(),
        ])
        self.assertEqual(rows[0].index("│"), rows[1].index("│"))
        self.assertEqual(rows[0].index("│"), rows[2].index("│") + 2)

    def test_warning_arrives_during_slow_command_and_cancels_for_fast_one(self):
        self.watch("sleep *")
        for _ in range(30):
            self.record(0.6)

        with interactive_shell(self.project) as terminal:
            terminal.send("sleep 1.3; printf 'DONE_%d\\n' 42")
            before_warning = terminal.until(WARNING)
            self.assertNotIn(b"DONE_42", before_warning)
            after_warning = terminal.until(PROMPT)
            self.assertIn(b"DONE_42", after_warning)
            self.assertNotIn(WARNING, after_warning)

            self.assertNotIn(WARNING, terminal.run("sleep 0.02"))
            self.assertNotIn(WARNING, terminal.run("command sleep 1"))
        self.assertEqual(len(pesadao.recent_runs(self.config, "build")), 32)

    def test_cli_previews_ascii_default_sound_and_custom_sound(self):
        player_log = self.mock_audio()
        default_sound = PLUGIN.parent / "assets" / "alert.wav"
        custom_sound = self.root / "another alert.wav"
        copyfile(default_sound, custom_sound)
        with interactive_shell(self.project) as terminal:
            output = terminal.run("pesadao status")
            self.assertIn(b"no pesadao.json found", output)
            self.assertIn("Sound · off".encode(), output)

            art = (PLUGIN.parent / "assets" / "ascii-art.txt").read_bytes()
            output = terminal.run("pesadao test").replace(b"\r\n", b"\n")
            self.assertIn(art.strip(), output)
            self.assertFalse(player_log.exists())

            terminal.run("pesadao sound use default")
            terminal.run("pesadao test sound")
            terminal.run(f"PESADAO_SOUND_FILE={shlex.quote(str(custom_sound))} pesadao test sound")
        self.assertEqual(player_log.read_text().splitlines(), [str(default_sound), str(custom_sound.resolve())])
        self.assertFalse(pesadao.database_path().exists())

    def test_controls_persist_and_audio_and_visual_alerts_are_independent(self):
        player_log = self.mock_audio()
        original = self.install_sound("original")
        art = (PLUGIN.parent / "assets" / "ansi-art.txt").read_bytes()
        self.watch("sleep *")
        for _ in range(30):
            self.record(0.24)

        with interactive_shell(self.project) as terminal:
            terminal.run("pesadao alert off")
            terminal.run("pesadao sound use original")
            terminal.run("pesadao sound on")
            output = terminal.run("sleep 0.75").replace(b"\r\n", b"\n")
            self.assertNotIn(WARNING, output)
            self.assertIn(art, output)
            self.assertEqual(player_log.read_text().splitlines(), [str(original)])

            terminal.run("pesadao sound off")
            output = terminal.run("sleep 0.65").replace(b"\r\n", b"\n")
            self.assertNotIn(WARNING, output)
            self.assertNotIn(art, output)
            self.assertEqual(len(pesadao.recent_runs(self.config, "build")), 32)
            terminal.run("pesadao off")

        with interactive_shell(self.project) as terminal:
            status = terminal.run("pesadao status").decode()
            for setting in ("Plugin", "Terminal alert", "Sound"):
                self.assertIn(f"{setting} · off", status)
            terminal.run("sleep 0.02")
            self.assertEqual(len(pesadao.recent_runs(self.config, "build")), 32)
            self.assertRegex(terminal.run("pesadao report build"), rb"build +32 +32 +0")

            terminal.run("pesadao on")
            terminal.run("pesadao alert on")
            output = terminal.run("sleep 1.3").replace(b"\r\n", b"\n")
            self.assertIn(WARNING, output)
            self.assertNotIn(art, output)
        self.assertEqual(len(pesadao.recent_runs(self.config, "build")), 33)
        self.assertEqual(len(player_log.read_text().splitlines()), 1)

    def test_slow_sound_displays_the_pixelated_color_art_before_the_command_finishes(self):
        player_log = self.mock_audio()
        self.watch("sleep *")
        for _ in range(30):
            self.record(0.24)
        art = (PLUGIN.parent / "assets" / "ansi-art.txt").read_bytes()

        with patch.dict(os.environ, {"NO_COLOR": "1"}), interactive_shell(self.project) as terminal:
            terminal.run("pesadao sound on")
            terminal.send("sleep 1; printf 'DONE_%d\\n' 42")
            output = terminal.until(WARNING).replace(b"\r\n", b"\n")
            self.assertIn(art, output)
            self.assertNotIn(b"DONE_42", output)
            self.assertIn(b"DONE_42", terminal.until(PROMPT))
            self.assertNotIn(art, terminal.run("sleep 0.02").replace(b"\r\n", b"\n"))

        self.assertEqual(len(player_log.read_text().splitlines()), 1)

    def test_presets_can_be_previewed_and_selected_without_affecting_sound_mode(self):
        player_log = self.mock_audio()
        plugin = self.copy_plugin()
        original = self.install_sound("original")
        remix = self.install_sound("remix")
        with interactive_shell(self.project, plugin) as terminal:
            status = terminal.run("pesadao sound && print -r -- SOUND_LIST_OK").decode()
            self.assertIn("SOUND_LIST_OK", status.splitlines())
            self.assertIn("default · selected", status)
            self.assertIn("remix · available", status)
            terminal.run("pesadao test sound remix")
            self.assertIn("default · selected", terminal.run("pesadao sound list").decode())
            terminal.run("pesadao sound use original")
            first_choice = terminal.run("pesadao status").decode()
            self.assertIn("Sound · off", first_choice)
            self.assertIn("Sound preset · original", first_choice)

        with interactive_shell(self.project, plugin) as terminal:
            self.assertIn("original · selected", terminal.run("pesadao sound list").decode())
            terminal.run("pesadao test sound")
            remix.unlink()
            self.assertIn("Install the remix preset", terminal.run("pesadao sound use remix").decode())
            self.assertIn("original · selected", terminal.run("pesadao sound list").decode())
            original.unlink()
            self.assertIn("default · selected", terminal.run("pesadao sound list").decode())

        self.assertEqual(player_log.read_text().splitlines(), [str(remix), str(original)])

    def test_bundled_sounds_work_without_local_files_and_allow_local_overrides(self):
        player_log = self.mock_audio()
        plugin = self.copy_plugin("original", "remix")
        assets = plugin.parent.resolve() / "assets"
        with interactive_shell(self.project, plugin) as terminal:
            status = terminal.run("pesadao sound").decode()
            self.assertIn("original · selected", status)
            self.assertIn("remix · available", status)
            terminal.run("pesadao test sound")

            terminal.run("pesadao sound use remix")
            terminal.run("pesadao test sound")
            local_remix = self.install_sound("remix")
            terminal.run("pesadao test sound")
            local_remix.unlink()
            terminal.run("pesadao test sound")

        self.assertEqual(
            player_log.read_text().splitlines(),
            [str(assets / "original.wav"), str(assets / "remix.wav"),
             str(local_remix), str(assets / "remix.wav")],
        )

    def test_sourcing_the_plugin_again_refreshes_commands_and_keeps_one_of_each_hook(self):
        plugin = self.copy_plugin()
        with interactive_shell(self.project, plugin) as terminal:
            terminal.run("pesadao() { print -r -- stale-command; }")
            source = f"source {shlex.quote(str(plugin))}"
            terminal.run(f"{source}; {source}")
            sound = terminal.run("pesadao sound").decode()
            self.assertIn("default · selected", sound)
            self.assertNotIn("stale-command", sound)

            hooks = terminal.run(
                "print -rl -- ${preexec_functions[@]} ${precmd_functions[@]} ${zshexit_functions[@]}"
            ).decode().splitlines()
            for hook in ("_pesadao_preexec", "_pesadao_precmd", "_pesadao_close_timer"):
                self.assertEqual(hooks.count(hook), 1)


class InstallerTest(unittest.TestCase):
    def install(self, *arguments, **overrides):
        installer = PLUGIN.with_name("install.sh")
        return subprocess.run(
            ["zsh", str(installer), *arguments],
            env={**os.environ, **overrides},
            capture_output=True,
            text=True,
            timeout=5,
        )

    def test_vanilla_installer_adds_source_once(self):
        with tempfile.TemporaryDirectory(prefix="pesadao dot files ") as directory:
            rc_file = Path(directory) / ".zshrc"
            rc_file.write_text("# previous settings\n", encoding="utf-8")
            for _ in range(2):
                result = self.install(ZDOTDIR=directory)
                self.assertEqual(result.returncode, 0, result.stderr)
            result = rc_file.read_text(encoding="utf-8")
            self.assertIn("# previous settings\n", result)
            self.assertEqual(result.count("pesadao.plugin.zsh"), 1)

    def test_oh_my_zsh_installer_reuses_its_link_and_respects_existing_paths(self):
        with tempfile.TemporaryDirectory(prefix="pesadao custom plugins ") as directory:
            destination = Path(directory) / "plugins" / "pesadao"
            for _ in range(2):
                result = self.install("--oh-my-zsh", ZSH_CUSTOM=directory)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(destination.is_symlink())
            self.assertEqual(destination.resolve(), PLUGIN.parent)
            destination.unlink()
            destination.mkdir()
            result = self.install("--oh-my-zsh", ZSH_CUSTOM=directory)
            self.assertEqual(result.returncode, 1)
            self.assertTrue(destination.is_dir())
            self.assertFalse(destination.is_symlink())


if __name__ == "__main__":
    unittest.main()
