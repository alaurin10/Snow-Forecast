# Deployment notes: the home setup

One real installation of Snow Watch, as an example to adapt: a mini PC at home
(Proxmox, with a Debian Docker VM), published at `https://snow.andrewlaurin.com`
through the Cloudflare Tunnel that the Home Assistant VM already runs. No router
port is open: the tunnel is outbound only.

The general steps are in [`DEPLOYMENT.md`](DEPLOYMENT.md); this file only adds
what is specific to this machine.

## What runs where

| Where | What |
|---|---|
| Docker VM (Debian 12) | `api` (port 8090), `worker`, `openmeteo` (self-hosted forecasts) and `openmeteo-ensembles` (self-hosted ensembles), from `/opt/snow-forecast` |
| Home Assistant VM | The Cloudflared app, which also runs the tunnel for `ha.` and `dash.` |
| Cloudflare | DNS and the tunnel edge (HTTPS) |

## Machine-specific steps

1. **VM size:** give the Docker VM 4 cores, 10 GB of memory, a 60 GB disk and the CPU
   type `host` (Proxmox: VM → Hardware → Processors → Type). `host` passes AVX2 through,
   which the self-hosted Open-Meteo server needs (the default type hides it); the
   memory covers the frontend build next to the other stacks plus the server. Tick
   **Discard** and **SSD emulation** on its disk (and on Home Assistant's), so space
   freed inside a VM goes back to the pool. **The 60 GB is not real space:** both VMs'
   disks sit on one thin pool of about 69 GB, so the limit that matters is the
   Docker VM's budget of 30 GB used ([The disk pool](#the-disk-pool), below), not its
   `df -h /`. That covers about 24 GB in steady use: the self-hosted server's 12 GB (its
   10 GB cache, `OPEN_METEO_CACHE_SIZE=10GB`, reserved in full when it starts, plus
   ~1.5–2 GB of downloaded ensemble runs), ~4 GB of images, a day of build cache and the
   OS, database and backups. In Nov 2026 the VM's own disk filled up (a 30 GB cache plus
   16.8 GB of build cache); on 5 Dec 2026 the pool did, and froze both VMs (see below).
   `docker builder prune -af` clears all build cache at once (without `-a`, only
   dangling entries go).
