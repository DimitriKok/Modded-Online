"""The relay as a service on a machine of its own (HOSTING.md): how it starts, says that it is alive, and stops.

systemd starts it (server/modded-online.service). It waits until the relay says that it listens, shows how many are playing,
and starts it again if nothing has been heard of it for a while.

Run:  python -m pytest tests/test_hosting.py -q
"""
from __future__ import annotations

import ast
import contextlib
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

import pytest

import test_sim_server as sims

srv = sims.srv
ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
unix = pytest.mark.skipif(not hasattr(socket, "AF_UNIX") or sys.platform == "win32", reason="there is no systemd here")


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def relay(folder, *options, port=None, **environment):
    """The real one as a process of its own. Yields it, and its port."""
    port = port or free_port()
    process = subprocess.Popen([sys.executable, "-u", str(SERVER / "server.py"), "--port", str(port), "--log-folder", str(folder), *options],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, **environment))
    try:
        yield process, port
    finally:
        process.kill()
        process.communicate()


@contextlib.contextmanager
def systemd(folder):
    """What stands for systemd: the socket that a service says things to."""
    path = str(folder / "notify")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(path)
        yield sock, path


def words(sock, until, seconds=20):
    """What comes on it, up to the first that says that."""
    got, end = [], time.time() + seconds
    while time.time() < end:
        sock.settimeout(max(0.01, end - time.time()))
        with contextlib.suppress(socket.timeout):
            got.append(sock.recv(4096).decode())
            if until in got[-1]:
                return got
    raise AssertionError(got)


@unix
def test_it_says_when_it_listens(tmp_path):
    with systemd(tmp_path) as (sock, path), relay(tmp_path, "--dedicated", NOTIFY_SOCKET=path) as (process, port):
        assert words(sock, "READY=1")[0].startswith("READY=1")
        # and it does: the port is taken
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other, pytest.raises(OSError):
            other.bind(("0.0.0.0", port))


@unix
@pytest.mark.parametrize("watchdog", ["400000", "60000000", ""])
def test_it_says_that_it_is_alive_and_who_is_there(tmp_path, watchdog):
    """Within a few seconds, however long systemd would wait: an update asks it whether somebody is playing
    (server/install.sh), and what it said half a minute ago would throw them out."""
    with systemd(tmp_path) as (sock, path), relay(tmp_path, "--dedicated", NOTIFY_SOCKET=path, WATCHDOG_USEC=watchdog) as (process, port):
        words(sock, "READY=1")
        assert "STATUS=nobody is playing" in words(sock, "WATCHDOG=1", 5)[-1]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as player:
            player.sendto(b'{"t":"create","cid":"a","name":"A","port":0,"mod":"m","modv":"2.0.0+x:1:2:3","pv":1}', ("127.0.0.1", port))
            said = words(sock, "STATUS=1 room", 5)
        assert "STATUS=1 room with 1 player, none of them in a run" in said[-1]


def test_how_many_are_playing_in_words():
    server = sims.Recorder()
    assert server.who_is_there() == "nobody is playing"
    for n, (kind, name) in enumerate([("create", "a"), ("create", "b"), ("create", "c")], 1):
        server.on_create({"t": kind, "cid": name, "name": name, "port": 0, "mod": "m", "modv": "v"}, ("127.0.0.%d" % n, 4000))
    assert server.who_is_there() == "3 rooms with 3 players, none of them in a run"
    room = next(iter(server.rooms.values()))
    server.on_join({"t": "join", "room": room.code, "cid": "d", "name": "d", "port": 0, "mod": "m", "modv": "v"}, ("127.0.0.9", 4000))
    server.start_run(room)
    assert server.who_is_there() == "3 rooms with 4 players, 2 of them in a run"


@pytest.mark.parametrize("where", ["", "/there/is/none", "@nobody"])
def test_without_systemd_it_says_nothing_and_goes_on(monkeypatch, where):
    monkeypatch.setenv("NOTIFY_SOCKET", where)
    srv.tell_systemd("READY=1")


