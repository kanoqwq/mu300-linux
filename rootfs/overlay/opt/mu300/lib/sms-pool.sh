# Shared SMS root selection; callers scope SIM2 once after resolving the root.
# The old dashboard default was never the native receiver's pool. Treat that
# default as an alias only for the native backend; never move/delete records.
mu300_sms_pool() {
    if [ -n "${MU300_SMS_POOL:-}" ]; then
        printf '%s\n' "$MU300_SMS_POOL"
        return
    fi
    local pool command=${MU300_SMS_BIN:-}
    pool=$(uci -q get unisoc_modem.main.sms_pool 2>/dev/null) || pool=
    if [ "${1:-native}" = adapter ]; then
        [ -n "$command" ] || command=$(uci -q get unisoc_modem.main.sms_command 2>/dev/null) || command=
        case ${command##*/} in
            ''|mu300-sms) ;;
            *) printf '%s\n' "${pool:-/etc/unisoc-modem/sms}"; return ;;
        esac
    fi
    case $pool in ''|/etc/unisoc-modem/sms|/etc/unisoc-modem/sms/) pool=/etc/mu300/sms ;; esac
    printf '%s\n' "$pool"
}

# Message-file field access, shared by mu300-sms and sms-forward (both source this file).
# Headers stop at the first blank line; the body is everything after it. The two spellings
# are the same two one-liners; hdr/body_of are kept so existing callers do not change.
msg_field() { sed -n "1,/^$/s/^$2: //p" "$1" 2>/dev/null | head -n1; }
msg_body() { sed -n '1,/^$/!p' "$1" 2>/dev/null; }
hdr() { msg_field "$1" "$2"; }  # hdr FILE field (headers only: the body may legitimately repeat any "field: " line)
body_of() { msg_body "$1"; }