2. **Code:** the VM clones over SSH with a read-only deploy key, so it works whether the
   repository is public or private:
   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/snowwatch_deploy -N "" -C "snowwatch deploy"
   ```
   Add `~/.ssh/snowwatch_deploy.pub` under GitHub → Settings → Deploy keys (no
   write access), then:
   ```bash
   printf 'Host github-snowwatch\n  HostName github.com\n  IdentityFile ~/.ssh/snowwatch_deploy\n' >> ~/.ssh/config
   ```
   ```bash
   git clone git@github-snowwatch:alaurin10/Snow-Forecast.git /opt/snow-forecast
   ```
3. **Settings and first start:** [`DEPLOYMENT.md`](DEPLOYMENT.md) steps 1–2. In
   `.env`: `TZ=America/Los_Angeles`, `PUBLIC_URL=https://snow.andrewlaurin.com`,
   `TRUSTED_PROXY=1`, a long `OWNER_PASSWORD`, and `DISK_BUDGET_GB=30` (the Docker
   VM's share of the disk pool: [The disk pool](#the-disk-pool)).
4. **Tunnel:** in Home Assistant → Settings → Apps → Cloudflared → Configuration,
   add to `additional_hosts`, then restart the app:
   ```yaml
   - hostname: "snow.andrewlaurin.com"
     service: "http://<docker-vm-ip>:8090"
   ```
5. **Self-hosted forecasts:** [`DEPLOYMENT.md`](DEPLOYMENT.md) step 5. Two lines in
   `.env` (`COMPOSE_PROFILES=openmeteo`, `OPEN_METEO_URL=http://openmeteo:8080`; drop any
   `MAX_LOCATIONS=25`), `docker compose up -d`, then `docker compose run --rm worker
   snowwatch openmeteo status` should end with `OK`. The home connection downloads
   roughly 300–450 GB a month for it.
6. **Self-hosted ensembles** (once step 5 runs): [`DEPLOYMENT.md`](DEPLOYMENT.md),
   "Self-hosted ensembles". Check `df -h /` shows at least 15 GB free, set
   `COMPOSE_PROFILES=openmeteo,ensembles` in `.env`, run `docker compose up -d`. For the
   first few days, check once a day (OPEN-METEO-PLAN.md, milestone 1b, "Verify on the
   mini PC"): `snowwatch openmeteo status` (each system's run and age, ECMWF with 51
   members), `ensembles/disk.log` in the volume (disk growth), `docker stats` during a
   forecast run (memory and CPU), and the router's counter (~15 GB a day more).
7. **Automatic updates and monitoring:** [`DEPLOYMENT.md`](DEPLOYMENT.md) step 4
   (the timer, Uptime Kuma on `/api/health`, two Healthchecks.io checks), plus the
   pool watch on the Proxmox host and an hourly trim in the Docker VM:
   [The disk pool](#the-disk-pool), "Setting up the guards".
8. **Check from outside**, on a phone with Wi-Fi off: the site opens, Manage asks
   for the password, Add to Home Screen works, and the router still has no
   port-forward rules.

The Home Assistant VM carries the tunnel, so the site is briefly unreachable
from outside while Home Assistant restarts. If that becomes a problem, run a
`cloudflared` container with its own tunnel token next to Snow Watch instead.

## The disk pool

Both VMs' disks are thin volumes on the Proxmox host's LVM thin pool `pve/data`
(storage `local-lvm`). A thin volume takes pool space only as it's written, so
the VMs were given more disk than the pool holds:

| | Size |
|---|---|
| The SSD | 128 GB (118 GB in the volume group) |
| Proxmox itself: `root` (also storage `local`) and `swap` | 40 GB + 8 GB |
| The pool `pve/data` | 68.7 GB (54 GB until 5 Dec 2026, 66 GB until 27 Dec 2026) |
| Left in the volume group, the emergency reserve | None (used on 27 Dec 2026) |
| Home Assistant's disk, as the VM sees it | 64 GB (~19 GB written) |
| The Docker VM's disk, as the VM sees it | 60 GB (~24–28 GB written) |

Neither VM can see the pool: each one's `df` shows its own disk, with plenty
free, right up to the moment the pool runs out. Then every VM that writes to it
**pauses on an I/O error** (`qmpstatus: io-error`), can't be shut down, and
Home Assistant takes the tunnel (and the site) down with it.

**The budget:** the pool alerts at 80% (55 GB). Home Assistant's ~19 GB plus the
Docker VM's 30 GB (`DISK_BUDGET_GB`) is 49 GB (71%), so the Docker VM clears its
cache before the alert fires, with room for Home Assistant to grow a little and
for the trim to lag. Keep Home Assistant's backups off the box (or few of them),
since they are written to its disk. If Home Assistant passes ~23 GB, lower
`DISK_BUDGET_GB` by as much.

**It happened again on 24 Dec 2026**, because the guards below had been written down but
not set up: no budget in `.env`, the trim still weekly, no `pool-watch`. The Docker VM
had 27 GB of files but held 48.6 GB of the pool, mostly deleted and never trimmed.

### The guards

- **Docker VM, the hard limit:** a 15 GB file, `/var/disk-reserve`, that is reserved but
  never written, so it takes nothing from the pool. Whatever goes wrong with the
  others, the VM can't touch more than ~45 GB: with Home Assistant's ~19 GB, 64 GB of
  the pool's 68.7. A runaway build then fails inside the VM instead of freezing both.
- **Docker VM, `DISK_BUDGET_GB=30` in `.env`:** every 5 minutes `deploy/deploy.sh`
  checks the disk used by Docker's filesystem. Past the budget it clears all build
  cache and dangling images, and logs a warning to `journalctl -u snowwatch-deploy`
  if that wasn't enough. Every deploy also keeps only a day of build cache. Both
  trim the disk right after (as root, or with passwordless sudo).
- **Docker VM, hourly trim:** what the VM deletes only goes back to the pool once
  it's trimmed (with **Discard** on the disk). Debian trims weekly by default; a
  week of build cache is what filled the pool. Hourly is cheap (ext4 skips what's
  already trimmed).
- **Proxmox host, `pool-watch`:** every 5 minutes, `deploy/proxmox/pool-watch.sh`
  checks every thin pool (data and metadata), any VM paused on an I/O error, and
  the free space on `/var/lib/vz`, and pings a Healthchecks.io check: `/fail` with
  what's wrong, or a plain ping when all is well. A missing ping (the mini PC or the
  home internet down) alerts too.
- **Proxmox host, LVM auto-extend:** past 90% the pool grows on its own by 4%
  (~2.7 GB), out of the volume group's reserve. There is none left since 27 Dec 2026, so
  this does nothing until the volume group has free space again. It buys time once, if everything
  above failed; `vgs` showing `VFree` near 0 means it has been used.

### Setting up the guards

In the Docker VM:

```bash
echo 'DISK_BUDGET_GB=30' >> /opt/snow-forecast/.env
```
```bash
sudo mkdir -p /etc/systemd/system/fstrim.timer.d && printf '[Timer]\nOnCalendar=\nOnCalendar=hourly\nRandomizedDelaySec=0\n' | sudo tee /etc/systemd/system/fstrim.timer.d/hourly.conf
```
```bash
sudo systemctl daemon-reload && sudo systemctl restart fstrim.timer && systemctl list-timers fstrim.timer
```

Then the hard limit. Trim first, so the reserve covers space the pool already has back:

```bash
sudo fstrim -av && sudo fallocate -l 15G /var/disk-reserve && sudo chmod 600 /var/disk-reserve && df -h /
```

`df` now counts those 15 GB as used; `deploy.sh` leaves them out of the budget. Never
copy or write to the file. In an emergency inside the VM, deleting it gives the 15 GB back.

On Healthchecks.io, create a check "Proxmox disk pool": period 5 minutes, grace
10 minutes. Then in the Proxmox host's shell (node → Shell), copy the files from
the Docker VM (it has the checkout) and install them:

```bash
scp <user>@<docker-vm-ip>:/opt/snow-forecast/deploy/proxmox/pool-watch.{sh,service,timer} /root/
```
```bash
install -m 755 /root/pool-watch.sh /usr/local/sbin/pool-watch && install -m 644 /root/pool-watch.service /root/pool-watch.timer /etc/systemd/system/
```
```bash
echo 'HC_URL=https://hc-ping.com/<the check's uuid>' > /etc/default/pool-watch
```
```bash
systemctl daemon-reload && systemctl enable --now pool-watch.timer && pool-watch
```

Then, still on the host, turn on LVM's auto-extend (the `lvm2-monitor` service,
on by default, does the extending):