@unix
@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGINT])
@pytest.mark.parametrize("options", [["--dedicated"], []])
def test_it_ends_when_it_is_told_to(tmp_path, how, options):
    """An update stops the old one, and the log says why it ends there."""
    with systemd(tmp_path) as (sock, path), relay(tmp_path, *options, NOTIFY_SOCKET=path) as (process, port):
        words(sock, "READY=1")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as player:
            player.settimeout(10)
            player.sendto(b'{"t":"create","cid":"a","name":"A","port":0,"mod":"m","modv":"2.0.0+x:1:2:3","pv":1}', ("127.0.0.1", port))
            player.recv(4096)
            process.send_signal(how)
            assert process.wait(10) == 0
        out = process.stdout.read()
        assert "Traceback" not in out, out
    log = (tmp_path / "relay_log.txt").read_text(encoding="utf-8")
    assert f"told to stop ({how.name}): 1 room with 1 player, none of them in a run" in log and log.splitlines()[-1].endswith("server stopped")


def test_a_hello_does_not_keep_one_going_that_was_told_to_stop():
    """(It does keep one going that was about to end by itself, because its last room had closed.)"""
    server = sims.Recorder()
    server.dedicated = False
    server.stop("SIGTERM")
    server.on_create({"t": "create", "cid": "a", "name": "a", "port": 0, "mod": "m", "modv": "v"}, ("127.0.0.1", 4000))
    assert server.stopping


@pytest.mark.parametrize("options,code", [(["--dedicated"], 1), ([], 0)])
def test_where_somebody_has_the_port(tmp_path, options, code):
    """For a service that is a fault, and systemd has to know of it. For a game that starts a relay it means that one
    runs already, which is what it wants."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
        other.bind(("0.0.0.0", 0))
        with relay(tmp_path, *options, port=other.getsockname()[1]) as (process, port):
            assert process.wait(20) == code
            assert f"port {port} is already in use" in process.stdout.read()


def test_a_port_that_it_cannot_have_for_another_reason(tmp_path):
    """That was called "already in use" as well."""
    with relay(tmp_path, "--host", "203.0.113.1") as (process, port):
        assert process.wait(20) == 1
        said = process.stdout.read()
    assert f"cannot listen on 203.0.113.1:{port}: " in said and "already in use" not in said


@unix
def test_what_the_systems_journal_gets(tmp_path):
    """It is kept for longer than our own log. It has how the relay started and what goes wrong, and no player's name.
    And our log has a mistake in the settings for Discord, because that is where somebody looks."""
    with systemd(tmp_path) as (sock, path), relay(tmp_path, "--dedicated", NOTIFY_SOCKET=path, MO_DISCORD_BOT_TOKEN="abc.def",
                                                  MO_DISCORD_CHANNEL_ID="general") as (process, port):
        words(sock, "READY=1")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as player:
            player.settimeout(10)
            player.sendto(b'{"t":"create","cid":"a","name":"Somebody","port":0,"mod":"m","modv":"2.0.0+x:1:2:3","pv":1}', ("127.0.0.1", port))
            player.recv(4096)
        process.send_signal(signal.SIGTERM)
        assert process.wait(10) == 0
        journal = process.stdout.read()
    log = (tmp_path / "relay_log.txt").read_text(encoding="utf-8")
    assert "Somebody" in log and "Somebody" not in journal
    for line in (f"relay {srv.SERVER_VERSION} on Python", f"listening on 0.0.0.0:{port}", "WARNING Discord: "):
        assert line in log and line in journal, line
    assert "abc.def" not in log + journal


# a relay that is told to stop while a log is on its way to Discord, and nobody answers there
HANGS = """
import asyncio, sys, time
sys.path.insert(0, sys.argv.pop(1))
import server
server.LOG_SHUTDOWN_WAIT_S = 0.5
tick = server.ModdedOnlineServer.tick
async def busy(self):
    self.posts_in_flight += 1
    asyncio.get_running_loop().run_in_executor(None, time.sleep, 60)
    self.stop("SIGTERM")
    await tick(self)
