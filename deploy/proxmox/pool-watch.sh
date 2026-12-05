#!/usr/bin/env bash
# Disk watch for a Proxmox host, run every 5 minutes by pool-watch.timer (as root, on the
# host itself, not in a VM). See docs/deploy-notes-home.md, "The disk pool".
#
# On 5 Dec 2026 the home mini PC's LVM thin pool filled up: its VMs had been given
# 124 GB of disk on a 54 GB pool, nothing inside either VM could see that, and both froze
# (paused on an I/O error), taking the Cloudflare Tunnel and the site down with them. This
# checks what the VMs can't see:
#   - every thin pool's data and metadata use, against WARN_PCT (80 by default)
#   - VMs paused on an I/O error (what a full pool does to them)
#   - free space on /var/lib/vz (the host's own "local" storage), against ROOT_MIN_FREE_GB
# and pings a Healthchecks.io check: a plain ping when all is well, /fail with the
# problems when not. A missing ping (host down, home internet down) alerts too.
#
# Settings, in /etc/default/pool-watch (all optional):
#   HC_URL=https://hc-ping.com/<uuid>   the check's ping URL; without it, only the journal
#   WARN_PCT=80
#   ROOT_MIN_FREE_GB=8
set -uo pipefail

CONF="${POOL_WATCH_CONF:-/etc/default/pool-watch}"
# shellcheck source=/dev/null
[ -r "$CONF" ] && . "$CONF"
WARN_PCT="${WARN_PCT:-80}"
ROOT_MIN_FREE_GB="${ROOT_MIN_FREE_GB:-8}"
HC_URL="${HC_URL:-}"

problems=()
summary=()

# 1. Thin pools: "vg/lv data% meta%" per pool.
if pools=$(lvs --noheadings -o vg_name,lv_name,data_percent,metadata_percent \
  -S 'segtype=thin-pool' 2>&1); then
  while read -r vg lv data meta; do
    [ -n "${lv:-}" ] || continue
    summary+=("$vg/$lv ${data}% (meta ${meta}%)")
    if awk -v d="$data" -v w="$WARN_PCT" 'BEGIN { exit !(d + 0 >= w + 0) }'; then
      problems+=("thin pool $vg/$lv is ${data}% full (alert at ${WARN_PCT}%)")
    fi
    if awk -v m="$meta" -v w="$WARN_PCT" 'BEGIN { exit !(m + 0 >= w + 0) }'; then
      problems+=("thin pool $vg/$lv metadata is ${meta}% full")
    fi
  done <<<"$pools"
else
  problems+=("lvs failed: $pools")
fi

# 2. VMs paused on an I/O error: a full pool pauses every VM that tries to write to it.
if command -v qm >/dev/null 2>&1; then
  for id in $(qm list 2>/dev/null | awk 'NR > 1 && $3 == "running" { print $1 }'); do
    if qm status "$id" --verbose 2>/dev/null | grep -q '^qmpstatus: io-error'; then
      problems+=("VM $id is paused on an I/O error (full disk pool?)")
    fi
  done
fi

# 3. The host's own disk, which also holds any VM disk moved to "local".
if free_gb=$(df -P -BG /var/lib/vz 2>/dev/null | awk 'NR == 2 { print $4 + 0 }') &&
  [ -n "$free_gb" ]; then
  summary+=("/var/lib/vz ${free_gb} GB free")
  if [ "$free_gb" -lt "$ROOT_MIN_FREE_GB" ]; then
    problems+=("/var/lib/vz has ${free_gb} GB free (alert under ${ROOT_MIN_FREE_GB} GB)")
  fi
fi

if [ ${#problems[@]} -eq 0 ]; then
  msg="OK: ${summary[*]}"
  path=""
else
  msg="$(printf '%s\n' "${problems[@]}")
Now: ${summary[*]}
Fix: docs/deploy-notes-home.md, \"The disk pool\""
  path="/fail"
fi
echo "$msg"

if [ -n "$HC_URL" ]; then
  curl -fsS -m 10 --retry 3 --data-raw "$msg" "${HC_URL%/}$path" >/dev/null ||
    echo "pool-watch: couldn't ping Healthchecks.io" >&2
fi

[ ${#problems[@]} -eq 0 ]
