#!/bin/sh
# Non-destructive firewall status for grok-spot.
exec "$(dirname "$0")/grok-spot-firewall.sh" --status "$@"
