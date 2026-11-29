#!/bin/sh
#
# BunnyTAK router setup: lets a Bash Bunny plugged into this router's (or Linux box's) USB port join
# the LAN like any other device. The Bunny then gets its address from your LAN's DHCP server and
# registers its hostname.
#
# Works on:  OpenWrt 21.02 and newer (apk or opkg), including GL.iNet and Turris builds
#            Linux with a LAN bridge already set up (Raspberry Pi OS, Debian, Ubuntu ...)
# Run as root on the router or Linux box:
#   sh bunnytak-router-setup.sh            set it up (safe to run again)
#   sh bunnytak-router-setup.sh status     show what is set up and whether a Bunny is plugged in
#   sh bunnytak-router-setup.sh remove     undo it (the USB network drivers stay installed)
#
# Only a Bash Bunny is bridged: it is matched by the address its USB network shows on this side,
# 00:11:22:33:44:55 on every Bash Bunny. Phones and other USB network devices are left alone.
# Change it with BUNNY_MAC=xx:xx:xx:xx:xx:xx if yours differs (see "status").
#
# Part of BunnyTAK by SECT0101. Community tool, not supported by Hak5.
grep -q "$(printf '\r')" "$0" 2>/dev/null && { tr -d '\r' < "$0" > /tmp/bunnytak-router-setup.lf.sh; exec sh /tmp/bunnytak-router-setup.lf.sh "$@"; } #
# ^ Saved on Windows? That line removes Windows line endings and runs the script again.

BUNNY_MAC=$(printf '%s' "${BUNNY_MAC:-00:11:22:33:44:55}" | tr 'A-F' 'a-f')
HOTPLUG=/etc/hotplug.d/net/30-bunnytak
RECORD=/etc/bunnytak-router.ports
UDEV_RULE=/etc/udev/rules.d/90-bunnytak.rules
HELPER=/usr/local/sbin/bunnytak-bridge
NM_CONF=/etc/NetworkManager/conf.d/90-bunnytak.conf

say() { echo "BunnyTAK: $*"; }
die() { echo "BunnyTAK: $*" >&2; exit 1; }

