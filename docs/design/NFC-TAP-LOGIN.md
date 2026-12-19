# NFC "tap to approve" login (design, proposal)

Status: SSH (tap and code mode) and LuCI (tap mode) implemented and run on a V50: mu300-tap-login, mu300-tapshell, the
site's /login/ page, a patch of LuCI's dispatcher. Cockpit (Ubuntu) and a code mode for LuCI are not done. Devices: U30 Air and V50 (they have the tag); not the F50 or the M3 (no
NFC). Off by default.

## What the hardware can do

The tag is a Fudan FM11NT08 (FINDINGS 33g, 229): a passive, dual-interface NFC EEPROM. The router writes and reads
it over I2C (bus 2, 0x57); a phone reads it over RF. It is **not a reader**: it makes no field of its own, so it
cannot read a bank card, an ID card or another tag. EMV-style card login is impossible with this chip, and would
be a poor factor anyway (a card number is readable by anyone, is not a secret, and storing it brings PCI and
privacy duties).

What it does offer:

* **Field detect.** The chip's field-detect output raises an interrupt when an NFC field comes near: GPIO 127 on
  both boards (the V50's device tree names it `ntag-irq-gpio`, `0x7f`; FINDINGS 33g saw it count every tap on a U30
  Air). The router can tell "a phone (or any reader) was held to me just now".
* **A rewritable NDEF area of 872 bytes.** The router can put a one-time URL or text there; a phone reads it with a
  tap (Android: any record; iOS reads URL and text records in the background and opens a URL in Safari).
* **The tag's RF switch** (`mu300-nfc on|off`, bit 5 of 0x3bf).

**Checked on a V50 (2026-12-07, OpenWrt, 6.18.60, tag idle with its reset line high):** the field-detect line is
`gpiochip4` line 127, active-low: it reads `active` at rest and `inactive` while a phone is held to the device.
Polled once a second with `gpioget` (no interrupt requested), three taps of an Android phone gave four
inactive/active pulses of about 1 s each, and the phone read the Wi-Fi record each time; nothing else moved the line
in 90 s. So the router sees a tap on mainline without the vendor `fm11tag` driver.

Two cautions from that run:

* A V50 on a computer's USB port restarted about once a minute while taps were tried, and twice earlier in the day;
  on a USB power adapter it ran steadily through the test. Field detect was not the cause on its own (the polled run
  with taps was fine), but a run that listened with `gpiomon` (an edge interrupt on line 127) ended in one of those
  restarts on the computer's port. Before relying on the interrupt, run `gpiomon` again on adapter power; until then
  the helper polls (a 0.2 s poll is enough for a tap of a second or more, and costs nothing measurable).
