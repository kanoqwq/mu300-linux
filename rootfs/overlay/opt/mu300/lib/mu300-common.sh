# Shared one-line helpers for the on-device shell scripts (sourced, never run).
# conf_get KEY: last "KEY=value" line of the caller's $CONF file.
conf_get() { [ -r "$CONF" ] && sed -n "s/^$1=//p" "$CONF" | tail -n1; }
