# -*- coding: utf-8 -*-
"""BunnyTAK Bluetooth LE decoding for the Bash Bunny Mark II.

The Mark II's BLE radio is a serial module on /dev/ttyS1 (115200 8N1). Hak5's
WAIT_FOR_PRESENT puts it in observer mode with AT+ROLE=2 then AT+RESET; it then
streams one binary frame per advertisement it hears:

    [L] [MAC x6, little-endian] [RSSI, signed byte] [advertising data, L-8 bytes]

Some frames arrive with the advertising data first and a header-only frame
(L=8) right after it; those are joined. Bytes that don't parse are skipped and
the parser resyncs on the next good frame. Passive: nothing is transmitted.

Also decodes Bluetooth 4 broadcast Remote ID (ASTM F3411 / ASD-STAN, service
data UUID 0xFFFA, app code 0x0D, counter, one 25-byte message) - the message
decoding follows PagerTAK's rid_decode.py.

Python 2.7 (Bash Bunny firmware 1.7) and Python 3. Standard library only.
"""
from __future__ import print_function, division

import struct

RSSI_MIN, RSSI_MAX = -110, -10
MAX_FRAME = 39            # 8-byte header + 31 bytes of advertising data
ODID_UUID = 0xFFFA
ODID_APP_CODE = 0x0D
MSG_SIZE = 25

# ---- frames ----------------------------------------------------------------


def _ad_structs(data):
    """Advertising data -> [(type, value bytes)], or None if it isn't valid AD data."""
    data = bytearray(data)
    out, i = [], 0
    while i < len(data):
        ln = data[i]
        if ln == 0:                      # padding: the rest must be zeros
            return out if not any(data[i:]) else None
        if i + 1 + ln > len(data):
            return None
        out.append((data[i + 1], bytes(data[i + 2:i + 1 + ln])))
        i += 1 + ln
    return out


def _rssi(b):
    return b - 256 if b > 127 else b


def _header_ok(buf, i):
    if i + 8 > len(buf):
        return False
    ln = buf[i]
    if ln < 8 or ln > MAX_FRAME or i + ln > len(buf):
        return False
    return RSSI_MIN <= _rssi(buf[i + 7]) <= RSSI_MAX


def _good(buf, i):
    """A plausible frame starts at i: header, RSSI and valid advertising data."""
    return _header_ok(buf, i) and _ad_structs(buf[i + 8:i + buf[i]]) is not None


def _mac(b6):
    return ":".join("%02X" % c for c in reversed(bytearray(b6)))


def parse(buf, final=False):
    """Parse a chunk of the serial stream. Returns (frames, rest): rest is the tail
    that may still become a frame when more bytes arrive (pass it back in front of
    the next chunk). frames: dicts with mac, rssi, ads."""
    buf = bytearray(buf)
    frames, i, orphan = [], 0, None
    while i < len(buf):
        if not final and len(buf) - i < MAX_FRAME + 8:
            break                                     # wait for more bytes (a frame and the next header)
        if _good(buf, i):
            ln = buf[i]
            ads = _ad_structs(buf[i + 8:i + ln])
            nxt = i + ln
            if nxt < len(buf) and not _good(buf, nxt):
                # the next frame doesn't line up: this "frame" may be a cut-off one swallowing the next.
                # If a good frame starts inside it and its own successor lines up, resync there.
                j = next((j for j in range(i + 1, nxt) if _good(buf, j)
                          and (j + buf[j] >= len(buf) or _good(buf, j + buf[j]))), None)
                if j is not None:
                    if orphan is None:
                        orphan = i
                    i = j
                    continue
            if ads is not None:
                if ln == 8 and orphan is not None:
                    ads = _ad_structs(buf[orphan:i]) or []
                frames.append({"mac": _mac(buf[i + 1:i + 7]), "rssi": _rssi(buf[i + 7]), "ads": ads})
                orphan = None
                i += ln
                continue
        if orphan is None:
            orphan = i
        i += 1
    start = i if orphan is None else min(orphan, i)
    if final:
        start = len(buf)
    return frames, bytes(buf[max(start, len(buf) - 2 * MAX_FRAME):])


