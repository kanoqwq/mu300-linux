"""Execute production EDMA and WLAN submission code, including fault windows."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from helpers import TOP

WCN=Path(os.environ.get('MU300_EDMA_SOURCE',TOP/'upstream/modules/wcn_bsp/pcie/edma_engine.c'))
WLAN=Path(os.environ.get('MU300_EDMA_WLAN_SOURCE',TOP/'upstream/modules/sprd_wlan_combo/sc2355/pcie.c'))


def definition(text,name):
    match=re.search(r'(?m)^(?:static )?int '+re.escape(name)+r'\([^;{}]*\)\s*\n\{',text)
    if not match:raise AssertionError('Function definition not found: '+name)
    return text[match.start():text.index('\n}',match.end())+2]


@unittest.skipUnless(shutil.which('cc'),'requires native C compiler')
class EdmaBackpressure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='mu300-edma-')
        cls.folder=Path(cls.temp.name)
        text=WCN.read_text()
        bodies='\n'.join(definition(text,name) for name in ('edma_pending_q_num','edma_pending_q_buffer','edma_push_link_async','edma_pending_q_flush'))
        source=(TOP/'tests/fixtures/wifi_edma_backpressure.c').read_text().replace('/* PRODUCTION */',bodies)
        cls.binary=cls.compile(source,'edma')

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @classmethod
    def compile(cls,source,name):
        path=cls.folder/(name+'.c');path.write_text(source)
        binary=cls.folder/name
        result=subprocess.run(['cc','-std=gnu11','-Wall','-Werror','-fsanitize=address,undefined',
            '-fno-pie','-no-pie',str(path),'-o',str(binary)],text=True,capture_output=True)
        if result.returncode:raise AssertionError(result.stderr)
        return binary

    def case(self,n):
        result=subprocess.run([str(self.binary),str(n)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_failed_empty_direct_submit_can_retry(self):self.case(0)
    def test_accepted_concurrent_entry_is_not_popped_or_reset(self):self.case(1)
    def test_full_ring_keeps_ownership_and_exact_counters(self):self.case(2)
    def test_immediate_completion_is_not_overwritten(self):self.case(3)
    def test_ten_thousand_interleaved_failures_preserve_fifo(self):self.case(4)
    def test_rx_direct_path_is_unchanged(self):self.case(5)

    def test_wlan_counts_pressure_but_only_logs_hard_failures(self):
        body=definition(WLAN.read_text(),'sc2355_pcie_push_link')
        code=r'''
#include <assert.h>
#include <errno.h>
#include <string.h>
static long long tx_push_failures;
#define atomic64_inc(p) (++*(p))
static int errors,result;
static unsigned long jiffies;
#define pr_err(...) (++errors)
#define pr_err_ratelimited(...) (++errors)
#define pr_info(...) ((void)0)
struct sprd_hif {int unused;};
struct mbuf_t {unsigned long phy;void *buf;struct mbuf_t *next;};
static int sprdwcn_bus_push_list(int ch,struct mbuf_t *head,struct mbuf_t *tail,int num) {
    assert(ch==10 && head==tail && num==1);return result;
}
''' + body + r'''
int main(void) {
    struct sprd_hif hif={0};struct mbuf_t mbuf={.phy=0x1234};
    int returns[]={0,-EAGAIN,-EIO,-ENOMEM};
    for(int cycle=0;cycle<10000;cycle++)
        for(int i=0;i<4;i++) {
            result=returns[i];
            assert(sc2355_pcie_push_link(&hif,10,&mbuf,&mbuf,1,0)==result);
        }
    assert(tx_push_failures==30000 && errors==20000);
    return 0;
}
'''
        binary=self.compile(code,'wlan')
        result=subprocess.run([str(binary)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
