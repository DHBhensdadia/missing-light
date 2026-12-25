#!/bin/sh
# Run from an extracted kit or a checkout. All scientific files stay outside the checkout.
set -eu
umask 077
if [ "$#" -ne 2 ]; then
    echo "Usage: sh scripts/train-worker.sh setup|pilot|status|run|export WORK_DIRECTORY" >&2
    exit 2
fi
root=$(CDPATH= cd -P "$(dirname "$0")/.." && pwd)
cd "$2"
tool="$root/.venv/bin/missing-light"

case "$1" in
    setup)
        (cd "$root" && uv sync --locked --no-dev)
        exec "$tool" doctor
        ;;
    pilot)
        # Each launch receives only a new tree budget. Exit 1 is an intentional pause.
        for count in 3 1; do
            "$tool" training run request --store worker.sqlite --steps "$count" || {
                code=$?
                if [ "$code" -ne 1 ]; then exit "$code"; fi
            }
        done
        exec "$tool" training status request --store worker.sqlite
        ;;
    run|status)
        exec "$tool" training "$1" request --store worker.sqlite
        ;;
    export)
        exec "$tool" training export request --store worker.sqlite --out return
        ;;
    *)
        echo "Choose setup, pilot, status, run or export." >&2
        exit 2
        ;;
esac
