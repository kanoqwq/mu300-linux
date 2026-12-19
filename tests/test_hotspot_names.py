"""A hotspot name or password with special characters arrives whole: from Android's XML through tools/android-install.sh,
and from hotspot.conf into OpenWrt's wireless configuration on the first boot. With a ' in the name openwrt-wifi-config
configured a hotspot without name, encryption and password, and "Tom & Jerry" became "Tom &amp; Jerry"."""
import re
import shlex
import shutil
import subprocess
import unittest
from xml.sax.saxutils import escape

from helpers import BIN, TOP, ShellTest

XML = '/data/misc/apexdata/com.android.wifi/WifiConfigStoreSoftAp.xml'
NAMES = ['Plain', "Leo's", "'", "''a'", 'Tom & Jerry', 'say "hi"', 'a<b>c', 'R&amp;D', 'x &lt; y', '50% $HOME `id` \\n \\', '热点 😀',
         ' two  spaces ', '#;|*?', '-n']
PASSWORDS = ['password123', "it's-my-wifi", "''''''''", 'a&lt;b&amp;c', '"quoted" & <more>', 'back\\slash\\\\', '$(reboot) `id`']
PAIRS = [(name, PASSWORDS[i % len(PASSWORDS)]) for i, name in enumerate(NAMES)]


class AndroidHotspot(ShellTest):
    """android-install.sh's own lines, on a file as Android's serializer writes it (a ' stays; &apos; is read too)."""

    def imported(self, shell, name, password, apostrophe="'"):
        entities = {'"': '&quot;', "'": apostrophe}
        path = self.tmp / 'softap.xml'
        path.write_bytes(("<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<WifiConfigStoreData>\n<SoftAp>\n"
                          f'<string name="WifiSsid">{escape(name, entities)}</string>\n<boolean name="HiddenSSID" value="false" />\n'
                          f'<string name="Passphrase">{escape(password, entities)}</string>\n</SoftAp>\n</WifiConfigStoreData>\n').encode())
        text = (TOP / 'tools/android-install.sh').read_text(encoding='utf-8')
        lines = re.search(r'\n    X=/data/misc.*?\n    psk=.*?\n', text, re.S).group(0).replace(XML, str(path))
        r = self.sh(shell, lines + 'printf "[%s]\\n[%s]\\n" "$ssid" "$psk"')
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_name_and_password_as_android_shows_them(self):
        for shell in self.each_shell():
            for name, password in PAIRS:
                for apostrophe in ("'", '&apos;') if "'" in name + password else ("'",):
                    with self.subTest(name=name, password=password, apostrophe=apostrophe):
                        self.assertEqual(self.imported(shell, f'"{name}"', password, apostrophe), f'[{name}]\n[{password}]\n')

    def test_an_unquoted_name(self):
        for shell in self.each_shell():
            self.assertEqual(self.imported(shell, 'Plain', 'password123'), '[Plain]\n[password123]\n')


class FirstBoot(ShellTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'root'
        for folder in ('etc/mu300', 'etc/config', 'sys/class/ieee80211/phy0'):
            (self.root / folder).mkdir(parents=True)
        (self.root / 'etc/openwrt_release').write_text("DISTRIB_ID='OpenWrt'\n")
        self.stub('wifi', 'exit 0')
        self.stub('logger', ':')

    def configure(self, shell, name, password):
        (self.root / 'etc/mu300/wifi-configured').unlink(missing_ok=True)
        (self.root / 'etc/config/wireless').write_text('')
        (self.root / 'etc/mu300/hotspot.conf').write_bytes(f'SSID={name}\nPSK={password}\nBAND=5\nCHANNEL=36\nCOUNTRY=CN\n'.encode())
        r = self.script(shell, BIN / 'openwrt-wifi-config', MU300_SYSROOT=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_batch_quotes_both(self):
        """uci batch takes single quotes the way a shell does: every line is one command with the whole value."""
        self.stub('uci', '[ "$1" = -q ] && shift; [ "$1" != batch ] || cat > "$STUBLOG/batch"; exit 0')
        for shell in self.each_shell():
            for name, password in PAIRS:
                with self.subTest(name=name, password=password):
                    self.configure(shell, name, password)
                    batch = [shlex.split(line) for line in (self.tmp / 'batch').read_bytes().decode().splitlines()]
                    for option, value in (('ssid', name), ('key', password), ('encryption', 'psk2')):
                        self.assertIn(['set', f'wireless.ap0.{option}={value}'], batch)

    @unittest.skipUnless(shutil.which('uci'), "no uci: OpenWrt's own parser reads the batch")
    def test_with_openwrts_uci(self):
        uci = [shutil.which('uci'), '-c', str(self.root / 'etc/config')]
        self.stub('uci', f'exec {uci[0]} -c "{uci[2]}" "$@"')
        for shell in self.each_shell():
            for name, password in PAIRS:
                with self.subTest(name=name, password=password):
                    self.configure(shell, name, password)
                    for option, value in (('ssid', name), ('key', password), ('encryption', 'psk2'), ('mode', 'ap')):
                        got = subprocess.run(uci + ['-q', 'get', f'wireless.ap0.{option}'], capture_output=True).stdout
                        self.assertEqual(got, value.encode() + b'\n', option)


if __name__ == '__main__':
    unittest.main()
