#!/usr/bin/env bash
# Build the PDF version of the technical decision note. Needs pandoc and Chrome.
set -euo pipefail
cd "$(dirname "$0")/../docs"
page=$(mktemp --suffix=.html)
trap 'rm -f "$page"' EXIT
pandoc technical-decision-note.md -s --embed-resources --css note.css --metadata pagetitle="Technical decision note" -o "$page"
google-chrome --headless --disable-gpu --no-pdf-header-footer --print-to-pdf=technical-decision-note.pdf "$page" 2>/dev/null