def frames(buf):
    """All frames in a complete capture (for files and tests)."""
    return parse(buf, final=True)[0]


# ---- what the frame is -----------------------------------------------------

AXON_OUI = ("00:25:DF", "00:58:28", "00:C0:D4", "84:70:03")
FLOCK_OUI = ("B4:1E:52",)
COMPANIES = {0x004C: "Apple", 0x0075: "Samsung", 0x0006: "Microsoft", 0x00E0: "Google", 0x0087: "Garmin",
             0x0157: "Huami", 0x038F: "Xiaomi", 0x0171: "Amazon", 0x09C8: "Flock Safety", 0x0059: "Nordic",
             0x02E5: "Espressif", 0x0131: "Cypress", 0x000F: "Broadcom", 0x0002: "Intel", 0x01DA: "Logitech",
             0x0310: "SGL Italia", 0x067C: "Tile", 0x0822: "adidas", 0x0499: "Ruuvi"}


def _u16(v):
    v = bytearray(v)
    return v[0] | (v[1] << 8) if len(v) >= 2 else None


def describe(fr):
    """Adds name, mfr (company ids), svc (16-bit uuids), company, tracker kind and Remote ID payloads."""
    name, mfr, svc, svc_data = "", [], [], []
    for t, v in fr["ads"]:
        if t in (0x08, 0x09):
            name = v.decode("utf-8", "replace").strip("\x00").strip()
        elif t == 0xFF and len(v) >= 2:
            mfr.append((_u16(v), v[2:]))
        elif t in (0x02, 0x03):
            svc += [_u16(v[j:j + 2]) for j in range(0, len(v) - 1, 2)]
        elif t == 0x16 and len(v) >= 2:
            svc_data.append((_u16(v), v[2:]))
            svc.append(_u16(v))
    fr["name"] = name
    fr["mfr"] = [m for m, _ in mfr]
    fr["svc"] = [s for s in svc if s is not None]
    fr["company"] = COMPANIES.get(fr["mfr"][0], "0x%04X" % fr["mfr"][0]) if fr["mfr"] else ""
    fr["tracker"] = tracker_kind(fr["mac"], name, mfr, fr["svc"], svc_data)
    fr["rid"] = [d for u, d in svc_data if u == ODID_UUID]
    return fr


# kind -> (label, is it a tracker tag)
KINDS = {"FINDMY": ("Apple Find My", True), "TILE": ("Tile", True), "SMARTTAG": ("Samsung SmartTag", True),
         "GOOGLEFMDN": ("Google Find My Device tag", True), "FLOCK": ("Flock Safety camera/battery", False),
         "AXON": ("Axon (TASER) device", False)}


def tracker_kind(mac, name, mfr, svc, svc_data):
    """Same signatures as PagerTAK's tracker watch."""
    for cid, d in mfr:
        d = bytearray(d)
        if cid == 0x004C and len(d) >= 1 and d[0] == 0x12:
            return "FINDMY"
        if cid == 0x09C8:
            return "FLOCK"
    if 0xFEED in svc or 0xFEEC in svc:
        return "TILE"
    if 0xFD5A in svc:
        return "SMARTTAG"
    for u, d in svc_data:
        d = bytearray(d)
        if u == 0xFEAA and len(d) >= 1 and d[0] in (0x40, 0x41):
            return "GOOGLEFMDN"
    n = name.lower()
    if n.startswith(("flock", "penguin", "fs ext battery")) or mac[:8] in FLOCK_OUI:
        return "FLOCK"
    if mac[:8] in AXON_OUI:
        return "AXON"
    return ""


# ---- Remote ID (Bluetooth 4 legacy advertising) -----------------------------

def _alt(raw):
    return None if raw == 0 else raw * 0.5 - 1000.0


def _text(b):
    return bytes(b).split(b"\0", 1)[0].decode("ascii", "replace").strip()


