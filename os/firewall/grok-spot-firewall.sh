#!/bin/sh
# Grok Spot outbound firewall / allowlist helper.
#
# Default is dry-run and non-destructive: prints nftables for table
# `inet grok_spot` and does not touch any other firewall.
#
# Usage:
#   grok-spot-firewall.sh              # dry-run (default)
#   grok-spot-firewall.sh --status     # whether the grok_spot table exists
#   grok-spot-firewall.sh --apply      # add/replace ONLY table inet grok_spot
#   grok-spot-firewall.sh --flush      # delete ONLY table inet grok_spot
#
# Never flashes hardware. Safe to run on a desktop for review.

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ALLOW_FILE=${GROK_SPOT_FIREWALL_ALLOW:-"$SCRIPT_DIR/allowlist.yaml"}
BLOCK_FILE=${GROK_SPOT_FIREWALL_BLOCK:-"$SCRIPT_DIR/blocklist.yaml"}
TABLE=grok_spot
FAMILY=inet
MODE=dry-run

usage() {
  sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
}

log() { printf '%s\n' "$*"; }

have_nft() {
  command -v nft >/dev/null 2>&1
}

extract_hosts() {
  # Pull hostname-looking tokens from a YAML file. Ignores cidrs and comments.
  awk '
    /^[[:space:]]*#/ { next }
    /cidrs:/ { skip=1; next }
    /nameservers:/ { skip=1; next }
    /suffixes:/ { skip=1; next }
    skip && /^[^[:space:]]/ { skip=0 }
    skip { next }
    /:[[:space:]]*$/ { next }
    {
      gsub(/["'\'']/, "", $0)
      for (i = 1; i <= NF; i++) {
        gsub(/^[[:space:]-]+/, "", $i)
        if ($i ~ /^[A-Za-z0-9._-]+\.[A-Za-z]{2,}$/) print $i
      }
    }
  ' "$1"
}

extract_cidrs() {
  awk '
    /cidrs:/ { grab=1; next }
    grab && /^[^[:space:]]/ { grab=0 }
    grab {
      gsub(/["'\'' -]/, "", $0)
      if ($0 ~ /^[0-9a-fA-F:.]+\/[0-9]+$/) print $0
    }
  ' "$1"
}

extract_suffixes() {
  awk '
    /suffixes:/ { grab=1; next }
    grab && /^[^[:space:]]/ { grab=0 }
    grab {
      gsub(/["'\'' -]/, "", $0)
      if ($0 ~ /^\.[A-Za-z0-9.-]+$/) print $0
    }
  ' "$1"
}

resolve_host() {
  host=$1
  if command -v getent >/dev/null 2>&1; then
    getent ahosts "$host" 2>/dev/null | awk '{ print $1 }' | sort -u
    return 0
  fi
  if command -v getent >/dev/null 2>&1; then
    :
  fi
  python3 - "$host" <<'PY' 2>/dev/null || true
import socket, sys
host = sys.argv[1]
seen = set()
try:
    for info in socket.getaddrinfo(host, None):
        addr = info[4][0]
        if addr not in seen:
            seen.add(addr)
            print(addr)
except OSError:
    pass
PY
}

emit_plan() {
  log "# grok-spot firewall plan (table ${FAMILY} ${TABLE})"
  log "# allow file: $ALLOW_FILE"
  log "# block file: $BLOCK_FILE"
  log "# mode: $MODE"
  log ""
  log "nft add table ${FAMILY} ${TABLE}"
  log "nft add chain ${FAMILY} ${TABLE} outbound '{ type filter hook output priority 0; policy accept; }'"
  log "nft add chain ${FAMILY} ${TABLE} inbound '{ type filter hook input priority 0; policy accept; }'"
  log "# established / related"
  log "nft add rule ${FAMILY} ${TABLE} outbound ct state established,related accept"
  log "nft add rule ${FAMILY} ${TABLE} inbound ct state established,related accept"
  log "# loopback"
  log "nft add rule ${FAMILY} ${TABLE} outbound oif lo accept"
  log "nft add rule ${FAMILY} ${TABLE} inbound iif lo accept"

  log "# Companion phone UI (8742) + WebSocket (8743) from RFC1918"
  for cidr in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
    log "nft add rule ${FAMILY} ${TABLE} inbound ip saddr ${cidr} tcp dport 8742 accept  # grok-spot.local web UI"
    log "nft add rule ${FAMILY} ${TABLE} inbound ip saddr ${cidr} tcp dport 8743 accept  # Companion WebSocket"
  done

  if [ -f "$ALLOW_FILE" ]; then
    extract_cidrs "$ALLOW_FILE" | while IFS= read -r cidr; do
      [ -n "$cidr" ] || continue
      log "nft add rule ${FAMILY} ${TABLE} outbound ip daddr ${cidr} accept  # LAN/HA allow"
    done
  fi

  log "# xAI / Grok / NTP allow (resolved at apply time)"
  if [ -f "$ALLOW_FILE" ]; then
    extract_hosts "$ALLOW_FILE" | sort -u | while IFS= read -r host; do
      [ -n "$host" ] || continue
      ips=$(resolve_host "$host" || true)
      if [ -z "$ips" ]; then
        log "# unresolved allow host: $host"
        continue
      fi
      printf '%s\n' "$ips" | while IFS= read -r ip; do
        [ -n "$ip" ] || continue
        case "$ip" in
          *:*) log "nft add rule ${FAMILY} ${TABLE} outbound ip6 daddr ${ip} accept  # $host" ;;
          *) log "nft add rule ${FAMILY} ${TABLE} outbound ip daddr ${ip} accept  # $host" ;;
        esac
      done
    done
  fi

  log "# Amazon Alexa / telemetry block"
  if [ -f "$BLOCK_FILE" ]; then
    extract_hosts "$BLOCK_FILE" | sort -u | while IFS= read -r host; do
      [ -n "$host" ] || continue
      ips=$(resolve_host "$host" || true)
      if [ -z "$ips" ]; then
        log "# unresolved block host: $host (suffix rules still apply in Python status)"
        continue
      fi
      printf '%s\n' "$ips" | while IFS= read -r ip; do
        [ -n "$ip" ] || continue
        case "$ip" in
          *:*) log "nft add rule ${FAMILY} ${TABLE} outbound ip6 daddr ${ip} drop  # $host" ;;
          *) log "nft add rule ${FAMILY} ${TABLE} outbound ip daddr ${ip} drop  # $host" ;;
        esac
      done
    done
  fi
  log ""
  log "# Table ${FAMILY} ${TABLE} is isolated. --flush removes only this table."
}

status_check() {
  if ! have_nft; then
    log "ok=false nft=missing table=${TABLE} applied=false local_only=policy-only"
    log "hint: nftables not installed; Python grok-spot firewall status still reports the policy"
    return 0
  fi
  if nft list table "${FAMILY}" "${TABLE}" >/dev/null 2>&1; then
    log "ok=true nft=present table=${FAMILY} ${TABLE} applied=true"
    nft list table "${FAMILY}" "${TABLE}" 2>/dev/null | sed 's/^/  /'
    return 0
  fi
  log "ok=true nft=present table=${TABLE} applied=false (dry-run policy only)"
  return 0
}

apply_table() {
  if ! have_nft; then
    log "nftables is not installed; refusing --apply"
    return 1
  fi
  tmp=$(mktemp)
  {
    echo "flush table ${FAMILY} ${TABLE}"
  } >"$tmp" 2>/dev/null || true
  # Create a fresh isolated table, then load the planned rules.
  nft add table "${FAMILY}" "${TABLE}" 2>/dev/null || true
  nft flush table "${FAMILY}" "${TABLE}" 2>/dev/null || true
  emit_plan | awk '/^nft / { $1=""; sub(/^ /,""); print }' | while IFS= read -r rule; do
    [ -n "$rule" ] || continue
    # shellcheck disable=SC2086
    nft $rule
  done
  rm -f "$tmp"
  log "applied table ${FAMILY} ${TABLE}"
  status_check
}

flush_table() {
  if ! have_nft; then
    log "nftables is not installed; nothing to flush"
    return 0
  fi
  if nft list table "${FAMILY}" "${TABLE}" >/dev/null 2>&1; then
    nft delete table "${FAMILY}" "${TABLE}"
    log "deleted table ${FAMILY} ${TABLE}"
  else
    log "table ${FAMILY} ${TABLE} not present"
  fi
}

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --dry-run) MODE=dry-run ;;
    --apply) MODE=apply ;;
    --flush) MODE=flush ;;
    --status) MODE=status ;;
    --allow) ALLOW_FILE=$2; shift ;;
    --block) BLOCK_FILE=$2; shift ;;
    *) log "unknown flag: $1"; usage; exit 2 ;;
  esac
  shift
done

case "$MODE" in
  status) status_check ;;
  apply) apply_table ;;
  flush) flush_table ;;
  *) emit_plan; log "# dry-run only; re-run with --apply to write table ${FAMILY} ${TABLE}" ;;
esac
