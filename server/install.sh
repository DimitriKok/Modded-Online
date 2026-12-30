#!/usr/bin/env bash
# Makes the relay in this folder a service of an Ubuntu or Debian machine, or updates the one that is there.
# HOSTING.md has every step. Nothing else on the machine is changed, and its firewall neither.
#
#   sudo bash install.sh            install, or update to what is in this folder
#   sudo bash install.sh --back     the version from before this one again
#   sudo bash install.sh --remove   take the relay away. Its log and its settings stay
#   ... --yes                       do not ask first when somebody is playing
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
PATH=$PATH:/usr/sbin:/sbin  # (after `su` on Debian they are not in it)

NAME=modded-online
AT=/opt/$NAME                                # a folder for each version, and `current` for the one that runs
CONF=/etc/$NAME.conf
UNIT=/etc/systemd/system/$NAME.service
LOG=/var/log/$NAME/relay_log.txt
PYTHON=/usr/bin/python3
FILES=(server.py referee.py intake.py server_version.py load_test.py modded-online.service)

say() { printf '%s\n' "$*"; }
fail() { printf '\n%s\n' "$*" >&2; exit 1; }

what=install yes=
for word in "$@"; do
    case $word in
        --back) what=back ;;
        --remove) what=remove ;;
        --yes) yes=1 ;;
        *) fail "There is no '$word'. It is: sudo bash $0 [--back | --remove] [--yes]" ;;
    esac
done

[ "$(id -u)" = 0 ] || fail "This changes the machine, so it needs: sudo bash $0"
[ -d /run/systemd/system ] || fail "This machine has no systemd running. Start the relay by hand there: python3 server.py --dedicated"

ours() { [ -L $AT/current ]; }  # did this script make that service? Somebody may have one by the same name for an older relay
runs() { systemctl is-active -q $NAME; }

# The versions that this script has put there, the newest first. Whatever else is in that folder is somebody else's
versions() {
    find $AT -mindepth 1 -maxdepth 1 -type d -regextype posix-extended -regex '.*/[0-9.]+-[0-9]{8}-[0-9]{6}' -printf '%T@ %f\n' \
        | sort -rn | cut -d ' ' -f 2
}

# What the settings say after --port or --host, or else the second word
option() {
    local gap="[[:space:]=]" said
    said=$(sed -n "s/^OPTIONS=.*--$1$gap$gap*[\"']*\([^[:space:]\"']*\).*/\1/p" $CONF 2>/dev/null | tail -n 1) || true
    echo "${said:-$2}"
}

# Asks the relay at an address and port of this machine for its version, as a game would. Prints nothing if there is no answer,
# or if that address cannot be asked
version_at() {
    (cd "$1" && $PYTHON -c 'import sys, server_version as v; print("=" + str(v.ask(sys.argv[1], int(sys.argv[2]), 2.0)[0] or ""))' "$2" "$3") \
        2>/dev/null | sed -n 's/^=//p' || true
}

ask_if_somebody_plays() {
    runs || return 0
    local who; who=$(systemctl show -p StatusText --value $NAME)
    if [ -z "$who" ] || [ "$who" = "nobody is playing" ] || [ -n "$yes" ]; then return 0; fi
    say "Right now there: $who. They are all thrown out when the relay starts again."
    local answer=n
    if [ -t 0 ]; then read -r -p "Go on? [y/N] " answer || true; else say "(To go on without being asked: --yes)"; fi
    [[ $answer == [yY]* ]] || fail "Nothing was changed."
}

# Starts what `current` names, and sees that it answers
start() {
    install -m 644 $AT/current/modded-online.service $UNIT
    systemctl daemon-reload
    systemctl enable -q $NAME
    systemctl restart $NAME || return 1
    local answer; answer=$(version_at $AT/current "$(option host 127.0.0.1)" "$(option port 26000)")
    [ -n "$answer" ] || return 1
    say "Relay $answer runs, and starts by itself with this machine."
}

point() { ln -sfn "$2" "$AT/$1.new" && mv -T "$AT/$1.new" "$AT/$1"; }  # in one step, so that there always is one

# ------------------------------------------------------------------ take it away

if [ $what = remove ]; then
    ours || fail "There is no relay on this machine that came from this installer."
    ask_if_somebody_plays
    systemctl disable -q --now $NAME 2>/dev/null || true
    rm -f $UNIT
    systemctl daemon-reload
    for old in $(versions); do rm -rf "${AT:?}/$old"; done
    rm -f $AT/previous $AT/current
    rmdir $AT 2>/dev/null || say "$AT has something else in it, so that stays."
    say "The relay is gone from this machine. Still there: $CONF, $(dirname $LOG) and the user $NAME"
    exit 0
fi

