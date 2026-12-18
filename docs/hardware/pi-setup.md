# Raspberry Pi setup (headless)

No keyboard or monitor needed: everything goes over SSH or a web browser.
Covers issue #15.

**Verified 2026-11-19** on a Pi 5 Model B Rev 1.1 running Raspberry Pi OS Lite
64-bit (Debian 13 "trixie"), booting from an SD card (moved to NVMe on
2026-11-28, see below). The first run passed
every health check, and a second run changed nothing.

**Power:** use a 5 V / 5 A USB-C supply (the official 27 W one). On a 3 A
supply the Pi runs, but it limits USB to 600 mA and has less headroom. Our
first boot on a 3 A supply dropped to standby (solid red LED) once.
`vcgencmd get_throttled` should read `0x0`.

A 5 A supply that doesn't speak USB-PD (the van's dedicated 5 V / 5 A
supply, fitted 2026-12-17) still looks like a 3 A one to the Pi. Tell the
bootloader, then reboot:

```bash
sudo rpi-eeprom-config > /tmp/boot.conf
echo PSU_MAX_CURRENT=5000 >> /tmp/boot.conf
sudo rpi-eeprom-config --apply /tmp/boot.conf && sudo reboot
# after the reboot: max_current 5000, usb_max_current_enable 1
od -An -tu4 --endian=big /proc/device-tree/chosen/power/max_current
od -An -tu4 --endian=big /proc/device-tree/chosen/power/usb_max_current_enable
```

Only do this when the supply really delivers 5 A. With it set, the Pi lets
USB devices draw 1.6 A and trusts the supply for the rest.