def rid_message(m, rec):
    """One 25-byte ODID message -> rec. Returns the message type or None."""
    m = bytearray(m)
    if len(m) < MSG_SIZE:
        return None
    mtype = m[0] >> 4
    if mtype == 0:                                          # Basic ID
        id_type, ua_type = m[1] >> 4, m[1] & 0x0F
        uid = _text(m[2:22])
        if uid and id_type in (1, 2, 3, 4):
            rec["uas_id"] = uid
            rec["id_type"] = id_type
        rec["ua_type"] = ua_type
    elif mtype == 1:                                        # Location / vector
        flags = m[1]
        rec["status"] = flags >> 4
        rec["direction"] = (m[2] + (180 if flags & 0x02 else 0)) if m[2] <= 179 else None
        sp = m[3]
        rec["speed"] = None if sp == 255 else round(sp * 0.25 if not flags & 0x01 else sp * 0.75 + 255 * 0.25, 2)
        vs = struct.unpack(str("<b"), bytes(m[4:5]))[0]
        rec["vspeed"] = vs * 0.5 if vs != 63 else None
        lat, lon = struct.unpack(str("<ii"), bytes(m[5:13]))
        if (lat or lon) and abs(lat) <= 900000000 and abs(lon) <= 1800000000:
            rec["lat"], rec["lon"] = lat / 1e7, lon / 1e7
        baro, geo, height = struct.unpack(str("<HHH"), bytes(m[13:19]))
        rec["alt_geo"] = _alt(geo)
        rec["alt_baro"] = _alt(baro)
        rec["height"] = _alt(height)
        rec["height_ref"] = "ground" if flags & 0x04 else "takeoff"
    elif mtype == 3:                                        # Self-ID
        d = _text(m[2:25])
        if d:
            rec["self_id"] = d
    elif mtype == 4:                                        # System (operator position)
        lat, lon = struct.unpack(str("<ii"), bytes(m[2:10]))
        if (lat or lon) and abs(lat) <= 900000000 and abs(lon) <= 1800000000:
            rec["op_lat"], rec["op_lon"] = lat / 1e7, lon / 1e7
        oalt = struct.unpack(str("<H"), bytes(m[18:20]))[0]
        rec["op_alt"] = _alt(oalt)
    elif mtype == 5:                                        # Operator ID
        o = _text(m[2:22])
        if o:
            rec["operator_id"] = o
    return mtype


def rid_payload(sd, rec):
    """Service data after the 0xFFFA UUID: [0x0D][counter][message or pack]. Returns messages decoded."""
    sd = bytearray(sd)
    if len(sd) < 2 + MSG_SIZE or sd[0] != ODID_APP_CODE:
        return 0
    data = sd[2:]
    if data[0] >> 4 == 0x0F:                                # message pack (rare in BT4, but cheap to handle)
        size, count = data[1], data[2]
        if size != MSG_SIZE or count > 9:
            return 0
        return sum(1 for k in range(count)
                   if rid_message(data[3 + k * MSG_SIZE:3 + (k + 1) * MSG_SIZE], rec) is not None)
    return 1 if rid_message(data[:MSG_SIZE], rec) is not None else 0


UA_TYPES = {0: "none", 1: "aeroplane", 2: "helicopter/multirotor", 3: "gyroplane", 4: "hybrid lift (VTOL)",
            5: "ornithopter", 6: "glider", 7: "kite", 8: "free balloon", 9: "captive balloon", 10: "airship",
            11: "parachute", 12: "rocket", 13: "tethered aircraft", 14: "ground obstacle", 15: "other"}


def drone_cot_type(ua_type):
    """Same CoT types as PagerTAK's Remote ID bridge."""
    if ua_type in (2, 3, 4):
        return "a-u-A-M-H-Q"
    if ua_type in (1, 6):
        return "a-u-A-M-F-Q"
    return "a-u-A"


if __name__ == "__main__":
    import sys
    for f in frames(open(sys.argv[1], "rb").read()):
        f = describe(f)
        print("%s %4d %-16s %-10s %s%s" % (f["mac"], f["rssi"], f["name"][:16], f["company"],
                                         ("TRACKER:" + f["tracker"]) if f["tracker"] else "",
                                         (" RID x%d" % len(f["rid"])) if f["rid"] else ""))
