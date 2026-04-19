# Raspberry Pi 4 — Operations Notes

## Hardware / OS
- Model: Raspberry Pi 4 (BCM2711, aarch64)
- Distro: DietPi on Debian 12 (bookworm)
- Kernel: 6.12.25+rpt-rpi-v8
- WiFi chip: BCM4345/6 (`brcmfmac` driver, firmware 7.45.265 dated Aug 2023)
- SSH server: **Dropbear v2022.83** (NOT OpenSSH — affects auth/log paths)
- Hostname: `DietPi`
- Local user: `root` only (no `dietpi` user configured for login)
- Power state: `vcgencmd get_throttled = 0x50005` (under-voltage history present — PSU marginal)

## Network Identity
| Path        | Address           | Iface         | Notes                              |
|-------------|-------------------|---------------|------------------------------------|
| Tailscale   | `100.85.125.15`   | `tailscale0`  | Tailnet name `dietpi`, owner `jerry.x0930@` |
| Ethernet    | `192.168.2.2/24`  | `eth0`        | Was up; user unplugged             |
| WiFi        | `172.17.21.171/22`| `wlan0`       | Y Combinator AP, 5 GHz, -51 dBm    |
| USB-C gadget| `10.55.0.1/30`    | `usb0`        | Pi side; Mac gets `10.55.0.2`      |

## SSH Access (from this Mac)

`~/.ssh/config` aliases:

```
Host pi
    HostName 100.85.125.15
    User root
    IdentityFile ~/.ssh/id_ed25519_pi
    IdentitiesOnly yes

Host pi-usbc
    HostName 10.55.0.1
    User root
    IdentityFile ~/.ssh/id_ed25519_pi
    IdentitiesOnly yes
    StrictHostKeyChecking accept-new
```

- Dedicated key: `~/.ssh/id_ed25519_pi` (no passphrase, this Pi only).
- Pubkey installed at `/root/.ssh/authorized_keys` on Pi.
- Default user `root` password is on file with user; not stored here.

Primary command going forward: `ssh pi` (over Tailscale on WiFi).

## USB-C Gadget Mode (configured)

Pi 4 USB-C set to peripheral / Ethernet gadget. Plug USB-C from Mac → Mac sees a new `enX` interface, gets DHCP `10.55.0.2`, can `ssh root@10.55.0.1`.

Files edited on Pi:
- `/boot/firmware/config.txt` — appended:
  ```
  # USB gadget mode (added by claude)
  dtoverlay=dwc2,dr_mode=peripheral
  ```
- `/boot/firmware/cmdline.txt` — inserted `modules-load=dwc2,g_ether` after `rootwait` (must remain single line).
- Backups: `/boot/firmware/{config,cmdline}.txt.bak.1776585158`.

Network for gadget:
- `/etc/network/interfaces.d/usb0`:
  ```
  allow-hotplug usb0
  iface usb0 inet static
    address 10.55.0.1
    netmask 255.255.255.252
    post-up /usr/sbin/dnsmasq --interface=usb0 --bind-interfaces --port=0 \
      --dhcp-range=10.55.0.2,10.55.0.2,255.255.255.252,12h \
      --dhcp-option=3 --dhcp-option=6 \
      --pid-file=/run/dnsmasq-usb0.pid --leasefile-ro --no-hosts
    post-down sh -c "kill $(cat /run/dnsmasq-usb0.pid 2>/dev/null) 2>/dev/null || true"
  ```
- Packages installed: `avahi-daemon`, `dnsmasq-base`.
- mDNS hostname: `dietpi.local`.

**Cable warning:** Many USB-C cables are power-only. First test cable failed; data cable (Thunderbolt / iPhone 15+) worked. Mac iface name was `en12` after replug.

## WiFi Setup

`/etc/wpa_supplicant/wpa_supplicant.conf`:

```
country=US
sae_pwe=2                 # GLOBAL — must NOT be inside network{} block
ctrl_interface=DIR=/run/wpa_supplicant GROUP=netdev
update_config=1

network={
    ssid=":)"
    scan_ssid=1
    key_mgmt=WPA-PSK
    psk=<hash>
}
network={
    ssid="Y Combinator"
    scan_ssid=1
    key_mgmt=SAE
    sae_password="makesomething"
    ieee80211w=2
}
```

Backup at `wpa_supplicant.conf.bak`.

`/etc/network/interfaces` already has wlan0 stanza using `wpa-conf /etc/wpa_supplicant/wpa_supplicant.conf` and `dhcp` — auto-comes-up at boot.

## Tailscale

- `tailscaled.service` enabled (auto-start on boot).
- State file: `/var/lib/tailscale/tailscaled.state`.
- Prefs: `WantRunning=true`, `LoggedOut=false`.
- Tailscale SSH **not** enabled (Dropbear handles SSH on :22). Enabling would require `tailscale set --ssh --accept-risk=lose-ssh`.

## Gotchas / Lessons Learned

1. **Dropbear ≠ OpenSSH.** No `sshd_config`; configured via `/etc/default/dropbear`. `sshd -T`, `journalctl -u ssh`, `auth.log` all empty/absent.
2. **`sae_pwe` is a GLOBAL wpa_supplicant directive**, not a `network={}` field. Inside the block → `Line N: unknown network field 'sae_pwe'` and entire config fails to parse.
3. **YC AP requires WPA3-SAE H2E** (`[SAE-H2E]` flag in scan results). Needs `sae_pwe=1` or `2`.
4. **Default route stuck on eth0 after cable unplug.** ifupdown does not auto-prune the route on link-down. After unplugging eth0 with wlan0 active, manually:
   ```
   ip route del default via 192.168.2.1 dev eth0
   ip route add default via 172.17.20.1 dev wlan0
   ```
   On a fresh boot with no eth cable, this doesn't happen — wlan0 wins by default.
5. **Pi 4 USB-C is the OTG-capable port.** dwc2 in `dr_mode=peripheral` lets Pi appear as USB ethernet device to Mac. Power input still works in this mode.
6. **`tailscale set --ssh` aborts over SSH** without `--accept-risk=lose-ssh` — it would reroute port 22 to Tailscale-auth and disconnect the active session.
7. **Mac SSH key (`~/.ssh/id_ed25519`) has a passphrase.** With `BatchMode=yes` (which agentic SSH calls need), signing fails silently — verbose log shows `Server accepts key` then `we did not send a packet, disable method`. Solution used: dedicated no-passphrase key.
8. **DietPi sources.list quirk:** `apt update` warns about `rpi4` component not present — harmless, packages still install.

## Useful Commands

```bash
# from Mac
ssh pi                                         # via Tailscale (WiFi)
ssh pi-usbc                                    # via USB-C cable

# inspect Pi network state
ssh pi 'ip -br addr; ip route; tailscale status --self --peers=false'

# reboot Pi safely (Tailscale auto-rejoins)
ssh pi 'systemctl reboot'

# wifi diagnostics on Pi
wpa_cli -i wlan0 status
wpa_cli -i wlan0 scan && sleep 3 && wpa_cli -i wlan0 scan_results
iw reg get
iw wlan0 link

# USB gadget diagnostics
dmesg | grep -iE 'g_ether|dwc2|usb0'
ip -br addr show usb0
```

## Recovery if Boot Breaks

If a future change to `/boot/firmware/config.txt` or `cmdline.txt` prevents boot:
1. Power off Pi, pull SD card, mount on Mac.
2. Restore from backups in `/Volumes/bootfs/*.bak.*`.
3. Reinsert, boot.
