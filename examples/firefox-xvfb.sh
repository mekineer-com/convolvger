#!/bin/sh
# Optional Linux launcher for aimode-firefox.mjs. stdout is the captured share.
set -eu
profile=$1
shift

connected() {
    timeout -k 1 2 browse-firefox status | grep -Eq '"connected":[[:space:]]*true'
}

command -v browse-firefox >/dev/null || { echo "Install Agent Browse for Firefox first." >&2; exit 1; }
for tool in Xvfb xauth mcookie; do
    command -v "$tool" >/dev/null || exec browse-firefox "$@"
done
export BROWSE_FIREFOX_NO_LAUNCH=1
if connected; then
    # A separate process group lets the script close its tab after Ctrl+C.
    exec timeout -k 1 50 browse-firefox "$@"
fi
command -v firefox >/dev/null || { echo "Install Firefox first." >&2; exit 1; }

# One writer per profile. Include queueing and startup in the capture budget.
deadline=$(( $(date +%s) + 45 ))
exec 9<"$profile"
flock -w 12 9 || { echo "Another invisible Firefox capture is still running. Retry shortly." >&2; exit 1; }

close_browser() {
    timeout -k 1 1 xdotool search --all --onlyvisible --pid "$pid" --class firefox windowfocus key ctrl+q 2>/dev/null || :
    for i in $(seq 1 25); do
        kill -0 "$pid" 2>/dev/null || break
        case "$i" in
            20) kill "$pid" 2>/dev/null || break ;;
            25) kill -KILL "$pid" 2>/dev/null || break ;;
        esac
        sleep .1
    done
    wait "$pid" || :
}

cleanup() {
    trap '' HUP INT TERM
    if [ -n "$capture" ]; then
        kill "$capture" 2>/dev/null || :
        wait "$capture" 2>/dev/null || :
    fi
    if [ -n "$pid" ]; then close_browser; fi
    if [ -n "$xvfb" ]; then
        kill "$xvfb" 2>/dev/null || :
        wait "$xvfb" 2>/dev/null || :
    fi
    rm -r "$relay"
}

# Own the display as well as Firefox: xvfb-run leaks it on terminal hangup.
unset WAYLAND_DISPLAY
capture= pid= xvfb=
relay=$(mktemp -d /tmp/convolvger.XXXXXXXX)
export GDK_BACKEND=x11 BROWSE_FIREFOX_SOCKET="$relay/relay.sock" XAUTHORITY="$relay/auth"
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
cookie=$(mcookie)
# Xvfb reads the cookie before assigning a display number. Clients need the actual number.
: > "$XAUTHORITY"
echo "add :0 . $cookie" | xauth source -
Xvfb -displayfd 3 -nolisten tcp -auth "$XAUTHORITY" 3>"$relay/display" 9<&- >/dev/null 2>&1 &
xvfb=$!
for i in $(seq 1 50); do
    [ ! -s "$relay/display" ] || break
    kill -0 "$xvfb" 2>/dev/null || exit 1
    sleep .1
done
read -r number < "$relay/display"
export DISPLAY=":$number"
echo "add $DISPLAY . $cookie" | xauth source -
firefox --no-remote --profile "$profile" about:blank 9<&- >/dev/null 2>&1 &
pid=$!
startup=$(( $(date +%s) + 10 ))
until [ -S "$BROWSE_FIREFOX_SOCKET" ] && connected; do
    if ! kill -0 "$pid" 2>/dev/null || [ "$(date +%s)" -ge "$startup" ]; then
        echo "Check that Agent Browse is enabled in $profile." >&2
        exit 1
    fi
    sleep .2
done
remaining=$(( deadline - $(date +%s) ))
[ "$remaining" -gt 0 ] || exit 1
# A shell waiting on a foreground command defers its signal traps until the command returns.
timeout -k 1 "$remaining" browse-firefox "$@" 9<&- &
capture=$!
if ! wait "$capture"; then
    capture=
    echo "Invisible capture failed. Open the share in your regular Firefox, complete any verification and retry with Firefox open." >&2
    exit 1
fi
capture=