server.ModdedOnlineServer.tick = busy
sys.exit(server.run())
"""


def test_no_warning_has_a_players_name_in_it():
    """What goes wrong goes to the journal as well. Until the review of dev133 there was one with a name."""
    text = (SERVER / "server.py").read_text(encoding="utf-8")
    calls = [node for node in ast.walk(ast.parse(text))
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", "") == "log"
             and node.func.attr in ("warning", "error", "exception", "critical")]
    assert len(calls) > 10
    named = [ast.get_source_segment(text, node) for node in calls
             if any(isinstance(part, ast.Attribute) and part.attr == "name" for part in ast.walk(node))]
    assert named == []


def test_it_does_not_wait_for_discord_for_ever(tmp_path):
    """The next one could not start before that: up to a minute and a half in which nobody can play."""
    begun = time.time()
    done = subprocess.run([sys.executable, "-c", HANGS, str(SERVER), "--dedicated", "--port", str(free_port()), "--log-folder", str(tmp_path)],
                          capture_output=True, timeout=100)
    assert done.returncode == 0 and time.time() - begun < 20
    assert (tmp_path / "relay_log.txt").read_text(encoding="utf-8").splitlines()[-1].endswith("server stopped")


@pytest.mark.parametrize("pack, code, says", [
    ("1.0.1", 0, ["[OK] The server is newer than this pack"]), (srv.SERVER_VERSION, 0, ["[OK] The server is running the same build"]),
    ("99.0.0", 1, ["[STALE] The server is older than this pack", "sudo bash server/install.sh"])])
def test_asking_a_relay_how_old_it_is(tmp_path, pack, code, says):
    """It said "copy the folder and start the relay again", which changes nothing where install.sh has put it."""
    here = tmp_path / "server"
    here.mkdir()
    for path in SERVER.glob("*.py"):
        shutil.copy(path, here)
    text = (here / "server.py").read_text(encoding="utf-8")
    (here / "server.py").write_text(text.replace(f'SERVER_VERSION = "{srv.SERVER_VERSION}"', f'SERVER_VERSION = "{pack}"', 1), encoding="utf-8")
    with relay(tmp_path, "--dedicated") as (process, port):
        while "listening on 0.0.0.0" not in process.stdout.readline():
            assert process.poll() is None
        for where in (["127.0.0.1", str(port)], [f"127.0.0.1:{port}"]):  # (as one word it was a name that nobody knows, until dev133)
            done = subprocess.run([sys.executable, str(here / "server_version.py"), *where], capture_output=True, text=True,
                                  encoding="utf-8", timeout=60, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            assert done.returncode == code and all(line in done.stdout for line in says), done.stdout


@pytest.mark.parametrize("typed, code, says", [
    (["a..b"], 1, "[FAIL] Found no server called a..b. Are you online?"), (["255.255.255.255"], 1, "[FAIL] This PC has no way there"),
    (["127.0.0.1:99999"], 2, "there is no port 99999"), (["127.0.0.1", "0"], 2, "there is no port 0"), (["127.0.0.1", "x"], 2, "usage:")])
def test_asking_where_there_is_no_relay(typed, code, says):
    """Until dev133 all of these were a page of Python's own words."""
    done = subprocess.run([sys.executable, str(SERVER / "server_version.py"), *typed], capture_output=True, text=True, encoding="utf-8",
                          timeout=60, env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1"))
    assert done.returncode == code and says in done.stdout + done.stderr and "Traceback" not in done.stderr, done.stdout + done.stderr


def test_windows_says_at_once_that_nobody_listens(monkeypatch, capsys):
    """There the next read of a socket fails if what it sent before was turned away."""
    import server_version

    class Socket:
        def __init__(self, *_):
            self.sent = 0

        def settimeout(self, _):
            pass

        def sendto(self, data, there):
            self.sent += 1

        def recvfrom(self, _):
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")

        def close(self):
            pass

    monkeypatch.setattr(server_version.socket, "socket", Socket)
    monkeypatch.setattr(sys, "argv", ["server_version.py", "127.0.0.1"])
    assert server_version.main() == 1
    said = capsys.readouterr().out
    assert said.count("nothing listens there") == 3 and "[FAIL] no usable reply." in said


def test_a_name_with_both_kinds_of_address_leads_to_the_ipv4_one(monkeypatch):
    """As in the game."""
    import server_version
    six = (socket.AF_INET6, socket.SOCK_DGRAM, 17, "", ("2001:db8::7", 26000, 0, 0))
    four = (socket.AF_INET, socket.SOCK_DGRAM, 17, "", ("203.0.113.7", 26000))
    went = []

    class Socket:
        def __init__(self, family, _):
            self.family = family

        def settimeout(self, _):
            pass

        def sendto(self, data, there):
            went.append((self.family, there))
            raise OSError(101, "Network is unreachable")

        def close(self):
            pass

    monkeypatch.setattr(server_version.socket, "socket", Socket)
    for found in ([six, four], [four, six], [six]):
        monkeypatch.setattr(server_version.socket, "getaddrinfo", lambda *_, found=found, **__: found)
        with pytest.raises(OSError):
            server_version.ask("relay.example.org", 26000)
    assert went == [(socket.AF_INET, four[4])] * 2 + [(socket.AF_INET6, six[4])]


# ------------------------------------------------------------------- the installer


def installed():
    """The files that install.sh puts into the relay's folder."""
    return re.search(r"^FILES=\((.*)\)$", (SERVER / "install.sh").read_text(encoding="utf-8"), re.M)[1].split()


def test_the_installer_takes_everything_along_that_the_relay_needs():
    """One forgotten, and the new version ends at once: "intake.py is not here"."""
    files, ours = installed(), {p.stem for p in SERVER.glob("*.py")}
    assert {"server.py", "server_version.py", "load_test.py", "modded-online.service"} <= set(files)
    for name in files:
        if name.endswith(".py"):
            tree = ast.parse((SERVER / name).read_text(encoding="utf-8"))
            uses = {n for node in ast.walk(tree) for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
                                                           else [node.module] if isinstance(node, ast.ImportFrom) else [])}
            assert {f"{n}.py" for n in uses & ours} <= set(files), name