* One tap may give two pulses (the phone's field comes, goes and comes again): `wait` counts a tap as the first
  inactive edge and ignores the line for 2 s after it.

**Later the same evening, faster sampling:** the pulse is short, about 50-60 ms per tap (a 50 ms poll saw
3819.83 inactive, 3819.89 active); the one-second poll above only caught pulses by luck, and a 200 ms poll missed most
taps. `gpiomon` (a falling-edge interrupt on line 127) caught every tap of an iPhone and an Android phone, on adapter
power, with no restart, so `mu300-tap-login wait` uses it (one edge, under `timeout`) and polls every 20 ms only
without it. The SSH gate then ran end to end with dropbear: a tap enabled it, an SSH login waited and was approved by a
tap, one without a tap was refused after 30 s, and a tap let `disable` through.

Still to check: the U30 Air (its line is the same 127).

## Two modes

### 1. Tap (physical presence)

After a correct password, the login waits up to 30 s for one field-detect event. Any NFC phone or card held to the
device approves it. Nothing to install, no phone on the network needed.

Proves: someone is at the device. Does not prove who.

### 2. Tap and confirm (one-time code)

**As built (2026-12-07):** the code goes onto the tag inside a link to the project's site,
`https://kaandikec.com/mu300-linux/login/#NNNNNN` (CODE_URL overrides the base), a static page that shows the six
digits from its own address; the part after `#` never reaches the server. On a V50: an iPhone showed a notification for
that link (with the page live or not), and for `https://192.168.79.1/`, but none for `http://192.168.79.1/` nor for the
device's own `https://192.168.79.1/mu300-tap.html#...`; with a phone the code read from the tag approved an SSH
login typed as `457642`. After a tap or a code the tag gets its Wi-Fi record back 5 s later, in the background: written
at once, it cut the phone's own read short (the chip answers I2C or RF, not both).

After a correct password the router writes a one-time record to the tag for 60 s:

* a URL `http://<LAN address>/mu300-approve?t=<128-bit random token>`: the phone opens it (it must be on the
  device's network) and the page asks "Approve login from <client address>, <web|SSH>?";
* or, for a phone not on the LAN, a text record with a 6-digit code that the user types into the waiting login page.

The token or code is single-use and dies with the 60 s window. Afterwards (approved, refused or timed out) the tag
gets its Wi-Fi record back (`mu300-nfc sync`).

Proves: whoever approved held a phone to the device *during this login*, and (URL form) could reach the LAN. An
attacker on the network but not at the device cannot approve.

Mode 1 is simple and sufficient against remote attackers; mode 2 also shows *what* is being approved, which helps
against approving someone else's login by habit. Recommendation: implement mode 1 first (it is the
field-detect plumbing that both need), then mode 2's URL form.

## Where it hooks in

### Web (LuCI, OpenWrt)

**As built (2026-12-07):** simpler than the plan below, and checked on a V50: `openwrt/patches/luci-dispatcher-tap-login.patch`
makes `session_setup()` call `mu300-tap-login wait` (as an argument array, no shell) right after rpcd accepted the
password and before the session gets its token; no tap within the window and the session is destroyed and the login
page comes back (the browser shows the login as loading meanwhile). With the gate on the login page gets a line
("This device asks for an NFC tap after the password", Turkish and Chinese by the browser's language), which on submit
turns into "Hold a phone to the device now". `mu300-tap-login enable web` also takes `login` out of rpcd's
`unauthenticated` ACL (only `access` stays), because a `session.login` over `/ubus` would otherwise make a full root
session without LuCI's page; `/etc/init.d/mu300-tap-login` (START=11, before rpcd) puts it back that way after an
update brings the image's file. On the V50: the ACL check `session access ... login` gave false, a LuCI login in a
browser waited and went through with a tap.

LuCI logs in through rpcd's `session.login`. A build patch to LuCI's dispatcher (applied with `--fuzz=0`, like the
fw4 and wifi-scripts patches) changes what happens after a correct password when tap login is on:

1. The session is created as usual, then every ACL scope is revoked (`session.revoke`), and the session is marked
   `mu300_tap=pending` (`session.set`). A pending session can call nothing over `/ubus`.
2. The browser gets a "Hold your phone to the device" page that polls a status-only endpoint for its own session.
3. `mu300-tap-login` (below) sees the tap (or the approved token), and grants the user's ACLs back
   (`session.grant`, the same grants rpcd made) and sets `mu300_tap=ok`. The page continues to the dashboard.
4. No tap within the window: the session is destroyed and the page says so.

Cockpit (Ubuntu) has PAM: there the factor is a small PAM module, or `pam_exec` calling the same helper.

### SSH (dropbear on OpenWrt, OpenSSH on Ubuntu)

* **OpenSSH (Ubuntu):** `pam_exec` in `/etc/pam.d/sshd` for keyboard-interactive, or `AuthenticationMethods
  publickey,keyboard-interactive` to require the tap after a key.
* **dropbear (OpenWrt):** no PAM. The factor goes into root's login shell: `/opt/mu300/bin/mu300-tapshell` asks for
  the tap and then `exec`s `/bin/ash -l` (or the command dropbear passes with `-c`). Policy setting: interactive
  logins only (default), or every session (scp, `ssh host cmd`; breaks unattended scripts), and whether keys listed in
  a file are exempt.

### One helper

`mu300-tap-login` (on both systems):

* `wait [SECONDS]`: one approval; exits 0 on a tap (mode 1) or a valid token/code (mode 2), 1 on timeout.
  One login at a time: a second one waiting is refused at once, and says so.
* `enable web|ssh`, `disable web|ssh`, `status`: the settings. **Enabling asks for a test tap first**, so a board
  whose field detect does not work cannot lock its owner out.
* While a login waits, the Wi-Fi lamp blinks (`mu300-led`), so the owner sees that someone asks.
* Every attempt goes to syslog (client address, web/SSH, approved/timed out); optionally to the SMS forwarder's
  channels (Telegram, webhook).

## Failure and recovery

Tap login only ever gates *logins*: boot, the hotspot, mobile data, the VPN and updates do not depend on it
(bootability over lockdown). A working way in always remains:

* the USB serial console (`getty`) is never gated;
* adb in Android, and Android itself (`su -c mu300-tap-login disable all` through the Linux partition, or the
  installer's recovery);
* `mu300-update` keeps the setting but never turns it on by itself.

If the tag stops answering at run time (I2C errors, no field detect at the enable test), logins **fail closed** with
a clear message, and the recovery paths above apply; the alternative, silently falling back to password only, would
make the factor worthless.

## Threat model, briefly

* Stops: a remote attacker who has the password (phished, reused, brute-forced) but is not at the device - **in code
  mode**, where the code typed has to be the one the tag showed for that login.
* **Tap mode does not bind the tap to a login:** a tap approves whichever login is waiting. Someone with the password
  who starts a login just before the owner holds a phone to the device for another reason (the Wi-Fi record) gets in.
  Narrowed, not closed: one login waits at a time, every wait is logged with its address, and after a wait that ended
  without approval new ones are refused for 60 s after its window, doubling to an hour until one is approved
  (armed before the wait starts, so a dropped session counts too), so a login cannot be kept
  waiting round the clock. Code mode for LuCI is the fix (planned).
* A package upgrade that replaces LuCI's dispatcher or rpcd's ACL file takes the web gate away until `apply` runs
  again: `/etc/init.d/mu300-tap-login` runs it every two minutes, and `status` and the log say when LuCI lost the gate.
* Does not stop: someone at the device who also has the password (mode 1), or who also has an unlocked phone on the
  LAN (mode 2).
* The tap range is a few centimetres; relaying an NFC field needs an attacker device at the router anyway.
* Not a replacement for a strong password. A passkey (WebAuthn) for LuCI is the standard, stronger second factor and
  could come later; the tap is the one that needs nothing but the device and any phone.

## Implementation steps

1. Device check: field detect on line 127 on mainline - done on a V50 with an Android phone (polled); still an
   iPhone, the U30 Air, and `gpiomon` (the interrupt) on adapter power.
2. `mu300-tap-login wait` with field detect, the lamp, the log; unit tests with a fake gpiomon.
3. SSH: `mu300-tapshell` (dropbear) and the PAM hook (Ubuntu); tests; a device run.
4. LuCI: the dispatcher patch and the waiting page; tests of the revoke/grant flow against a fake rpcd; device run.
5. Mode 2 (URL token), then the text code.
6. Settings in LuCI (System > Administration) and Cockpit, translations, FINDINGS entry.
