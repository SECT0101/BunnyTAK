# BunnyTAK – TAK payload for the Hak5 [Bash Bunny Mark II](https://hak5.org/products/bash-bunny)

<p align="center"><img src="docs/logo.png" width="260" alt="BunnyTAK Mark II Edition: the Bash Bunny in a Kevlar helmet painted like his hat with Bash Bunny Mark IIs in the band, night vision, a WiFi Pineapple Pager on his plate carrier and a breaching sledge"></p>

[![Buy Me a Coffee](https://img.shields.io/badge/Buy_me_a_coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://www.buymeacoffee.com/sect0101)

A community payload that connects the **Hak5 Bash Bunny Mark II** (and the first Bash Bunny, without Bluetooth) to the **TAK** ecosystem (ATAK, WinTAK, iTAK, WebTAK, CloudTAK) over Cursor-on-Target. The Bunny becomes a sensor on the TAK map riding on the computer it is plugged into, and its Bluetooth LE radio watches for tracker tags, surveillance devices, your watched devices and Remote ID drones.

**BunnyTAK is written in Bash + Python 2.7 for the Bash Bunny Mark II (firmware 1.7). It is a community payload and is not supported or guaranteed by Hak5.** See [Legal](#legal).

Also see [PlunderTAK](https://github.com/SECT0101/PlunderTAK) for the Plunder Bug, [CoconutTAK](https://github.com/SECT0101/CoconutTAK) for the WiFi Coconut, [SquirrelTAK](https://github.com/SECT0101/SquirrelTAK) for the Packet Squirrel, [TurtleTAK](https://github.com/SECT0101/TurtleTAK) for the LAN Turtle, [SharkTAKDisplay](https://github.com/SECT0101/SharkTAKDisplay) for the Shark Jack Display, [PineappleTAK](https://github.com/SECT0101/PineappleTAK-MK7) for the WiFi Pineapple and [PagerTAK](https://github.com/SECT0101/PagerTAK) for the WiFi Pineapple Pager. All projects: [tak5.org](https://tak5.org).

---

## On the TAK map

<p align="center"><img src="docs/atak-bunny.jpg" width="49%" alt="ATAK: BUNNY-1 with a Remote ID drone, tracker and camera alert markers, and the alerts in GeoChat (demo data)"> <img src="docs/wintak-bunny.jpg" width="49%" alt="WinTAK: BUNNY-1 with the same markers and the alerts in chat (demo data)"></p>

ATAK (left) and WinTAK (right): BUNNY-1 as a sensor marker, a Remote ID drone, the tracker and camera alert markers next to it, and the same alerts in GeoChat. Real ATAK and WinTAK with demo data.

## Web console

<p align="center"><img src="docs/web-map.jpg" width="49%" alt="BunnyTAK web console Map tab: the offline USGS The National Map, TAK users and the Other items list (demo data)"> <img src="docs/web-bluetooth.jpg" width="49%" alt="BunnyTAK web console Bluetooth tab: a Remote ID drone and tracker tags (demo data)"></p>

## Payload

| Payload | Device | Version | Description |
|---|---|---|---|
| [BunnyTAK](payloads/library/recon/BunnyTAK/) | Bash Bunny Mark II (Mark I without Bluetooth) | 1.0.1 | The Bunny on TAK as a sensor on its USB host or on a router's LAN: position and status reports and GeoChat; passive Bluetooth LE tracker / counter-surveillance watch (Find My, Tile, SmartTag, Google Find My, Flock Safety, Axon) with a *following* alert; watched BLE devices (missing / arrived); Bluetooth Remote ID drones as TAK markers; alerts with per-type settings and quiet hours; privacy switches; a Bluetooth survey data package; an offline Bluetooth log on switch 2 that is sent later; TAK setup like ATAK (connection package, certificates with their own passwords, or enrollment); a LAN address by DHCP with your hostname when it runs from a router's USB port; and a web console on port 8484 with an offline map. |

## Repository layout

```
payloads/
└── library/
    └── recon/
        └── BunnyTAK/
            ├── payload.txt         # Bash Bunny payload: switch position, USB Ethernet, route, starts the service
            ├── README.md           # setup, features, getting online, location, LED, settings, files
            ├── router/
            │   └── bunnytak-router-setup.sh  # run once on an OpenWrt router or Linux box: the Bunny joins its LAN
            └── bunnytak/
                ├── bunnytak.py     # the service (Python 2.7 / 3): TAK link, alerts, location, web console
                ├── bunny_ble.py    # the Bunny's BLE radio: frames, tracker signatures, Remote ID
                ├── index.html      # web console
                └── static/         # Leaflet (web map)
docs/
├── logo.png                        # BunnyTAK Mark II Edition
├── web-*.jpg                       # web console screenshots (demo data)
├── atak-bunny.jpg                  # what ATAK users see (demo data)
└── wintak-bunny.jpg                # what WinTAK users see (demo data)
.github/
├── FUNDING.yml                     # Buy Me a Coffee (Sponsor button)
└── workflows/                      # shellcheck + Python checks on every push; the payload zip on every release
```

Your settings and certificates live on the Bunny under `/root/bunnytak/`, outside the payload, so updating the payload never touches them.

## Requirements

- Bash Bunny Mark II, firmware 1.7 (Python 2.7, openssl and the BLE radio are built in). The first Bash Bunny (Mark I, firmware 1.6) runs everything except the Bluetooth features.
- A TAK Server, plus a client certificate for TLS (or enroll with a TAK username)
- A computer that shares its internet with the Bunny, or a router's USB port (switch 1)

## Legal

Use this payload only where you are authorized to monitor. You are responsible for complying with all applicable laws and policies. This project is not affiliated with or endorsed by Hak5 or the TAK Product Center.

## License

[GPL-3.0](LICENSE). Leaflet is bundled under BSD-2-Clause; see [THIRD-PARTY-LICENSES.txt](THIRD-PARTY-LICENSES.txt).
