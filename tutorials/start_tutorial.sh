#!/bin/bash
##
## This file is part of MSS
##
## copyright: Copyright 2024-2026 by the MSS team, see AUTHORS.
## license: APACHE-2.0, see LICENSE for details.
##
## ./start_tutorial.sh python ./tutorial_hexagoncontrol.py
## xvfb-run --server-args="-screen 0 1920x1080x24" ./start_tutorial.sh python ./tutorial_commands.py
##
export LC_ALL=C
export MSUI_CONFIG_PATH=/tmp/msui_tutorials
# fluxbox &
set -e

# the directory of the script
DIR="/tmp/"

# the temp directory used, within $DIR
# omit the -p parameter to create a temporal directory in the default location
WORK_DIR=`mktemp -d -p "$DIR"`

# check if tmp dir was created
if [[ ! "$WORK_DIR" || ! -d "$WORK_DIR" ]]; then
  echo "Could not create temp dir"
  exit 1
fi

# deletes the temp directory
function cleanup {
  if [[ -n "$HIGHLIGHT_PID" ]]; then kill "$HIGHLIGHT_PID" 2>/dev/null || true; fi
  if [[ -n "$TUTORIAL_PID" ]]; then
    pkill -TERM -P "$TUTORIAL_PID" 2>/dev/null || true
    kill "$TUTORIAL_PID" 2>/dev/null || true
  fi
  if [[ -n "$MSCOLAB_PID" ]]; then kill "$MSCOLAB_PID" 2>/dev/null || true; fi
  rm -rf "$WORK_DIR"
  echo "Deleted temp working directory $WORK_DIR"
}

HIGHLIGHT_PID=
TUTORIAL_PID=
MSCOLAB_PID=

# register the cleanup function to be called on the EXIT signal
trap cleanup EXIT

~/bin/highlight-pointer -r 10 &
HIGHLIGHT_PID=$!

if [[ "$2" == "./tutorial_mscolab.py" ]]; then
  python $PYTHONPATH/mslib/mscolab/mscolab.py db --seed --yes
  # sleep(2)
  python $PYTHONPATH/mslib/mscolab/mscolab.py start &
  MSCOLAB_PID=$!
  # sleep(2)
fi

export MSUI_CONFIG_PATH=$WORK_DIR

"$@" &
TUTORIAL_PID=$!
wait "$TUTORIAL_PID"
