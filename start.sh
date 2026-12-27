#!/bin/sh
# Start the game. Options are passed on, e.g. ./start.sh --port 8090
cd "$(dirname "$0")" && exec python3 server.py "$@"