def test_the_service_starts_what_the_installer_puts_there():
    unit, script = (SERVER / "modded-online.service").read_text(encoding="utf-8"), (SERVER / "install.sh").read_text(encoding="utf-8")
    at = re.search(r"^NAME=(.*)$", script, re.M)[1]
    assert f"/opt/{at}/current/server.py --dedicated --log-folder /var/log/{at} $OPTIONS" in unit
    assert f"EnvironmentFile=/etc/{at}.conf" in unit and f"User={at}" in unit and "Type=notify" in unit
    options = re.search(r"^OPTIONS=(.*)$", script, re.M)[1]
    assert subprocess.run([sys.executable, str(SERVER / "server.py"), *options.split(), "--help"], capture_output=True).returncode == 0
    # as long as it takes the relay to say that it is alive, and several times that
    assert int(re.search(r"^WatchdogSec=(\d+)$", unit, re.M)[1]) >= 10 * srv.ALIVE_S


def test_bash_and_systemd_can_read_them():
    """A copy of this repository on Windows, or an editor there, may give every line another end."""
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    for name in ("install.sh", "modded-online.service"):
        assert b"\r" not in (SERVER / name).read_bytes()
        assert f"server/{name} text eol=lf" in attributes


def out_of_the_installer(start, end="$"):
    """A line of it, or all up to another."""
    return re.search(rf"^{start}.*?^{end}" if end != "$" else rf"^{start}.*$", (SERVER / "install.sh").read_text(encoding="utf-8"),
                     re.M if end == "$" else re.M | re.S)[0]


def bash(script, where):
    done = subprocess.run(["bash", "-c", "set -euo pipefail\n" + script], cwd=where, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


@unix
@pytest.mark.parametrize("ends", ["\n", "\r\n"])
def test_the_installer_reads_the_version_of_a_copy_from_windows_too(tmp_path, ends):
    """git gives every line another end there. The installer read no version, and so took back what ran as it should."""
    (tmp_path / "server.py").write_bytes((SERVER / "server.py").read_text(encoding="utf-8").replace("\n", ends).encode("utf-8"))
    assert bash(out_of_the_installer("version=") + '\necho "$version"', tmp_path) == [srv.SERVER_VERSION]


@unix
@pytest.mark.parametrize("line, port, host", [
    ("--port 26123", "26123", "127.0.0.1"), ("--port   26123", "26123", "127.0.0.1"), ("--port=26123", "26123", "127.0.0.1"),
    ("--port\t26123", "26123", "127.0.0.1"), ('--port "26123" --referee log', "26123", "127.0.0.1"), ("'--port 26123'", "26123", "127.0.0.1"),
    ('"--referee log --port 26123 --host 10.0.0.4"', "26123", "10.0.0.4"), ("--port 26100 --port 26123", "26123", "127.0.0.1"),
    ("--max-rooms 9", "26000", "127.0.0.1"), ("", "26000", "127.0.0.1")])
def test_the_installer_looks_where_the_settings_put_the_relay(tmp_path, line, port, host):
    """However somebody writes it, systemd and the relay understand it. Where the installer looked somewhere else it heard
    nothing, and went back to the old version."""
    (tmp_path / "conf").write_text(f"#OPTIONS=--port 1\nOPTIONS={line}\n#--port 2\n", encoding="utf-8")
    script = "CONF=conf\n" + out_of_the_installer(r"option\(\) \{", "\\}")
    assert bash(script + "\noption port 26000; option host 127.0.0.1", tmp_path) == [port, host]


@unix
def test_the_installer_takes_away_only_what_is_its_own(tmp_path):
    """It is a folder that somebody may have had an older relay in. That went as the sixth version came."""
    ours = ["1.0.36-20261224-221033", "1.0.37-20261225-000000", "1.0.37-20261225-000001"]
    for n, name in enumerate(["server", ours[0], "1.0.37", ours[1], "old-20261224-221033", ours[2], "1.0.35-20261224-221033.kept"]):
        (tmp_path / name).mkdir()
        os.utime(tmp_path / name, (1000 + n, 1000 + n))
    assert bash(f"AT='{tmp_path}'\n" + out_of_the_installer(r"versions\(\) \{", "\\}") + "\nversions", tmp_path) == ours[::-1]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="it reads /proc")
