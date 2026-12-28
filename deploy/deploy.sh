#!/usr/bin/env bash
# Poll-and-deploy for Snow Watch, run every 5 minutes by snowwatch-deploy.timer
# on the server (see docs/DEPLOYMENT.md, "Automatic updates").
#
# Fetches main, fast-forwards, and rebuilds only when app files changed.
# Outbound only: no webhook, no open port. A failed build leaves the running
# containers as they were; check `journalctl -u snowwatch-deploy`.
#
# The checkout is a deploy target, not a dev checkout: keep it on main with no
# local edits (git merge --ff-only refuses to overwrite anything).
set -euo pipefail

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
BRANCH="${DEPLOY_BRANCH:-main}"
WATCH=(backend frontend config docker docker-compose.yml)

cd "$REPO_DIR"

# Disk budget: DISK_BUDGET_GB in .env (unset or 0: off). On a VM whose disk sits on a
# thin pool shared with other VMs (the home mini PC: docs/deploy-notes-home.md, "The
# disk pool"), the VM's own `df` can show plenty free while the pool behind it is full,
# and then every VM on it freezes. So the VM keeps to a budget it can see: past it, all
# build cache and dangling images go, every run (every 5 minutes), not only on deploys.
disk_budget_gb=""
RESERVE_FILE="${RESERVE_FILE:-/var/disk-reserve}"
if [ -r .env ]; then
  disk_budget_gb=$(sed -n 's/^DISK_BUDGET_GB=\([0-9]*\).*/\1/p' .env | tail -n1)
fi
docker_used_gb() {
  local root
  root=$(docker info -f '{{.DockerRootDir}}' 2>/dev/null) || root=/
  # The reserve file (docs/deploy-notes-home.md, "The hard limit") counts as used in df,
  # but holds no real data.
  local reserve=0
  [ -f "$RESERVE_FILE" ] && reserve=$(($(stat -c %s "$RESERVE_FILE") / 1073741824))
  df -P -BG "$root" | awk -v r="$reserve" 'NR==2 {print $3-r}'
}
# What was just deleted only goes back to the thin pool once it's trimmed. Waiting for
# Debian's weekly trim filled the pool again on 24 Dec 2026, with the VM itself half empty.
# Only with a disk budget set; needs root, or sudo without a password.
trim_disk() {
  [ "${disk_budget_gb:-0}" -gt 0 ] || return 0
  local root mount as=()
  root=$(docker info -f '{{.DockerRootDir}}' 2>/dev/null) || root=/
  mount=$(df --output=target "$root" 2>/dev/null | tail -n1) || mount=/
  [ "$(id -u)" -eq 0 ] || as=(sudo -n)
  PATH="$PATH:/usr/sbin:/sbin" "${as[@]}" fstrim "${mount:-/}" >/dev/null 2>&1 ||
    echo "$(date -u +%FT%TZ) disk: couldn't trim ${mount:-/}; the hourly fstrim.timer has to" >&2
}
disk_guard() {
  [ "${disk_budget_gb:-0}" -gt 0 ] || return 0
  local used
  used=$(docker_used_gb) || return 0
  [ "$used" -gt "$disk_budget_gb" ] || return 0
  echo "$(date -u +%FT%TZ) disk: ${used} GB used, budget ${disk_budget_gb} GB; clearing build cache" >&2
  docker builder prune -af >/dev/null || true
  docker image prune -f >/dev/null || true
  trim_disk
  used=$(docker_used_gb) || return 0
  if [ "$used" -gt "$disk_budget_gb" ]; then
    echo "$(date -u +%FT%TZ) disk: still ${used} GB used, over the ${disk_budget_gb} GB budget;" \
      "see docs/deploy-notes-home.md, \"The disk pool\"" >&2
  fi
}
disk_guard

git fetch --quiet origin "$BRANCH"

local_sha=$(git rev-parse HEAD)
remote_sha=$(git rev-parse "origin/$BRANCH")
[ "$local_sha" = "$remote_sha" ] && exit 0

if git diff --quiet "$local_sha" "$remote_sha" -- "${WATCH[@]}"; then
  echo "$(date -u +%FT%TZ) $BRANCH moved, no app changes; fast-forwarding only"
  git merge --ff-only --quiet "origin/$BRANCH"
  exit 0
fi

echo "$(date -u +%FT%TZ) deploying $local_sha -> $remote_sha"
git merge --ff-only --quiet "origin/$BRANCH"
GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build
# The ensemble downloader reads its script from the checkout (a bind mount), so a new
# script needs a restart; `up` doesn't see it. Nothing happens without the profile.
if ! git diff --quiet "$local_sha" "$remote_sha" -- docker/ensembles.sh; then
  docker compose restart openmeteo-ensembles >/dev/null 2>&1 || true
fi
docker image prune -f >/dev/null
# Build cache too: every deploy adds to it. On the home VM it reached 16.8 GB in Nov 2026
# with a week kept, and on 5 Dec 2026 a week's 9.3 GB filled the Proxmox thin pool and
# froze both VMs. -a: unused cache, not only dangling entries. A day's worth keeps
# same-day rebuilds fast.
docker builder prune -af --filter until=24h >/dev/null
trim_disk
disk_guard
echo "$(date -u +%FT%TZ) deployed $remote_sha"
