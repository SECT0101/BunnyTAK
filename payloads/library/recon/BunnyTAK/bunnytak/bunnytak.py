#!/usr/bin/env python
# -*- coding: utf-8 -*-
# BunnyTAK - core service for the Hak5 Bash Bunny Mark II (copied to /root/bunnytak/app/ and started by
# payload.txt). Puts the Bunny on TAK as a sensor riding on the computer it is plugged into: position and
# status, GeoChat, Bluetooth LE tracker / counter-surveillance watch, watched BLE devices, Bluetooth Remote ID
# drones, alerts and a web console. Ported from TurtleTAK Hub Edition's core, same settings and behavior.
# Python 2.7 (Bash Bunny firmware 1.7) and Python 3, standard library only. TLS with Python's ssl module or
# the Bunny's openssl command. Use only where you are authorized to monitor.
from __future__ import print_function, unicode_literals, division

import base64, binascii, calendar, hashlib, hmac, io, json, math, os, random, re, select, shutil
import socket, ssl, struct, subprocess, sys, threading, time, traceback, uuid, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bunny_ble as BLE                                                    # noqa: E402

PY2 = sys.version_info[0] == 2
if PY2:                                                                    # pragma: no cover (Bunny)
    import urllib2 as _ureq  # novm
    from urllib2 import HTTPError, URLError  # novm
    from urllib import urlencode, unquote  # novm
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer  # novm
    from SocketServer import ThreadingMixIn  # novm
    text_type = unicode                                                    # noqa: F821  # novm
else:
    import urllib.request as _ureq  # novm
    from urllib.error import HTTPError, URLError  # novm
    from urllib.parse import urlencode, unquote  # novm
    from http.server import BaseHTTPRequestHandler, HTTPServer  # novm
    from socketserver import ThreadingMixIn  # novm
    text_type = str  # novm
from xml.sax.saxutils import escape as _xesc                               # noqa: E402

OSE = (OSError, IOError)
VERSION = "1.0.1"
BUILD = ""                       # test builds only; blank for a release
PRODUCT = "BunnyTAK"
BASE = os.environ.get("BT_BASE", "/root/bunnytak")
APP = os.path.join(BASE, "app")
CERTS = os.path.join(BASE, "certs")
LOGS = os.path.join(BASE, "logs")
QUEUE = os.path.join(BASE, "queue.jsonl")
SITES = os.path.join(BASE, "sites.txt")
STATEF = os.path.join(BASE, "state.json")
CFG_FILE = os.path.join(BASE, "default.cfg")
DEVICES_FILE = os.path.join(BASE, "devices.json")
CLOCK_FILE = os.path.join(BASE, "clock")
UDISK = os.environ.get("BT_UDISK", "/root/udisk")
DROP = os.path.join(UDISK, "bunnytak")                  # arming mode: drop default.cfg / certificates here
MODE = os.environ.get("BT_MODE", "online")             # online (switch 1) | offline (switch 2: BLE log only)
USB_MODE = os.environ.get("BT_USB", "")
SERIAL = os.environ.get("BT_SERIAL", "/dev/ttyS1")
# the Mark II's Bluetooth LE radio is on ttyS1; the first Bash Bunny (Mark I) has no radio and no ttyS1
HAS_BLE = os.path.exists(SERIAL)
DEVICE = "Bash Bunny Mark II" if HAS_BLE else "Bash Bunny Mark I"
DRY = os.environ.get("BT_DRY") == "1"                  # tests: log Bunny commands instead of running them


def loot_dir():
    if os.path.isdir(os.path.join(UDISK, "payloads")):
        return os.path.join(UDISK, "loot", "BunnyTAK")
    return os.path.join(BASE, "loot")


# ----------------------------------------------------------------------------------------------
# small Python 2 / 3 helpers
# ----------------------------------------------------------------------------------------------
def mkd(p):
    try:
        os.makedirs(p)
    except OSE:
        pass


def es(e):
    try:
        return text_type(e) or e.__class__.__name__
    except Exception:
        return repr(e)


def read_text(p):
    with io.open(p, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def write_bytes(p, data, mode=0o644):
    tmp = "%s.%d.%d.tmp" % (p, os.getpid(), threading.current_thread().ident)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.rename(tmp, p)


def write_text(p, text, mode=0o644):
    write_bytes(p, text.encode("utf-8"), mode)


def jdump(obj, **kw):
    s = json.dumps(obj, **kw)
    return s.decode("utf-8") if isinstance(s, bytes) else s


def bg(target, *args):
    t = threading.Thread(target=target, args=args, name=getattr(target, "__name__", "bg"))
    t.daemon = True
    t.start()
    return t


def run(cmd, timeout=15, env=None, data=None):
    """-> (returncode, output text). Never raises."""
    if PY2:
        cmd = [a.encode("utf-8") if isinstance(a, text_type) else a for a in cmd]
    try:
        e = dict(os.environ)
        e.update(env or {})
        if PY2:
            e = dict((k.encode("utf-8") if isinstance(k, text_type) else k, v.encode("utf-8") if isinstance(v, text_type) else v)
                     for k, v in e.items())
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE if data is not None else None, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, env=e)
    except OSE as ex:
        return 127, es(ex)
    timer = threading.Timer(timeout, lambda: p.poll() is None and p.kill())
    timer.start()
    try:
        out = p.communicate(data)[0]
    finally:
        timer.cancel()
    return p.returncode, (out or b"").decode("utf-8", "replace")


def nat(s):
    """Native str: Python 2's httplib turns the whole request into unicode (and breaks binary bodies) when
    the URL or a header is unicode."""
    return s.encode("utf-8") if PY2 and isinstance(s, text_type) else s


def mkreq(url, data=None, headers=None, method=None):
    r = _ureq.Request(nat(url), data=data, headers=dict((nat(k), nat(v)) for k, v in (headers or {}).items()))
    if method:
        r.get_method = lambda: nat(method)
    return r


def have(prog):
    for d in os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin").split(":"):
        if os.access(os.path.join(d, prog), os.X_OK):
            return True
    return False


def thread_ident():
    return threading.current_thread().ident


# ----------------------------------------------------------------------------------------------
# settings (default.cfg, "KEY: value") - same names as the other SECT0101 TAK payloads
# ----------------------------------------------------------------------------------------------
DEFAULTS = [
    ("# TAK Server", None),
    ("TAK_HOST", "takserver.example.com"),
    ("TAK_PROTO", "tls"),            # tls (8089, client cert) | tcp (8087/8088) | udp (send only)
    ("TAK_PORT", "8089"),
    ("TAK_VERIFY_HOST", "0"),        # 1 = check the server name against its certificate
    ("TLS_ENGINE", "auto"),          # auto | python | openssl (the Bunny's openssl command)
    ("CLIENT_PASSWORD", "atakatak"), # client certificate (.p12) password - TAK default atakatak
    ("CA_PASSWORD", "atakatak"),     # truststore (.p12) password - can differ from the client one
    ("API_PORT", "8443"),
    ("ENROLL_PORT", "8446"),
    ("CALLSIGN", "BUNNY-1"),
    ("UID", ""),                     # blank = made once
    ("TEAM", "Cyan"),
    ("ROLE", "Team Member"),
    ("COT_TYPE", "a-f-G-E-S"),       # friendly ground equipment sensor
    ("SA_INTERVAL", "30"),           # seconds between position/status reports
    ("# Location", None),
    ("LOC_MODE", "auto"),            # primary source: auto | atak | site | manual | ip (the rest stay as fallback)
    ("SITE", ""),
    ("MANUAL_LAT", ""),
    ("MANUAL_LON", ""),
    ("MY_ATAK", ""),                 # your ATAK callsign, for "anchor to my ATAK"
    ("ANCHOR_MAX_AGE", "1800"),      # seconds your ATAK position stays usable
    ("IPGEO", "1"),
    ("IPGEO_URL", "https://ipinfo.io/json"),
    ("# USB and network", None),
    ("NET_MODE", "auto"),            # auto (RNDIS or ECM) | rndis (Windows) | ecm (Linux / macOS)
    ("OFFLINE_SWITCH", "switch2"),   # switch position that logs Bluetooth offline (switch1 / switch2 / none)
    ("HOSTNAME", "bunnytak"),        # name the Bunny gives a router's DHCP, for http://bunnytak:8484 (next boot)
    ("NET_DHCP", "auto"),            # auto = take an address from a router or host by DHCP, keep 172.16.64.1 | off
    ("HOST_GW", "172.16.64.64"),     # the host's address when it shares its internet (Hak5's setup)
    ("DNS", "8.8.8.8"),              # used only when there is no DNS server
    ("CLOCK_SYNC", "1"),             # set the clock from the TAK Server / web before TLS (no RTC on the Bunny)
    ("# Bluetooth LE", None),
    ("BLE", "1"),                    # passive BLE listening on the Bunny's radio
    ("BLE_RSSI_MIN", "-100"),        # ignore weaker signals (dBm)
    ("TRACKERS", "1"),               # tracker / counter-surveillance watch
    ("TRACKER_ANY", "0"),            # 1 = alert on any tracker tag nearby (0 = only when it follows you)
    ("TRACKER_FOLLOW", "1"),         # alert when the same tag stays with you across places
    ("FOLLOW_MIN_SEC", "600"),
    ("FOLLOW_MIN_PLACES", "3"),
    ("FOLLOW_MIN_DIST", "200"),      # meters between places
    ("FLOCK_AXON", "1"),             # Flock Safety and Axon devices
    ("BLE_WATCH", "1"),              # watched BLE devices (Bluetooth tab)
    ("BLE_MISSING_SEC", "300"),      # a watched device not heard this long = missing
    ("REMOTE_ID", "1"),              # Bluetooth 4 broadcast Remote ID drones to TAK
    ("BLE_LOG", "1"),                # BLE devices heard -> loot/BunnyTAK/ble-YYYYMMDD.csv
    ("# Alerts", None),
    ("ALERTS_ON", "tracker,following,surveillance,watched,drone,uplink,cert"),
    ("ALERT_MARKER", "1"),
    ("MARKER_MIN_LEVEL", "warning"), # info | warning | critical - lowest level that gets a map marker
    ("ALERT_CHAT", "1"),
    ("CHAT_MIN_LEVEL", "info"),      # lowest level that goes to chat
    ("QUIET_HOURS", ""),             # e.g. 22-06: no chat lines or LED flashes then (still logged + marked)
    ("QUIET_CRITICAL", "1"),         # 1 = critical alerts still go out in quiet hours
    ("CERT_WARN_DAYS", "30"),
    ("ALERT_TO", ""),                # blank = All Chat Rooms, or a callsign for a direct chat instead
    ("ALERT_STALE_HOURS", "12"),
    ("UPLINK_WATCH", "1"),
    ("UPLINK_GRACE", "120"),
    ("# Privacy (what goes to TAK; loot logs keep full detail; drone Remote ID is never masked)", None),
    ("ID_MAC", "show"),              # show | partial | hide
    ("ID_BTNAME", "show"),           # show | partial | hide
    ("# Map", None),
    ("MAP_SOURCE", "usgs_topo"),     # usgs_topo | usgs_imagery | usgs_hybrid | osm (osm: live only)
    ("TILE_CACHE_MB", "300"),
    ("TILE_MAX_DOWNLOAD", "20000"),
    ("# Bunny", None),
    ("LED", "1"),                    # 0 = keep the LED dark
    ("CHAT_COMMANDS", "1"),          # answer status, where, ble, alerts, help sent to this callsign
    ("CHAT_COMMANDS_FROM", ""),      # blank = anyone, or a comma list of callsigns
    ("WEB", "1"),
    ("WEB_PORT", "8484"),
    ("WEB_BIND", "0.0.0.0"),         # every interface: the USB host, and any VPN or bridge
    ("WEB_PASS_HASH", ""),
]
CFG = {}
CFG_LOCK = threading.Lock()


def cfg_parse(text):
    out = {}
    for line in text.splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def cfg_load():
    vals = dict((k, v) for k, v in DEFAULTS if v is not None)
    if os.path.exists(CFG_FILE):
        vals.update(cfg_parse(read_text(CFG_FILE)))
    with CFG_LOCK:
        CFG.clear()
        CFG.update(vals)
    drop_settings()
    cfg_write()


def drop_settings():
    """Arming mode: a default.cfg in the BunnyTAK folder on the Bunny's drive is merged in once, then deleted."""
    p = os.path.join(DROP, "default.cfg")
    if not os.path.exists(p):
        return
    try:
        ch = dict((k, v) for k, v in cfg_parse(read_text(p)).items() if k not in ("WEB_PASS_HASH", "UID"))
        with CFG_LOCK:
            CFG.update(ch)
        cfg_write()  # saved to internal flash first, then the drive copy (it may hold passwords) is deleted
        os.unlink(p)
        log("applied %d setting(s) from the Bunny drive (bunnytak/default.cfg) and removed it from the drive" % len(ch))
    except OSE as e:
        log("drive settings: %s" % es(e), "warning")


def cfg_write():
    out = ["# %s settings - KEY: value. Change them in the web console, over SSH, or drop a default.cfg" % PRODUCT,
           "# with just the keys to change in the bunnytak folder on the Bunny's drive (arming mode)."]
    known = set()
    with CFG_LOCK:
        for k, v in DEFAULTS:
            if v is None:
                out += ["", k]
            else:
                out.append("%s: %s" % (k, CFG.get(k, v)))
                known.add(k)
        extra = [k for k in CFG if k not in known]
        if extra:
            out += ["", "# Other"] + ["%s: %s" % (k, CFG[k]) for k in extra]
    write_text(CFG_FILE, "\n".join(out) + "\n", 0o600)


def cfg(k, default=""):
    with CFG_LOCK:
        return CFG.get(k, default)


def cfgi(k, default=0):
    try:
        return int(float(cfg(k, default)))
    except (TypeError, ValueError):
        return default


def cfgb(k):
    return cfg(k, "0").strip().lower() in ("1", "yes", "true", "on")


def cfg_set(changes):
    with CFG_LOCK:
        for k, v in changes.items():
            CFG[k] = text_type(v).replace("\n", " ").strip()
    cfg_write()


# ----------------------------------------------------------------------------------------------
# logging, Bunny commands, LED
# ----------------------------------------------------------------------------------------------
LOGQ = []
LOG_LOCK = threading.Lock()
PREV_LOG = os.path.join(LOGS, "log-before-restart.txt")   # what bunnytak.log held when this run started


