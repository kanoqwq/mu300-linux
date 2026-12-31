# WPA3 / SAE notice (2026-12-31)

> **WPA3 and WPA2/WPA3 mixed (`sae-mixed`) work — clients join — but may
> cause slow Wi-Fi speed on this firmware.** WPA2-PSK with PMF off
> (`ieee80211w=0`) is the fastest configuration measured.

Device-measured on MU300 (r20261231.100419, 5 GHz VHT80, LAN iperf3):

| Mode | DL single | DL 4-stream | UL single |
| --- | ---: | ---: | ---: |
| WPA2-PSK, PMF off (`ieee80211w=0`) | 464 Mbps | 604 Mbps | 190 Mbps |
| WPA2/WPA3 mixed, PMF required (`ieee80211w=2`) | 406 Mbps | 309 Mbps | 341 Mbps |
| WPA2/WPA3 mixed, PMF optional (`ieee80211w=1`) | 272 Mbps | 110 Mbps | 47 Mbps |

Mechanism: with PMF optional, firmware TX ADDBA negotiation times out
(`tx_addba failed, reason=2`), so A-MPDU aggregation never establishes.
With PMF required the firmware aggregates again; mixed mode still trails
WPA2 PMF-off on multi-stream download. PMF-required also excludes
non-PMF PSK clients.

Security caveat: SAE PMK import relies on a firmware record carried in
the client-controlled new-station IE list. Parser hardening (single
terminal marker, PMKID cross-check) is included, but that is not origin
provenance; upstream keeps SAE disabled for this reason. Enabling WPA3
is an explicit operator decision.

Join fixes included in this series: `sae_groups=19` generation, hostapd
SAE gate terminator fix, stripping `WPA-PSK-SHA256` from the firmware
AP-SME AKM list (its presence breaks PSK joins), and the ap.uc
single-import fix with a ucode compile regression test.