@pytest.mark.parametrize("how, by", [
    ("sleep 30 & echo $!; wait", "THE FIRST"),  # as in a script that starts the relay again whenever it ends
    ("true sudo /usr/bin/sudo su; sleep 30 & echo $!; wait", "THE FIRST"),  # ...with sudo in it
    *[(f"""exec -a {word} bash -c 'sleep 30 & echo $!; wait' """, "THIS TEST") for word in ("sudo", "/usr/bin/sudo", "su", "/usr/sbin/runuser")],
    ("setsid -f bash -c 'echo $$; exec sleep 30'", "")])
def test_the_installer_says_what_has_started_the_old_relay(tmp_path, how, by):
    """Until the review of dev133 it only said how to kill it. Where something starts the next one, that went round in circles."""
    first = subprocess.Popen(["bash", "-c", how], stdout=subprocess.PIPE, text=True, start_new_session=True)
    pid = int(first.stdout.readline())
    try:
        for _ in range(100):  # (whoever has no parent any more is the system's, which takes a moment)
            said = bash(out_of_the_installer(r"started_by\(\) \{", "\\}") + f"\nstarted_by {pid}", tmp_path)
            if by or not said:
                break
            time.sleep(0.05)
    finally:
        os.kill(pid, signal.SIGKILL)
        first.kill()
        first.communicate()
    if by == "THE FIRST":
        assert said == [f"process {first.pid}, bash -c {how} "]
    elif by:
        assert len(said) == 1 and said[0].startswith(f"process {os.getpid()}, ")
    else:
        assert said == [] or "sleep" not in said[0]  # (in a container somebody else than the first process may take it)


@unix
@pytest.mark.parametrize("first, how, ends", [
    ("7", "control-group", True), ("7", "mixed", True), ("7", "process", True), ("7", "none", False),
    ("5", "control-group", True), ("5", "mixed", True), ("5", "process", False), ("5", "none", False), ("0", "control-group", False)])
def test_the_installer_names_a_service_only_if_the_relay_ends_with_it(tmp_path, first, how, ends):
    """`systemctl disable --now cron` would not end what cron has started, and everything else that it does."""
    script = f"""systemctl() {{ if [ "$3" = MainPID ]; then echo {first}; else echo {how}; fi; }}
    {out_of_the_installer(r"ends_with\(\) \{", "\\}")}
    if ends_with 7 old.service; then echo yes; else echo no; fi; if ends_with 7 ""; then echo yes; else echo no; fi"""
    assert bash(script, tmp_path) == ["yes" if ends else "no", "no"]


@unix
@pytest.mark.parametrize("address", ["127.0.0.1", "255.255.255.255", "nobody.invalid"])
def test_the_trial_says_so_if_there_is_no_answer(address):
    """No answer, and an address that cannot be asked at all. With the second the installer ended in the middle of it without a word."""
    script = f"PYTHON='{sys.executable}'\n" + out_of_the_installer(r"version_at\(\) \{", "\\}")
    assert bash(script + f"""\nanswer=$(version_at '{SERVER}' {address} {free_port()})\necho "it goes on with [$answer]" """, ROOT) == [
        "it goes on with []"]


@unix
@pytest.mark.parametrize("group", [True, False])
def test_the_installer_makes_a_user_also_where_the_group_is_left_over(tmp_path, group):
    script = "NAME=modded-online\nid() { return 1; }\nuseradd() { echo \"$*\"; }\ngetent() { return %d; }\n" % (0 if group else 2)
    made = bash(script + out_of_the_installer("if ! id -u", "fi$"), tmp_path)
    assert made == ["--system %s --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin modded-online"
                    % ("--gid=modded-online" if group else "--user-group")]