def log(msg, level="info"):
    line = "%s [%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), level, msg)
    with LOG_LOCK:
        LOGQ.append(line)
        del LOGQ[:-400]
        p = os.path.join(LOGS, "bunnytak.log")
        try:
            with io.open(p, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            if os.path.getsize(p) > 512 * 1024:
                os.rename(p, p + ".1")
        except OSE:
            pass
    try:
        if PY2:
            sys.stdout.write(line.encode("utf-8") + b"\n")
        else:
            sys.stdout.write(line + "\n")
        sys.stdout.flush()
    except Exception:
        pass


BUNNY_LOCK = threading.Lock()


def bunny(*args):
    """Run a Bash Bunny command (LED ...). payload.txt exports the firmware's functions to child shells.
    The LED command leaves a blinker running in the background, so never wait on its output pipes."""
    cmd = " ".join(sh_quote(text_type(a)) for a in args)
    if DRY and os.environ.get("BT_TEST_LED") != "1":     # tests can run a stub LED command for real
        log("bunny> " + cmd, "debug")
        return 0
    with BUNNY_LOCK:
        try:
            devnull = open(os.devnull, "r+b")
            p = subprocess.Popen(["bash", "-c", nat(cmd)], stdin=devnull, stdout=devnull, stderr=devnull, close_fds=True)
        except OSE as e:
            log("bunny command %s: %s" % (cmd, es(e)), "warning")
            return 127
        t0 = time.time()
        while p.poll() is None and time.time() - t0 < 10:
            time.sleep(0.1)
        if p.poll() is None:
            p.kill()
        devnull.close()
        return p.returncode


def sh_quote(s):
    if re.match(r"^[A-Za-z0-9_./:@,+=-]+$", s):
        return s
    return "'" + s.replace("'", "'\\''") + "'"


# LED states shared by every SECT0101 TAK payload (Hak5 common payload states)
LED_STARTING, LED_SETUP_NEEDED, LED_CONNECTING = "SETUP", "FAIL", "Y DOUBLE"
LED_ON_TAK, LED_ON_TAK_NOFIX, LED_UNREAD = "G SOLID", "G DOUBLE", "M SLOW"
LED_WARNING, LED_CRITICAL, LED_OFFLINE = "SPECIAL", "R FAST", "B SLOW"
LED_STATE = {"base": LED_STARTING, "until": 0, "shown": None}


def led(state=None, flash=None, secs=60):
    if state:
        LED_STATE["base"] = state
    if flash:
        LED_STATE["flash"] = flash
        LED_STATE["until"] = time.time() + secs
    want = LED_STATE["base"]
    if want == LED_ON_TAK and S["pos"]["src"] != "atak":
        want = LED_ON_TAK_NOFIX                     # on TAK without a live position
    if want in (LED_ON_TAK, LED_ON_TAK_NOFIX) and S.get("unread"):
        want = LED_UNREAD
    if time.time() < LED_STATE.get("until", 0):
        want = LED_STATE.get("flash", want)
    if not cfgb("LED"):
        want = "OFF"
    if want != LED_STATE["shown"]:
        LED_STATE["want"] = want
        LED_KICK.set()


LED_KICK = threading.Event()


def led_worker():
    """Applies LED changes off the caller's thread, so a slow LED command never blocks TAK or BLE."""
    while True:
        LED_KICK.wait(30)
        LED_KICK.clear()
        want = LED_STATE.get("want")
        if want and want != LED_STATE["shown"]:
            LED_STATE["shown"] = want
            bunny("LED", *want.split())


# ----------------------------------------------------------------------------------------------
# shared state
# ----------------------------------------------------------------------------------------------
S = {
    "started": time.time(),
    "tak": {"state": "starting", "since": time.time(), "error": "", "tx": 0, "rx": 0, "last_rx": 0},
    "pos": {"lat": None, "lon": None, "ce": 9999999, "hae": 0, "src": "none", "time": 0},
    "contacts": {},       # uid -> {callsign, lat, lon, type, team, time}
    "chat": [],           # {time, dir, from, to, room, text, id}
    "unread": 0,
    "alerts": [],         # {id, time, kind, level, title, detail}
    "ble": {"state": "off", "frames": 0, "bytes": 0, "devices": {}, "error": "", "since": 0},
    "drones": {},         # key -> record
    "status": {},
    "clock": "",
}
SL = threading.RLock()


def save_state():
    try:
        with SL:
            keep = {"pos": S["pos"], "alerts": S["alerts"][-200:], "chat": S["chat"][-300:]}
        write_text(STATEF, jdump(keep))
    except Exception as e:
        log("state save failed: %s" % es(e), "warning")


def load_state():
    try:
        d = json.loads(read_text(STATEF))
        with SL:
            if d.get("pos", {}).get("lat") is not None:
                S["pos"] = d["pos"]
                S["pos"]["src"] = "last known"
            S["alerts"] = d.get("alerts", [])
            S["chat"] = d.get("chat", [])
    except Exception:
        pass


# ----------------------------------------------------------------------------------------------
# clock: the Bunny has no RTC. Keep the last good time on flash, and set it from the web before TLS.
# ----------------------------------------------------------------------------------------------
def clock_restore():
    try:
        saved = float(read_text(CLOCK_FILE).strip())
    except (OSError, IOError, ValueError):
        return
    if time.time() < saved:
        set_clock(saved, "last saved time (the Bunny was off since)")


def clock_save():
    if S["clock"].startswith("synced") or time.time() > 1700000000:
        try:
            write_text(CLOCK_FILE, "%d\n" % time.time())
        except OSE:
            pass


def set_clock(t, why):
    if DRY:
        log("clock> %s (%s)" % (iso(t), why), "debug")
        return
    delta = t - time.time()
    rc, out = run(["date", "-u", "-s", time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))], 10)
    if rc == 0 or abs(time.time() - t) < 120:
        shift_times(delta)
        log("clock set to %s UTC from %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)), why))
    else:
        log("could not set the clock: %s" % out.strip(), "warning")


def shift_times(delta):
    """The clock jumped: move the times already recorded (start, link state, devices) with it."""
    if abs(delta) < 30:
        return
    with SL:
        S["started"] += delta
        S["tak"]["since"] += delta
        if S["ble"]["since"]:
            S["ble"]["since"] += delta
        for d in S["ble"]["devices"].values():
            d["first"] += delta
            d["last"] += delta
        for r in S["drones"].values():
            r["first"] = r.get("first", 0) + delta
            r["last"] += delta
        for c in S["contacts"].values():
            c["time"] += delta
    IPGEO["t"] = 0


HTTP_DATE = re.compile(r"^Date:\s*(.+)$", re.M | re.I)


def clock_sync():
    """Date header from the TAK Server's API port (no certificate check - only the time is read), then the web."""
    if not cfgb("CLOCK_SYNC"):
        return False
    tries = []
    host = cfg("TAK_HOST")
    if host and not host.endswith("example.com"):
        tries.append(("https", host, cfgi("API_PORT", 8443)))
    tries += [("http", "www.google.com", 80), ("http", "detectportal.firefox.com", 80)]
    for scheme, h, port in tries:
        try:
            s = socket.create_connection((h, port), timeout=8)
            if scheme == "https":
                ctx = ssl.SSLContext(ssl.PROTOCOL_SSLv23)
                ctx.verify_mode = ssl.CERT_NONE
                s = ctx.wrap_socket(s, server_hostname=h)
            s.sendall(("HEAD / HTTP/1.0\r\nHost: %s\r\nUser-Agent: BunnyTAK\r\n\r\n" % h).encode())
            head = s.recv(4096).decode("latin-1", "replace")
            s.close()
            m = HTTP_DATE.search(head)
            if not m:
                continue
            t = calendar.timegm(time.strptime(m.group(1).strip(), "%a, %d %b %Y %H:%M:%S GMT"))
            if abs(t - time.time()) > 30:
                set_clock(t, "%s:%d" % (h, port))
            S["clock"] = "synced %s from %s" % (time.strftime("%H:%M"), h)
            clock_save()
            return True
        except Exception as e:
            log("clock from %s:%d: %s" % (h, port, es(e)), "debug")
    if have("ntpdate") and run(["ntpdate", "-u", "pool.ntp.org"], 20)[0] == 0:
        S["clock"] = "synced %s (NTP)" % time.strftime("%H:%M")
        return True
    S["clock"] = "not synced"
    return False


# ----------------------------------------------------------------------------------------------
# CoT helpers
# ----------------------------------------------------------------------------------------------
def rx1(pattern, text, flags=0):
    """First group of a regex search, or "" (Python 2 match objects can't be indexed with [1])."""
    m = re.search(pattern, text, flags)
    return m.group(1) if m else ""


def x(v):
    return _xesc(text_type(v), {'"': "&quot;"})


def iso(t=None):
    t = time.time() if t is None else t
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int((t % 1) * 1000)


def my_uid():
    u = cfg("UID")
    if not u:
        u = "BunnyTAK-" + uuid.uuid4().hex[:8]
        cfg_set({"UID": u})
    return u


def point_xml(lat, lon, ce=9999999, hae=0):
    if lat is None:
        lat, lon, ce = 0.0, 0.0, 9999999
    return '<point lat="%.7f" lon="%.7f" hae="%s" ce="%s" le="9999999"/>' % (lat, lon, hae or 0, int(ce))


def ev_open(uid, ctype, stale_s, how="h-e", t=None):
    t = time.time() if t is None else t
    return '<event version="2.0" uid="%s" type="%s" how="%s" time="%s" start="%s" stale="%s">' % (
        x(uid), x(ctype), how, iso(t), iso(t), iso(t + stale_s))


def sa_event():
    p = S["pos"]
    interval = max(10, cfgi("SA_INTERVAL", 30))
    return (ev_open(my_uid(), cfg("COT_TYPE", "a-f-G-E-S"), interval * 3 + 30, "m-g" if p["src"] == "atak" else "h-e")
            + point_xml(p["lat"], p["lon"], p["ce"], p.get("hae", 0))
            + "<detail>"
            + '<contact callsign="%s" endpoint="*:-1:stcp"/>' % x(cfg("CALLSIGN"))
            + '<__group name="%s" role="%s"/>' % (x(cfg("TEAM")), x(cfg("ROLE")))
            + '<takv device="%s" platform="%s" os="%s" version="%s"/>' % (DEVICE, PRODUCT, x(S["status"].get("os", "Linux")), VERSION)
            + '<precisionlocation geopointsrc="%s" altsrc="???"/>' % ("GPS" if p["src"] == "atak" else "USER")
            + '<uid Droid="%s"/>' % x(cfg("CALLSIGN"))
            + "<remarks>%s</remarks>" % x(status_text())
            + "</detail></event>")


def chat_event(text, to_cs=None, to_uid=None):
    uid, cs, mid = my_uid(), cfg("CALLSIGN"), text_type(uuid.uuid4())
    room, rid = (to_cs, to_uid) if to_uid else ("All Chat Rooms", "All Chat Rooms")
    p = S["pos"]
    dest = '<marti><dest callsign="%s"/></marti>' % x(to_cs) if to_uid else ""
    return (ev_open("GeoChat.%s.%s.%s" % (uid, rid, mid), "b-t-f", 86400, "h-g-i-g-o")
            + point_xml(p["lat"], p["lon"], p["ce"]) + "<detail>"
            + '<__chat parent="RootContactGroup" groupOwner="false" messageId="%s" chatroom="%s" id="%s" senderCallsign="%s">'
            % (mid, x(room), x(rid), x(cs))
            + '<chatgrp uid0="%s" uid1="%s" id="%s"/></__chat>' % (x(uid), x(rid), x(rid))
            + '<link uid="%s" type="%s" relation="p-p"/>' % (x(uid), x(cfg("COT_TYPE")))
            + '<remarks source="BAO.F.ATAK.%s" to="%s" time="%s">%s</remarks>' % (x(uid), x(rid), iso(), x(text))
            + dest + "</detail></event>"), mid, room


def marker_event(uid, ctype, title, remarks, lat, lon, ce, stale_s, hae=0, how="h-e", extra=""):
    return (ev_open(uid, ctype, stale_s, how) + point_xml(lat, lon, ce, hae) + "<detail>"
            + '<contact callsign="%s"/>' % x(title)
            + '<link uid="%s" production_time="%s" type="%s" parent_callsign="%s" relation="p-p"/>'
            % (x(my_uid()), iso(), x(cfg("COT_TYPE")), x(cfg("CALLSIGN")))
            + '<archive/><usericon iconsetpath="COT_MAPPING_2525B/%s/%s"/>' % (ctype[:3], ctype)
            + extra + "<remarks>%s</remarks></detail></event>" % x(remarks))


ATTR_RE = re.compile(r'([A-Za-z_:][-\w:.]*)\s*=\s*"([^"]*)"|([A-Za-z_:][-\w:.]*)\s*=\s*\'([^\']*)\'')


def attrs(t):
    out = {}
    for m in ATTR_RE.finditer(t):
        if m.group(1):
            out[m.group(1)] = xml_unesc(m.group(2))
        else:
            out[m.group(3)] = xml_unesc(m.group(4))
    return out


def xml_unesc(v):
    return (v.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'")
            .replace("&#10;", "\n").replace("&amp;", "&"))


def tag(ev, name):
    m = re.search(r"<%s\b([^>]*?)/?>" % re.escape(name), ev)
    return attrs(m.group(1)) if m else None


def parse_time(s):
    try:
        base_, _, frac = s.rstrip("Z").partition(".")
        return calendar.timegm(time.strptime(base_, "%Y-%m-%dT%H:%M:%S")) + float("0." + (re.sub(r"\D", "", frac) or "0"))
    except Exception:
        return time.time()


# ----------------------------------------------------------------------------------------------
# privacy: what goes to TAK (Settings > ID_MAC / ID_BTNAME). Loot logs keep full detail.
# ----------------------------------------------------------------------------------------------
def tak_mac(mac):
    mode = cfg("ID_MAC", "show")
    if mode == "partial":
        return mac[:8] + ":xx:xx:xx"
    if mode == "hide":
        return "[MAC withheld]"
    return mac


def tak_btname(name):
    if not name:
        return ""
    mode = cfg("ID_BTNAME", "show")
    if mode == "partial":
        return name[:2] + "**"
    if mode == "hide":
        return "[name withheld]"
    return name


def idkey(mac):
    return hashlib.sha1(("bunnytak:" + mac).encode()).hexdigest()[:10]


# ----------------------------------------------------------------------------------------------
# certificates: ATAK connection package (.zip), .p12 (the Bunny's openssl), PEM, enrollment
# ----------------------------------------------------------------------------------------------
def b64_cert(v):
    v = re.sub(r"-----[A-Z0-9 ]+-----", "", text_type(v)).replace("\\n", "").replace("\\r", "")
    v = re.sub(r"[^A-Za-z0-9+/=]", "", v)
    der = base64.b64decode(v + "=" * (-len(v) % 4))
    if not der or bytearray(der)[0] != 0x30:
        raise ValueError("not a certificate")
    return base64.b64encode(der).decode()


def cert_pem(v):
    b = b64_cert(v)
    return "-----BEGIN CERTIFICATE-----\n%s\n-----END CERTIFICATE-----\n" % "\n".join(b[i:i + 64] for i in range(0, len(b), 64))


def pem_summary(path):
    try:
        t = read_text(path)
    except OSE:
        return "missing"
    kinds = re.findall(r"-----BEGIN ([A-Z0-9 ]+)-----", t)
    if not kinds:
        return "no PEM blocks (%d bytes)" % len(t)
    out = ["%s x%d" % (k, kinds.count(k)) for k in sorted(set(kinds))]
    if t.count("-----BEGIN") != t.count("-----END"):
        out.append("UNBALANCED begin/end")
    return ", ".join(out)


def tls_client_ctx():
    ctx = ssl.SSLContext(getattr(ssl, "PROTOCOL_TLS_CLIENT", ssl.PROTOCOL_SSLv23))
    ctx.options |= getattr(ssl, "OP_NO_SSLv2", 0) | getattr(ssl, "OP_NO_SSLv3", 0)
    ctx.check_hostname = False  # novm (backported to Python 2.7.9)
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def pem_check(kind, path):
    """Does a PEM file load as a client cert+key / truststore? openssl checks too, so it works with either engine."""
    if kind == "client":
        t = read_text(path)
        if "PRIVATE KEY" not in t or "BEGIN CERTIFICATE" not in t:
            raise RuntimeError("needs both the certificate and its private key (%s)" % pem_summary(path))
        if "ENCRYPTED" in t:
            raise RuntimeError("the private key has a password: export it without one (-nodes)")
        try:
            tls_client_ctx().load_cert_chain(path)
        except (ssl.SSLError, OSError, IOError) as e:
            rc, out = run(["openssl", "x509", "-in", path, "-noout"], 15)
            if rc != 0:
                raise RuntimeError("does not load (%s; %s)" % (es(e), pem_summary(path)))
    else:
        if "BEGIN CERTIFICATE" not in read_text(path):
            raise RuntimeError("no CA certificate in it (%s)" % pem_summary(path))
        try:
            tls_client_ctx().load_verify_locations(path)
        except (ssl.SSLError, OSError, IOError) as e:
            raise RuntimeError("does not load (%s; %s)" % (es(e), pem_summary(path)))


def save_cert_files(client=None, ca=None, why=""):
    """Check new PEM text first; keep the old files in certs/backup/<time>/."""
    tmp = {}
    try:
        for kind, t in (("client", client), ("ca", ca)):
            if t is None:
                continue
            p = os.path.join(CERTS, ".new-%s.pem" % kind)
            write_text(p, t, 0o600)
            tmp[kind] = p
            try:
                pem_check(kind, p)
            except RuntimeError as e:
                raise RuntimeError("the new %s %s - your old certificates are unchanged"
                                   % ("client certificate" if kind == "client" else "truststore", es(e)))
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for kind, p in tmp.items():
            cur = os.path.join(CERTS, kind + ".pem")
            if os.path.exists(cur):
                bdir = os.path.join(CERTS, "backup", stamp)
                mkd(bdir)
                os.rename(cur, os.path.join(bdir, kind + ".pem"))
            os.rename(p, cur)
        if tmp:
            log("certificates updated (%s)%s" % (", ".join(sorted(tmp)), (" - " + why) if why else ""))
            bg(cert_check)
    finally:
        for p in tmp.values():
            if os.path.exists(p):
                os.unlink(p)


def restore_certs():
    bdir = os.path.join(CERTS, "backup")
    snaps = sorted(os.listdir(bdir)) if os.path.isdir(bdir) else []
    if not snaps:
        raise RuntimeError("no earlier certificates saved")
    last = os.path.join(bdir, snaps[-1])
    for kind in ("client", "ca"):
        f = os.path.join(last, kind + ".pem")
        if os.path.exists(f):
            os.rename(f, os.path.join(CERTS, kind + ".pem"))
    shutil.rmtree(last, ignore_errors=True)
    TAK.reconnect()
    return "restored the certificates from %s" % snaps[-1]


def p12_to_pem(p12, kind, passwords):
    """.p12 -> PEM with the Bunny's openssl. kind client: cert + key (CA certs go to ca.pem if none yet)."""
    if not have("openssl"):
        raise RuntimeError("openssl is needed for .p12 files (it is in the Bash Bunny firmware)")
    tried, last = [], ""
    for pw in passwords:
        if pw is None or pw in tried:
            continue
        tried.append(pw)
        env = {"BT_P12_PASS": pw}
        if kind == "client":
            rc, out = run(["openssl", "pkcs12", "-in", p12, "-nodes", "-clcerts", "-passin", "env:BT_P12_PASS"], 30, env)
        else:
            rc, out = run(["openssl", "pkcs12", "-in", p12, "-nokeys", "-passin", "env:BT_P12_PASS"], 30, env)
        if rc != 0:
            last = out
            if re.search(r"mac verify|invalid password|bad decrypt", out, re.I):
                continue
            break
        pem = "".join(re.findall(r"-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----\n?", out, re.S))
        if kind == "client":
            if "PRIVATE KEY" not in pem:
                raise RuntimeError("%s has no private key - is it the truststore instead of the client cert?"
                                   % os.path.basename(p12))
            cas = None
            if not os.path.exists(os.path.join(CERTS, "ca.pem")):
                rc2, out2 = run(["openssl", "pkcs12", "-in", p12, "-nokeys", "-cacerts", "-passin", "env:BT_P12_PASS"], 30, env)
                found = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----\n?", out2, re.S) if rc2 == 0 else []
                cas = "".join(found) or None
            save_cert_files(client=pem, ca=cas, why=os.path.basename(p12))
        else:
            if "BEGIN CERTIFICATE" not in pem:
                raise RuntimeError("%s has no certificates" % os.path.basename(p12))
            save_cert_files(ca=pem, why=os.path.basename(p12))
        return pw
    if re.search(r"mac verify|invalid password|bad decrypt", last, re.I) or tried:
        raise RuntimeError("wrong password for %s - type its password in Setup (client and truststore passwords "
                           "are separate)" % os.path.basename(p12))
    raise RuntimeError("could not read %s: %s" % (os.path.basename(p12), last.strip()[-160:]))


def pref(xmltext, key):
    m = re.search(r'<entry[^>]*key="%s"[^>]*>([^<]*)</entry>' % re.escape(key), xmltext)
    return xml_unesc(m.group(1).strip()) if m else ""


def import_package(path, client_pw=None, ca_pw=None):
    """ATAK connection data package -> server settings + certs/client.pem + certs/ca.pem."""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    prefs = [n for n in names if n.lower().endswith(".pref")]
    if not prefs:
        raise RuntimeError("no .pref file in %s - is it an ATAK connection package?" % os.path.basename(path))
    t = "\n".join(z.read(n).decode("utf-8", "replace") for n in prefs)
    parts = pref(t, "connectString0").split(":")
    if len(parts) < 2:
        raise RuntimeError("no TAK Server (connectString0) in the package")
    changes = {"TAK_HOST": parts[0], "TAK_PORT": parts[1],
               "TAK_PROTO": {"ssl": "tls", "tcp": "tcp", "udp": "udp"}.get((parts[2] if len(parts) > 2 else "ssl").lower(), "tls")}
    by_base = dict((os.path.basename(n), n) for n in names if n.lower().endswith(".p12"))
    for kind, key, pwkey in (("ca", "caLocation", "caPassword"), ("client", "certificateLocation", "clientPassword")):
        src = by_base.get(os.path.basename(pref(t, key)))
        if not src:
            continue
        tmp = os.path.join(CERTS, ".%s.p12" % kind)
        write_bytes(tmp, z.read(src), 0o600)
        try:
            setting = "CLIENT_PASSWORD" if kind == "client" else "CA_PASSWORD"
            typed = client_pw if kind == "client" else ca_pw
            changes[setting] = p12_to_pem(tmp, kind, [typed, pref(t, pwkey), cfg(setting), "atakatak"])
        finally:
            os.unlink(tmp)
    cfg_set(changes)
    log("imported connection package %s -> %s:%s (%s)" % (os.path.basename(path), changes["TAK_HOST"],
                                                         changes["TAK_PORT"], changes["TAK_PROTO"]))
    return changes


def cert_kind(name):
    return "ca" if re.search(r"trust|(^|[^a-z])ca([^a-z]|$)|root", name, re.I) else "client"


def scan_certs():
    """Pick up a connection package, .p12 or .pem dropped in certs/ (SSH) or in the bunnytak folder on the
    Bunny's drive (arming mode). Files on the drive are deleted once imported - keys stay on internal flash."""
    for folder, on_drive in ((CERTS, False), (DROP, True)):
        try:
            names = sorted(os.listdir(folder))
        except OSE:
            continue
        for n in names:
            p = os.path.join(folder, n)
            low = n.lower()
            if not os.path.isfile(p) or not low.endswith((".zip", ".p12", ".pfx")) and not (on_drive and low.endswith(".pem")):
                continue
            try:
                if low.endswith(".zip"):
                    import_package(p)
                    msg = "imported TAK connection package %s" % n
                elif low.endswith((".p12", ".pfx")):
                    kind = cert_kind(n)
                    setting = "CLIENT_PASSWORD" if kind == "client" else "CA_PASSWORD"
                    cfg_set({setting: p12_to_pem(p, kind, [cfg(setting), "atakatak"])})
                    msg = "imported %s as the %s" % (n, "client certificate" if kind == "client" else "truststore")
                else:
                    kind = cert_kind(n)
                    save_cert_files(**{kind: read_text(p)})
                    msg = "imported %s as %s.pem" % (n, kind)
                log(msg)
                if on_drive:
                    os.unlink(p)
                else:
                    mkd(os.path.join(CERTS, "imported"))
                    os.rename(p, os.path.join(CERTS, "imported", n))
                TAK.reconnect()
            except Exception as e:
                log("%s: %s" % (n, es(e)), "error")
                try:
                    os.rename(p, p + ".failed")
                except OSE:
                    pass


def enroll(user, password):
    """TAK Server certificate enrollment (port 8446). Key and CSR from the Bunny's openssl."""
    if not user or not password:
        raise RuntimeError("enter your TAK Server username and password")
    host, port = cfg("TAK_HOST"), cfgi("ENROLL_PORT", 8446)
    auth = "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode("utf-8")).decode()
    ctx = tls_client_ctx()

    def call(path, body=None):
        req = mkreq("https://%s:%d%s" % (host, port, path), data=body,
                    headers={"Authorization": auth, "Content-Type": "text/plain", "Accept": "application/json"})
        try:
            r = _ureq.urlopen(req, timeout=60, context=ctx)
            try:
                return r.read().decode("utf-8", "replace")
            finally:
                r.close()
        except HTTPError as e:
            if e.code == 401:
                raise RuntimeError("the TAK Server rejected that username or password")
            raise RuntimeError("enrollment %s failed: HTTP %d" % (path.split("?")[0], e.code))
        except (URLError, socket.error) as e:
            raise RuntimeError("cannot reach %s:%d for enrollment: %s" % (host, port, es(getattr(e, "reason", e))))

    conf = call("/Marti/api/tls/config")
    names = re.findall(r'<nameEntry[^>]*name="([^"]+)"[^>]*value="([^"]*)"', conf)
    subj = "".join("/%s=%s" % (k, v.replace("/", "\\/")) for k, v in names if k.upper() != "CN") + "/CN=%s" % user
    keyf, csrf = os.path.join(CERTS, ".enroll.key"), os.path.join(CERTS, ".enroll.csr")
    log("enrollment: making a 2048-bit key with openssl")
    try:
        rc, out = run(["openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", keyf, "-out", csrf,
                       "-subj", subj], 120)
        if rc != 0:
            raise RuntimeError("openssl could not make the key / request: %s" % out.strip()[-160:])
        os.chmod(keyf, 0o600)
        body = "".join(l for l in read_text(csrf).splitlines(True) if "CERTIFICATE REQUEST" not in l)
        raw = call("/Marti/api/tls/signClient/v2?clientUid=%s&version=%s" % (my_uid(), VERSION), body.encode())
        try:
            resp = json.loads(raw)
        except ValueError:
            resp = dict(re.findall(r"<(signedCert|ca\d*)>\s*([^<]+?)\s*</\1>", raw))
            if "ca" in resp:
                resp["ca0"] = resp.pop("ca")
        if "signedCert" not in resp:
            raise RuntimeError("the TAK Server did not return a certificate (fields: %s)" % ", ".join(sorted(resp)))
        cas = [cert_pem(v) for k, v in sorted(resp.items()) if re.match(r"^ca\d*$", k)]
        save_cert_files(client=cert_pem(resp["signedCert"]) + read_text(keyf), ca="".join(cas) or None, why="enrollment")
    finally:
        for f in (keyf, csrf):
            if os.path.exists(f):
                os.unlink(f)
    cfg_set({"TAK_PROTO": "tls"})
    log("enrolled with %s:%d" % (host, port))
    TAK.reconnect()


def cert_info():
    path = os.path.join(CERTS, "client.pem")
    if not os.path.exists(path):
        return {}
    rc, out = run(["openssl", "x509", "-in", path, "-noout", "-enddate", "-subject", "-issuer"], 15)
    m = re.search(r"notAfter=(.+)", out)
    if rc != 0 or not m:
        return {"error": out.strip()[-120:]}
    try:
        exp = calendar.timegm(time.strptime(re.sub(r"\s+", " ", m.group(1).strip()), "%b %d %H:%M:%S %Y GMT"))
    except ValueError:
        return {"error": "unreadable date %s" % m.group(1)}
    g = lambda k: rx1(r"^%s=\s*(.+)$" % k, out, re.M).strip()
    return {"subject": g("subject"), "issuer": g("issuer"), "expires": exp, "days": int((exp - time.time()) // 86400)}


def cert_check():
    c = cert_info()
    with SL:
        S["cert"] = c
    if "days" not in c or not S["clock"].startswith("synced"):
        return                                   # a wrong clock would give a wrong warning
    day = time.strftime("%Y-%m-%d")
    exp = time.strftime("%Y-%m-%d", time.localtime(c["expires"]))
    if c["days"] < 0:
        raise_alert("cert", "critical", "Client certificate expired",
                    "Expired %s - BunnyTAK cannot connect until it is renewed (Setup > Enroll)" % exp,
                    marker=False, key="certexp:" + day)
    elif c["days"] <= cfgi("CERT_WARN_DAYS", 30):
        raise_alert("cert", "warning", "Client certificate expires in %d days" % c["days"],
                    "Expires %s - renew it (Setup > Enroll, or a new certificate)" % exp, marker=False, key="certwarn:" + day)


# ----------------------------------------------------------------------------------------------
# TAK Server link: Python's ssl module, or the Bunny's openssl s_client as the TLS engine
# ----------------------------------------------------------------------------------------------
class OpensslSock(object):
    """openssl s_client as a socket: what we write goes to the server, what it prints is the server's data."""

    def __init__(self, host, port, client, ca, verify_host):
        cmd = ["openssl", "s_client", "-quiet", "-connect", "%s:%d" % (host, port), "-servername", host,
               "-cert", client, "-key", client]
        if ca:
            cmd += ["-CAfile", ca, "-verify_return_error"]
            if verify_host:
                cmd += ["-verify_hostname", host]
        self.err = os.path.join(LOGS, "s_client.err")
        self.timeout = None
        args = [a.encode("utf-8") for a in cmd] if PY2 else cmd
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(self.err, "wb"))
        r, _, _ = select.select([self.p.stdout], [], [], 4)
        if self.p.poll() is not None:
            raise RuntimeError("TLS (openssl): %s" % self._why())

    def _why(self):
        try:
            t = read_text(self.err)
        except OSE:
            t = ""
        m = re.search(r"verify error:[^\n]*|alert [^\n]*|errno=\d+|[^\n]*:error:[^\n]*", t)
        return (m.group(0) if m else t.strip()[-160:]) or "closed"

    def sendall(self, data):
        try:
            self.p.stdin.write(data)
            self.p.stdin.flush()
        except (IOError, OSError) as e:
            raise socket.error(es(e))

    def recv(self, n):
        if self.timeout is not None:
            r, _, _ = select.select([self.p.stdout], [], [], self.timeout)
            if not r:
                raise socket.timeout("timed out")
        d = os.read(self.p.stdout.fileno(), n)
        if not d and self.p.poll() is not None:
            raise socket.error(self._why())
        return d

    def settimeout(self, t):
        self.timeout = t

    def close(self):
        try:
            self.p.kill()
            self.p.wait()
        except OSE:
            pass


def python_tls_ok():
    return hasattr(ssl, "PROTOCOL_TLSv1_2") or hasattr(ssl, "PROTOCOL_TLS_CLIENT")


class TakLink(object):
    def __init__(self):
        self.sock = None
        self.lock = threading.Lock()
        self.kick = threading.Event()
        self.down_since = time.time()
        self.alerted_down = False
        self.engine = ""

    def connected(self):
        return self.sock is not None

    def reconnect(self):
        with self.lock:
            self._close()
        self.kick.set()

    def _close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSE:
                pass
        self.sock = None

    def set_state(self, st, err=""):
        with SL:
            if (S["tak"]["state"] == "connected") != (st == "connected"):
                S["tak"]["since"] = time.time()
            S["tak"]["state"] = st
            S["tak"]["error"] = err

    def open(self):
        host, port, proto = cfg("TAK_HOST"), cfgi("TAK_PORT", 8089), cfg("TAK_PROTO", "tls").lower()
        if not host or host.endswith("example.com"):
            raise RuntimeError("set TAK_HOST (Setup, or drop a connection package in the bunnytak folder)")
        if proto == "udp":
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((host, port))
            return s
        client, ca = os.path.join(CERTS, "client.pem"), os.path.join(CERTS, "ca.pem")
        if proto == "tls" and not os.path.exists(client):
            raise RuntimeError("no client certificate - import a connection package (.zip), certificates or enroll")
        engine = cfg("TLS_ENGINE", "auto").lower()
        if proto == "tls" and (engine == "openssl" or (engine == "auto" and not python_tls_ok())):
            self.engine = "openssl"
            return OpensslSock(host, port, client, ca if os.path.exists(ca) else "", cfgb("TAK_VERIFY_HOST"))
        raw = socket.create_connection((host, port), timeout=15)
        if proto != "tls":
            raw.settimeout(None)
            self.engine = proto
            return raw
        ctx = tls_client_ctx()
        ctx.load_cert_chain(client)
        if os.path.exists(ca):
            ctx.load_verify_locations(ca)
            ctx.verify_mode = ssl.CERT_REQUIRED
            ctx.check_hostname = cfgb("TAK_VERIFY_HOST")  # novm (backported to Python 2.7.9)
        else:
            log("no truststore - the server certificate is not checked", "warning")
        try:
            s = ctx.wrap_socket(raw, server_hostname=host)
        except ssl.SSLError as e:
            raw.close()
            if engine == "auto" and have("openssl") and "CERTIFICATE_VERIFY" not in es(e).upper():
                log("Python TLS failed (%s) - trying the openssl engine" % es(e), "warning")
                self.engine = "openssl"
                return OpensslSock(host, port, client, ca if os.path.exists(ca) else "", cfgb("TAK_VERIFY_HOST"))
            raise
        s.settimeout(None)
        self.engine = "python ssl"
        return s

    def send(self, xml, queue=False):
        data = xml.encode("utf-8")
        with self.lock:
            if self.sock:
                try:
                    self.sock.sendall(data)
                    with SL:
                        S["tak"]["tx"] += 1
                    return True
                except (socket.error, OSError, IOError) as e:
                    log("TAK send failed: %s" % es(e), "warning")
                    self._close()
                    self.kick.set()
        if queue:
            with io.open(QUEUE, "a", encoding="utf-8") as fh:
                fh.write(jdump({"t": time.time(), "xml": xml}) + "\n")
        return False

    def flush_queue(self):
        if not os.path.exists(QUEUE):
            return
        lines = read_text(QUEUE).splitlines()
        os.unlink(QUEUE)
        sent = 0
        for i, l in enumerate(lines):
            try:
                xml = json.loads(l)["xml"]
            except Exception:
                continue
            if not self.send(xml):
                with io.open(QUEUE, "a", encoding="utf-8") as fh:
                    fh.write("\n".join(lines[i:]) + "\n")
                break
            sent += 1
        if sent:
            log("sent %d queued message(s)" % sent)

    def run(self):
        if MODE == "offline":
            self.set_state("offline", "switch 2: Bluetooth log only - alerts are sent next time on switch 1")
            led(LED_OFFLINE)
            return
        backoff = 5
        synced = False
        while True:
            self.kick.clear()
            try:
                self.set_state("connecting")
                led(LED_CONNECTING)
                if not synced:
                    synced = clock_sync()
                s = self.open()
                with self.lock:
                    self.sock = s
                self.set_state("connected")
                led(LED_ON_TAK)
                log("TAK connected to %s:%s (%s, %s)" % (cfg("TAK_HOST"), cfg("TAK_PORT"), cfg("TAK_PROTO"), self.engine))
                if self.alerted_down:
                    raise_alert("uplink", "info", "TAK link restored",
                                "Back on the TAK Server after %s." % dur(time.time() - self.down_since), marker=False)
                self.alerted_down = False
                backoff = 5
                self.send(sa_event())
                self.flush_queue()
                if cfg("TAK_PROTO") == "udp":
                    while not self.kick.wait(30):
                        pass
                else:
                    self.read_loop(s)
            except Exception as e:
                err = es(e)
                if "certificate verify failed" in err.lower() and not synced:
                    err += " (the Bunny's clock may be wrong - no internet for the time sync yet)"
                self.set_state("down", err)
                if err != getattr(self, "_last_err", None):
                    log("TAK: %s" % err, "warning")
                self._last_err = err
            with self.lock:
                self._close()
            if S["tak"]["state"] == "connected":
                self.set_state("down", "disconnected")
            setup = "certificate" in S["tak"]["error"] or "TAK_HOST" in S["tak"]["error"]
            led(LED_SETUP_NEEDED if setup else LED_CONNECTING)
            self.kick.wait(backoff)
            backoff = min(backoff * 2, 60)

    def read_loop(self, s):
        buf = b""
        while True:
            try:
                chunk = s.recv(65536)
            except (socket.error, OSError, IOError) as e:
                raise RuntimeError("read: %s" % es(e))
            if not chunk:
                raise RuntimeError("server closed the connection")
            buf += chunk
            if len(buf) > 2 * 1024 * 1024:
                buf = buf[-65536:]
            while b"</event>" in buf:
                ev, buf = buf.split(b"</event>", 1)
                start = ev.find(b"<event")
                if start >= 0:
                    handle_event((ev[start:] + b"</event>").decode("utf-8", "replace"))

    def watchdog(self):
        while MODE != "offline":
            time.sleep(10)
            if not cfgb("UPLINK_WATCH") or self.connected() or self.alerted_down:
                continue
            if S["tak"]["state"] in ("down", "connecting") and time.time() - S["tak"]["since"] > cfgi("UPLINK_GRACE", 120):
                if "TAK_HOST" in S["tak"]["error"] or "certificate" in S["tak"]["error"]:
                    continue
                self.alerted_down = True
                self.down_since = S["tak"]["since"]
                raise_alert("uplink", "warning", "TAK link down",
                            "No TAK Server for %s: %s" % (dur(time.time() - S["tak"]["since"]), S["tak"]["error"]),
                            marker=False)


TAK = TakLink()


def handle_event(ev):
    uid = rx1(r'<event[^>]*\suid="([^"]*)"', ev)
    ctype = rx1(r'<event[^>]*\stype="([^"]*)"', ev)
    if not uid or uid == my_uid():
        return
    with SL:
        S["tak"]["rx"] += 1
        S["tak"]["last_rx"] = time.time()
    if ctype.startswith("b-t-f"):
        chat_in(ev, ctype)
        return
    if ctype.startswith("t-x"):
        return
    pt = tag(ev, "point") or {}
    contact = tag(ev, "contact") or {}
    if not contact.get("callsign"):
        return
    try:
        lat, lon = float(pt.get("lat", 0)), float(pt.get("lon", 0))
    except ValueError:
        return
    grp = tag(ev, "__group") or {}
    stale = rx1(r'<event[^>]*\sstale="([^"]*)"', ev)
    with SL:
        S["contacts"][uid] = {"callsign": contact["callsign"], "lat": lat, "lon": lon,
                              "ce": float(pt.get("ce", 9999999) or 9999999), "type": ctype, "team": grp.get("name", ""),
                              "role": grp.get("role", ""), "time": time.time(), "stale": parse_time(stale) if stale else 0,
                              "endpoint": contact.get("endpoint", "")}
        if len(S["contacts"]) > 2000:
            for k in sorted(S["contacts"], key=lambda k: S["contacts"][k]["time"])[:200]:
                del S["contacts"][k]


def chat_in(ev, ctype):
    if ctype != "b-t-f":
        return
    c = tag(ev, "__chat") or {}
    m = re.search(r"<remarks[^>]*>(.*?)</remarks>", ev, re.S)
    t = xml_unesc(m.group(1)) if m else ""
    sender_uid = (tag(ev, "link") or {}).get("uid") or ""
    mid = c.get("messageId", "")
    with SL:
        if mid and any(cc.get("id") == mid for cc in S["chat"][-200:]):
            return
        to_me = c.get("id") == my_uid() or c.get("chatroom") == cfg("CALLSIGN")
        S["chat"].append({"time": time.time(), "dir": "in", "from": c.get("senderCallsign", "?"), "from_uid": sender_uid,
                          "room": "Direct" if to_me else c.get("chatroom", ""), "text": t, "id": mid})
        del S["chat"][:-300]
        S["unread"] += 1
    log("chat from %s: %s" % (c.get("senderCallsign", "?"), t[:120]))
    led()
    if to_me and cfgb("CHAT_COMMANDS"):
        chat_command(t.strip(), c.get("senderCallsign", ""))
    save_state()


def dm_targets():
    """callsign -> uid for everyone you can direct-message: friendly contacts, chat clients (they send an
    endpoint), and anyone who has messaged the Bunny (CloudTAK users, sensors) even when their position is stale."""
    out = {}
    with SL:
        for m in S["chat"]:
            if m.get("dir") == "in" and m.get("from_uid") and m.get("from"):
                out[m["from"]] = m["from_uid"]
        for u, c in S["contacts"].items():
            if c["type"].startswith("a-f-") or c.get("endpoint"):
                out[c["callsign"]] = u
    out.pop(cfg("CALLSIGN"), None)
    return out


def chat_send(t, to_cs=None):
    to_uid = None
    if to_cs:
        to_uid = dm_targets().get(to_cs)
        if not to_uid:
            raise RuntimeError("no TAK contact called %s" % to_cs)
    xml, mid, room = chat_event(t, to_cs, to_uid)
    ok = TAK.send(xml, queue=True)
    with SL:
        S["chat"].append({"time": time.time(), "dir": "out", "from": cfg("CALLSIGN"), "room": room, "text": t,
                          "id": mid, "sent": ok})
        del S["chat"][:-300]
    save_state()
    return ok


def chat_command(t, cs):
    allow = [a.strip() for a in cfg("CHAT_COMMANDS_FROM").split(",") if a.strip()]
    if allow and cs not in allow:
        return
    cmd = t.lower().split()[0] if t else ""
    if cmd == "status":
        reply = status_text()
    elif cmd == "where":
        p = S["pos"]
        reply = "%s at %s (%s, +/- %s m)" % (cfg("CALLSIGN"), fmt_ll(p["lat"], p["lon"]), p["src"], int(p["ce"]))
    elif cmd == "ble":
        reply = ble_summary()
    elif cmd == "alerts":
        with SL:
            al = S["alerts"][-5:]
        reply = "; ".join("%s %s" % (time.strftime("%H:%M", time.localtime(a["time"])), a["title"]) for a in al) or "No alerts."
    elif cmd == "help":
        reply = "BunnyTAK commands: status, where, ble, alerts"
    else:
        return
    try:
        chat_send(reply, cs)
    except RuntimeError:
        pass


# ----------------------------------------------------------------------------------------------
# alerts (same rules as every SECT0101 TAK payload: ALERTS_ON, levels, QUIET_HOURS, ALERT_TO)
# ----------------------------------------------------------------------------------------------
ALERT_TYPES = {"warning": "a-u-G", "critical": "a-h-G", "info": "a-n-G"}
LEVELS = {"info": 0, "warning": 1, "critical": 2}
ALERT_KINDS = [("tracker", "Tracker tag nearby"), ("following", "Tracker following you"),
               ("surveillance", "Flock / Axon device"), ("watched", "Watched BLE device missing / arrived"),
               ("drone", "Drone (Remote ID)"), ("uplink", "TAK link down / restored"), ("cert", "Certificate expiring")]


def in_quiet_hours(now=None):
    q = cfg("QUIET_HOURS").replace(" ", "")
    m = re.match(r"^(\d{1,2})(?::(\d\d))?-(\d{1,2})(?::(\d\d))?$", q)
    if not m:
        return False
    t = time.localtime(now or time.time())
    cur = t.tm_hour * 60 + t.tm_min
    start = int(m.group(1)) * 60 + int(m.group(2) or 0)
    end = int(m.group(3)) * 60 + int(m.group(4) or 0)
    return start <= cur < end if start < end else (cur >= start or cur < end)


def raise_alert(kind, level, title, detail, marker=True, key=None, pos=None):
    now = time.time()
    if kind != "test" and kind not in [k.strip() for k in cfg("ALERTS_ON").split(",")]:
        log("alert type %s is off: %s - %s" % (kind, title, detail), "debug")
        return
    with SL:
        if key and any(a.get("key") == key and now - a["time"] < 3600 for a in S["alerts"]):
            return
        aid = "%s-%d-%04d" % (kind, int(now), random.randint(0, 9999))
        S["alerts"].append({"id": aid, "key": key, "time": now, "kind": kind, "level": level, "title": title, "detail": detail})
        del S["alerts"][:-200]
    rank = LEVELS.get(level, 0)
    quiet = in_quiet_hours(now) and not (level == "critical" and cfgb("QUIET_CRITICAL"))
    log("ALERT [%s] %s - %s%s" % (level, title, detail, " (quiet hours)" if quiet else ""), "warning" if level != "info" else "info")
    loot_line("alerts.log", "%s [%s] %s - %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), level, title, detail))
    if level != "info" and not quiet:
        led(flash=LED_WARNING if level == "warning" else LED_CRITICAL)
    when = "" if MODE != "offline" else " (at %s, logged offline)" % time.strftime("%Y-%m-%d %H:%M")
    line = "[%s] %s %s - %s%s" % (cfg("CALLSIGN"), {"critical": "CRITICAL", "warning": "WARNING"}.get(level, "INFO"),
                                   title, detail, when)
    p = pos or S["pos"]
    if marker and cfgb("ALERT_MARKER") and p["lat"] is not None and rank >= LEVELS.get(cfg("MARKER_MIN_LEVEL"), 1):
        ang = random.uniform(0, 2 * math.pi)
        dlat = 15 * math.cos(ang) / 111111.0
        dlon = 15 * math.sin(ang) / (111111.0 * max(0.1, math.cos(math.radians(p["lat"]))))
        rem = "%s\n%s\nFrom %s (%s) at %s. Position is the Bunny's (where it heard it), offset a few meters." % (
            title, detail, cfg("CALLSIGN"), PRODUCT, time.strftime("%Y-%m-%d %H:%M:%S %Z"))
        TAK.send(marker_event("%s.alert.%s" % (my_uid(), aid), ALERT_TYPES.get(level, "a-u-G"),
                              "%s %s" % (cfg("CALLSIGN"), title), rem, p["lat"] + dlat, p["lon"] + dlon,
                              max(15, p["ce"]), cfgi("ALERT_STALE_HOURS", 12) * 3600), queue=True)
    if cfgb("ALERT_CHAT") and not quiet and rank >= LEVELS.get(cfg("CHAT_MIN_LEVEL"), 0):
        to = cfg("ALERT_TO").strip() or None
        try:
            chat_send(line, to)
        except RuntimeError:
            chat_send(line, None)
    save_state()


def loot_line(name, line):
    d = loot_dir()
    try:
        mkd(d)
        with io.open(os.path.join(d, name), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSE:
        pass


# ----------------------------------------------------------------------------------------------
# BLE devices you named / watch / ignore (devices.json: MAC -> {name, watch, alert, ignore})
# ----------------------------------------------------------------------------------------------
DEV_LOCK = threading.Lock()
DEV_CACHE = {"t": 0, "d": {}}


def devices(fresh=False):
    with DEV_LOCK:
        if not fresh and time.time() - DEV_CACHE["t"] < 5:
            return DEV_CACHE["d"]
        try:
            DEV_CACHE["d"] = json.loads(read_text(DEVICES_FILE))
        except (OSError, IOError, ValueError):
            DEV_CACHE["d"] = {}
        DEV_CACHE["t"] = time.time()
        return DEV_CACHE["d"]


def set_device(mac, name=None, watch=None, alert=None, ignore=None):
    mac = mac.upper().strip()
    if not re.match(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$", mac):
        raise RuntimeError("bad MAC address")
    with DEV_LOCK:
        try:
            d = json.loads(read_text(DEVICES_FILE))
        except (OSError, IOError, ValueError):
            d = {}
        e = d.get(mac, {})
        if name is not None:
            e["name"] = name.strip()[:40]
        if watch is not None:
            e["watch"] = bool(watch)
        if alert in ("missing", "arrive", "both"):
            e["alert"] = alert
        if ignore is not None:
            e["ignore"] = bool(ignore)
        if e.get("name") or e.get("watch") or e.get("ignore"):
            d[mac] = e
        else:
            d.pop(mac, None)
        write_text(DEVICES_FILE, jdump(d, indent=1))
        DEV_CACHE["t"] = 0
    return e


# ----------------------------------------------------------------------------------------------
# Bluetooth LE watch on the Bunny's radio (/dev/ttyS1, observer mode)
# ----------------------------------------------------------------------------------------------
class BleWatch(object):
    def __init__(self):
        self.sight = {}          # mac -> [(t, lat, lon)]  trackers only, for "following"
        self.logged = {}         # mac -> last time written to the loot CSV
        self.present = {}        # watched mac -> True/False

    def run(self):
        if not HAS_BLE:
            with SL:
                S["ble"].update({"state": "none", "error": "no Bluetooth radio on the %s" % DEVICE})
            log("no Bluetooth radio (%s): the Bluetooth features are off; TAK, chat, alerts and the console work" % DEVICE)
            return
        while True:
            if not cfgb("BLE"):
                with SL:
                    S["ble"]["state"] = "off"
                time.sleep(10)
                continue
            try:
                self.read()
            except Exception as e:
                with SL:
                    S["ble"]["state"] = "error"
                    S["ble"]["error"] = es(e)
                log("BLE: %s" % es(e), "warning")
            time.sleep(10)

    def setup_radio(self, fd):
        for _ in range(2):                       # Hak5 sets the line twice before talking to the module
            run(["stty", "-F", SERIAL, "speed", "115200", "cs8", "-cstopb", "-parenb", "-echo", "-ixon", "-icanon", "-opost"], 5)
        time.sleep(1)
        os.write(fd, b"AT+ROLE=2")
        time.sleep(0.3)
        os.write(fd, b"AT+RESET")

    def read(self):
        if not os.path.exists(SERIAL):
            raise RuntimeError("no BLE radio at %s (Bash Bunny Mark II only)" % SERIAL)
        fd = os.open(SERIAL, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            if not DRY:
                self.setup_radio(fd)
            with SL:
                S["ble"].update({"state": "listening", "error": "", "since": time.time()})
            log("Bluetooth LE listening on %s (observer mode, passive)" % SERIAL)
            rest, quiet_since = b"", time.time()
            while cfgb("BLE"):
                r, _, _ = select.select([fd], [], [], 5)
                if not r:
                    if time.time() - quiet_since > 120:
                        raise RuntimeError("the BLE radio went quiet - restarting it")
                    continue
                chunk = os.read(fd, 4096)
                if not chunk:
                    raise RuntimeError("serial closed")
                quiet_since = time.time()
                with SL:
                    S["ble"]["bytes"] += len(chunk)
                frames, rest = BLE.parse(rest + chunk)
                for f in frames:
                    self.frame(BLE.describe(f))
        finally:
            os.close(fd)

    def frame(self, f):
        if f["rssi"] < cfgi("BLE_RSSI_MIN", -100):
            return
        now, mac = time.time(), f["mac"]
        dev = devices().get(mac, {})
        with SL:
            S["ble"]["frames"] += 1
            d = S["ble"]["devices"].get(mac)
            if d is None:
                d = S["ble"]["devices"][mac] = {"first": now, "count": 0, "name": "", "company": "", "kind": ""}
            d["last"], d["rssi"] = now, f["rssi"]
            d["count"] += 1
            if f["name"]:
                d["name"] = f["name"]
            if f["company"]:
                d["company"] = f["company"]
            if f["tracker"]:
                d["kind"] = f["tracker"]
            name, kind = d["name"], d["kind"]
        if cfgb("BLE_LOG") and now - self.logged.get(mac, 0) > 3600:
            self.logged[mac] = now
            p = S["pos"]
            loot_line("ble-%s.csv" % time.strftime("%Y%m%d"), "%s,%s,%d,%s,%s,%s,%s,%s" % (
                time.strftime("%Y-%m-%d %H:%M:%S"), mac, f["rssi"], name.replace(",", " "), f["company"], kind,
                "" if p["lat"] is None else "%.6f" % p["lat"], "" if p["lon"] is None else "%.6f" % p["lon"]))
        if dev.get("ignore"):
            return
        if f["rid"] and cfgb("REMOTE_ID"):
            for sd in f["rid"]:
                self.remote_id(mac, sd, f["rssi"])
        if dev.get("watch") and cfgb("BLE_WATCH") and not self.present.get(mac):
            was_missing = mac in self.present
            self.present[mac] = True
            label = dev.get("name") or name or mac
            if was_missing and dev.get("alert", "missing") in ("missing", "both"):
                raise_alert("watched", "info", "Watched BLE device back: %s" % label,
                            "%s %s heard again (%d dBm)" % (tak_btname(label), tak_mac(mac), f["rssi"]), marker=False)
            elif dev.get("alert", "missing") in ("arrive", "both"):
                raise_alert("watched", "warning", "Watched BLE device arrived: %s" % tak_btname(label),
                            "%s heard near %s (%d dBm)" % (tak_mac(mac), cfg("CALLSIGN"), f["rssi"]), key="arrive:" + mac)
        if kind and cfgb("TRACKERS"):
            self.tracker(mac, kind, name, f["rssi"])

    def tracker(self, mac, kind, name, rssi):
        label, is_tag = BLE.KINDS.get(kind, (kind, False))
        shown = "%s%s" % (tak_mac(mac), (' "%s"' % tak_btname(name)) if name else "")
        if not is_tag:
            if cfgb("FLOCK_AXON"):
                raise_alert("surveillance", "warning", "%s nearby" % label, "%s %d dBm near %s" % (shown, rssi, cfg("CALLSIGN")),
                            key="surv:" + mac)
            return
        p, now = S["pos"], time.time()
        s = self.sight.setdefault(mac, [])
        if p["lat"] is not None and (not s or now - s[-1][0] > 30):
            s.append((now, p["lat"], p["lon"]))
            del s[:-60]
        if cfgb("TRACKER_FOLLOW") and self.following(mac):
            raise_alert("following", "critical", "Tracker FOLLOWING: %s" % label,
                        "%s appears to be following %s (%s, seen across %d places over %s)"
                        % (label, cfg("CALLSIGN"), shown, self.places(mac), dur(s[-1][0] - s[0][0])), key="follow:" + mac)
        elif cfgb("TRACKER_ANY"):
            raise_alert("tracker", "warning", "%s nearby" % label, "%s %d dBm near %s" % (shown, rssi, cfg("CALLSIGN")),
                        key="trk:" + mac)

    def places(self, mac):
        pts = []
        for _, la, lo in self.sight.get(mac, []):
            if all(dist_brg(la, lo, a, b)[0] >= cfgi("FOLLOW_MIN_DIST", 200) for a, b in pts):
                pts.append((la, lo))
        return len(pts)

    def following(self, mac):
        s = self.sight.get(mac, [])
        return (len(s) >= 2 and s[-1][0] - s[0][0] >= cfgi("FOLLOW_MIN_SEC", 600)
                and self.places(mac) >= cfgi("FOLLOW_MIN_PLACES", 3))

    def remote_id(self, mac, sd, rssi):
        rec_new = {}
        if not BLE.rid_payload(sd, rec_new):
            return
        now = time.time()
        with SL:
            key = rec_new.get("uas_id") or next((k for k, r in S["drones"].items() if r.get("mac") == mac), mac)
            rec = S["drones"].get(key)
            if rec is None and key != mac and mac in S["drones"]:
                rec = S["drones"].pop(mac)                  # learned its UAS ID: re-key by it
            first = rec is None
            rec = rec or {"mac": mac, "first": now}
            rec.update(rec_new)
            rec.update({"last": now, "rssi": rssi, "mac": mac})
            S["drones"][key] = rec
        if first:
            log("drone (Remote ID) %s" % key)
            loot_line("drones.log", "%s %s mac=%s rssi=%d %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), key, mac, rssi, jdump(rec)))
            raise_alert("drone", "warning", "Drone (Remote ID): %s" % key,
                        "%s, heard by %s over Bluetooth (%d dBm)" % (BLE.UA_TYPES.get(rec.get("ua_type"), "UAS"), cfg("CALLSIGN"), rssi),
                        marker=False, key="drone:" + key)
        if now - rec.get("sent", 0) >= 3 and rec.get("lat") is not None:
            rec["sent"] = now
            drone_cot(key, rec)

    def watch_loop(self):
        while True:
            time.sleep(15)
            if not (cfgb("BLE") and cfgb("BLE_WATCH")) or S["ble"]["state"] != "listening":
                continue
            now, devs = time.time(), devices()
            with SL:
                seen = dict((m, d["last"]) for m, d in S["ble"]["devices"].items())
            for mac, e in devs.items():
                if not e.get("watch"):
                    continue
                last = seen.get(mac, S["ble"]["since"])
                if self.present.get(mac, True) and now - last > cfgi("BLE_MISSING_SEC", 300):
                    self.present[mac] = False             # arrive-only devices: re-armed quietly for the next arrival
                    if e.get("alert", "missing") not in ("missing", "both"):
                        continue
                    label = e.get("name") or mac
                    raise_alert("watched", "warning", "Watched BLE device missing: %s" % tak_btname(label),
                                "%s not heard by %s for %s" % (tak_mac(mac), cfg("CALLSIGN"), dur(now - last)), key="missing:%s:%d" % (mac, last))
            with SL:
                for m in [m for m, d in S["ble"]["devices"].items() if now - d["last"] > 3600]:
                    del S["ble"]["devices"][m]
                for k in [k for k, r in S["drones"].items() if now - r["last"] > 1800]:
                    del S["drones"][k]


def drone_cot(key, r):
    """Drone and operator markers - same types and remarks as PagerTAK (Remote ID is never masked)."""
    uid = "%s.rid.%s" % (my_uid(), re.sub(r"[^A-Za-z0-9_-]", "_", key))
    lines = ["Remote ID (Bluetooth) - %s" % BLE.UA_TYPES.get(r.get("ua_type"), "UAS"), "UAS ID: %s" % key]
    for k, lbl in (("alt_geo", "Geo altitude m"), ("height", "Height m"), ("speed", "Speed m/s"), ("direction", "Heading"),
                   ("operator_id", "Operator ID"), ("self_id", "Self-ID")):
        if r.get(k) is not None:
            lines.append("%s: %s" % (lbl, r[k]))
    lines.append("MAC %s, %d dBm, heard by %s" % (r["mac"], r.get("rssi", 0), cfg("CALLSIGN")))
    track = ""
    if r.get("speed") is not None and r.get("direction") is not None:
        track = '<track speed="%s" course="%s"/>' % (r["speed"], r["direction"])
    TAK.send(marker_event(uid, BLE.drone_cot_type(r.get("ua_type")), "UAS %s" % key[-8:], "\n".join(lines),
                          r["lat"], r["lon"], 30, 30, hae=r.get("alt_geo") or 0, how="m-g", extra=track))
    if r.get("op_lat") is not None:
        TAK.send(marker_event(uid + "-OPR", "a-u-G-E-S-E", "OPR %s" % key[-8:], "Operator / home point of %s" % key,
                              r["op_lat"], r["op_lon"], 30, 60, hae=r.get("op_alt") or 0, how="m-g"))


BLEW = BleWatch()


def ble_summary():
    with SL:
        n = len([d for d in S["ble"]["devices"].values() if time.time() - d["last"] < 300])
        t = len([d for d in S["ble"]["devices"].values() if d["kind"] and time.time() - d["last"] < 300])
        dr = len([r for r in S["drones"].values() if time.time() - r["last"] < 120])
        st = S["ble"]["state"]
    if st == "none":
        return "BLE: no Bluetooth radio on the %s" % DEVICE
    if st != "listening":
        return "BLE: %s" % st
    return "BLE: %d devices in the last 5 min, %d tracker/surveillance, %d drone(s)" % (n, t, dr)


# ----------------------------------------------------------------------------------------------
# status
# ----------------------------------------------------------------------------------------------
def rd(p):
    try:
        return read_text(p).strip()
    except OSE:
        return ""


def default_route():
    for line in rd("/proc/net/route").splitlines()[1:]:
        f = line.split()
        if len(f) >= 3 and f[1] == "00000000" and f[2] != "00000000":
            return socket.inet_ntoa(struct.pack(str("<I"), int(f[2], 16))), f[0]
    return None, None


def usb_host():
    """The computer on the other end of the USB cable (Hak5's GET TARGET_IP / TARGET_HOSTNAME)."""
    t = rd("/var/lib/dhcp/dhcpd.leases")
    ips = re.findall(r"^lease\s+(\S+)", t, re.M)
    names = re.findall(r'client-hostname\s+"([^"]+)"', t)
    return (ips[-1] if ips else ""), (names[-1] if names else "")


DHCP_STATE = os.environ.get("BT_DHCP_STATE", "/tmp/bunnytak-dhcp")


def dhcp_state():
    """What the payload's DHCP client got at boot: (LAN address, router, hostname sent) or blanks."""
    f = rd(DHCP_STATE).split()
    if len(f) >= 2 and f[0] == "lease":
        return f[1], (f[2] if len(f) > 2 and f[2] != "none" else ""), (f[3] if len(f) > 3 else "")
    return "", "", ""


DHCP_LOG = {"seen": None}


def dhcp_log_follow():
    """Copy new lines of logs/dhcp.log (written by payload.txt) into the console log; return the last one."""
    lines = rd(os.path.join(LOGS, "dhcp.log")).splitlines()
    seen = DHCP_LOG["seen"]
    if seen is None:  # first look: this boot's lines
        boots = [i for i, l in enumerate(lines) if " boot: " in l]
        seen = boots[-1] if boots else len(lines)
    elif seen > len(lines):  # the payload trimmed the file
        seen = len(lines)
    for l in lines[seen:]:
        log("dhcp: " + l[20:])
    DHCP_LOG["seen"] = len(lines)
    return lines[-1][20:] if lines else ""


HOSTNAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def iface_ip(n, skip=""):
    rc, out = run(["ip", "-o", "-4", "addr", "show", "dev", n], 5)
    ips = [a for a in re.findall(r"inet\s+(\S+)", out) if not (skip and a.split("/")[0] == skip)]
    if ips:
        return ips[0]
    rc, out = run(["ifconfig", n], 5)
    m = re.search(r"inet addr:(\S+)", out)
    return m.group(1) if m else ""


def status_collect():
    gw, dev = default_route()
    lan_ip, lan_router, lan_name = dhcp_state()
    dhcp_note = dhcp_log_follow()
    hip, hname = ("", "") if lan_ip else usb_host()  # on a router the Bunny's own DHCP server is off
    mem = {}
    for line in rd("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        mem[k] = int(v.split()[0]) if v.split() else 0
    osname = ""
    for line in rd("/etc/os-release").splitlines():
        if line.startswith("PRETTY_NAME="):
            osname = line.split("=", 1)[1].strip('"')
    st = {
        "usb_mode": USB_MODE or "?", "usb_ip": iface_ip("usb0", lan_ip), "host_ip": hip, "host_name": hname,
        "lan_ip": lan_ip, "lan_router": lan_router, "hostname": lan_name or cfg("HOSTNAME") or "bunnytak",
        "hostname_saved": cfg("HOSTNAME") or "bunnytak", "dhcp_note": dhcp_note,
        "uplink": dev or "none", "gateway": gw or "", "firmware": rd("/root/version.txt"),
        "uptime": float((rd("/proc/uptime") or "0").split()[0]), "load": (rd("/proc/loadavg") or "0").split()[0],
        "mem_free_kb": mem.get("MemAvailable", mem.get("MemFree", 0) + mem.get("Cached", 0)), "mem_total_kb": mem.get("MemTotal", 0),
        "os": osname or "Debian", "public_ip": S["status"].get("public_ip", ""), "isp": S["status"].get("isp", ""),
        "python": sys.version.split()[0], "python_ssl": getattr(ssl, "OPENSSL_VERSION", "?"),
        "python_tls12": python_tls_ok(), "openssl": run(["openssl", "version"], 5)[1].strip() if have("openssl") else "",
        "clock": S["clock"], "tls_engine": TAK.engine, "mode": MODE, "loot": loot_dir(),
        "tools": dict((t, have(t)) for t in ("openssl", "ncat", "curl", "tcpdump", "stty", "ntpdate")),
    }
    with SL:
        S["status"] = st
    return st


def status_text():
    st, p = S["status"], S["pos"]
    parts = ["%s %s on a %s%s" % (PRODUCT, VERSION, DEVICE, " (offline log)" if MODE == "offline" else ""),
             "USB: %s %s%s" % (st.get("usb_mode", "?"), st.get("usb_ip", ""),
                               (", host %s %s" % (st.get("host_name", ""), st.get("host_ip", ""))).rstrip() if st.get("host_ip") else ""),
             ] + (["LAN: %s (%s)" % (st["lan_ip"], st.get("hostname", ""))] if st.get("lan_ip") else []) + [
             "Uplink: %s%s" % (st.get("uplink", "none"), (" via " + st["gateway"]) if st.get("gateway") else "")]
    if st.get("public_ip"):
        parts.append("Public IP: %s %s" % (st["public_ip"], st.get("isp", "")))
    if cfgb("BLE") and HAS_BLE:
        parts.append(ble_summary())
    parts.append("Location: %s, +/- %s m" % (p["src"], int(p["ce"]) if p["ce"] < 9999999 else "?"))
    parts.append("Up %s, %d MB free" % (dur(st.get("uptime", 0)), st.get("mem_free_kb", 0) // 1024))
    return "\n".join(parts)


def dur(s):
    s = int(max(0, s))
    if s < 90:
        return "%ds" % s
    if s < 5400:
        return "%dm" % (s // 60)
    if s < 172800:
        return "%dh%02dm" % (s // 3600, (s % 3600) // 60)
    return "%dd%02dh" % (s // 86400, (s % 86400) // 3600)


def fmt_ll(lat, lon):
    return "unknown" if lat is None else "%.5f, %.5f" % (lat, lon)


def dist_brg(a1, o1, a2, o2):
    r = 6371000.0
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, dl = p2 - p1, math.radians(o2 - o1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    d = 2 * r * math.asin(min(1, math.sqrt(a)))
    b = math.degrees(math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)))
    return int(round(d)), int(round((b + 360) % 360))


# ----------------------------------------------------------------------------------------------
# location (no GPS on the Bunny): my ATAK, saved site, manual, public IP
# ----------------------------------------------------------------------------------------------
LOC_ORDER = ["atak", "site", "manual", "ip"]


def sites():
    out = []
    for line in (read_text(SITES).splitlines() if os.path.exists(SITES) else []):
        p = line.split("|")
        if len(p) >= 3:
            try:
                out.append({"name": p[0], "lat": float(p[1]), "lon": float(p[2])})
            except ValueError:
                pass
    return out


def save_site(name, lat, lon):
    rows = [s for s in sites() if s["name"] != name] + [{"name": name, "lat": lat, "lon": lon}]
    write_text(SITES, "".join("%s|%.7f|%.7f\n" % (s["name"].replace("|", "/"), s["lat"], s["lon"]) for s in rows))


IPGEO = {"t": 0, "lat": None, "lon": None}


def ipgeo():
    if MODE == "offline" or time.time() - IPGEO["t"] < 3600:
        return IPGEO
    IPGEO["t"] = time.time()
    try:
        r = _ureq.urlopen(mkreq(cfg("IPGEO_URL")), timeout=10)
        try:
            d = json.loads(r.read().decode("utf-8"))
        finally:
            r.close()
        if "loc" in d:
            IPGEO["lat"], IPGEO["lon"] = [float(v) for v in d["loc"].split(",")]
        elif "lat" in d:
            IPGEO["lat"], IPGEO["lon"] = float(d["lat"]), float(d.get("lon", d.get("lng")))
        with SL:
            S["status"]["public_ip"] = d.get("ip") or d.get("query", "")
            S["status"]["isp"] = d.get("org") or d.get("isp", "")
    except Exception as e:
        IPGEO["t"] = time.time() - 3600 + 120       # try again in 2 minutes (clock or internet not ready yet)
        log("IP geolocation failed: %s" % es(e), "debug")
    return IPGEO


def locate():
    # the public IP (shown in Status) is looked up even when another source gives the location
    if cfgb("IPGEO"):
        ipgeo()
    mode = cfg("LOC_MODE", "auto").lower()
    order = LOC_ORDER if mode not in LOC_ORDER else [mode] + [m for m in LOC_ORDER if m != mode]
    for m in order:
        r = None
        if m == "atak" and cfg("MY_ATAK"):
            with SL:
                for c in S["contacts"].values():
                    if c["callsign"] == cfg("MY_ATAK") and time.time() - c["time"] < cfgi("ANCHOR_MAX_AGE", 1800):
                        r = (c["lat"], c["lon"], max(10, c["ce"] if c["ce"] < 9999999 else 10), 0)
        elif m == "site" and cfg("SITE"):
            for s in sites():
                if s["name"] == cfg("SITE"):
                    r = (s["lat"], s["lon"], 10, 0)
        elif m == "manual" and cfg("MANUAL_LAT") and cfg("MANUAL_LON"):
            try:
                r = (float(cfg("MANUAL_LAT")), float(cfg("MANUAL_LON")), 10, 0)
            except ValueError:
                pass
        elif m == "ip" and cfgb("IPGEO"):
            g = ipgeo()
            if g["lat"] is not None:
                r = (g["lat"], g["lon"], 25000, 0)
        if r:
            with SL:
                changed = S["pos"]["src"] != m
                S["pos"] = {"lat": r[0], "lon": r[1], "ce": r[2], "hae": r[3], "src": m, "time": time.time()}
            if changed:
                log("location from %s: %s" % (m, fmt_ll(r[0], r[1])))
                save_state()
            return


# ----------------------------------------------------------------------------------------------
# loops
# ----------------------------------------------------------------------------------------------
def sa_loop():
    while True:
        try:
            status_collect()
            locate()
            if TAK.connected():
                TAK.send(sa_event())
            led()
        except Exception as e:
            log("SA: %s" % es(e), "warning")
            traceback.print_exc()
        time.sleep(max(10, cfgi("SA_INTERVAL", 30)))


def housekeeping():
    last_cert = last_clock = 0
    while True:
        time.sleep(15)
        scan_certs()
        now = time.time()
        if now - last_cert > 3600:
            last_cert = now
            cert_check()
        if now - last_clock > 60:
            last_clock = now
            clock_save()
        with SL:
            for k in [k for k, c in S["contacts"].items() if (c.get("stale") or c["time"] + 900) < now - 3600]:
                del S["contacts"][k]
        led()


# ----------------------------------------------------------------------------------------------
# Bluetooth survey data package (MANIFEST v2), like the other payloads' site survey
# ----------------------------------------------------------------------------------------------
def survey_build():
    now = time.time()
    muid = "%s.survey.%s" % (my_uid(), uuid.uuid4().hex[:8])
    name = "%s-ble-survey-%s" % (re.sub(r"[^A-Za-z0-9_-]", "_", cfg("CALLSIGN")), time.strftime("%Y%m%d-%H%M", time.localtime(now)))
    devs = devices()
    with SL:
        seen = sorted(S["ble"]["devices"].items(), key=lambda kv: -kv[1]["last"])
        drones = dict(S["drones"])
        alerts = list(S["alerts"][-50:])
        p = dict(S["pos"])
    summary = ["%s Bluetooth survey - %s" % (cfg("CALLSIGN"), time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(now))), "",
               status_text(), "", "%d BLE devices heard in the last hour, %d tracker/surveillance, %d drone(s)" % (
                   len(seen), len([1 for _, d in seen if d["kind"]]), len(drones)), ""]
    csv = ["mac,name,company,kind,rssi,first_seen,last_seen,count,your_name,watched"]
    for m, d in seen:
        e = devs.get(m, {})
        csv.append("%s,%s,%s,%s,%s,%s,%s,%d,%s,%s" % (
            tak_mac(m), tak_btname(d["name"]).replace(",", " "), d["company"], d["kind"], d.get("rssi", ""),
            iso(d["first"]), iso(d["last"]), d["count"], tak_btname(e.get("name", "")).replace(",", " "), "yes" if e.get("watch") else ""))
        if d["kind"]:
            summary.append("%-17s %-26s %s dBm  %s" % (tak_mac(m), BLE.KINDS.get(d["kind"], (d["kind"],))[0], d.get("rssi", ""),
                                                       tak_btname(d["name"])))
    altxt = ["%s [%s] %s - %s" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(a["time"])), a["level"], a["title"], a["detail"]) for a in alerts]
    drtxt = ["%s %s" % (k, jdump(r)) for k, r in drones.items()]
    marker = marker_event(muid, "b-m-p-s-m", "%s BLE survey %s" % (cfg("CALLSIGN"), time.strftime("%m-%d %H:%M", time.localtime(now))),
                          "Bluetooth survey by %s\n%d devices, see the data package." % (cfg("CALLSIGN"), len(seen)),
                          p["lat"], p["lon"], p["ce"], 7 * 86400)
    files = {"survey/summary.txt": "\n".join(summary) + "\n", "survey/ble-devices.csv": "\n".join(csv) + "\n",
             "survey/alerts.txt": "\n".join(altxt) + "\n", "survey/drones.txt": "\n".join(drtxt) + "\n",
             "survey/survey.cot": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + marker}
    manifest = ['<MissionPackageManifest version="2">', " <Configuration>",
                '  <Parameter name="uid" value="%s"/>' % uuid.uuid4(), '  <Parameter name="name" value="%s"/>' % x(name),
                '  <Parameter name="onReceiveDelete" value="false"/>', " </Configuration>", " <Contents>"]
    for f in sorted(files):
        manifest.append('  <Content ignore="false" zipEntry="%s"><Parameter name="uid" value="%s"/></Content>' % (f, muid))
    manifest += [" </Contents>", "</MissionPackageManifest>"]
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
    z.writestr(str("MANIFEST/manifest.xml"), ("\n".join(manifest) + "\n").encode("utf-8"))
    for f, t in sorted(files.items()):
        z.writestr(str(f), t.encode("utf-8"))
    z.close()
    data = buf.getvalue()
    mkd(loot_dir())
    write_bytes(os.path.join(loot_dir(), name + ".zip"), data)
    return name + ".zip", data, marker


def marti_upload(name, data):
    tls = cfg("TAK_PROTO") == "tls"
    base_url = "%s://%s:%s" % ("https" if tls else "http", cfg("TAK_HOST"), cfg("API_PORT", "8443" if tls else "8080"))
    ctx = None
    if tls:
        ctx = tls_client_ctx()
        ctx.load_cert_chain(os.path.join(CERTS, "client.pem"))
        ca = os.path.join(CERTS, "ca.pem")
        if os.path.exists(ca):
            ctx.load_verify_locations(ca)
            ctx.verify_mode = ssl.CERT_REQUIRED
    h = hashlib.sha256(data).hexdigest()
    bnd = "----BunnyTAK" + uuid.uuid4().hex
    body = (("--%s\r\nContent-Disposition: form-data; name=\"assetfile\"; filename=\"%s\"\r\n"
             "Content-Type: application/x-zip-compressed\r\n\r\n" % (bnd, name)).encode() + data
            + ("\r\n--%s--\r\n" % bnd).encode())
    q = urlencode({str("hash"): h, str("filename"): name.encode("utf-8") if PY2 else name, str("creatorUid"): my_uid()})
    req = mkreq("%s/Marti/sync/missionupload?%s" % (base_url, q), data=body,
                headers={"Content-Type": "multipart/form-data; boundary=" + bnd})
    kw = {"context": ctx} if ctx is not None else {}
    try:
        r = _ureq.urlopen(req, timeout=120, **kw)
        try:
            url = r.read().decode("utf-8", "replace").strip()
        finally:
            r.close()
    except HTTPError as e:
        raise RuntimeError("TAK Server refused the upload: HTTP %d" % e.code)
    except (URLError, socket.error) as e:
        raise RuntimeError("cannot reach the TAK Server API (%s): %s" % (base_url, es(getattr(e, "reason", e))))
    if not url.startswith("http"):
        url = "%s/Marti/sync/content?hash=%s" % (base_url, h)
    try:
        put = mkreq("%s/Marti/api/sync/metadata/%s/tool" % (base_url, h), data=b"public",
                    headers={"Content-Type": "text/plain"}, method="PUT")
        _ureq.urlopen(put, timeout=30, **kw).close()
    except Exception:
        pass
    return url, h


def survey_send(to):
    if to and to != "upload" and to not in dm_targets():
        raise RuntimeError("no TAK contact called %s" % to)
    name, data, marker = survey_build()
    url, h = marti_upload(name, data)
    TAK.send(marker, queue=True)
    if to == "upload":
        log("survey %s uploaded to the TAK Server" % name)
        return "%s uploaded to the TAK Server's data packages" % name
    dest = ""
    if to:
        dest = '<marti><dest callsign="%s"/></marti>' % x(to)
    p = S["pos"]
    ev = (ev_open(text_type(uuid.uuid4()), "b-f-t-r", 600) + point_xml(p["lat"], p["lon"], p["ce"]) + "<detail>"
          + '<fileshare filename="%s" senderUrl="%s" sizeInBytes="%d" sha256="%s" senderUid="%s" senderCallsign="%s" name="%s"/>'
          % (x(name), x(url), len(data), h, x(my_uid()), x(cfg("CALLSIGN")), x(name[:-4]))
          + '<ackrequest uid="%s" ackrequested="true" tag="%s"/>%s</detail></event>' % (uuid.uuid4(), x(name[:-4]), dest))
    TAK.send(ev, queue=True)
    log("survey %s sent to %s" % (name, to or "everyone"))
    return "%s sent to %s" % (name, to or "everyone")


# ----------------------------------------------------------------------------------------------
# map tiles, cached on the Bunny so the web map works offline (same sources as TurtleTAK)
# ----------------------------------------------------------------------------------------------
TILE_SOURCES = {
    "usgs_topo": ("USGS Topo", "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}", 16, True),
    "usgs_imagery": ("USGS Imagery", "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}", 16, True),
    "usgs_hybrid": ("USGS Imagery + Topo", "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryTopo/MapServer/tile/{z}/{y}/{x}", 16, True),
    "osm": ("OpenStreetMap (live only)", "https://tile.openstreetmap.org/{z}/{x}/{y}.png", 19, False),
}


class Tiles(object):
    def __init__(self):
        self.job = None
        self.lock = threading.Lock()
        self.size = None
        self.count = 0

    def root(self):
        return os.path.join(BASE, "tiles")

    def path(self, src, z, x_, y):
        return os.path.join(self.root(), src, text_type(z), text_type(x_), "%d.tile" % y)

    def fetch(self, src, z, x_, y):
        url = TILE_SOURCES[src][1].format(z=z, x=x_, y=y)
        r = _ureq.urlopen(mkreq(url, headers={"User-Agent": "BunnyTAK/%s (Bash Bunny)" % VERSION}), timeout=10)
        try:
            data = r.read()
        finally:
            r.close()
        if len(data) < 64:
            raise ValueError("empty tile")
        fp = self.path(src, z, x_, y)
        if self.size is None or self.size < cfgi("TILE_CACHE_MB", 300) * 1048576:
            mkd(os.path.dirname(fp))
            write_bytes(fp, data)
            if self.size is not None:
                self.size += len(data)
        return data

    def get(self, src, z, x_, y):
        if src not in TILE_SOURCES or z > TILE_SOURCES[src][2]:
            return None
        fp = self.path(src, z, x_, y)
        if os.path.exists(fp):
            with open(fp, "rb") as fh:
                return fh.read()
        if MODE == "offline":
            return None
        try:
            return self.fetch(src, z, x_, y)
        except Exception:
            return None

    def measure(self):
        total = n = 0
        for d, _, fs in os.walk(self.root()):
            for f in fs:
                total += os.path.getsize(os.path.join(d, f))
                n += 1
        self.size, self.count = total, n
        return total

    @staticmethod
    def tile_range(s_, w, n, e, z):
        def xy(lat, lon):
            lat = max(-85.05, min(85.05, lat))
            k = 2 ** z
            xt = int((lon + 180) / 360 * k)
            yt = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * k)
            return min(k - 1, max(0, xt)), min(k - 1, max(0, yt))
        x0, y0 = xy(n, w)
        x1, y1 = xy(s_, e)
        return x0, x1, y0, y1

    def plan(self, b, zmin, zmax):
        total = 0
        for z in range(zmin, zmax + 1):
            x0, x1, y0, y1 = self.tile_range(b["s"], b["w"], b["n"], b["e"], z)
            total += (x1 - x0 + 1) * (y1 - y0 + 1)
        return total

    def download(self, src, b, zmin, zmax):
        if src not in TILE_SOURCES or not TILE_SOURCES[src][3]:
            raise RuntimeError("%s can't be saved for offline use - pick a USGS map" % TILE_SOURCES.get(src, ("that map",))[0])
        zmax = min(zmax, TILE_SOURCES[src][2])
        n = self.plan(b, zmin, zmax)
        if n > cfgi("TILE_MAX_DOWNLOAD", 20000):
            raise RuntimeError("that is %d tiles - zoom in, or lower the top zoom (limit TILE_MAX_DOWNLOAD %s)" % (n, cfg("TILE_MAX_DOWNLOAD")))
        with self.lock:
            if self.job and self.job.get("running"):
                raise RuntimeError("a map download is already running")
            self.job = {"running": True, "total": n, "done": 0, "saved": 0, "failed": 0, "src": src, "started": time.time()}
        self.measure()
        bg(self._run, src, b, zmin, zmax)
        return "saving %d tiles of %s for offline use" % (n, TILE_SOURCES[src][0])

    def _run(self, src, b, zmin, zmax):
        j = self.job
        try:
            for z in range(zmin, zmax + 1):
                x0, x1, y0, y1 = self.tile_range(b["s"], b["w"], b["n"], b["e"], z)
                for x_ in range(x0, x1 + 1):
                    for y in range(y0, y1 + 1):
                        if not j.get("running"):
                            return
                        if not os.path.exists(self.path(src, z, x_, y)):
                            if self.size is not None and self.size >= cfgi("TILE_CACHE_MB", 300) * 1048576:
                                j["error"] = "tile cache is full (TILE_CACHE_MB)"
                                return
                            try:
                                self.fetch(src, z, x_, y)
                                j["saved"] += 1
                            except Exception:
                                j["failed"] += 1
                            time.sleep(0.05)
                        j["done"] += 1
        finally:
            j["running"] = False
            j["finished"] = time.time()
            log("map download: %d saved, %d failed, %d already there" % (j["saved"], j["failed"], j["done"] - j["saved"] - j["failed"]))

    def clear(self):
        shutil.rmtree(self.root(), ignore_errors=True)
        self.size = 0
        return "tile cache cleared"

    def status(self):
        if self.size is None:
            self.size = 0
            bg(self.measure)
        return {"root": self.root(), "mb": round((self.size or 0) / 1048576.0, 1), "limit_mb": cfgi("TILE_CACHE_MB", 300),
                "job": self.job, "sources": dict((k, v[0]) for k, v in TILE_SOURCES.items()), "source": cfg("MAP_SOURCE", "usgs_topo"),
                "offline_ok": dict((k, v[3]) for k, v in TILE_SOURCES.items())}


TILES = Tiles()


# ----------------------------------------------------------------------------------------------
# web console
# ----------------------------------------------------------------------------------------------
SESSIONS = {}
SECRET_KEYS = {"WEB_PASS_HASH", "CLIENT_PASSWORD", "CA_PASSWORD"}


def hash_pw(pw, salt=None):
    salt = salt or binascii.hexlify(os.urandom(8)).decode()
    h = hashlib.pbkdf2_hmac(str("sha256"), pw.encode("utf-8"), salt.encode(), 40000)
    return "pbkdf2$%s$%s" % (salt, binascii.hexlify(h).decode())


def check_pw(pw, stored):
    try:
        _, salt, _h = stored.split("$")
        return hmac.compare_digest(hash_pw(pw, salt), stored)
    except ValueError:
        return False


def queue_len():
    try:
        return len(read_text(QUEUE).splitlines())
    except OSE:
        return 0


def state_json():
    devs = devices()
    with SL:
        now = time.time()
        p = S["pos"]
        contacts = []
        for u, c in S["contacts"].items():
            d = dict(c, uid=u, age=int(now - c["time"]))
            if p["lat"] is not None:
                d["dist"], d["brg"] = dist_brg(p["lat"], p["lon"], c["lat"], c["lon"])
            contacts.append(d)
        for c in contacts:     # TAK users (ATAK, WinTAK, iTAK...) vs everything else on the map
            c["user"] = c["type"].startswith("a-f-G-U-C") or bool(c.get("team")) or bool(c.get("endpoint"))
        contacts.sort(key=lambda c: c.get("dist", 0))
        users = [c for c in contacts if c["user"]]
        contacts = users + [c for c in contacts if not c["user"]][:400]
        ble = []
        for m, d in S["ble"]["devices"].items():
            e = devs.get(m, {})
            ble.append(dict(d, mac=m, my_name=e.get("name", ""), watch=e.get("watch", False), alert=e.get("alert", "missing"),
                            ignore=e.get("ignore", False), missing=BLEW.present.get(m) is False))
        for m, e in devs.items():                       # watched devices not heard yet
            if m not in S["ble"]["devices"] and (e.get("watch") or e.get("name")):
                ble.append({"mac": m, "my_name": e.get("name", ""), "watch": e.get("watch", False), "alert": e.get("alert", "missing"),
                            "ignore": e.get("ignore", False), "missing": BLEW.present.get(m) is False, "name": "", "company": "",
                            "kind": "", "last": 0, "first": 0, "count": 0, "rssi": None})
        ble.sort(key=lambda d: (not d["watch"], not d["kind"], -d["last"]))
        out = {"product": PRODUCT, "version": VERSION + ((" (%s)" % BUILD) if BUILD else ""), "device": DEVICE, "mode": MODE, "callsign": cfg("CALLSIGN"),
               "uid": my_uid(), "now": now, "uptime": now - S["started"],
               "tak": dict(S["tak"], host=cfg("TAK_HOST"), port=cfg("TAK_PORT"), proto=cfg("TAK_PROTO"), queued=queue_len()),
               "pos": p, "status": S["status"], "contacts": contacts, "chat": S["chat"][-150:], "unread": S["unread"],
               "dm_targets": sorted(dm_targets(), key=lambda n: n.lower()),
               "alerts": S["alerts"][-100:][::-1], "alert_kinds": ALERT_KINDS, "quiet": in_quiet_hours(),
               "ble": {"state": S["ble"]["state"], "error": S["ble"]["error"], "frames": S["ble"]["frames"],
                       "bytes": S["ble"]["bytes"], "since": S["ble"]["since"], "summary": ble_summary(), "devices": ble[:400]},
               "drones": [dict(r, key=k) for k, r in S["drones"].items()],
               "cert": S.get("cert", {}), "tiles": TILES.status(), "sites": sites(), "status_text": status_text(),
               "certs": dict((f, os.path.exists(os.path.join(CERTS, f))) for f in ("client.pem", "ca.pem"))}
    return jdump(out, default=text_type).encode("utf-8")


def action(a, d):
    if a == "chat":
        t = (d.get("text") or "").strip()[:1000]
        if not t:
            raise RuntimeError("empty message")
        return "sent" if chat_send(t, d.get("to") or None) else "queued (TAK offline)"
    if a == "chat_read":
        with SL:
            S["unread"] = 0
        led()
        return "read"
    if a == "chat_delete":
        # one message, by its TAK message id (or its time when it has none)
        mid, when = d.get("id") or "", d.get("time")
        with SL:
            n = len(S["chat"])
            S["chat"] = [m for m in S["chat"] if not ((mid and m.get("id") == mid) or
                                                      (not mid and when is not None and abs(m.get("time", 0) - float(when)) < 0.001))]
            gone = n - len(S["chat"])
        if not gone:
            raise RuntimeError("message not found")
        save_state()
        return "deleted"
    if a == "chat_clear":
        with SL:
            S["chat"] = []
            S["unread"] = 0
        save_state()
        led()
        return "chat cleared"
    if a == "clear_alerts":
        with SL:
            S["alerts"] = []
        save_state()
        return "cleared"
    if a == "test_alert":
        raise_alert("test", "warning", "Test alert", "This is a BunnyTAK test alert.")
        return "sent"
    if a == "reconnect":
        TAK.reconnect()
        return "reconnecting"
    if a == "send_sa":
        locate()
        return "sent" if TAK.send(sa_event()) else "TAK offline"
    if a == "set_pos":
        lat, lon = float(d["lat"]), float(d["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise RuntimeError("bad coordinates")
        ch = {"MANUAL_LAT": "%.7f" % lat, "MANUAL_LON": "%.7f" % lon}
        if d.get("site"):
            save_site(d["site"].strip()[:40], lat, lon)
            ch = {"SITE": d["site"].strip()[:40], "LOC_MODE": "site"}
        elif cfg("LOC_MODE") not in ("manual", "auto"):
            ch["LOC_MODE"] = "manual"
        cfg_set(ch)
        locate()
        TAK.send(sa_event())
        return "location set"
    if a == "enroll":
        enroll(d.get("user", ""), d.get("password", ""))
        return "enrolled"
    if a == "set_password":
        pw = d.get("password", "")
        if len(pw) < 8:
            raise RuntimeError("use at least 8 characters")
        cfg_set({"WEB_PASS_HASH": hash_pw(pw)})
        return "password changed"
    if a == "set_device":
        e = set_device(d.get("mac", ""), d.get("name"), d.get("watch"), d.get("alert"), d.get("ignore"))
        return "saved %s" % (e.get("name") or d.get("mac"))
    if a == "clock_sync":
        return S["clock"] if clock_sync() else "could not get the time (no internet?)"
    if a == "send_survey":
        return survey_send((d.get("to") or "").strip())
    if a == "tiles_download":
        b = dict((k, float(d["bounds"][k])) for k in ("s", "w", "n", "e"))
        return TILES.download(d.get("src") or cfg("MAP_SOURCE"), b, int(d.get("zmin", 1)), int(d.get("zmax", 15)))
    if a == "tiles_plan":
        b = dict((k, float(d["bounds"][k])) for k in ("s", "w", "n", "e"))
        src = d.get("src") or cfg("MAP_SOURCE")
        return "%d tiles" % TILES.plan(b, int(d.get("zmin", 1)), min(int(d.get("zmax", 15)), TILE_SOURCES.get(src, ("", "", 16))[2]))
    if a == "tiles_stop":
        if TILES.job:
            TILES.job["running"] = False
        return "stopping"
    if a == "tiles_clear":
        return TILES.clear()
    if a == "restore_certs":
        return restore_certs()
    if a == "diagnose":
        return "\n".join(diagnose())
    if a == "port_check":
        return port_check()
    raise RuntimeError("unknown action")


PORT_CHECKS = [
    ("Interfaces", "ip -br link 2>/dev/null || ip link; echo; ip -br addr 2>/dev/null || ip addr"),
    ("USB network (usb0)", "echo \"address $(cat /sys/class/net/usb0/address 2>/dev/null), state $(cat /sys/class/net/usb0/operstate 2>/dev/null)\"; "
                           "echo \"interfaces: $(ls /sys/class/net | tr '\\n' ' ')\""),
    ("Routes", "ip route"),
    ("DNS servers", "grep -v '^#' /etc/resolv.conf"),
    ("Reach the host / router and the internet",
     "gw=$(ip route | awk '/^default/ {print $3; exit}'); echo \"default gateway: ${gw:-none}\"; "
     "[ -n \"$gw\" ] && ping -c 1 -W 2 \"$gw\" | grep -E 'bytes from|100% packet loss'; "
     "ping -c 1 -W 3 8.8.8.8 | grep -E 'bytes from|100% packet loss'"),
    ("Neighbours (ARP)", "ip neigh"),
    ("The Bunny's own DHCP server (for a laptop)", "systemctl is-active isc-dhcp-server 2>&1"),
    ("LAN address from a router (DHCP)", "cat /tmp/bunnytak-dhcp 2>/dev/null; echo; tail -n 12 %s 2>/dev/null"),
    ("Listening ports", "netstat -ltn 2>/dev/null || ss -ltn"),
]


def port_check():
    """Read-only checks of the Bunny's USB network, routes, DNS and DHCP, and whether the TAK Server's
    port answers. Shown in the web console (Setup > Port check), so no SSH is needed."""
    out = ["%s %s port check, %s, %s, USB %s" % (PRODUCT, VERSION, time.strftime("%Y-%m-%d %H:%M:%S"), DEVICE, USB_MODE or "?")]
    for title, cmd in PORT_CHECKS:
        if "%s" in cmd:
            cmd = cmd % os.path.join(LOGS, "dhcp.log")
        rc, txt = run(["sh", "-c", cmd], timeout=15)
        out.append("== %s\n%s" % (title, txt.strip() or "(nothing)"))
    host, port = cfg("TAK_HOST"), cfgi("TAK_PORT", 8089)
    lines = []
    for name in (host, "google.com"):
        try:
            lines.append("%s -> %s" % (name, ", ".join(sorted(set(a[4][0] for a in socket.getaddrinfo(name, None, socket.AF_INET))))))
        except Exception as e:
            lines.append("%s -> FAILED (%s)" % (name, es(e)))
    out.append("== Name lookup\n" + "\n".join(lines))
    t0 = time.time()
    try:
        sk = socket.create_connection((host, port), 6)
        sk.close()
        txt = "%s:%d answers (%d ms)" % (host, port, (time.time() - t0) * 1000)
    except Exception as e:
        txt = "%s:%d FAILED (%s)" % (host, port, es(e))
    out.append("== TAK Server port\n" + txt)
    txt = "\n\n".join(out)
    try:      # also over SSH: /root/bunnytak/logs/port-check.txt
        write_text(os.path.join(LOGS, "port-check.txt"), txt[:60000] + "\n")
    except OSE:
        pass
    return txt


def diagnose():
    host, port, proto = cfg("TAK_HOST"), cfgi("TAK_PORT", 8089), cfg("TAK_PROTO", "tls").lower()
    out = ["Server: %s:%d (%s)" % (host, port, proto)]
    gw, dev = default_route()
    out.append("0. Route: %s. DNS: %s. Clock: %s" % (
        ("default via %s on %s" % (gw, dev)) if gw else "NO DEFAULT ROUTE - share the host's internet (README: Getting online)",
        ", ".join(re.findall(r"^nameserver\s+(\S+)", rd("/etc/resolv.conf"), re.M)) or "none", S["clock"] or "not synced"))
    try:
        socket.inet_aton(host)
        out.append("1. DNS: %s is an IP address" % host)
    except (socket.error, OSError):
        try:
            ips = [ai[4][0] for ai in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)]
            out.append("1. DNS: OK -> %s" % ips[0])
        except socket.gaierror as e:
            out.append("1. DNS: FAILED - %s. Check the name, or use the server's IP address." % es(e))
            return out
    if proto == "udp":
        out.append("2. UDP: send-only, nothing to test")
        return out
    try:
        t0 = time.time()
        raw = socket.create_connection((host, port), timeout=10)
        out.append("2. TCP %d: OK (%d ms)" % (port, (time.time() - t0) * 1000))
    except (socket.error, OSError) as e:
        out.append("2. TCP %d: FAILED - %s. Check the port, a firewall, or the host's internet sharing." % (port, es(e)))
        return out
    if proto != "tls":
        raw.close()
        out.append("3. TLS: not used (tcp)")
        return out
    raw.close()
    client, ca = os.path.join(CERTS, "client.pem"), os.path.join(CERTS, "ca.pem")
    if not os.path.exists(client):
        out.append("3. TLS: no client certificate loaded")
        return out
    for kind, f in (("client", client), ("ca", ca)):
        if os.path.exists(f):
            try:
                pem_check(kind, f)
                out.append("3%s. %s file: OK (%s)" % ("a" if kind == "client" else "b", "Client certificate" if kind == "client" else "Truststore", pem_summary(f)))
            except RuntimeError as e:
                out.append("3. %s file: BROKEN - %s" % (kind, es(e)))
                return out
    try:
        probe = TakLink()
        s = probe.open()
        s.settimeout(3)
        out.append("3. TLS: OK (%s engine)" % probe.engine)
        try:
            s.recv(4096)
            out.append("4. Server accepted the client certificate")
        except socket.timeout:
            out.append("4. Server accepted the client certificate (connection held open)")
        except (socket.error, ssl.SSLError, OSError) as e:
            out.append("4. Server REJECTED the client certificate: %s (wrong CA / revoked / not enrolled?)" % es(e))
        s.close()
    except Exception as e:
        out.append("3. TLS: FAILED - %s" % es(e))
    return out


class Web(BaseHTTPRequestHandler):
    server_version = "BunnyTAK"
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def send(self, code, body=b"", ctype="application/json", extra=()):
        self.send_response(code)
        self.send_header(str("Content-Type"), str(ctype))
        self.send_header(str("Content-Length"), str(len(body)))
        if not any(k == "Cache-Control" for k, _ in extra):
            self.send_header(str("Cache-Control"), str("no-store"))
        self.send_header(str("X-Frame-Options"), str("DENY"))
        for k, v in extra:
            self.send_header(str(k), v.encode("utf-8") if PY2 else v)
        self.end_headers()
        self.wfile.write(body)

    def hdr(self, k):
        v = self.headers.get(k) or ""
        if not v:
            return None
        v = unquote(nat(v))
        return v.decode("utf-8", "replace") if isinstance(v, bytes) else v

    def session(self):
        m = re.search(r"bt_session=([0-9a-f]{32})", self.headers.get("Cookie") or "")
        s = m and SESSIONS.get(m.group(1))
        return bool(s and s > time.time())

    def body(self, limit=64 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise RuntimeError("too large")
        return self.rfile.read(n)

    def jbody(self):
        b = self.body()
        return json.loads(b.decode("utf-8") if b else "{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(APP, "index.html"), "rb") as fh:
                return self.send(200, fh.read(), "text/html; charset=utf-8")
        if path.startswith("/static/") and re.match(r"^/static/[a-z0-9_.-]+$", path):
            fp = os.path.join(APP, "static", path[8:])
            if os.path.exists(fp):
                with open(fp, "rb") as fh:
                    data = fh.read()
                return self.send(200, data, "text/css" if fp.endswith(".css") else "application/javascript",
                                 extra=[("Cache-Control", "max-age=86400")])
            return self.send(404)
        if not self.session():
            return self.send(401, b'{"login":true}')
        if path == "/api/state":
            return self.send(200, state_json())
        if path == "/api/cfg":
            with CFG_LOCK:
                c = [{"key": k, "value": ("" if k in SECRET_KEYS and CFG.get(k) else CFG.get(k, v)) if v is not None else None,
                      "set": bool(CFG.get(k)), "secret": k in SECRET_KEYS, "section": v is None} for k, v in DEFAULTS]
            return self.send(200, jdump(c).encode("utf-8"))
        m = re.match(r"^/tiles/([a-z_]+)/(\d+)/(\d+)/(\d+)$", path)
        if m:
            data = TILES.get(m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)))
            if data is None:
                return self.send(404)
            return self.send(200, data, "image/png" if data[:4] == b"\x89PNG" else "image/jpeg")
        if path == "/api/survey":
            fname, body, _ = survey_build()
            return self.send(200, body, "application/octet-stream", extra=[("Content-Disposition", 'attachment; filename="%s"' % fname)])
        if path == "/api/log":
            if "prev=1" in self.path:
                txt = rd(PREV_LOG) or "(no log from before the last restart)"
                return self.send(200, txt.encode("utf-8"), "text/plain; charset=utf-8")
            with LOG_LOCK:
                return self.send(200, "\n".join(LOGQ[-250:]).encode("utf-8"), "text/plain; charset=utf-8")
        self.send(404, b'{"error":"not found"}')

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/login":
                d = self.jbody()
                time.sleep(0.5)
                if check_pw(d.get("password", ""), cfg("WEB_PASS_HASH")):
                    sid = binascii.hexlify(os.urandom(16)).decode()
                    SESSIONS[sid] = time.time() + 12 * 3600
                    return self.send(200, b'{"ok":true}', extra=[("Set-Cookie", "bt_session=%s; HttpOnly; SameSite=Strict; Path=/" % sid)])
                log("web login failed from %s" % self.client_address[0], "warning")
                return self.send(403, b'{"error":"wrong password"}')
            if not self.session():
                return self.send(401, b'{"login":true}')
            if self.headers.get("X-BT") != "1":
                return self.send(403, b'{"error":"missing header"}')
            if path == "/api/logout":
                m = re.search(r"bt_session=([0-9a-f]{32})", self.headers.get("Cookie") or "")
                if m:
                    SESSIONS.pop(m.group(1), None)
                return self.send(200, b'{"ok":true}')
            if path == "/api/action":
                d = self.jbody()
                return self.send(200, jdump({"ok": True, "msg": action(d.get("action"), d)}).encode("utf-8"))
            if path == "/api/cfg":
                d = self.jbody()
                known = set(k for k, v in DEFAULTS if v is not None) - {"WEB_PASS_HASH", "UID"}
                ch = dict((k, v) for k, v in d.items() if k in known and not (k in SECRET_KEYS and v == ""))
                if "HOSTNAME" in ch:
                    ch["HOSTNAME"] = (ch["HOSTNAME"] or "").strip().lower()
                    if not HOSTNAME_RE.match(ch["HOSTNAME"]):
                        raise RuntimeError("hostname: use 1 to 63 letters, numbers or dashes, with no dash at the start or end")
                if "NET_DHCP" in ch and ch["NET_DHCP"] not in ("auto", "off"):
                    raise RuntimeError("NET_DHCP: auto or off")
                cfg_set(ch)
                if set(ch) & {"TAK_HOST", "TAK_PORT", "TAK_PROTO", "TAK_VERIFY_HOST", "TLS_ENGINE"}:
                    TAK.reconnect()
                if "LED" in ch:
                    LED_STATE["shown"] = None
                    led()
                log("settings changed in the web console: %s" % ", ".join(sorted(ch)))
                boot = " (takes effect after the next boot)" if set(ch) & {"HOSTNAME", "NET_DHCP", "NET_MODE", "OFFLINE_SWITCH", "HOST_GW", "DNS"} else ""
                return self.send(200, jdump({"ok": True, "msg": "saved %d setting(s)%s" % (len(ch), boot)}).encode("utf-8"))
            if path == "/api/upload":
                name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(self.hdr("X-Filename") or "upload.bin"))[:80]
                low = name.lower()
                if not low.endswith((".zip", ".p12", ".pfx", ".pem")):
                    raise RuntimeError("upload a .zip connection package, .p12 or .pem")
                dest = os.path.join(CERTS, name)
                write_bytes(dest, self.body(limit=8 * 1024 * 1024), 0o600)
                kind = (self.hdr("X-Cert-Kind") or "").lower()
                try:
                    if low.endswith(".zip"):
                        import_package(dest, self.hdr("X-Client-Password"), self.hdr("X-CA-Password"))
                        msg = "connection package imported"
                    elif low.endswith((".p12", ".pfx")):
                        kind = kind if kind in ("client", "ca") else cert_kind(name)
                        setting = "CLIENT_PASSWORD" if kind == "client" else "CA_PASSWORD"
                        cfg_set({setting: p12_to_pem(dest, kind, [self.hdr("X-Cert-Password"), cfg(setting), "atakatak"])})
                        msg = "%s imported" % ("client certificate" if kind == "client" else "truststore")
                    else:
                        kind = kind if kind in ("client", "ca") else cert_kind(name)
                        save_cert_files(**{kind: read_text(dest)})
                        msg = "saved as %s.pem" % kind
                finally:
                    if os.path.exists(dest):
                        os.unlink(dest)
                TAK.reconnect()
                return self.send(200, jdump({"ok": True, "msg": msg}).encode("utf-8"))
            self.send(404, b'{"error":"not found"}')
        except Exception as e:
            log("web %s: %s" % (path, es(e)), "warning")
            self.send(400, jdump({"ok": False, "error": es(e)}).encode("utf-8"))


class WebServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def web_run():
    if not cfgb("WEB"):
        return
    port = cfgi("WEB_PORT", 8484)
    try:
        srv = WebServer((cfg("WEB_BIND", "0.0.0.0"), port), Web)
    except (socket.error, OSError) as e:
        log("web console could not use port %d: %s" % (port, es(e)), "error")
        return
    log("web console on http://172.16.64.1:%d from the host (bound to %s, every interface)" % (port, cfg("WEB_BIND")))
    srv.serve_forever()


def first_run_password():
    if cfg("WEB_PASS_HASH"):
        return
    pw = "".join(random.SystemRandom().choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))
    cfg_set({"WEB_PASS_HASH": hash_pw(pw)})
    note = ("BunnyTAK web console first password: %s\nOpen http://172.16.64.1:%s from the computer the Bunny is "
            "plugged into. Change the password in Setup, then delete this file.\n" % (pw, cfg("WEB_PORT")))
    write_text(os.path.join(BASE, "web-password.txt"), note, 0o600)
    if os.path.isdir(os.path.join(UDISK, "payloads")):
        try:
            mkd(DROP)
            write_text(os.path.join(DROP, "web-password.txt"), note)
        except OSE:
            pass
    log("web console first password written to %s/web-password.txt (and bunnytak/ on the Bunny drive)" % BASE)


def main():
    for d in (BASE, APP, CERTS, LOGS):
        mkd(d)
    os.chmod(CERTS, 0o700)
    # the last run's log is kept for the web console (Setup > Log from before the last restart)
    try:
        if os.path.exists(os.path.join(LOGS, "bunnytak.log")):
            os.rename(os.path.join(LOGS, "bunnytak.log"), PREV_LOG)
    except OSE:
        pass
    clock_restore()
    cfg_load()
    load_state()
    log("%s %s%s starting on a %s (%s mode, USB %s, python %s, firmware %s)" % (
        PRODUCT, VERSION, (" (%s)" % BUILD) if BUILD else "", DEVICE, MODE, USB_MODE or "?", sys.version.split()[0], rd("/root/version.txt") or "?"))
    bg(led_worker)
    led(LED_STARTING)
    first_run_password()
    status_collect()
    scan_certs()
    locate()
    for target in (web_run, TAK.run, TAK.watchdog, sa_loop, housekeeping, BLEW.run, BLEW.watch_loop):
        bg(target)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        save_state()
        clock_save()


if __name__ == "__main__":
    main()
