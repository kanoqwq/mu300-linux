# Real native RPC/event dispatch under repeated clients and wake requests.
check state idle
before=$(sed -n 's/^VmRSS:[[:space:]]*\([0-9]*\).*/\1/p' "/proc/$daemon/status")
for n in $(seq 1 1500); do
 ubus call fixture set '{"clients":1}' >/dev/null
 ubus call unisoc.wifi-sleep get '{}' >/dev/null
 ubus send unisoc.wifi-wake '{}'
done
sleep 1
check state clients
check sleeping false
after=$(sed -n 's/^VmRSS:[[:space:]]*\([0-9]*\).*/\1/p' "/proc/$daemon/status")
[ "$after" -le "$((before+4096))" ]
ubus call fixture set '{"clients":0}' >/dev/null;sleep 1
check state idle
printf '1301 0' > "$base/root/proc/uptime";refresh
check sleeping true
ubus send unisoc.wifi-wake '{}';sleep 1
check sleeping false
kill "$daemon";wait "$daemon";daemon=
echo "PASS sustained 4500 native operations, connected-client protection, sleep/wake after load; RSS ${before}->${after} KiB"
