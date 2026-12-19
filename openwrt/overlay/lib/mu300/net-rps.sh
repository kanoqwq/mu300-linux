#!/bin/sh
# MU300: network receive work on the fast cores (logirl, #512; measured on an F50: 272 -> 480 Mbps).
# Sourced by /usr/libexec/platform/packet-steering.sh, which OpenWrt's packet_steering service runs at boot, on network
# and firewall reloads and on every interface event, and by /etc/hotplug.d/net/99-mu300-net-rps for a device that
# appears in between (usb*/rndis* at USB enumeration, sipa_eth* at a 5G data call).
#   - RPS of sipa_eth*/usb*/rndis*: when the online cores differ in cpu_capacity, every online core within 75 % of
#     the fastest (the A76 cluster on the UMS9620); when they are all alike (the big cluster offline), every online
#     core but CPU0, and CPU0 only when it is the only one left.
#   - the dwc3 interrupt: the fastest online core but CPU0 (CPU0 when it is the only one).
# Only the cores online when this runs count. mu300-cpu taking cores offline later does not re-run it: the kernel
# then steers the work to the cores of the mask that are left (and to the receiving core when none is).
# The mask is shell arithmetic: fewer than 32 CPUs. MU300_SYS_CPU, MU300_SYS_NET and MU300_PROC are the roots
# (tests: a fake tree).
MU300_SYS_CPU=${MU300_SYS_CPU:-/sys/devices/system/cpu}
MU300_SYS_NET=${MU300_SYS_NET:-/sys/class/net}
MU300_PROC=${MU300_PROC:-/proc}

mu300_rps_log() { logger -t mu300-net-rps "$*" 2>/dev/null; }

# A core without an online file is not hotpluggable (CPU0 on this SoC): online. Every other one has to say 1.
mu300_cpu_online() {
	[ -e "$1/online" ] || return 0
	[ "$(cat "$1/online" 2>/dev/null)" = 1 ]
}
# mu300_cpu_cap DIR: the core's cpu_capacity when it is online and has a positive one, else nothing
mu300_cpu_cap() {
	mu300_cpu_online "$1" || return 0
	_cap=$(cat "$1/cpu_capacity" 2>/dev/null)
	case $_cap in ''|*[!0-9]*) return 0 ;; esac
	[ "$_cap" -gt 0 ] && echo "$_cap"
}

# mu300_rps_mask: the hex mask the RPS queues get
mu300_rps_mask() {
	_m=0; _max=0; _min=0
	for _c in "$MU300_SYS_CPU"/cpu[0-9]*; do
		_cap=$(mu300_cpu_cap "$_c"); [ -n "$_cap" ] || continue
		[ "$_max" -gt 0 ] || _min=$_cap
		[ "$_cap" -gt "$_max" ] && _max=$_cap
		[ "$_cap" -lt "$_min" ] && _min=$_cap
	done
	if [ "$_max" -gt "$_min" ]; then
		for _c in "$MU300_SYS_CPU"/cpu[0-9]*; do
			_cap=$(mu300_cpu_cap "$_c"); [ -n "$_cap" ] || continue
			[ $((_cap * 4)) -ge $((_max * 3)) ] && _m=$((_m | (1 << ${_c##*/cpu})))
		done
	fi
	if [ "$_m" -eq 0 ]; then
		for _c in "$MU300_SYS_CPU"/cpu[0-9]*; do
			[ "${_c##*/cpu}" -eq 0 ] && continue
			mu300_cpu_online "$_c" && _m=$((_m | (1 << ${_c##*/cpu})))
		done
		[ "$_m" -ne 0 ] || _m=1
	fi
	printf '%x\n' "$_m"
}

# mu300_rps_apply DEV [MASK]: every receive queue of DEV
mu300_rps_apply() {
	_mask=${2:-$(mu300_rps_mask)}
	for _q in "$MU300_SYS_NET/$1"/queues/rx-*/rps_cpus; do
		[ -w "$_q" ] || continue
		echo "$_mask" > "$_q" 2>/dev/null || mu300_rps_log "write failed: $_q mask=$_mask"
	done
}
# mu300_rps_apply_all [MASK]: every sipa_eth*/usb*/rndis* there is now
mu300_rps_apply_all() {
	_all=${1:-$(mu300_rps_mask)}
	for _d in "$MU300_SYS_NET"/sipa_eth* "$MU300_SYS_NET"/usb* "$MU300_SYS_NET"/rndis*; do
		[ -e "$_d" ] && mu300_rps_apply "${_d##*/}" "$_all"
	done
}

# the dwc3 interrupt's number: the line whose last word is dwc3 (or dwc3.0); dwc3-phy / dwc3-wakeup are others
mu300_dwc3_irq() {
	awk '{for (i = NF; i >= 2; i--) if ($i ~ /^dwc3(\.0)?$/) {sub(/:$/, "", $1); print $1; exit}}' "$MU300_PROC/interrupts" 2>/dev/null
}
mu300_dwc3_pin() {
	_irq=$(mu300_dwc3_irq); [ -n "$_irq" ] || return 0
	_best=; _bestcap=0
	for _c in "$MU300_SYS_CPU"/cpu[0-9]*; do
		[ "${_c##*/cpu}" -eq 0 ] && continue
		_cap=$(mu300_cpu_cap "$_c"); [ -n "$_cap" ] || continue
		[ "$_cap" -gt "$_bestcap" ] && { _best=${_c##*/cpu}; _bestcap=$_cap; }
	done
	[ -n "$_best" ] || _best=0
	_f=$MU300_PROC/irq/$_irq/smp_affinity_list
	[ -w "$_f" ] || return 0
	echo "$_best" > "$_f" 2>/dev/null || { mu300_rps_log "write failed: $_f cpu=$_best"; return 0; }
	[ "$(cat "$_f" 2>/dev/null)" = "$_best" ] || mu300_rps_log "verify failed: $_f want=$_best got=$(cat "$_f" 2>/dev/null)"
}
