# Changelog

BunnyTAK versions (the payload in `payloads/library/recon/BunnyTAK`). Newest first.

## 1.0.1
- Chat: delete one message (×) or clear the whole chat (**Clear chat**), and click a sender's name to direct-message them. Sender names and Reply links are easier to read.
- Map: **Contacts** (TAK users, in their team colour) and an **Other items** list with a name filter and Friendly / Hostile / Neutral / Unknown, each with a tick box on the map. Click a row to center the map on it. The Bunny's own label no longer covers your ATAK's when they share a spot.
- Setup: **Port check** puts the USB network, routes, DNS, ARP, the router DHCP, name lookups and whether the TAK Server's port answers in one report (also saved to `logs/port-check.txt`). The Log card shows the **log from before the last restart** (`logs/log-before-restart.txt`).
- README: on Windows, `Restart-Service SharedAccess` when sharing is on but the Bunny has no internet.

## 1.0.0
- First release for the Bash Bunny Mark II (firmware 1.7): `payload.txt` plus a Python 2.7 service and web console in `bunnytak/`. Also runs on the first Bash Bunny (Mark I, firmware 1.6): BunnyTAK sees there is no Bluetooth radio, reports as "Bash Bunny Mark I", shows **No Bluetooth (Mark I)** and runs everything except the Bluetooth features.
- Sensor on TAK: a position and status marker (`a-f-G-E-S`) every 30 s with team and role, plus GeoChat send and receive. Chat commands `status`, `where`, `ble`, `alerts` and `help`.
- Direct messages to any friendly contact (not only team members, so CloudTAK users and sensors too) and to anyone who has messaged the Bunny, with a Reply link on incoming chat.
- Passive Bluetooth LE on the Bunny's radio (observer mode):
  - Tracker watch with the same signatures as PagerTAK, and a critical *following* alert.
  - Flock Safety and Axon devices.
  - Watched devices: missing, arrived, or both; ignore list.
  - Bluetooth 4 Remote ID drones and operators as TAK markers.
- Alerts: markers, chat (or `ALERT_TO`), LED, drive log; per-type, levels, quiet hours; queued while TAK is down.
- Switch 2: offline Bluetooth log (LED blue slow), sent with its times on the next online run.
- Privacy switches for MACs and Bluetooth names in what goes to TAK.
- Bluetooth survey data package (send, upload or download).
- TAK setup like ATAK: connection package, certificates with their own passwords, or enrollment; Python or openssl TLS; certificate expiry warning; clock set before TLS.
- Arming-mode setup: drop the connection package and a `default.cfg` in `bunnytak/` on the drive. Both are imported and then deleted from the drive.
- Same LED states as every SECT0101 TAK payload (starting, setup needed, connecting, on TAK with or without a live position, unread chat, warning, critical, offline log).
- On a router's USB port: a LAN address by DHCP with the `HOSTNAME` setting (default `bunnytak`, editable in **Setup > 3. Bunny**), so the web console opens by name on networks whose router registers names. It keeps 172.16.64.1 for a laptop, never answers DHCP on a router's LAN, asks again when the USB link switches from ECM to RNDIS, and logs every step to `logs/dhcp.log`. `NET_DHCP` (`auto` / `off`).
- More than one Bunny on a LAN: every Bash Bunny ships with the same network address (MAC) and the name `bunny`, so BunnyTAK gives each Bunny its own MAC and system name, made from its `HOSTNAME`.
- `router/bunnytak-router-setup.sh`: one run as root on an OpenWrt router (21.02 and newer, `apk` or `opkg`) or a Linux box with a LAN bridge puts any Bash Bunny plugged into its USB port into the LAN bridge. It matches only a Bash Bunny, keeps the bridge's own address, and has `status` and `remove`. Attached to each release.
- Web console on port 8484 on every interface, with an offline map.