```bash
grep -nE '^\s*thin_pool_autoextend_(threshold|percent)' /etc/lvm/lvm.conf || sed -i '/^activation {/a\	thin_pool_autoextend_threshold = 90\n\tthin_pool_autoextend_percent = 4' /etc/lvm/lvm.conf
```

If the `grep` prints lines, the settings are already there, uncommented: change those
two by hand instead. Check:

```bash
lvmconfig activation/thin_pool_autoextend_threshold activation/thin_pool_autoextend_percent && systemctl is-active lvm2-monitor
```

It should print `thin_pool_autoextend_threshold=90`, `thin_pool_autoextend_percent=4`
and `active`.

The `pool-watch` command above printed the pool's state (`OK: pve/data 72% …`) and
turned the check green. `/etc/default/pool-watch` also takes `WARN_PCT` (80) and
`ROOT_MIN_FREE_GB` (8). The script doesn't update itself: copy it again when it
changes.

Check both VMs' disks have Discard on (`qm config 100` and `qm config 102`: the
`scsi0` line ends in `discard=on,…,ssd=1`). If not, add it with `qm set` (keep the
rest of the line) and restart the VM.

### If the pool fills anyway

`lvs` on the host shows `pve/data` at 100% with a `D` in its attributes, and
`qm status <id> --verbose` shows `qmpstatus: io-error`. What fixed it on 5 Dec 2026:

1. **Buy room at once** from the volume group's reserve (none left since 27 Dec 2026: go
   to step 2): `vgs` shows `VFree`;
   `lvextend -L +<n>G pve/data` (or `-l +100%FREE`). Each paused VM then carries on with
   `qm resume <id>`.
2. **Or move Home Assistant's disk** to the host's own disk (storage `local`; it
   needs `images` in its content: `pvesm set local --content iso,vztmpl,backup,import,images`),
   with the VM stopped: `qm disk move 100 scsi0 local --format qcow2 --delete 1`. It
   frees ~20 GB in the pool. Move it back once there's room, so it can't fill the disk
   Proxmox runs on (`qm disk move 100 scsi0 local-lvm --delete 1`, which works with
   the VM running), then take `images` out of `local`'s content again.
3. **A VM that won't stop** ("can't lock file … lock-<id>.conf - got timeout"):
   another task holds its lock. Stop that task in the Tasks panel, or find it with
   `fuser -v /var/lock/qemu-server/lock-<id>.conf`, then `qm stop <id>`.
4. **Free space in the Docker VM** once it runs: `docker system df`,
   `sudo docker builder prune -af`, then `sudo fstrim -av` to hand it back to the
   pool (`lvs` shows the drop). `snowwatch_openmeteo-data` is the next largest; the
   server rebuilds its cache if it's deleted.

Don't mount a VM's disk on the host while the pool is full: ext4 has to replay
its journal to mount, which needs a write, and the mount fails.

## Moving from Cloudflare Access to the owner password (version 1.0)

Before 1.0 the site sat behind Cloudflare Access, which also made the owner the
owner. Snow Watch now has its own owner password and the forecasts are public.
Once, after the timer deploys 1.0:

1. Put a long `OWNER_PASSWORD` (12+ characters), `PUBLIC_URL` and
   `TRUSTED_PROXY=1` in `.env`, and remove `ADMIN_EMAILS`, `CF_ACCESS_TEAM`,
   `CF_ACCESS_AUDS` and `DEV_ADMIN_EMAIL` (they are ignored now). Then:
   ```bash
   docker compose up -d
   ```
2. Open the site, go to Settings → Manage locations and sign in with the password.
3. In Cloudflare Zero Trust → Access → Applications, delete the two Snow Watch
   applications (the whole site, and the `admin` / `api/admin` paths). Until you
   do, Access still asks visitors to log in.
4. Read the display terms of avalanche.org and Avalanche Canada again, now that
   the ratings are public (Snow Watch shows them exactly as published, hides
   them once expired, and links to the center).

Push subscriptions made before 1.0 keep working.