# the network interface name the Bunny has right now, if it is plugged in
bunny_if() {
    for d in /sys/class/net/*; do
        [ -f "$d/address" ] || continue
        [ -d "$d/bridge" ] && continue      # a bridge can carry the Bunny's address; it isn't the Bunny
        [ "$(cat "$d/address")" = "$BUNNY_MAC" ] && { basename "$d"; return 0; }
    done
    return 1
}

# a bridge normally takes the lowest address of its ports, and the Bunny's (00:11:...) is very low:
# setting the bridge's address to itself pins it, so the router keeps its own address on the LAN
pin_bridge_mac() {
    [ -e "/sys/class/net/$BR" ] || return 0
    [ "$(cat "/sys/class/net/$BR/addr_assign_type" 2>/dev/null)" = 3 ] && return 0
    ip link set dev "$BR" address "$(cat "/sys/class/net/$BR/address")"
}

########## OpenWrt ##########

owrt_bridge() {
    BR=$(uci -q get network.lan.device)
    [ -n "$BR" ] || die "no network.lan.device found. This needs OpenWrt 21.02 or newer with a LAN bridge."
    # the device section of the LAN bridge, by its stable id (cfgXXXXXX), not its position
    SEC=$(uci -X show network | sed -n "s/^network\.\([^.]*\)\.name='$BR'\$/\1/p" | head -n 1)
    [ -n "$SEC" ] || die "no device section named $BR found (uci show network)."
    [ "$(uci -q get "network.$SEC.type")" = bridge ] || die "$BR is not a bridge, so there is no LAN bridge to join."
}

owrt_drivers() {
    if [ -d /sys/module/cdc_ether ] && [ -d /sys/module/rndis_host ]; then
        say "USB network drivers already loaded"
        return 0
    fi
    say "installing the USB network drivers (needs internet on this router)"
    if command -v apk >/dev/null 2>&1; then
        apk update >/dev/null || die "apk update failed: check this router's internet connection"
        apk add kmod-usb-net-cdc-ether kmod-usb-net-rndis || die "apk add failed"
    elif command -v opkg >/dev/null 2>&1; then
        opkg update >/dev/null || die "opkg update failed: check this router's internet connection"
        opkg install kmod-usb-net-cdc-ether kmod-usb-net-rndis || die "opkg install failed"
    else
        die "neither apk nor opkg found"
    fi
}

# add one interface name to the LAN bridge (persistent, managed by OpenWrt itself)
owrt_add_port() {
    if uci -q get "network.$SEC.ports" | tr ' ' '\n' | grep -qx "$1"; then
        say "$1 is already in $BR"
        return 0
    fi
    pin_bridge_mac
    uci add_list "network.$SEC.ports=$1"
    uci commit network
    grep -qx "$1" "$RECORD" 2>/dev/null || echo "$1" >> "$RECORD"
    say "added $1 to $BR"
    /etc/init.d/network reload
}

owrt_install() {
    owrt_bridge
    owrt_drivers
    cat > "$HOTPLUG" <<EOF
#!/bin/sh
# BunnyTAK: put a Bash Bunny's USB network into the LAN bridge ($BR) whenever one is plugged in.
# Written by bunnytak-router-setup.sh; remove with "sh bunnytak-router-setup.sh remove".
[ "\$ACTION" = add ] || exit 0
[ "\$(cat "/sys/class/net/\$DEVICENAME/address" 2>/dev/null)" = "$BUNNY_MAC" ] || exit 0
uci -q get network.$SEC.ports | tr ' ' '\\n' | grep -qx "\$DEVICENAME" && exit 0
[ ! -e /sys/class/net/$BR ] || [ "\$(cat /sys/class/net/$BR/addr_assign_type 2>/dev/null)" = 3 ] || ip link set dev $BR address "\$(cat /sys/class/net/$BR/address)"
uci add_list "network.$SEC.ports=\$DEVICENAME"
uci commit network
grep -qx "\$DEVICENAME" $RECORD 2>/dev/null || echo "\$DEVICENAME" >> $RECORD
logger -t bunnytak "added \$DEVICENAME to $BR"
/etc/init.d/network reload
EOF
    chmod 755 "$HOTPLUG"
    say "hotplug rule written: $HOTPLUG"
    if IF=$(bunny_if); then
        owrt_add_port "$IF"
    else
        say "no Bunny plugged in right now. Plug it in (switch 1); it joins $BR on its own."
    fi
    say "done. The Bunny gets its address from your LAN's DHCP server; look for its hostname (default bunnytak)."
}

owrt_remove() {
    owrt_bridge
    rm -f "$HOTPLUG"
    if [ -f "$RECORD" ]; then
        while read -r p; do
            [ -n "$p" ] || continue
            uci -q del_list "network.$SEC.ports=$p" && say "removed $p from $BR"
        done < "$RECORD"
        uci commit network
        rm -f "$RECORD"
        /etc/init.d/network reload
    fi
    say "removed. The USB network drivers stay installed."
}

owrt_status() {
    owrt_bridge
    say "OpenWrt, LAN bridge $BR (network.$SEC), address $(cat "/sys/class/net/$BR/address" 2>/dev/null)"
    say "bridge ports: $(uci -q get "network.$SEC.ports")"
    if [ -x "$HOTPLUG" ]; then say "hotplug rule: installed"; else say "hotplug rule: not installed"; fi
    if [ -d /sys/module/cdc_ether ] && [ -d /sys/module/rndis_host ]; then
        say "USB network drivers: loaded"
    else
        say "USB network drivers: not loaded"
    fi
}

########## Linux with a bridge ##########

linux_bridge() {
    if [ -n "$BRIDGE" ]; then
        [ -d "/sys/class/net/$BRIDGE/bridge" ] || die "$BRIDGE is not a bridge"
        BR=$BRIDGE
        return 0
    fi
    set --
    for d in /sys/class/net/*/bridge; do
        [ -d "$d" ] || continue
        n=$(basename "$(dirname "$d")")
        case "$n" in docker*|virbr*|lxc*|lxd*|cni*|flannel*|podman*) continue ;; esac
        set -- "$@" "$n"
    done
    case $# in
        0) die "this Linux box has no LAN bridge. Make one that holds its LAN port first (your distro's bridge setup), then run this again." ;;
        1) BR=$1 ;;
        *) die "more than one bridge ($*). Pick one: BRIDGE=name sh $0" ;;
    esac
}

