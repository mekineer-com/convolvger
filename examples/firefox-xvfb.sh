#!/bin/sh
# Optional Linux launcher for aimode-firefox.mjs. stdout is the captured share.
set -eu
profile=$1
shift

connected() {
    timeout -k 1 2 browse-firefox status | grep -Eq '"connected":[[:space:]]*true'
}

if [ "$1" != --virtual ]; then
    for tool in xvfb-run Xvfb xauth; do
        command -v "$tool" >/dev/null || exec browse-firefox "$@"
    done
    export BROWSE_FIREFOX_NO_LAUNCH=1
    if connected; then
        exec browse-firefox "$@"
    fi

    # One writer per profile. Include queueing and startup in the capture budget.
    deadline=$(( $(date +%s) + 45 ))
    exec 9<"$profile"
    if ! flock -n 9; then
        flock -w 12 9 || { echo "Another invisible Firefox capture is still running. Retry shortly." >&2; exit 1; }
        if connected; then
            exec timeout -k 1 "$(( deadline - $(date +%s) ))" browse-firefox "$@" 9<&-
        fi
    fi
    exec xvfb-run -a sh "$0" "$profile" --virtual "$deadline" "$@"
fi
deadline=$2
shift 2

# A normal Firefox started mid-export must never share this relay or display.
unset WAYLAND_DISPLAY
relay=$(mktemp -d /tmp/convolvger.XXXXXXXX)
export GDK_BACKEND=x11 BROWSE_FIREFOX_SOCKET="$relay/relay.sock"
firefox --no-remote --profile "$profile" about:blank 9<&- >/dev/null 2>&1 &
pid=$!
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
    if [ -S "$BROWSE_FIREFOX_SOCKET" ]; then unlink "$BROWSE_FIREFOX_SOCKET"; fi
    rmdir "$relay"
}
trap close_browser EXIT
trap 'exit 1' HUP INT TERM
startup=$(( $(date +%s) + 10 ))
until [ -S "$BROWSE_FIREFOX_SOCKET" ] && connected; do
    if ! kill -0 "$pid" 2>/dev/null || [ "$(date +%s)" -ge "$startup" ]; then
        echo "Check that Agent Browse is enabled in $profile." >&2
        exit 1
    fi
    sleep .2
done
remaining=$(( deadline - $(date +%s) ))
if [ "$remaining" -lt 1 ] || ! timeout -k 1 "$remaining" browse-firefox "$@"; then
    echo "Invisible capture failed. Open the share in your regular Firefox, complete any verification and retry with Firefox open." >&2
    exit 1
fi