# ------------------------------------------------------------------ one version back

if [ $what = back ]; then
    if ! ours || [ ! -e $AT/previous/server.py ]; then fail "There is no version from before this one here."; fi
    ask_if_somebody_plays
    now=$(readlink $AT/current) then=$(readlink $AT/previous)
    point current "$then"
    point previous "$now"
    start || fail "It does not start. This is why: journalctl -u $NAME -n 30"
    exit 0
fi

# ------------------------------------------------------------------ install or update

cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
for file in "${FILES[@]}"; do
    [ -f "$file" ] || fail "$file is not in $PWD. Copy the whole server folder onto this machine."
done
$PYTHON -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null \
    || fail "It needs Python 3.8 or newer as $PYTHON: sudo apt install python3"
command -v ss > /dev/null || fail "It needs ss, which says who has the port: sudo apt install iproute2"
version=$(sed -n 's/^SERVER_VERSION = "\([^"]*\)".*/\1/p' server.py)  # (a copy from Windows may have other ends of lines)
port=$(option port 26000)

# Would a process end with that service? Not with cron and the like: they only start things, and have to stay
ends_with() {
    local first
    [ -n "$2" ] && first=$(systemctl show -p MainPID --value "$2") && [ "$first" != 0 ] || return 1
    case $(systemctl show -p KillMode --value "$2") in
        control-group | mixed) ;;
        process) [ "$first" = "$1" ] || return 1 ;;
        *) return 1 ;;
    esac
}

# What has started a process: a loop in somebody's script, for example, which would start the next one. sudo and su are only in between
started_by() {
    local at=$1 words
    while at=$(sed -n 's/^PPid:[[:space:]]*//p' "/proc/$at/status" 2>/dev/null) && [ "${at:-0}" -gt 1 ]; do
        words=$(tr '\0' ' ' 2>/dev/null < "/proc/$at/cmdline" || true)
        case ${words%% *} in sudo | */sudo | su | */su | runuser | */runuser) ;; *) echo "process $at, $words"; return ;; esac
    done
}

