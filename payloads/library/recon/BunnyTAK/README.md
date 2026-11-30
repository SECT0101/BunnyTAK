# BunnyTAK

<p align="center"><img src="../../../../docs/logo.png" width="260" alt="BunnyTAK Mark II Edition"></p>

The **Hak5 Bash Bunny Mark II** on **TAK** (ATAK, WinTAK, iTAK, WebTAK, CloudTAK) as a sensor riding on the computer it is plugged into, with its Bluetooth LE radio watching for trackers, surveillance devices and drones.

Plug the Bunny into a laptop or MDT that shares its internet with it, and BunnyTAK:

- **puts the Bunny on the TAK map** as a sensor marker, with the USB host, uplink and Bluetooth counts in its remarks, and GeoChat both ways;
- **listens on Bluetooth LE** (passive: it never transmits) for **tracker tags** (AirTag and other Find My accessories, Tile, Samsung SmartTag, Google Find My Device tags) and alerts when one **follows you** across places; for **Flock Safety** cameras and batteries and **Axon** body cams; and for **watched devices** of yours that go missing or arrive;
- sends **drones heard on Bluetooth Remote ID** to TAK as drone and operator markers;
- **logs Bluetooth offline on switch 2** (a power bank is enough) and sends those alerts the next time it runs online.

> Use BunnyTAK only where you are authorized to monitor. It is a community payload and is not supported by Hak5.

## Features

