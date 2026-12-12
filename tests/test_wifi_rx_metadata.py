"""Execute the driver's W2W paths with poisoned, newly allocated skb headers."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from helpers import TOP
from test_wifi_rx_forward import forwarding_branch

RX=TOP/'upstream/modules/sprd_wlan_combo/sc2355/rx.c'


def helper(text):
    marker='static void rx_skb_forward('
    if marker not in text:return ''
    start=text.index(marker)
    return text[start:text.index('\n}',start)+2]


def execute(text, old=False):
    branch=forwarding_branch(text)
    if old:
        branch=branch.replace('rx_skb_forward(ndev, skb);','skb->dev = ndev; dev_queue_xmit(skb);')
        branch=branch.replace('rx_skb_forward(ndev, tx_skb);','tx_skb->dev = ndev; dev_queue_xmit(tx_skb);')
    code=(TOP/'tests/fixtures/wifi_rx_metadata.c').read_text().replace('/* HELPER */',helper(text)).replace('/* BRANCH */',branch)
    with tempfile.TemporaryDirectory(prefix='wifi-rx-metadata-') as directory:
        source=Path(directory)/'test.c';binary=Path(directory)/'test'
        source.write_text(code)
        result=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Wno-unused-parameter',
                               '-Wno-unused-function','-fsanitize=address,undefined','-fno-pie','-no-pie',
                               str(source),'-o',str(binary)],capture_output=True,text=True)
        assert result.returncode==0,result.stdout+result.stderr
        return subprocess.run([str(binary)],capture_output=True,text=True,timeout=10)


@unittest.skipUnless(shutil.which('cc'),'host C compiler required')
class RxMetadata(unittest.TestCase):
    def test_forwarded_frames_keep_bytes_and_have_linux_metadata(self):
        result=execute(RX.read_text())
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_old_forwarding_reproduces_uninitialized_metadata(self):
        result=execute(RX.read_text(),old=True)
        self.assertEqual(result.returncode,1,result.stdout+result.stderr)
        self.assertNotIn('invalid forwarded metadata=0',result.stdout)


if __name__=='__main__':unittest.main(verbosity=2)