# What starts a server.py with the machine or at some time. Not a line that is switched off with a #, nor a service that is
starts_too() {
    local there
    there=$(grep -lsE '^[^#]*server\.py' /etc/crontab /etc/cron.d/* /var/spool/cron/crontabs/* /etc/rc.local /etc/systemd/system/*.wants/*.service \
        /home/*/.config/systemd/user/*.wants/*.service 2>/dev/null | grep -v "^/etc/.*/$NAME.service$" || true)
    [ -n "$there" ] || return 0
    say ""
    say "Something here starts a server.py too, with the machine or at some time. If it is the old relay take it out, or it gets the port first:"
    say "$there"
}

# Somebody else on the port: most likely an older relay that was started by hand. It is not ours to stop
own=0
if ours; then own=$(systemctl show -p MainPID --value $NAME); fi
for pid in $(ss -Hulnp "sport = :$port" | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u); do
    [ "$pid" != "$own" ] || continue
    folder=$(readlink "/proc/$pid/cwd" || true)
    while IFS= read -r -d '' word; do  # (it may have been started from somewhere else than its own folder)
        case $word in
            /*/server.py) folder=${word%/*} ;;
            */server.py) folder=$folder/${word%/*} ;;
        esac
    done < "/proc/$pid/cmdline"
    service=$(sed -n 's|.*/system\.slice/\(.*/\)\{0,1\}\([^/]*\.service\)$|\2|p' "/proc/$pid/cgroup" | tail -n 1)
    say "UDP port $port of this machine is taken by process $pid, in $folder:"
    say "    $(tr '\0' ' ' < "/proc/$pid/cmdline")"
    ends=
    if ends_with "$pid" "$service"; then
        ends=1
        say "It belongs to the service $service. To stop that for good:  sudo systemctl disable --now $service"
    else
        say "If that is the old relay, stop it:  sudo kill $pid"
        if [ -n "$service" ]; then say "($service has started it)"; fi
        starter=$(started_by "$pid")
        if [ -n "$starter" ]; then say "If another one is there after that, this has started it:  $starter"; fi
    fi
    if [ -f "$folder/discord_config.json" ] && [ ! -e discord_config.json ] && [ ! -e $CONF ]; then
        say "It sends desync logs to Discord. To keep that:  sudo cp '$folder/discord_config.json' '$PWD/'"
    fi
    if [ ! -e $CONF ] && grep -qz '^MO_DISCORD_' "/proc/$pid/environ" 2>/dev/null; then
        say "It got settings for Discord as it was started (MO_DISCORD_...). Write the same into $CONF when this is done."
    fi
    if [ -z "$ends" ]; then starts_too; fi
    fail "Nothing was changed. Start this again when the port is free."
done
if runs && ! ours; then
    say "The service $NAME runs here already, and it did not come from this installer."
    say "If that is the old relay, stop it for good:  sudo systemctl disable --now $NAME"
    fail "Nothing was changed. Start this again after that."
fi

ask_if_somebody_plays
say "Relay $version for UDP port $port, on $($PYTHON -V)"

if ! id -u $NAME >/dev/null 2>&1; then
    group=--user-group
    if getent group $NAME >/dev/null; then group=--gid=$NAME; fi  # (left over from somebody who took the user away)
    useradd --system $group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin $NAME
fi

if [ ! -e $CONF ]; then
    (umask 077; cat > $CONF) <<'X'
# Settings of the Modded Online relay (HOSTING.md). They count from the next start on: sudo systemctl restart modded-online

# Options of server.py. More of them: python3 /opt/modded-online/current/server.py --help
OPTIONS=--port 26000

# Where the desync logs go of players who allow it (server/DISCORD.md): a bot and a channel, or a webhook.
# Whoever has the token can write as your bot. Only root can read this file.
#MO_DISCORD_BOT_TOKEN=
#MO_DISCORD_CHANNEL_ID=
#MO_DISCORD_WEBHOOK_URL=
X
    if [ -f discord_config.json ]; then
        $PYTHON - discord_config.json >> $CONF <<'X' || say "discord_config.json could not be read. Write its values into /etc/modded-online.conf yourself."
import json, re, sys
values = json.load(open(sys.argv[1], encoding="utf-8"))
for key in ("bot_token", "channel_id", "webhook_url"):
    value = str(values.get(key) or "").strip()
    if re.fullmatch(r"[\w.:/?=&-]+", value):
        print(f"MO_DISCORD_{key.upper()}={value}")
X
    fi
fi

# Into a folder of its own, and there it has to run before it takes the place of the one that is there
new=$version-$(date +%Y%m%d-%H%M%S)
install -d -m 755 $AT "$AT/$new"
install -m 644 "${FILES[@]}" "$AT/$new/"
spare=$($PYTHON -c 'import socket; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
try=$(mktemp -d)
chown $NAME "$try"
trial=
end_trial() {
    if [ -n "$trial" ]; then kill "$trial" 2>/dev/null || true; wait "$trial" 2>/dev/null || true; fi
    trial=
    rm -rf "$try"
}
trap end_trial EXIT
runuser -u $NAME -- $PYTHON "$AT/$new/server.py" --dedicated --port "$spare" --log-folder "$try" > "$try/said" 2>&1 &
trial=$!
answer=$(version_at "$AT/$new" 127.0.0.1 "$spare")
if [ "$answer" != "$version" ]; then
    cat "$try/said" >&2
    rm -rf "${AT:?}/$new"
    fail "This version does not run on this machine. The one that was there before still does, if there was one."
fi
end_trial

if [ -e $UNIT ] && ! ours; then
    cp -p $UNIT $UNIT.old
    say "There was a $UNIT that did not come from here. It is called $NAME.service.old now, and does nothing."
fi

# `previous` is what --back goes to: not this very version once more, if somebody installs it twice
same() { local file; for file in "${FILES[@]}"; do cmp -s "$AT/$1/$file" "$AT/$2/$file" || return 1; done; }
before=$(readlink $AT/current || true)
earlier=$(readlink $AT/previous || true)
if [ -n "$before" ] && ! same "$before" "$new"; then point previous "$before"; fi
point current "$new"
if ! start; then
    journalctl -u $NAME -n 15 --no-pager >&2 || true
    if [ -n "$before" ]; then
        point current "$before"
        if [ -n "$earlier" ]; then point previous "$earlier"; else rm -f $AT/previous; fi
        start && fail "The new version did not start, so the one from before runs again."
    fi
    fail "It does not start. Above is what it said."
fi

# Five versions stay
previous=$(readlink $AT/previous || true)
for old in $(versions | tail -n +6); do
    case $old in "$new" | "$previous") ;; *) rm -rf "${AT:?}/$old" ;; esac
done

say ""
say "    who is playing   systemctl status $NAME"
say "    its log          sudo less $LOG"
say "    settings         sudo nano $CONF, then: sudo systemctl restart $NAME"
if [ -n "$previous" ]; then say "    the old version  sudo bash $0 --back"; fi

starts_too
rules=$(iptables -S INPUT 2>/dev/null || true)
if grep -qE -- '-j (REJECT|DROP)|^-P INPUT DROP' <<< "$rules" && ! grep -qE -- "--dports? [0-9:,]*\b$port\b.*-j ACCEPT" <<< "$rules"; then
    say ""
    say "This machine's own firewall may keep the players out. If nobody can connect, HOSTING.md has the two commands for it."
fi
