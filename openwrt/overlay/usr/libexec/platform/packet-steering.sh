#!/bin/sh
# OpenWrt's packet_steering service (/etc/init.d/packet_steering: at boot, on every network and firewall reload and on
# every interface event) runs this instead of its own packet-steering.uc when it is there. So: OpenWrt's steering
# first, as it would have run, then the MU300 mask over it (lib/mu300/net-rps.sh): RPS of sipa_eth*/usb*/rndis* on the
# fast cores and the dwc3 interrupt on the fastest. One owner, in one order: OpenWrt's alone put usb0 back on CPU0 at
# every interface event. packet_steering 0 (Network > Global network options) turns both off.
# $1: network.globals.packet_steering as the service read it.
opts=
flows=$(uci -q get network.@globals[0].steering_flows)
[ "${flows:-0}" -gt 0 ] 2>/dev/null && opts="-l $flows"
# shellcheck disable=SC2086
/usr/libexec/network/packet-steering.uc $opts "$@"
. /lib/mu300/net-rps.sh
# off: OpenWrt's script cleared its own devices, and these are cleared too
if [ "${1:-}" = 0 ]; then mu300_rps_apply_all 0; exit 0; fi
mu300_dwc3_pin
mask=$(mu300_rps_mask)
mu300_rps_apply_all "$mask"
mu300_rps_log "online=$(cat "$MU300_SYS_CPU/online" 2>/dev/null) rps=$mask dwc3_irq=$(mu300_dwc3_irq)"
