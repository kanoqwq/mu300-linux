"""Production Unicode codecs: no AT ports, devices or real SMS storage."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest

TOP = Path(__file__).resolve().parents[1]
PDU = TOP / 'rootfs/overlay/opt/mu300/lib/sms-pdu.awk'
SMS = TOP / 'rootfs/overlay/opt/mu300/bin/mu300-sms'


def awk_commands():
    commands = [[shutil.which(name)] for name in ('mawk', 'gawk') if shutil.which(name)]
    if shutil.which('busybox'):
        commands.append([shutil.which('busybox'), 'awk'])
    return commands or ([[shutil.which('awk')]] if shutil.which('awk') else [])


@unittest.skipUnless(os.name == 'posix' and awk_commands(), 'POSIX shell and awk')
class SmsUnicode(unittest.TestCase):
    def codec(self, command, mode, data=b'', **variables):
        args = command + ['-F', '\t', '-v', 'mode=' + mode]
        for key, value in variables.items():
            args += ['-v', key + '=' + str(value)]
        return subprocess.run(args + ['-f', str(PDU)], input=data, capture_output=True,
                              env=dict(os.environ, LC_ALL='C'), check=True, timeout=5).stdout

    def deliver(self, command, payload):
        raw = '000404812143000862017021436500' + f'{len(payload):02X}' + payload.hex()
        row = self.codec(command, 'decode', ('1\t' + raw + '\n').encode())
        return row[:-1].split(b'\t')[6].decode('utf-8')

    def test_pdu_receive_and_ussd_supplementary_characters(self):
        for command in awk_commands():
            for text in ('中文', 'A😀👍', '\U00010000', '𠀀', '\U0010ffff', '😀中文👍'):
                with self.subTest(awk=command, text=text):
                    raw = text.encode('utf-16-be')
                    self.assertEqual(self.deliver(command, raw), text)
                    answer = self.codec(command, 'ussd', hex=raw.hex(), dcs=8)
                    self.assertEqual(answer[:-1].decode('utf-8'), text)

    def test_unpaired_surrogates_do_not_become_invalid_utf8(self):
        for command in awk_commands():
            for raw in ('D83D', 'DE00', 'D83D0041', 'D83DD83DDE00', 'DE00D83D'):
                with self.subTest(awk=command, raw=raw):
                    payload = bytes.fromhex(raw)
                    expected = payload.decode('utf-16-be', errors='replace')
                    self.assertEqual(self.deliver(command, payload), expected)
                    actual = self.codec(command, 'ussd', hex=raw, dcs=8)
                    self.assertEqual(actual[:-1].decode('utf-8'), expected)

    def test_legacy_sender_pdu_bytes_and_utf16_length(self):
        for command in awk_commands():
            for text in ('中文', 'A😀👍', '\U00010000', '𠀀', '\U0010ffff', '😀' * 35, '中文\n😀'):
                with self.subTest(awk=command, text=text):
                    answer = self.codec(command, 'encode', number='+420123456789', text=text)
                    length, raw = answer.decode().strip().split()
                    payload = text.encode('utf-16-be')
                    self.assertEqual(len(raw) % 2, 0)
                    self.assertEqual(int(length), len(bytes.fromhex(raw)) - 1)
                    self.assertTrue(raw.endswith('0008AA' + f'{len(payload):02X}' + payload.hex().upper()), raw)

    def test_legacy_pdu_never_writes_a_surrogate_or_out_of_range_scalar(self):
        for command in awk_commands():
            for raw in (bytes.fromhex('EDA080'), bytes.fromhex('F4908080')):
                with self.subTest(awk=command, raw=raw):
                    answer=subprocess.run(command + ['-v','mode=encode','-v','number=10010',
                        '-v',b'text='+raw,'-f',str(PDU)],input=b'',capture_output=True,
                        env=dict(os.environ,LC_ALL='C'),check=True,timeout=5).stdout
                    self.assertTrue(answer.decode().strip().endswith('0008AA02FFFD'), answer)

    def test_gsm7_send_receive_remains_unchanged(self):
        for command in awk_commands():
            with self.subTest(awk=command):
                answer = self.codec(command, 'encode', number='+420123456789', text='hello')
                self.assertTrue(answer.decode().strip().endswith('0000AA05E8329BFD06'))
                row = self.codec(command, 'decode', b'1\t00040481214300006201702143650005E8329BFD06\n')
                self.assertEqual(row[:-1].split(b'\t')[6], b'hello')

    def test_text_mode_receive_uses_full_unicode_codepoint(self):
        source = SMS.read_text(encoding='utf-8')
        start = source.index('ucs2_to_esc() {')
        body = source[start:source.index('\n}\n', start) + 3]
        shells = [[shutil.which('dash')], [shutil.which('bash')]]
        if shutil.which('busybox'):
            shells.append([shutil.which('busybox'), 'sh'])
        for shell in (s for s in shells if s[0]):
            for raw in ('0041D83DDE00D83DDC4D', 'D800DC00', 'DBFFDFFF',
                        '4E2D6587', 'D83D', 'DE00', 'D83D0041', '005C000A'):
                with self.subTest(shell=shell, raw=raw):
                    script = body + '\nprintf \'%b\' "$(printf \'%s\\n\' "$1" | ucs2_to_esc)"\n'
                    answer = subprocess.run(shell + ['-c', script, 'unicode-test', raw],
                                            env=dict(os.environ, LC_ALL='C'), capture_output=True,
                                            check=True, timeout=5).stdout
                    self.assertEqual(answer.decode('utf-8'),
                                     bytes.fromhex(raw).decode('utf-16-be', errors='replace'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
