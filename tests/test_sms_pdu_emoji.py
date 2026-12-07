#!/usr/bin/env python3
"""Characters above U+FFFF (emoji) in rootfs/overlay/opt/mu300/lib/sms-pdu.awk (dikeckaan/mu300-linux#507).

UCS-2 user data is UTF-16 in practice: an emoji is a surrogate pair. The decoder used to turn each half into a
three-byte sequence of its own (invalid UTF-8 in the pool), and the encoder wrote the code point as an odd number
of hex digits, a corrupt PDU the modem still accepted ("sent", never delivered). Every awk the device may run
(busybox on OpenWrt, mawk on Ubuntu, gawk here) must give the same answer.
"""
import os
from pathlib import Path
import shutil
import subprocess
import unittest

TOP = Path(__file__).resolve().parents[1]
PDU = TOP / 'rootfs/overlay/opt/mu300/lib/sms-pdu.awk'
STAMP = '62017021436500'


def awks():
    """[argv] of the awks the device scripts run with that are available here (another awk, such as macOS's,
    is not a target and may print %c differently)."""
    out = []
    if shutil.which('busybox'):
        out.append(['busybox', 'awk'])
    for name in ('mawk', 'gawk'):
        if shutil.which(name):
            out.append([name])
    return out


def deliver(text_hex):
    """An SMS-DELIVER from 1234 with UCS-2 user data TEXT_HEX and no header."""
    return '0004048121430008' + STAMP + f'{len(text_hex) // 2:02X}' + text_hex


def utf16(text):
    return text.encode('utf-16-be').hex().upper()


@unittest.skipUnless(awks(), 'needs busybox awk, mawk or gawk')
class Emoji(unittest.TestCase):
    def run_awk(self, awk, *args, stdin=''):
        result = subprocess.run([*awk, *args, '-f', str(PDU)], input=stdin.encode(), capture_output=True,
                                env=dict(os.environ, LC_ALL='C'), timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def decode(self, awk, pdu):
        out = self.run_awk(awk, '-F', '\t', '-v', 'mode=decode', stdin='0\t' + pdu + '\n')
        return out.rstrip(b'\n').split(b'\t')[6].decode('utf-8')   # strict: the pool must be valid UTF-8

    def test_received_emoji_are_one_character_each(self):
        for awk in awks():
            with self.subTest(awk=awk[0]):
                self.assertEqual(self.decode(awk, deliver(utf16('A😀👍'))), 'A😀👍')
                self.assertEqual(self.decode(awk, deliver(utf16('收到 🇨🇳 好'))), '收到 🇨🇳 好')
                # the characters below U+FFFF are as they were
                self.assertEqual(self.decode(awk, deliver(utf16('Ahoj, 你好 €'))), 'Ahoj, 你好 €')

    def test_a_lone_surrogate_becomes_the_replacement_character(self):
        for awk in awks():
            with self.subTest(awk=awk[0]):
                # a high half at the end (a pair split across two parts of a long message), a low half alone
                self.assertEqual(self.decode(awk, deliver('0041D83D')), 'A�')
                self.assertEqual(self.decode(awk, deliver('DC4D0042')), '�B')
                self.assertEqual(self.decode(awk, deliver('D83D0041')), '�A')

    def test_a_ussd_answer_in_ucs2_keeps_its_emoji(self):
        for awk in awks():
            with self.subTest(awk=awk[0]):
                out = self.run_awk(awk, '-v', 'mode=ussd', '-v', 'hex=' + utf16('Bakiye 😀'), '-v', 'dcs=72')
                self.assertEqual(out.decode('utf-8'), 'Bakiye 😀\n')

    def test_sent_emoji_are_surrogate_pairs(self):
        text = 'Ahoj 😀👍'
        for awk in awks():
            with self.subTest(awk=awk[0]):
                out = self.run_awk(awk, '-v', 'mode=encode', '-v', 'number=+420123456789', '-v', 'text=' + text)
                length, pdu = out.decode('ascii').split()
                user_data = utf16(text)
                # 9 UTF-16 units: UDL 0x12 octets, the data an even number of hex digits
                self.assertTrue(pdu.endswith('0008AA12' + user_data), pdu)
                self.assertEqual(user_data, '00410068006F006A0020D83DDE00D83DDC4D')
                self.assertEqual(int(length), len(pdu) // 2 - 1)
                # what is sent is what a phone receives
                self.assertEqual(self.decode(awk, deliver(pdu[-len(user_data):])), text)

    def test_a_value_utf16_cannot_carry_is_sent_as_the_replacement_character(self):
        for awk in awks():
            with self.subTest(awk=awk[0]):
                # CESU-8 halves (ED A0 BD = U+D83D) and a four-byte value past U+10FFFF
                for raw in (b'\xed\xa0\xbd', b'\xf4\x90\x80\x80'):
                    result = subprocess.run([*awk, '-v', 'mode=encode', '-v', 'number=1234', '-v', b'text=' + raw,
                                             '-f', str(PDU)], capture_output=True, timeout=30,
                                            env=dict(os.environ, LC_ALL='C'))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(result.stdout.decode().split()[1].endswith('0008AA02FFFD'), result.stdout)


if __name__ == '__main__':
    unittest.main()