linux_install() {
    linux_bridge
    command -v udevadm >/dev/null 2>&1 || die "udev not found"
    modprobe cdc_ether 2>/dev/null
    modprobe rndis_host 2>/dev/null
    mkdir -p "$(dirname "$HELPER")"
    cat > "$HELPER" <<EOF
#!/bin/sh
# BunnyTAK: put a Bash Bunny's USB network ("\$1") into the LAN bridge $BR. Called by $UDEV_RULE.
# The bridge's own address is pinned first, so it never takes over the Bunny's address.
[ ! -e /sys/class/net/$BR ] || [ "\$(cat /sys/class/net/$BR/addr_assign_type 2>/dev/null)" = 3 ] || ip link set dev $BR address "\$(cat /sys/class/net/$BR/address)"
ip link set dev "\$1" master $BR && ip link set dev "\$1" up && logger -t bunnytak "added \$1 to $BR"
EOF
    chmod 755 "$HELPER"
    echo "ACTION==\"add\", SUBSYSTEM==\"net\", ATTR{address}==\"$BUNNY_MAC\", RUN+=\"$HELPER %k\"" > "$UDEV_RULE"
    udevadm control --reload 2>/dev/null
    say "udev rule written: $UDEV_RULE"
    if [ -d /etc/NetworkManager/conf.d ]; then
        printf '[keyfile]\nunmanaged-devices=mac:%s\n' "$BUNNY_MAC" > "$NM_CONF"
        nmcli general reload conf >/dev/null 2>&1 || systemctl reload NetworkManager 2>/dev/null
        say "NetworkManager told to leave the Bunny alone: $NM_CONF"
    fi
    if IF=$(bunny_if); then
        "$HELPER" "$IF" && say "added $IF to $BR"
    else
        say "no Bunny plugged in right now. Plug it in (switch 1); it joins $BR on its own."
    fi
    say "done. The Bunny gets its address from your LAN's DHCP server; look for its hostname (default bunnytak)."
}

linux_remove() {
    IF=$(bunny_if) && ip link set dev "$IF" nomaster 2>/dev/null && say "took $IF out of its bridge"
    rm -f "$UDEV_RULE" "$HELPER"
    udevadm control --reload 2>/dev/null
    if [ -f "$NM_CONF" ]; then
        rm -f "$NM_CONF"
        nmcli general reload conf >/dev/null 2>&1 || systemctl reload NetworkManager 2>/dev/null
    fi
    say "removed."
}

linux_status() {
    linux_bridge
    say "Linux, LAN bridge $BR, address $(cat "/sys/class/net/$BR/address" 2>/dev/null)"
    if [ -f "$UDEV_RULE" ]; then say "udev rule: installed"; else say "udev rule: not installed"; fi
}

########## main ##########

[ "$(id -u)" = 0 ] || die "run this as root"
if [ -f /etc/openwrt_release ] && command -v uci >/dev/null 2>&1; then
    OS=owrt
elif [ "$(uname -s)" = Linux ]; then
    OS=linux
else
    die "this works on OpenWrt and Linux only"
fi

case "${1:-install}" in
    install) "${OS}_install" ;;
    remove)  "${OS}_remove" ;;
    status)
        "${OS}_status"
        if IF=$(bunny_if); then
            say "Bunny plugged in: yes, as $IF$( [ -e "/sys/class/net/$IF/master" ] && echo ", in bridge $(basename "$(readlink "/sys/class/net/$IF/master")")")"
        else
            say "Bunny plugged in: no (looking for $BUNNY_MAC)"
        fi
        ;;
    *) die "usage: sh $0 [install|status|remove]" ;;
esac