#: Everything of the installer from where it looks at the port to where it begins, with a machine that is made up.
SOMEBODY_ELSE = r"""
NAME=modded-online CONF=./conf port=26000 PYTHON=python3
say() { printf '%s\n' "$*"; }
fail() { printf '%s\n' "$*"; exit 0; }
ours() { false; }
runs() { false; }
ss() { printf 'UNCONN 0 0 0.0.0.0:26000 0.0.0.0:* users:(("python3",pid=%s,fd=6))\n' "$RELAY"; }
systemctl() { if [ "$3" = MainPID ]; then echo 0; else echo control-group; fi; }
grep() { if [ "$1" = -lsE ]; then echo /etc/cron.d/relay; else command grep "$@"; fi; }
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="it reads /proc")
def test_the_installer_says_all_that_it_knows_about_an_older_relay(tmp_path):
    """Where it is, how to stop it, what has started it, what would start it again with the machine, and what it got for Discord."""
    old = tmp_path / "old"
    old.mkdir()
    (old / "server.py").write_text("import time\nprint('up', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
    (old / "discord_config.json").write_text("{}", encoding="utf-8")
    first = subprocess.Popen(["bash", "-c", f"'{sys.executable}' server.py & echo $!; wait"], cwd=old, stdout=subprocess.PIPE, text=True,
                             start_new_session=True, env={**os.environ, "MO_DISCORD_BOT_TOKEN": "x"})
    pid = int(first.stdout.readline())
    try:
        assert first.stdout.readline() == "up\n"
        part = out_of_the_installer("# Would a process end with that service", "if runs && ! ours").rsplit("\n", 1)[0]
        said = "\n".join(bash(f"RELAY={pid}\n" + SOMEBODY_ELSE + part + "\necho 'it goes on'", tmp_path))
    finally:
        os.kill(pid, signal.SIGKILL)
        first.kill()
        first.communicate()
    assert f"UDP port 26000 of this machine is taken by process {pid}, in {old}:" in said
    assert f"stop it:  sudo kill {pid}" in said
    assert f"this has started it:  process {first.pid}, bash -c" in said
    assert "Something here starts a server.py too" in said and "/etc/cron.d/relay" in said
    assert f"sudo cp '{old}/discord_config.json'" in said and "MO_DISCORD_" in said
    assert said.endswith("Nothing was changed. Start this again when the port is free.") and "it goes on" not in said


@pytest.mark.parametrize("name", ["server.py", "load_test.py", "fake_player.py", "server_version.py"])
def test_it_starts_with_a_python_that_does_not_look_beside_the_script(tmp_path, name):
    """Python's embeddable package for Windows is one, and that is what HOSTING.md has left for Proton if the installer does not run. `-I`
    is another way to it. From dev128 on the relay is more than one file, and it said that the others were missing."""
    ran = subprocess.run([sys.executable, "-I", str(SERVER / name), "--help"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0 and "usage:" in ran.stdout, ran.stdout + ran.stderr


@unix
@pytest.mark.parametrize("has, says", [("python3 ss", ""), ("ss", "sudo apt install python3"), ("python3", "sudo apt install iproute2")])
def test_the_installer_says_what_it_needs(tmp_path, has, says):
    """Without `ss` it saw no older relay on the port. Then the service did not start, and nobody knew who has the port."""
    for name in has.split():
        (tmp_path / name).write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    part = out_of_the_installer(r"\$PYTHON -c 'import sys", "version=").rsplit("\n", 1)[0]
    said = bash(f"PATH='{tmp_path}' PYTHON='{tmp_path}/python3'\nfail() {{ echo \"$*\"; exit 0; }}\n{part}\necho", tmp_path)
    assert len(said) == 1 and says in said[0] and bool(says) == bool(said[0])


@unix
def test_the_installer_finds_its_tools_after_su():
    """Debian's `su` leaves /usr/sbin out, and useradd is in there."""
    script = (SERVER / "install.sh").read_text(encoding="utf-8")
    assert script.index("PATH=$PATH:/usr/sbin:/sbin") < script.index("useradd --system")


@unix
def test_bash_understands_the_installer():
    assert subprocess.run(["bash", "-n", str(SERVER / "install.sh")], capture_output=True).returncode == 0
