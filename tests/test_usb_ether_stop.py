"""usb0 goes down and up while the host is connected (upstream/patches/0033): the host keeps its endpoints.

eth_stop() in the kernel's u_ether.c disabled and enabled the bulk endpoints of a host that had a read pending. Windows'
NCM driver takes the gap for a broken endpoint and never reads it again. The patch is applied to the kernel's own
functions (fixtures/u_ether_stop.c) and they run against a small model of such a host. The model is no USB controller:
what a real host does has to be seen on a device.
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOP

PATCH = TOP / 'upstream/patches/0033-usb-gadget-u_ether-endpoints-outlive-the-interface.patch'
NAME = 'drivers/usb/gadget/function/u_ether.c'

MODEL = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
typedef unsigned gfp_t;
enum {GFP_KERNEL, REQUESTS = 4};
struct usb_endpoint_descriptor {int unused;};
struct usb_ep {const struct usb_endpoint_descriptor *desc; bool enabled, host_uses_it;};
struct gether {struct usb_ep *in_ep, *out_ep; void (*open)(struct gether *), (*close)(struct gether *);};
struct net_device {bool stopped; struct {long rx_packets, tx_packets, rx_errors, tx_errors;} stats;};
struct eth_dev {int lock, req_lock, tx_qlen, tx_reqs; struct gether *port_usb; struct net_device *net;};
static struct net_device usb0 = {.stopped = true};
static struct usb_endpoint_descriptor descriptor;
static struct usb_ep in = {&descriptor, true, true}, out = {&descriptor, true, true};
static struct gether port = {.in_ep = &in, .out_ep = &out};
static struct eth_dev eth = {.tx_reqs = REQUESTS, .port_usb = &port, .net = &usb0};
#define DBG(d, ...) ((void)(d))
#define VDBG(d, ...) ((void)(d))
#define netdev_dbg(n, ...) ((void)(n))
#define netdev_vdbg(n, ...) ((void)(n))
#define netdev_priv(n) ((void)(n), &eth)
#define netif_carrier_ok(n) ((void)(n), true)
#define netif_stop_queue(n) ((n)->stopped = true)
#define netif_wake_queue(n) ((n)->stopped = false)
#define atomic_set(p, n) (*(p) = (n))
#define list_empty(count) (!*(count))
#define rx_fill(d, flags) ((void)(d), (void)(flags))
static __attribute__((unused)) int *lock(int *l) {assert(!*l); *l = 1; return l;}
static __attribute__((unused)) void unlock(int **l) {assert(**l); **l = 0;}
#define guard(kind) __attribute__((cleanup(unlock))) int *held = lock
#define spin_lock_irqsave(l, f) ((f) = 0, (void)lock(l))
#define spin_unlock_irqrestore(l, f) ((void)(f), *(l) = 0)
#define spin_lock_irq(l) ((void)lock(l))
#define spin_unlock_irq(l) (*(l) = 0)
static void tx_complete(void) {eth.tx_reqs++; eth.tx_qlen--; netif_wake_queue(&usb0);}
/* the host always has a read pending, and gives up an endpoint that does not answer it */
static __attribute__((unused)) void usb_ep_disable(struct usb_ep *ep) {
    ep->enabled = ep->host_uses_it = false; ep->desc = NULL;
    while (ep == &in && eth.tx_reqs < REQUESTS) tx_complete();
}
static __attribute__((unused)) void usb_ep_enable(struct usb_ep *ep) {assert(ep->desc); ep->enabled = true;}
static bool host_reads(void) {
    if (!in.host_uses_it || eth.tx_reqs == REQUESTS) return false;
    tx_complete(); return true;
}
static bool send(void) {                                /* eth_start_xmit(): the last request stops the queue */
    if (usb0.stopped) return false;
    assert(eth.tx_reqs && "the queue is open with no request left");
    eth.tx_qlen++; if (!--eth.tx_reqs) usb0.stopped = true;
    return true;
}
'''
MAIN = r'''
int main(int argc, char **argv) {
    (void)argv; eth_open(&usb0);
    assert(send() && host_reads());
    if (argc > 1) while (send()) {}                     /* every request waits for the host */
    eth_stop(&usb0); assert(usb0.stopped);
    eth_open(&usb0); assert(usb0.stopped == (argc > 1));
    if (argc == 1) assert(send());
    assert(host_reads() && "the host no longer reads");
    while (host_reads()) {}
    assert(send() && host_reads() && in.enabled && out.enabled && out.host_uses_it);
    assert(!eth.tx_qlen && eth.tx_reqs == REQUESTS && !eth.lock && !eth.req_lock);
    return 0;
}
'''


@unittest.skipUnless(sys.platform == 'linux' and shutil.which('patch') and shutil.which('cc'), 'needs patch and a C compiler')
class EtherStop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.source = (TOP / 'tests/fixtures/u_ether_stop.c').read_text(encoding='utf-8')

    def patched(self, source):
        path = self.tmp / NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding='utf-8')
        r = subprocess.run(['patch', '-p1', '-F0', '-s', '-i', str(PATCH)], cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return path.read_text(encoding='utf-8')

    def run_model(self, functions, *args):
        (self.tmp / 'test.c').write_text(MODEL + functions + MAIN, encoding='utf-8')
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Werror', 'test.c', '-o', 'test'], cwd=self.tmp, check=True)
        return subprocess.run(['./test', *args], cwd=self.tmp, capture_output=True, text=True)

    def test_the_host_keeps_reading(self):
        # 6.18.68 and 7.3.9 write the debug lines with netdev_dbg(); one patch file has to fit both forms
        new = self.source.replace('DBG(dev, ', 'netdev_dbg(dev->net, ').replace('Vnetdev_dbg(', 'netdev_vdbg(')
        for source in (self.source, new):
            functions = self.patched(source)
            self.assertNotIn('usb_ep_', functions)
            for args in ((), ('every request in flight',)):
                r = self.run_model(functions, *args)
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_kernel_without_the_patch_loses_the_host(self):
        self.assertIn('the host no longer reads', self.run_model(self.source).stderr)


if __name__ == '__main__':
    unittest.main()