| Feature | What it does |
|---|---|
| **Sensor on TAK** | Every `SA_INTERVAL` seconds (default 30) a CoT marker (`a-f-G-E-S`, or the type in `COT_TYPE`) with team and role. Its remarks show the USB mode and host, the uplink, public IP, Bluetooth counts and the location source. If reports stop, the marker goes stale. |
| **GeoChat** | Send to All Chat Rooms or a direct message from the web console, and read incoming chat. You can direct-message any friendly contact on the map (team members, CloudTAK, sensors and other devices) and anyone who has messaged the Bunny, even when their position is stale; every incoming message has a **Reply** link (or click the sender's name), and **×** deletes a message (**Clear chat** deletes them all, on the Bunny only). Anyone can direct-message the Bunny `status`, `where`, `ble`, `alerts` or `help` for a reply (`CHAT_COMMANDS_FROM` limits who). |
| **Tracker watch** | The same detections as PagerTAK: Apple Find My (type 0x12), Tile (0xFEED / 0xFEEC), SmartTag (0xFD5A), Google Find My Device (0xFEAA frame 0x40/0x41). **Following**: the same tag heard for `FOLLOW_MIN_SEC` at `FOLLOW_MIN_PLACES` places at least `FOLLOW_MIN_DIST` m apart is a **critical** alert. `TRACKER_ANY` also alerts on any tag nearby. |
| **Flock Safety and Axon** | Flock (company 0x09C8, `Flock` / `Penguin` / `FS Ext Battery` names, OUI b4:1e:52) and Axon (OUIs 00:25:DF, 00:58:28, 00:C0:D4, 84:70:03) devices nearby are a warning. |
| **Watched BLE devices** | In the Bluetooth tab, name a device and **Watch** it: an alert when it goes **missing** (not heard for `BLE_MISSING_SEC`), when it **arrives**, or both. **Ignore** keeps your own tags out of tracker alerts. Watch fixed tags and beacons: phones change their Bluetooth address often. |
| **Drone Remote ID** | Bluetooth 4 broadcast Remote ID (ASTM F3411, service data 0xFFFA): the drone as `a-u-A-M-H-Q` (rotary / VTOL), `a-u-A-M-F-Q` (fixed-wing) or `a-u-A`, updated about every 3 s, plus the operator / home point as `a-u-G-E-S-E`. A new drone is an alert. Remote ID is never masked. The Bunny has no Wi-Fi, so drones that broadcast Remote ID on Wi-Fi only (DJI and most others) are not heard. |
| **Alerts** | A marker next to the Bunny and a line to All Chat Rooms (or `ALERT_TO`), an LED flash, and a line in `loot/BunnyTAK/alerts.log` on the drive. Per-type on/off, the lowest level for a marker and for chat, and quiet hours: the same alert settings as every SECT0101 TAK payload. If TAK can't be reached, alerts and chat are **queued** and sent when it's back. |
| **Offline log (switch 2)** | No TAK connection: Bluetooth watch and alerts only, written to the drive and queued. The LED shows **blue slow** while it logs. The next run on switch 1 sends them, marked with the time they happened. |
| **Privacy** | `ID_MAC` and `ID_BTNAME`: `show`, `partial` or `hide` for what goes to TAK (markers, chat, survey). The loot logs on the drive keep full detail. |
| **Bluetooth survey data package** | Devices heard, trackers, drones and alerts, as a TAK data package with a survey marker. Send it to everyone or one contact, upload it to the server's data packages only, or download it. A copy goes to `loot/BunnyTAK/`. |
| **TAK setup like ATAK** | A connection package (.zip), certificates (client and truststore, each with its own password), or enrollment with a TAK username and password. TLS with Python's ssl module, or the Bunny's own `openssl` (`TLS_ENGINE`). Warns `CERT_WARN_DAYS` (30) days before the client certificate expires. |
| **Clock** | The Bunny has no clock battery. BunnyTAK keeps the last good time on flash and sets the clock from the TAK Server (or the web) before TLS, so certificates check and CoT times are right. |
| **Web console** | Status, Map (USGS or OpenStreetMap, offline USGS tiles, drones, TAK users and an **Other items** list with an affiliation filter; click a row to center on it), Chat, Alerts, Bluetooth, Settings and Setup (with **Port check**: the USB network, routes, DNS, DHCP and the TAK Server port in one report, and the **log from before the last restart**) on port **8484**, on every interface: open `http://172.16.64.1:8484` on the computer the Bunny is plugged into. Password protected. |
## Screenshots

Web console, with demo data.

| Status | Bluetooth |
|---|---|
| <img src="../../../../docs/web-status.jpg" width="420" alt="Status tab: TAK connected, the USB host and uplink, and the marker remarks (demo data)"> | <img src="../../../../docs/web-bluetooth.jpg" width="420" alt="Bluetooth tab: a Remote ID drone and tracker tags (demo data)"> |
| **Map** | **Alerts** |
| <img src="../../../../docs/web-map.jpg" width="420" alt="Map tab: the offline USGS The National Map, TAK users and the Other items list (demo data)"> | <img src="../../../../docs/web-alerts.jpg" width="420" alt="Alerts tab (demo data)"> |
| **Chat** | **Setup** |
| <img src="../../../../docs/web-chat.jpg" width="420" alt="Chat tab: Reply, delete and Clear chat (demo data)"> | <img src="../../../../docs/web-setup.jpg" width="420" alt="Setup tab: TAK Server connection, Port check, location and hostname (demo data)"> |

## Setup

In **arming mode** (switch 3) the Bunny shows up as a USB drive. The Mark II runs payloads only from its internal storage, so **take the microSD card out** before you plug it in for arming mode (with a card in, the drive you see is the card).

1. Copy **`payload.txt`** and the **`bunnytak`** folder into `payloads/switch1/`. For the offline log, copy them into `payloads/switch2/` too.
2. Make a folder named **`bunnytak`** at the top of the drive and copy into it:
   - your **TAK connection package** (the `.zip` from your TAK admin), or the client and truststore `.p12` files;
   - optionally a **`default.cfg`** with just the settings to change, for example:
     ```
     CALLSIGN: BUNNY-1
     MY_ATAK: your-ATAK-callsign
     ```
3. Eject, slide the switch to **1**, and plug the Bunny into the computer. Share that computer's internet with the Bunny (below).

BunnyTAK takes in the connection package and the `default.cfg` and removes them from the drive (certificates are kept on the Bunny's internal flash, never on the drive). The first web console password is left in `bunnytak/web-password.txt` on the drive. Change it in **Setup**, then delete that file.

You can also do all of it in the web console: **Setup > TAK Server connection**.

## Getting online

The Bunny reaches TAK through the computer it is plugged into, which shares its internet with the Bunny's USB network adapter (Hak5: *Getting the Bash Bunny Online*):

- **Windows** (`RNDIS_ETHERNET`): *Network Connections* (`ncpa.cpl`) > your internet adapter > *Properties > Sharing* > allow sharing with the Bunny's adapter (*USB Ethernet/RNDIS Gadget*). Then give that adapter the static address **172.16.64.64**, mask 255.255.255.0.
  Each Bunny can show up as a new adapter, and Windows shares with only one at a time. If sharing is on and the address is set but the Bunny still has no internet (the console's **Test connection** fails at DNS), restart the sharing service in PowerShell as administrator: `Restart-Service SharedAccess`.
- **Linux** (`ECM_ETHERNET`): Hak5's `bunny-connecter.sh`, or NAT from `usb0` to your uplink with the Bunny's adapter at 172.16.64.64.
- **macOS**: *Internet Sharing* to the Bunny's adapter.

`NET_MODE` picks `auto` (the firmware's `AUTO_ETHERNET`), `rndis` or `ecm`. BunnyTAK routes through `HOST_GW` (172.16.64.64). Without internet BunnyTAK still runs: alerts queue, and the web console still answers from the computer.

### On a router's USB port

The Bunny can also run from a router's USB port, as one more device on your LAN. The router has to put the Bunny's USB network into its LAN bridge. [`router/bunnytak-router-setup.sh`](router/bunnytak-router-setup.sh) (also attached to each release) does that in one run as root:

```
sh bunnytak-router-setup.sh
```

- **OpenWrt 21.02 and newer** (GL.iNet and Turris builds too): installs the USB network drivers with `apk` or `opkg`, and adds a hotplug rule that puts a Bunny into the LAN bridge whenever one is plugged in, whatever name it gets (`eth2`, `usb0` ...).
- **Linux with a LAN bridge** (a Raspberry Pi, for example): a udev rule does the same.
- Only a Bash Bunny is bridged (matched by the address its USB network shows on the router, `00:11:22:33:44:55` on every Bash Bunny), so a phone sharing its internet over USB is left alone. The bridge keeps its own address.
- `sh bunnytak-router-setup.sh status` shows what is set up and whether a Bunny is plugged in; `remove` undoes it.

Stock routers without OpenWrt can't do this; use a laptop or an OpenWrt router.

At boot on switch 1, BunnyTAK asks for an address by DHCP and sends its `HOSTNAME` (default `bunnytak`):

- **A router answers:** the Bunny takes a LAN address, uses the router for internet and DNS, and keeps 172.16.64.1 as well. Its own DHCP server stays off, so it never hands out addresses on your LAN. Open `http://bunnytak:8484` (if your router puts DHCP names in its DNS) or the LAN address from the router's DHCP list.
- **Nothing answers (a laptop):** after about 15 seconds the Bunny turns its DHCP server back on and works as before.
- **More than one Bunny on a LAN:** every Bash Bunny comes with the same network address (MAC), so before it asks, BunnyTAK gives the Bunny its own, made from its hostname (it starts `02:` and is the same on every boot). Give each Bunny its own `HOSTNAME` and each gets its own LAN address. The Bunny's own system name (Hak5's default is `bunny` on every Bunny) is set to `HOSTNAME` too, because some routers name a device from what it announces on the LAN.

Change the hostname in **Setup > 3. Bunny**. It takes effect at the next boot. Set `NET_DHCP` to `off` to skip DHCP. In `auto` mode the USB link can switch from ECM to RNDIS about 25 seconds after boot; the Bunny then asks the router again. Every DHCP step is logged to `/root/bunnytak/logs/dhcp.log` and shown in the console log.

## Location

The Bunny has no GPS. In **auto** mode the first of these that works is used (`LOC_MODE` makes one the primary, the rest stay as fallback):

1. **My ATAK**: your phone's position from the TAK Server (`MY_ATAK`, positions newer than `ANCHOR_MAX_AGE`). This is a live position, and the one tracker *following* needs.
2. A **saved site** (Setup > Location, or the map).
3. A **manual** lat/lon (or click the web map).
4. **Public IP** geolocation (city level, 25 km CE).

## LED

The same states as every SECT0101 TAK payload (`LED: 0` keeps it dark):

| LED | Meaning |
|---|---|
| Magenta solid | Starting |
| Red slow | Setup needed: no server or certificate |
| Yellow double | Connecting to TAK, or retrying |
| Green solid | On TAK, live position (your ATAK) |
| Green double | On TAK, no live position (site, manual, IP) |
| Magenta slow | Unread chat (until you open Chat in the web console) |
| Cyan inverse (60 s) | Warning alert |
| Red fast (60 s) | Critical alert |
| Blue slow | Switch 2: offline Bluetooth log |

## Settings

Every setting is in `/root/bunnytak/default.cfg` (`KEY: value`), in the web console under **Settings**, or in a `default.cfg` dropped in `bunnytak/` on the drive.

| Key | Default | |
|---|---|---|
| `TAK_HOST` / `TAK_PROTO` / `TAK_PORT` | `takserver.example.com` / `tls` / `8089` | placeholder, set by the connection package |
| `TLS_ENGINE` | `auto` | `python` (ssl module), `openssl` (the Bunny's openssl command), or `auto` |
| `TAK_VERIFY_HOST` | `0` | `1` = also check the server name against its certificate |
| `CLIENT_PASSWORD` / `CA_PASSWORD` | `atakatak` | client certificate and truststore passwords (set for you when you import) |
| `API_PORT` / `ENROLL_PORT` | `8443` / `8446` | |
| `CALLSIGN` | `BUNNY-1` | name on the map |
| `TEAM` / `ROLE` / `COT_TYPE` | `Cyan` / `Team Member` / `a-f-G-E-S` | |
| `CHAT_COMMANDS` / `CHAT_COMMANDS_FROM` | `1` / | answer `status`, `where`, `ble`, `alerts`, `help`; blank = anyone, or a comma list of callsigns |
| `SA_INTERVAL` | `30` | seconds between reports |
| `LOC_MODE` | `auto` | `auto`, `atak`, `site`, `manual` or `ip` |
| `MY_ATAK` / `ANCHOR_MAX_AGE` | | your ATAK callsign / `1800` s |
| `SITE`, `MANUAL_LAT`, `MANUAL_LON`, `IPGEO` | | |
| `IPGEO_URL` | `https://ipinfo.io/json` | where `ip` location comes from |
| `NET_MODE` | `auto` | `auto`, `rndis` (Windows), `ecm` (Linux / macOS) |
| `OFFLINE_SWITCH` | `switch2` | the switch position that logs offline |
| `HOSTNAME` | `bunnytak` | the name sent to a router's DHCP; letters, digits and `-` (next boot) |
| `NET_DHCP` | `auto` | `auto` takes a LAN address from a router by DHCP, `off` skips it |
| `HOST_GW` / `DNS` | `172.16.64.64` / `8.8.8.8` | DNS only when the Bunny has none |
| `CLOCK_SYNC` | `1` | set the clock before TLS |
| `BLE` / `BLE_RSSI_MIN` | `1` / `-100` | Bluetooth listening, weakest signal kept |
| `TRACKERS` / `TRACKER_ANY` / `TRACKER_FOLLOW` | `1` / `0` / `1` | |
| `FOLLOW_MIN_SEC` / `FOLLOW_MIN_PLACES` / `FOLLOW_MIN_DIST` | `600` / `3` / `200` | following rule (seconds / places / meters) |
| `FLOCK_AXON` | `1` | |
| `BLE_WATCH` / `BLE_MISSING_SEC` | `1` / `300` | watched devices |
| `REMOTE_ID` | `1` | Bluetooth Remote ID drones |
| `BLE_LOG` | `1` | devices heard to `loot/BunnyTAK/ble-YYYYMMDD.csv` (once an hour per device) |
| `ALERTS_ON` | all types | `tracker,following,surveillance,watched,drone,uplink,cert` |
| `ALERT_MARKER` / `ALERT_CHAT` | `1` / `1` | send alerts as map markers / chat lines at all |
| `MARKER_MIN_LEVEL` / `CHAT_MIN_LEVEL` | `warning` / `info` | lowest level that gets a map marker / chat line |
| `QUIET_HOURS` / `QUIET_CRITICAL` | / `1` | e.g. `22-06`; critical alerts still go out |
| `ALERT_TO` | | blank = All Chat Rooms, or one callsign |
| `ALERT_STALE_HOURS` | `12` | how long alert markers stay on the map |
| `UPLINK_WATCH` / `UPLINK_GRACE` | `1` / `120` | warning alert when TAK has been unreachable this many seconds |
| `CERT_WARN_DAYS` | `30` | |
| `ID_MAC` / `ID_BTNAME` | `show` | `show`, `partial` or `hide` |
| `MAP_SOURCE` / `TILE_CACHE_MB` / `TILE_MAX_DOWNLOAD` | `usgs_topo` / `300` / `20000` | web map, its tile cache, and the most tiles one *Save this area offline* fetches |
| `WEB` / `WEB_PORT` / `WEB_BIND` | `1` / `8484` / `0.0.0.0` | web console on / port / address (all interfaces) |
| `LED` | `1` | `0` = keep the LED dark |

## Files

| Path | |
|---|---|
| `/root/bunnytak/default.cfg` | settings |
| `/root/bunnytak/certs/` | TAK certificates (internal flash only) |
| `/root/bunnytak/devices.json` | your names, watched and ignored BLE devices |
| `/root/bunnytak/sites.txt` | saved sites: `name\|lat\|lon` |
| `/root/bunnytak/logs/` | `bunnytak.log` (also in the web console), `log-before-restart.txt` (the previous run's, also in the web console), `console.log`, `dhcp.log` and `port-check.txt` |
| `/root/bunnytak/app/` | the service and web page, copied from the payload folder on every run |
| `loot/BunnyTAK/` (drive) | `alerts.log`, `ble-YYYYMMDD.csv`, `drones.log`, survey data packages |
| `bunnytak/` (drive) | drop folder: connection package, `.p12` / `.pem`, `default.cfg`; `web-password.txt` |

## Requirements

- Bash Bunny **Mark II** (the BLE radio), firmware 1.7. Python 2.7 and `openssl` are in the firmware; nothing to install.
- Or the first **Bash Bunny (Mark I)**, firmware 1.6: it has no Bluetooth radio, so BunnyTAK runs without the Bluetooth features (see below).
- A TAK Server and a client certificate (or enroll with a TAK username).
- A computer that shares its internet with the Bunny, or a router's USB port, for switch 1.

## Bash Bunny Mark I

BunnyTAK finds out which Bunny it is on by itself: the Mark II's Bluetooth radio is on `/dev/ttyS1`, and the Mark I has none. On a Mark I it reports as "Bash Bunny Mark I" on TAK, the console shows **No Bluetooth (Mark I)**, and the tracker, Flock / Axon, watched device, Remote ID and survey features are off. The TAK marker, GeoChat and chat commands, alerts, location, the web console and the router DHCP all work. The Mark I has no microSD slot, so the arming-mode note about the card doesn't apply. Switch 2 (the offline Bluetooth log) has nothing to log on a Mark I: set `OFFLINE_SWITCH` to `none` to run switch 2 online too.

## Notes

- **Passive Bluetooth only.** The radio is in observer mode (`AT+ROLE=2`, the same as Hak5's `WAIT_FOR_PRESENT`); nothing is transmitted.
- **Offline times.** On a power bank the Bunny starts from the last time it saved, so offline log times can be behind by however long it was switched off.
- Alert markers sent from the offline queue keep the stale time they were made with, so markers older than `ALERT_STALE_HOURS` arrive already stale. The chat line always carries the time.

## Credits

Tracker signatures as in PagerTAK (Flock-You by colonelpanichacks; Axon OUIs as credited in BluePine by cncartist). Remote ID message format from ASTM F3411-22a and the opendroneid core-c reference. Bluetooth module setup from Hak5's `WAIT_FOR_PRESENT` extension. Leaflet (BSD-2-Clause) for the web map. USGS map tiles are from The National Map.
