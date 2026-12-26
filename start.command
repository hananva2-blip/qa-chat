#!/bin/sh
# Double-click to open the chat. Keep this window open while you use it.
cd "$(dirname "$0")" || exit 1
url=http://localhost:8010
if ! curl -s "$url/hello" > /dev/null; then
  (sleep 3; open "$url") &
  exec .venv/bin/uvicorn main:app --port 8010
fi
open "$url"