**RTC battery** (fitted 2026-12-17): the official Pi RTC battery, a
rechargeable Li-Mn cell, on the J5 connector. It keeps the Pi 5's clock
through a power cut, so the clock is right from the first second of boot.
fake-hwclock and the forward-only restore (Decision #53) stay as the
fallback. The battery is trickle-charged by this line in
`/boot/firmware/config.txt`, which the bootstrap does not write:

```
dtparam=rtc_bbat_vchg=3000000
```

Only use that line with a rechargeable cell. Never trickle-charge a CR2032.
Check with `vcgencmd pmic_read_adc BATT_V` (about 3.0 V) and
`dmesg | grep rtc` ("setting system clock to" the right UTC time).

## 1. Flash the SD card (on the Mac)

1. Open **Raspberry Pi Imager**.
   - Device: **Raspberry Pi 5**
   - OS: **Raspberry Pi OS (other) → Raspberry Pi OS Lite (64-bit)**
   - Storage: the SD card
2. **Next → Edit settings** (OS customisation):
   - **General:** hostname `bigair-ha`; your username and a password; Wi-Fi set to
     your **home** network for now; time zone and keyboard layout.
   - **Services:** enable SSH, then **Allow public-key authentication only**,
     and paste your public key (`pbcopy < ~/.ssh/id_ed25519.pub` copies it).
     **Check which key is in that box.** Imager pre-fills one it finds
     (here it chose `~/.ssh/id_rsa.pub`), and SSH fails with
     `Permission denied (publickey)` if you then use a different key.
3. Write the card, put it in the Pi, power on, and wait 2–3 minutes.

## 2. First login

```bash
ssh <user>@bigair-ha.local
```

If `bigair-ha.local` doesn't resolve, find the Pi's IP in your router's client
list and use `ssh <user>@<ip>`.

Optional entry in `~/.ssh/config` on the Mac, so plain `ssh bigair-ha` works:

```
Host bigair-ha bigair-ha.local
    HostName bigair-ha.local
    User <user>
    IdentityFile ~/.ssh/<the key Imager used>
    IdentitiesOnly yes
```

### sudo asks for a password (trixie)

On Raspberry Pi OS based on trixie, the user Imager creates needs its
password for `sudo`. The old `pi` user's passwordless sudo is gone. You can
run the bootstrap interactively (`ssh -t`) and type it when asked, or allow
passwordless sudo once. That's reasonable here because SSH accepts only your
key. Run it from the Mac's Terminal:

```bash
ssh -t bigair-ha 'echo "<user> ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/010-<user>-nopasswd >/dev/null \
  && sudo chmod 440 /etc/sudoers.d/010-<user>-nopasswd && sudo visudo -c'
```

It should end with `parsed OK`. Passwordless sudo is also what lets Claude
Code run the bootstrap over SSH.

## 3. Run the bootstrap (on the Pi)

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/weaties/BigAirHomeAssistant.git
cd BigAirHomeAssistant
./deploy/bootstrap.sh
```

What it does, in order (each step is skipped if already done):

1. **Preflight:** confirms a 64-bit OS and the Pi model, and warns if booted
   from the SD card.
2. **Packages:** git, jq, chrony and openssl from Debian; Docker Engine and the
   Compose plugin from Docker's official Debian repository. Adds you to the
   `docker` group.
3. **Docker log rotation** (10 MB × 3 per container) to spare the SD card.
4. **Secrets:** creates `deploy/.env` (mode 600) with freshly generated
   passwords and tokens, and `homeassistant/secrets.yaml`. Nothing is printed.
5. **Starts Mosquitto, Home Assistant and InfluxDB.**
6. **Provisions InfluxDB:** the `van_history` bucket, InfluxQL DBRP mappings for
   both buckets, a read-only token for Grafana and a write token for bigair.
7. **Starts Grafana** with the provisioned datasources and dashboards.
8. **Health checks:** both dashboards present, both datasources healthy,
   Mosquitto answering, Home Assistant up.

**GPS:** set `GPS_BT_MAC` and `GPS_BT_CHANNEL` in `deploy/.env` after pairing
the receiver, and the bootstrap sets up gpsd on the host and checks for a fix
(`docs/hardware/gps-xgps160-trial.md`, step 6). It also points chrony at the
GPS, so the clock stays right offline. Check with `chronyc sources`: `GPS` is
listed, and it becomes the `*` reference when there's no internet. With `GPS_BT_MAC` empty, it
skips GPS. The bigair service isn't started yet; it's a Compose profile that
waits for the M1 services.

## 4. After the bootstrap (in a browser)

| What | URL | First step |
|---|---|---|
| Home Assistant | `http://bigair-ha.local:8123` | Create your account, then **Settings → Devices & services → Add integration → MQTT**, broker `localhost`, port `1883`, username `homeassistant`, password from `grep MQTT_HOMEASSISTANT_PASSWORD deploy/.env` (#19). HA uses host networking, so it's `localhost`, not `mosquitto`. |
| Grafana | `http://bigair-ha.local:3000` | User `admin`; password from `grep GRAFANA_ADMIN_PASSWORD deploy/.env` on the Pi. Check **BigAir** folder → *Engine history* and *MPG map*. They'll be empty until data flows. |
| InfluxDB | `http://bigair-ha.local:8086` | User `admin`; password from `grep INFLUX_ADMIN_PASSWORD deploy/.env`. Rarely needed. |

Then install the **Home Assistant Companion app** on your iPhone and connect it
to `http://bigair-ha.local:8123` while on the same Wi-Fi.

## Updating

```bash
cd ~/BigAirHomeAssistant && git pull && ./deploy/bootstrap.sh
```

## MQTT logins (#19)

Every MQTT client logs in with its own user, and the broker's ACL
(`deploy/mosquitto/acl`) limits it to its own topics, so nothing on the van
Wi-Fi or the tailnet can post a fake fill-up or switch off Athena aboard
(docs/decisions.md Decision #67). The bootstrap generates the passwords into
`deploy/.env` and writes the broker's files to `deploy/volumes/mosquitto/auth/`.

| Login | Client | Gets its password |
|---|---|---|
| `bigair` | fuel service | from Compose, automatically |
| `planner` | trip planner (Pi and the Mac copy) | from Compose; on the Mac, `deploy/mac/setup.sh --copy-keys` |
| `homeassistant` | Home Assistant | by hand, below |
| `dial` | M5 Dial | by hand, below (reflash) |

`MQTT_ALLOW_ANONYMOUS` in `deploy/.env` says whether clients without a login
still connect. A fresh install starts at `false`. An install from before #19
starts at `true`, so nothing breaks while you move clients over:

1. **Back up, then update:** `sudo ./deploy/backup.sh`, then
   `git pull && ./deploy/bootstrap.sh`. bigair and the planner reconnect with
   their logins. The health check lists the clients still connecting
   without one.
2. **Home Assistant:** **Settings → Devices & services → MQTT → ⋮ →
   Reconfigure**: username `homeassistant`, password from
   `grep MQTT_HOMEASSISTANT_PASSWORD deploy/.env`. Check the Van dashboard
   still updates.
3. **M5 Dial:** add `mqtt_username: dial` and `mqtt_password:` (from
   `grep MQTT_DIAL_PASSWORD deploy/.env`) to `esphome/secrets.yaml`, then flash
   it over the air (docs/hardware/m5dial.md). Check it shows live values.
4. **Mac copy (if used):** `deploy/mac/setup.sh --copy-keys`.
5. **Check:** with the Dial powered on, re-run `./deploy/bootstrap.sh`. The
   check reads the broker log, so a client that was off never shows up. When it
   says "No anonymous MQTT clients in the last 24 h", set
   `MQTT_ALLOW_ANONYMOUS=false` in `deploy/.env` and run it once more. The
   broker restarts and refuses anonymous clients.

If something goes dark afterwards, the broker log names who it refused:
`sudo docker compose -f deploy/docker-compose.yml logs mosquitto | grep 'not authorised'`.
The fuel number keeps counting either way. The state file and the WiCAN
don't use MQTT, only the displays and fill-up prompts do. Setting
`MQTT_ALLOW_ANONYMOUS=true` and re-running the bootstrap opens it again.

## The van Wi-Fi (`bigair`)

A router in the van provides SSID **`bigair`** (docs/decisions.md Decision #31). The
Pi keeps both profiles; the bootstrap never touches networking. Save the van
profile **without switching to it** (works even when the router is off):

```bash
sudo nmcli connection add type wifi ifname wlan0 con-name bigair ssid bigair \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk '<password>' \
  connection.autoconnect yes connection.autoconnect-priority 10
nmcli -f NAME,AUTOCONNECT,AUTOCONNECT-PRIORITY connection show
```

Priority 10 makes `bigair` win when both networks are in range at
(re)connect, so everything is on the van network together (WiCAN, LilyGo,
phone). NetworkManager doesn't roam away from a working connection on its
own. To move now: `sudo nmcli connection up bigair`.

The password lives only in NetworkManager on the Pi and in eink-screen's
gitignored `config.h`. Never put it in this repo, which is public.

## Tailscale (remote access)

Set `TAILSCALE_ENABLE=true` in `deploy/.env` and run the bootstrap. It
installs Tailscale and, without `TAILSCALE_AUTHKEY`, prints the command to
log in:

```bash
sudo tailscale up --ssh --accept-dns=false --hostname bigair-ha   # opens a login URL
```

MagicDNS is off on purpose (Decision #30): Docker's DNS and offline running
must not depend on tailscaled.

## Moving from SD card to SSD

InfluxDB writes constantly and SD cards wear out (docs/decisions.md Decisions #6,
#25 and #51). **Done 2026-11-28:** the Pi now boots from a Micron 2550
256 GB NVMe on a PCIe HAT, and the SD card is removed. The steps below are
the ones that worked. The whole copy took about 6 minutes for 17 GB, and the
fuel state survived (bigair logged `fuel state restored`).

Check first that the drive is seen and empty: `lsblk` should show
`nvme0n1` with no partitions. The Pi 5's default boot order (`BOOT_ORDER=0xf416`,
read right to left: NVMe, then SD, then USB) already tries NVMe first, so no
EEPROM setting changes. A blank NVMe just falls through to the SD card.

Run on the Pi, with the van parked (fuel isn't counted while bigair is down):

```bash
cd ~/BigAirHomeAssistant
sudo docker compose -f deploy/docker-compose.yml down     # down, not stop (see below)
sudo systemctl stop docker.socket docker containerd syncthing@$USER

# Same layout as the SD card: 512 MB FAT boot partition, ext4 root for the rest.
ID=0x$(openssl rand -hex 4)
sudo sfdisk /dev/nvme0n1 <<EOF
label: dos
label-id: $ID
unit: sectors
start=16384, size=1048576, type=c
start=1064960, type=83
EOF
sudo mkfs.vfat -F 32 -n bootfs /dev/nvme0n1p1
sudo mkfs.ext4 -q -L rootfs /dev/nvme0n1p2

# Copy the running system, then point the copy at its own partitions.
sudo mkdir -p /mnt/nvroot
sudo mount /dev/nvme0n1p2 /mnt/nvroot
sudo mkdir -p /mnt/nvroot/boot/firmware
sudo mount /dev/nvme0n1p1 /mnt/nvroot/boot/firmware
sudo rsync -aHAXx --numeric-ids / /mnt/nvroot/
sudo rsync -rtx /boot/firmware/ /mnt/nvroot/boot/firmware/
OLD=$(findmnt -n -o PARTUUID / | cut -d- -f1)
sudo sed -i "s/PARTUUID=$OLD-/PARTUUID=${ID#0x}-/" \
  /mnt/nvroot/etc/fstab /mnt/nvroot/boot/firmware/cmdline.txt
sudo umount /mnt/nvroot/boot/firmware /mnt/nvroot

sudo rpi-eeprom-update -a     # newer bootloader, applied at the reboot
sudo reboot
```

After the reboot, `findmnt /` must show `/dev/nvme0n1p2`. Then run
`./deploy/bootstrap.sh`, which brings the stack back up and runs the health
checks. Once that passes, power off and remove the SD card. Recovery from a
dead SSD is a re-image plus a restore from the Mac's backups (`docs/backup.md`).

**Use `down`, not `stop`.** Every service has `restart: unless-stopped`, and
a container stopped by hand stays stopped across the reboot. On 2026-11-28
`stop` left the whole stack down after the reboot until it was started by
hand. `down` removes the containers, and the bootstrap recreates them.

**PCIe stays at Gen 2** (5 GT/s, the Pi 5 default). Gen 3
(`dtparam=pciex1_gen=3`) is out of spec. Gen 2 is still about 400 MB/s, far
more than InfluxDB at 1 Hz needs.

## Troubleshooting

- **Docker repo fails for your OS codename:** Docker may not publish packages
  for a brand-new Raspberry Pi OS release yet. Check
  `https://download.docker.com/linux/debian/dists/` for the codename in
  `/etc/os-release`.
- **A service won't start:** `cd ~/BigAirHomeAssistant/deploy && sudo docker compose logs <service>`
  (`mosquitto`, `homeassistant`, `influxdb`, `grafana`).
- **Grafana datasource unhealthy:** check that `INFLUX_GRAFANA_TOKEN` is set in
  `deploy/.env`. If it's empty, re-run the bootstrap.

## Letting Claude Code run it

Once `ssh <user>@bigair-ha.local` works from the Mac without a password, Claude
Code can run these steps over SSH from the Mac. It confirms before each step
that changes the Pi.

## Pi supply on the dash Van screen

The dash's Van screen (tap the panel, pick **Van**) can show the Pi's supply
voltage, under-voltage and throttle flags, and uptime. That needs the host
debug feed:

```bash
sudo install -D -m 755 deploy/host/bigair-debug.py /opt/bigair/bigair-debug.py
sudo install -m 644 deploy/host/bigair-debug.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now bigair-debug
# deploy/.env: DISPLAY_DEBUG_FILE=/run/bigair/debug.json (and DISPLAY_REFRESH_SECONDS=20)
docker compose -f deploy/docker-compose.yml up -d display
```

`UNDERVOLT!` means the Pi is under-voltage right now. `(UV,THR since boot)`
means it has been at some point since boot. The van battery voltage comes from
the fuel service (WiCAN `ATRV`). With `DISPLAY_DEBUG_FILE` empty, the Pi rows
show `--`.

## Dash preview in a browser (tailnet)

The bootstrap's Tailscale step runs `tailscale serve` for the keyless dash
preview (Decision #37). From any device on the tailnet, open
`http://bigair-ha.<tailnet>.ts.net:8091/` (the bootstrap prints it). Use the
name: `tailscale serve` routes by hostname, so the bare tailnet IP returns 404.
It isn't reachable from the van LAN.
