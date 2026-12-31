"""Execute production TX completion/submit paths with delayed reclamation."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import TOP

WLAN = Path(os.environ.get('MU300_TXC_SOURCE', TOP / 'upstream/modules/sprd_wlan_combo/sc2355'))


def function(text, name):
    m = re.search(r'(?m)^(?:(?:static|inline)\s+)*(?:int|void)\s+' + name + r'\(', text)
    if not m:
        raise AssertionError('missing production function: ' + name)
    return text[m.start():text.index('\n}', m.start()) + 2]


def structure(text, name):
    start = text.index(f'\nstruct {name} {{')
    return text[start:text.index(';\n', text.index('\n}', start)) + 2]


# The kernel primitives behind the frames the chip holds. A lock that is taken twice, or bottom halves let go with
# interrupts off, stops the test: both hang or warn on a device.
KERNEL = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define __packed __attribute__((packed))
#define unlikely(x) (x)
#define pr_info(...) ((void)0)
#define pr_debug(...) ((void)0)
#define pr_debug_ratelimited(...) ((void)0)
#define GFP_KERNEL 0
#define LINUX_VERSION_CODE 2
#define KERNEL_VERSION(a,b,c) 1
#define TASK_UNINTERRUPTIBLE 2
#define DMA_TO_DEVICE 1
#define SPRD_PHYS_MASK ((1UL<<40)-1)
#define SPRD_MH_ADDRESS_BIT (1UL<<39)
#define kzalloc(n,f) calloc(1,(n))
#define kfree free
typedef unsigned char u8; typedef unsigned short u16;
typedef struct { int v; } atomic_t;
static inline int atomic_read(atomic_t *a) { return a->v; }
static inline void atomic_set(atomic_t *a, int n) { a->v=n; }
static inline void atomic_add(int n, atomic_t *a) { a->v+=n; }
static inline void atomic_sub(int n, atomic_t *a) { a->v-=n; }
static inline void atomic_dec(atomic_t *a) { a->v--; }
static inline int atomic_inc_return(atomic_t *a) { return ++a->v; }
struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD(n) struct list_head n={&n,&n}
static inline void INIT_LIST_HEAD(struct list_head *h) { h->next=h->prev=h; }
static inline int list_empty(const struct list_head *h) { return h->next==h; }
static inline void list_del(struct list_head *e) { e->prev->next=e->next; e->next->prev=e->prev; e->next=e->prev=NULL; }
static inline void list_add_tail(struct list_head *e, struct list_head *h) { e->prev=h->prev; e->next=h; h->prev->next=e; h->prev=e; }
static inline void list_splice_init(struct list_head *from, struct list_head *to) {
    if (list_empty(from)) return;
    from->prev->next=to->next; to->next->prev=from->prev; to->next=from->next; from->next->prev=to; INIT_LIST_HEAD(from);
}
#define list_entry(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define list_first_entry(h,t,m) list_entry((h)->next,t,m)
#define list_for_each_entry(p,h,m) for (p=list_entry((h)->next,__typeof__(*p),m); &p->m!=(h); p=list_entry(p->m.next,__typeof__(*p),m))
#define list_for_each_entry_safe(p,n,h,m) for (p=list_entry((h)->next,__typeof__(*p),m), n=list_entry(p->m.next,__typeof__(*p),m); \
    &p->m!=(h); p=n, n=list_entry(n->m.next,__typeof__(*p),m))
typedef struct { int held; } spinlock_t;
static int locks, irqs_off;
static inline void spin_lock_init(spinlock_t *l) { l->held=0; }
static inline void spin_lock_bh(spinlock_t *l) { assert(!l->held); l->held=1; locks++; }
static inline void spin_unlock_bh(spinlock_t *l) { assert(l->held && !irqs_off); l->held=0; locks--; }
#define spin_lock_irqsave(l,f) do { assert(!(l)->held); (l)->held=1; locks++; (f)=irqs_off; irqs_off=1; } while (0)
#define spin_unlock_irqrestore(l,f) do { assert((l)->held); (l)->held=0; locks--; irqs_off=(f); } while (0)
'''


class TxcReclaim(unittest.TestCase):
    def run_c(self, code):
        cc = shutil.which('cc')
        if not cc:
            self.skipTest('host C compiler required')
        with tempfile.TemporaryDirectory(prefix='mu300-txc-') as tmp:
            src, binary = Path(tmp) / 'test.c', Path(tmp) / 'test'
            src.write_text(code)
            p = subprocess.run([cc, '-std=gnu11', '-Wall', '-Werror', '-Wno-unused-function',
                                '-fsanitize=address,undefined', '-fno-pie', '-no-pie',
                                str(src), '-o', str(binary)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            p = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
            self.assertEqual(p.returncode, 0, p.stderr)

    def test_rx_returns_credit_only_after_actual_reclaim_without_work_allocation(self):
        text = (WLAN / 'rx.c').read_text()
        old = 'void sc2355_tx_free_data_num(' in text
        early = function(text, 'sc2355_tx_free_data_num') if old else ''
        dispatch = function(text, 'sc2355_rx_mh_addr_process')
        self.run_c(r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#define pr_debug(...) ((void)0)
#define pr_err(...) ((void)0)
#define SPRD_PCIE_TX_FREE_BUF 23
#define atomic_sub(n,p) (*(p)-=(n))
#define atomic_read(p) (*(p))
struct tx_mgmt { struct { int free_num; } xmit_msg_list; };
struct sprd_hif { int hif_offset; void *priv, *tx_mgmt; };
struct rx_mgmt { struct sprd_hif *hif; int mm_entry; };
struct sprd_common_hdr { unsigned char reserv; };
struct txc_addr_buff { unsigned char reserv; unsigned short number; };
struct sprd_work { int id,len; unsigned char data[32]; };
static struct tx_mgmt tx;
static int released,wakeups,disposed,allocations,rx_events;
static void sc2355_tx_up(struct tx_mgmt *t) {
    assert(released==4); assert(t->xmit_msg_list.free_num==0); wakeups++;
}
static struct sprd_work *sprd_alloc_work(int len) { allocations++; return NULL; }
static void sprd_queue_work(void *priv,struct sprd_work *w) { assert(0); }
static void sc2355_free_data(void *p,int type) { assert(type==7); disposed++; }
static void sc2355_mm_mh_data_event_process(int *mm,void *p,int len,int type) { rx_events++; }
static int sc2355_tx_free_pcie_data(unsigned char *data,int len) {
    assert(len==sizeof(struct txc_addr_buff)); assert(tx.xmit_msg_list.free_num==4);
    released=4; tx.xmit_msg_list.free_num-=4; sc2355_tx_up(&tx); return 0;
}
''' + early + '\n' + dispatch + r'''
int main(void) {
    struct sprd_hif hif={0}; struct rx_mgmt rx={.hif=&hif};
    struct txc_addr_buff event={.number=4}; hif.tx_mgmt=&tx; tx.xmit_msg_list.free_num=4;
    sc2355_rx_mh_addr_process(&rx,&event,sizeof(event),7);
    assert(released==4 && disposed==1 && wakeups==1 && allocations==0);
    event.reserv=1;
    sc2355_rx_mh_addr_process(&rx,&event,sizeof(event),7);
    assert(rx_events==1 && disposed==2 && wakeups==1);
    return 0;
}
''')

    def test_completion_accounting_counts_reclaimed_messages_and_wakes_after_free(self):
        text = (WLAN / 'pcie.c').read_text()
        body = function(text, 'sc2355_tx_free_pcie_data')
        has_len = re.search(r'sc2355_tx_free_pcie_data\([^)]*\bint\s+len', body) is not None
        call = 'sc2355_tx_free_pcie_data((unsigned char *)&event, sizeof(event))' if has_len else 'sc2355_tx_free_pcie_data((unsigned char *)&event)'
        self.run_c(r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdbool.h>
#define smp_load_acquire(p) (*(p))
static void debug(const char *format,...) {}
#define pr_debug(...) debug(__VA_ARGS__)
#define pr_info(...) ((void)0)
#define pr_err_ratelimited(...) ((void)0)
#define SPRD_MODE_NONE 0
#define SPRD_PHYS_LEN 5
#define SPRD_MAX_DATA_TXLEN 2048
#define DMA_TO_DEVICE 1
#define atomic_sub(n,p) (*(p)-=(n))
#define atomic_read(p) (*(p))
struct sprd_priv { int unused; };
struct sprd_msg { int id,len; unsigned long pcie_addr; };
struct tx_mgmt { int net_stopped; unsigned long txc_num,tx_num; struct { int free_num; } xmit_msg_list; };
struct sprd_hif { struct tx_mgmt *tx_mgmt; struct sprd_priv *priv; struct {int dev;} *pdev; };
struct txc_addr_buff { unsigned char flags[3]; unsigned short number,rsvd; } __attribute__((packed));
static struct sprd_msg messages[3];
static struct tx_mgmt tx;
static struct sprd_hif hif;
static int reclaimed, wakes, net_wakes, attempts;
static unsigned int claimed;
static unsigned char eventbuf[64];
static struct sprd_hif *sc2355_pcie_get_hif(void){return &hif;}
static int printk_timed_ratelimit(unsigned long *p,int ms){return 0;}
static void *sc2355_mm_phys_to_virt(void *d,unsigned long addr,int n,int direction,bool mh){
    assert(addr>=0x1000 && addr<=0x1002); return &messages[addr-0x1000];
}
#define RESTORE_ADDR(out,p,n) ((out)=(struct sprd_msg *)(p))
static int free_message(struct tx_mgmt *t,struct sprd_msg *m){
    attempts++;
    assert(t->xmit_msg_list.free_num==(int)claimed); /* no early credit */
    if(m->id<0)return -1;
    m->id=-1; reclaimed++;return 0;
}
static int sprd_tx_free_txc_msg(struct tx_mgmt *t,unsigned long addr,unsigned long *start){
    assert(addr>=0x1000 && addr<=0x1002); return free_message(t,&messages[addr-0x1000]);
}
static void sc2355_tx_up(struct tx_mgmt *t){assert(reclaimed==2 && t->xmit_msg_list.free_num==1);wakes++;}
static void sprd_net_flowcontrl(struct sprd_priv *p,int mode,bool on){assert(reclaimed==2);net_wakes++;}
''' + ('' if has_len else '#define sprd_tx_free_txc_msg(t,m) free_message((t),(m))\n') + body + '\n' + r'''
int main(void){
    struct { struct txc_addr_buff head; unsigned char addr[3][5]; } __attribute__((packed)) event={0};
    struct {int dev;} device={0}; struct sprd_priv priv={0};
    hif.tx_mgmt=&tx;hif.pdev=(void *)&device;hif.priv=&priv;
    tx.net_stopped=1;tx.xmit_msg_list.free_num=3;claimed=3;
    for(int i=0;i<3;i++)messages[i].id=i;
    event.head.number=3;
    for(int i=0;i<3;i++){unsigned long addr=0x1010+(i==2?0:i);memcpy(event.addr[i],&addr,5);}
    int result=CALL;
    assert(result==0 && reclaimed==2 && attempts==3 && wakes==1 && net_wakes==1);
    assert(tx.xmit_msg_list.free_num==1 && tx.txc_num==2 && !tx.net_stopped);
''' .replace('CALL',call) + (r'''
    /* A truncated/overlong receipt must not manufacture credits or read past its buffer. */
    event.head.number=4;
    assert(sc2355_tx_free_pcie_data((unsigned char *)&event,sizeof(event))<0);
    assert(sc2355_tx_free_pcie_data((unsigned char *)&event,1)<0);
    assert(reclaimed==2 && wakes==1 && tx.xmit_msg_list.free_num==1);
    hif.tx_mgmt=NULL;
    assert(sc2355_tx_free_pcie_data((unsigned char *)&event,sizeof(event))<0);
''' if has_len else '') + r'''
    (void)eventbuf;
    return 0;
}
''')

    def test_only_owned_dma_mappings_are_unmapped_with_their_original_length(self):
        text = (WLAN / 'pcie.c').read_text()
        body = '\n'.join(function(text, name) for name in ('pcie_free_held_msg', 'sprd_tx_free_txc_msg') if name + '(' in text)
        self.run_c(r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#define MORE_DEBUG 1
#define DMA_TO_DEVICE 1
#define SPRD_PHYS_MASK ((1UL<<40)-1)
#define SPRD_MH_ADDRESS_BIT (1UL<<39)
#define pr_debug_ratelimited(...) ((void)0)
#define spin_lock_irqsave(p,f) ((void)(p),(void)(f))
#define spin_unlock_irqrestore(p,f) ((void)(p),(void)(f))
struct list_head {int active;};
struct sprd_msg {struct list_head list;unsigned long pcie_addr,tx_start_time;int len;void *node,*skb,*data,*tran_data,*msglist;};
struct sprd_hif {struct {int dev;} *pdev;};
struct tx_mgmt {struct sprd_hif *hif;struct {int free_lock;struct list_head to_free_list;} xmit_msg_list;};
static struct sprd_msg messages[2];
#define list_for_each_entry(pos,head,member) for(pos=((void)(head),messages);pos<messages+2;pos++) if(pos->list.active)
static void list_del(struct list_head *p){assert(p->active);p->active=0;}
static int unmaps,returned,freed_skb,freed_msg;
static void *sc2355_mm_phys_to_virt(void *dev,unsigned long addr,int len,int direction,bool mh){
    assert(direction==DMA_TO_DEVICE && !mh);
    assert((addr==(SPRD_MH_ADDRESS_BIT|0x1000) && len==89) || (addr==0x2000 && len==1500));unmaps++;return NULL;
}
static void pcie_free_tx_buf(void *node){assert(node);returned++;}
static void dev_kfree_skb(void *p){assert(p);freed_skb++;}
static void sprd_free_msg(struct sprd_msg *msg,void *list){assert(!msg->node && !msg->skb && !msg->pcie_addr && !msg->len);freed_msg++;}
''' + body + r'''
int main(void){
    struct {int dev;} dev={0};struct sprd_hif hif={.pdev=(void *)&dev};struct tx_mgmt tx={.hif=&hif};
    messages[0]=(struct sprd_msg){.list={1},.pcie_addr=SPRD_MH_ADDRESS_BIT|0x1000,.len=89,.node=&dev,.tx_start_time=42};
    messages[1]=(struct sprd_msg){.list={1},.pcie_addr=0x2000,.len=1500,.skb=&dev};
    unsigned long start=0;
    assert(sprd_tx_free_txc_msg(&tx,0x1000,&start)==0 && start==42);
    assert(sprd_tx_free_txc_msg(&tx,SPRD_MH_ADDRESS_BIT|0x1000,&start)<0); /* duplicate */
    assert(sprd_tx_free_txc_msg(&tx,0x9999,&start)<0); /* unknown */
    assert(unmaps==1 && returned==1 && freed_msg==1 && !freed_skb);
    assert(sprd_tx_free_txc_msg(&tx,SPRD_MH_ADDRESS_BIT|0x2000,&start)==0);
    assert(unmaps==2 && freed_msg==2 && freed_skb==1 && start==42);
    return 0;
}
''')

    def test_allocation_failure_cannot_be_submitted_as_a_stale_dma_address(self):
        body = function((WLAN / 'pcie.c').read_text(), 'sc2355_pcie_hif_tx_list')
        start = body.index('\t\t\tif (msg_pos->skb)')
        end = body.index('\n\t\t\tpr_debug("debug pcie addr:', start)
        prepare = body[start:end]
        self.run_c(r'''
#include <assert.h>
#include <errno.h>
struct msg {void *skb;int prepared;} item,*msg_pos=&item;
static int result,freed;
static int pcie_skb_to_tx_buf(void *h,struct msg *m){if(!result){m->prepared=1;m->skb=0;}return result;}
static void sprdwl_mbuf_list_free(void *h,void *head,void *tail,int n){freed++;}
static int submit(void){void *hif=0,*head=0,*tail=0;int pcie_count=1,ret=0;
    (void)hif;(void)head;(void)tail;(void)pcie_count;(void)ret;
''' + prepare + r'''
    assert(msg_pos->prepared); /* address must never reach the bus after a failed conversion */
    return 0;
}
int main(void){
    item.skb=&item;result=-ENOMEM;
    assert(submit()==-ENOMEM && item.skb==&item && !item.prepared && freed==1);
    result=0;assert(submit()==0 && item.prepared && !item.skb);
    return 0;
}
''')

    def held_frames(self, main):
        """MAIN over the production message pool, buffer pool, flush, release and power-on. RELEASE is the PCIe op, or
        NULL in a source without it."""
        pcie, tx = (WLAN / 'pcie.c').read_text(), (WLAN / 'tx.c').read_text()
        common = WLAN.parent / 'common'
        msg_h, msg_c, buf_h, buf_c = ((common / 'msg.h').read_text(), (common / 'msg.c').read_text(),
                                      (WLAN / 'pcie_buf.h').read_text(), (WLAN / 'pcie_buf.c').read_text())
        new = 'sc2355_pcie_release_held(' in pcie
        self.run_c(KERNEL + r'''
enum { SPRD_HW_SC2355_SDIO=2, SPRD_HW_SC2355_PCIE=3 };
enum { WCN_BUS_DOWN, WCN_BUS_UP };
enum { MARLIN_WIFI=2 };
enum { SPRD_AC_MAX=4, SPRD_MEMORY_FREE=0, SPRD_MEMORY_ALLOC=0x5a, LOC_BUFF_FREE=0, SPRD_MSG_EXIT_VAL=0x8000 };
enum sprd_mode { SPRD_MODE_NONE, SPRD_MODE_STATION, SPRD_MODE_AP, SPRD_MODE_MAX };
struct sk_buff { int unused; };
struct sprd_qos_peer_list { spinlock_t p_lock; };
struct qos_tx_t { atomic_t mode_list_num; };
''' + ''.join(structure(msg_h, n) for n in ('sprd_msg_list', 'sprd_xmit_msg_list', 'sprd_msg'))
            + ''.join(structure(buf_h, n) for n in ('sprd_buf_node', 'sprd_buf_mm')) + r'''
struct sprd_hif;
struct sprd_hif_ops { int (*reset)(struct sprd_hif *); void (*free_msg_content)(struct sprd_msg *); void (*tx_release)(struct sprd_hif *); };
struct platform_device { int dev; };
struct sprd_hif { struct sprd_hif_ops *ops; void *priv, *tx_mgmt; struct platform_device *pdev; atomic_t power_cnt; int exit, cp_asserted, hw_type; };
struct sprd_priv { struct sprd_hif hif; };
struct tx_mgmt { struct sprd_hif *hif; struct sprd_msg_list tx_list_qos_pool; struct sprd_xmit_msg_list xmit_msg_list; struct qos_tx_t *tx_list[SPRD_MODE_MAX]; };
#define FRAMES 1024
static struct sprd_buf_mm buffers, *g_tx_buf=&buffers;
static struct sprd_priv priv;
static struct platform_device pdev;
static struct qos_tx_t idle;
static struct tx_mgmt tx;
static struct sprd_buf_node *nodes[FRAMES];
static int unmapped[FRAMES], freed_skbs, refrees, sleeps, bus, power;
static void (*while_freeing)(void);
static void pcie_buf_mm_dump(void) { refrees++; }
static void dev_kfree_skb(void *skb) { assert(skb); freed_skbs++; }
static void *sc2355_mm_phys_to_virt(void *dev, unsigned long addr, int len, int direction, bool mh) {
    int i=(int)((addr & ~SPRD_MH_ADDRESS_BIT)/0x1000)-1;
    assert(dev==&pdev.dev && direction==DMA_TO_DEVICE && !mh && !locks && !irqs_off);
    assert(i>=0 && i<FRAMES && len==100+i && !unmapped[i]++);
    if (while_freeing) while_freeing();
    return NULL;
}
static void sc2355_flush_mode_txlist(struct tx_mgmt *t, enum sprd_mode mode) { assert(0); }
static int sprdwcn_bus_get_status(void) { return bus; }
static void usleep_range_state(int a, int b, int c) { sleeps++; }
static int marlin_get_power(void) { return power; }
static unsigned int get_max_fw_tx_dscr(void) { return FRAMES; }
static unsigned int pcie_get_tx_buf_num(void) { return FRAMES; }
static void sc2355_pcie_note_credit_limit(int remaining) {}
static int bluetooth, off_calls;
static int stop_marlin(int subsys) { assert(subsys==MARLIN_WIFI); off_calls++; if (!bluetooth) { power=0; bus=WCN_BUS_DOWN; } return 0; }
static int sprd_hif_post_init(struct sprd_hif *h) { return 0; }
static void sprd_hif_post_deinit(struct sprd_hif *h) {}
static int sprd_sync_version(struct sprd_hif *h) { return 0; }
static void sprd_clean_work(void *p) {}
static void sprd_download_hw_param(struct sprd_hif *h) {}
static int start_marlin(int subsys);
#define pr_err(...) ((void)0)
''' + '\n'.join([
            *(function(msg_c, n) for n in ('sprd_init_msg', 'sprd_free_msg')), function(buf_c, 'pcie_buf_node_init'),
            function(buf_c, 'pcie_buf_mm_free'), function(buf_c, 'pcie_free_tx_buf'),
            function((WLAN / 'pcie.h').read_text(), 'pcie_free_msg_content'),
            function(tx, 'tx_dequeue_data_msg'), function(tx, 'sc2355_flush_tosendlist'),
            *(function(pcie, n) for n in ('pcie_free_held_msg', 'sc2355_pcie_release_held', 'pcie_tx_release') if new),
            *([] if new else [function(tx, 'sc2355_dequeue_tofreelist_buf')]),
            *(function(pcie, n) for n in ('sprd_tx_free_txc_msg', 'sc2355_pcie_fc_test_send_num')),
            function(tx, 'tx_flush_data_txlist'), *(function((common / 'hif.h').read_text(), n) for n in (('sprd_hif_release_held',) if new else ()) + ('sprd_hif_power_on', 'sprd_hif_power_off')),
            '#define RELEASE ' + ('pcie_tx_release' if new else 'NULL')]) + r'''
static struct sprd_msg *get_msg(void) {   /* as sprd_alloc_msg() */
    struct sprd_msg *m=list_first_entry(&tx.tx_list_qos_pool.freelist,struct sprd_msg,list);
    assert(!list_empty(&tx.tx_list_qos_pool.freelist)); list_del(&m->list); atomic_inc_return(&tx.tx_list_qos_pool.ref);
    m->msglist=&tx.tx_list_qos_pool; m->xmit_msg_list=&tx.xmit_msg_list; return m;
}
static struct sprd_buf_node *get_node(void) {
    struct sprd_buf_node *n=buffers.head;
    assert(n && buffers.free_num>0 && n->flag==SPRD_MEMORY_FREE);
    buffers.head=n->next; if (!--buffers.free_num) buffers.head=buffers.tail=NULL;
    n->next=NULL; n->flag=SPRD_MEMORY_ALLOC; return n;
}
/* The chip holds N frames: most are copied into a buffer of the pool, every 16th still has its skb. */
static void hand_over(int n) {
    memset(unmapped,0,sizeof(unmapped)); freed_skbs=0;
    for (int i=0;i<n;i++) {
        struct sprd_msg *m=get_msg();
        if (i%16==15) m->skb=(void *)&idle; else m->node=get_node();
        m->pcie_addr=SPRD_MH_ADDRESS_BIT|(0x1000UL*(i+1)); m->len=100+i;
        list_add_tail(&m->list,&tx.xmit_msg_list.to_free_list); atomic_add(1,&tx.xmit_msg_list.free_num);
    }
}
static int held(void) { return atomic_read(&tx.xmit_msg_list.free_num); }
static int credit(void) { return sc2355_pcie_fc_test_send_num(&priv.hif,SPRD_MODE_AP,1); }
static void all_back(int n) {
    assert(list_empty(&tx.xmit_msg_list.to_free_list) && held()==0 && credit()==1);
    for (int i=0;i<FRAMES;i++) assert(unmapped[i]==(i<n));
    assert(buffers.free_num==FRAMES && atomic_read(&tx.tx_list_qos_pool.ref)==0 && freed_skbs==n/16 && !refrees && !locks && !irqs_off);
}
static int reset(struct sprd_hif *h) { h->exit=h->cp_asserted=0; tx_flush_data_txlist(h->tx_mgmt); return 0; }   /* as sc2355_reset() */
static struct sprd_hif_ops ops={.reset=reset,.free_msg_content=pcie_free_msg_content,.tx_release=RELEASE};
static void setup(void) {
    struct sprd_hif *h=&priv.hif;
    h->ops=&ops; h->priv=&priv; h->tx_mgmt=&tx; h->pdev=&pdev; h->hw_type=SPRD_HW_SC2355_PCIE; tx.hif=h;
    INIT_LIST_HEAD(&tx.xmit_msg_list.to_send_list); INIT_LIST_HEAD(&tx.xmit_msg_list.to_free_list);
    for (int i=0;i<SPRD_MODE_MAX;i++) tx.tx_list[i]=&idle;
    assert(!sprd_init_msg(FRAMES+8,&tx.tx_list_qos_pool));
    for (int i=0;i<FRAMES;i++) {
        nodes[i]=calloc(1,sizeof(**nodes)+2048);
        nodes[i]->flag=SPRD_MEMORY_ALLOC; pcie_free_tx_buf(nodes[i]);
    }
    assert(buffers.free_num==FRAMES && credit()==1);
}
''' + main)

    def test_frames_of_a_chip_that_lost_its_power_give_their_credit_back(self):
        self.held_frames(r'''
static int expect_held, starts, start_result;
static int start_marlin(int subsys) {
    assert(subsys==MARLIN_WIFI); starts++;
    assert(held()==expect_held);          /* released before the chip starts again */
    if (start_result) return start_result;
    power=1; bus=WCN_BUS_UP; return 0;
}
static void again(void) {                 /* the TX thread's flush and a late receipt, in the middle of a release */
    unsigned long start=0;
    while_freeing=NULL;
    ops.tx_release(&priv.hif);
    assert(sprd_tx_free_txc_msg(&tx,0x2000,&start)<0);
}
static void off(void) { atomic_set(&priv.hif.power_cnt,0); power=0; bus=WCN_BUS_DOWN; }
int main(void) {
    struct sprd_hif *h=&priv.hif; unsigned long start=0;
    setup();
    /* the first power-on: nothing was ever handed over */
    off(); assert(!sprd_hif_power_on(h) && starts==1); all_back(0);

    /* a chip reset under load: the whole credit was with the chip */
    hand_over(FRAMES); assert(held()==FRAMES && credit()==0);
    off(); h->exit=h->cp_asserted=1; while_freeing=again;
    assert(!sprd_hif_power_on(h) && starts==2);
    all_back(FRAMES); assert(!sleeps && !h->exit);

    /* an ordinary off and on, one frame left behind; the start fails and is tried again */
    hand_over(1); off(); start_result=-1;
    assert(sprd_hif_power_on(h)==-ENODEV && atomic_read(&h->power_cnt)==0); all_back(1);
    start_result=0; assert(!sprd_hif_power_on(h)); all_back(1);

    /* a second release has nothing to do, and a receipt for a released frame gives no credit */
    ops.tx_release(h); all_back(1);
    assert(sprd_tx_free_txc_msg(&tx,0x1000,&start)<0); all_back(1);

    /* a second interface, and a chip that Bluetooth kept powered: the frames are still the chip's */
    hand_over(3); expect_held=3; starts=0;
    assert(atomic_read(&h->power_cnt)==1 && !sprd_hif_power_on(h) && atomic_read(&h->power_cnt)==2 && !starts && held()==3);
    atomic_set(&h->power_cnt,0); power=1;
    assert(!sprd_hif_power_on(h) && starts==1 && held()==3);
    for (int i=0;i<3;i++) { assert(!sprd_tx_free_txc_msg(&tx,0x1000UL*(i+1),&start)); atomic_sub(1,&tx.xmit_msg_list.free_num); }
    all_back(3);

    /* switched off with frames left, and Bluetooth powers the chip on before Wi-Fi does: they went when it was off */
    atomic_set(&h->power_cnt,1); hand_over(5); expect_held=0; off_calls=0;
    sprd_hif_power_off(h); assert(off_calls==1 && !power); all_back(5);
    power=1; assert(!sprd_hif_power_on(h)); all_back(5);
    /* Bluetooth goes off at this moment: the power state is cleared already, the card is still there */
    atomic_set(&h->power_cnt,0); hand_over(2); expect_held=2; power=0; bus=WCN_BUS_UP;
    assert(!sprd_hif_power_on(h) && held()==2); sprd_hif_power_off(h); all_back(2); expect_held=0; off_calls=1;
    atomic_set(&h->power_cnt,1); power=1; bus=WCN_BUS_UP;
    /* with Bluetooth on all the time they stay the chip's, and so they do when only the second interface goes */
    bluetooth=1; hand_over(4); sprd_hif_power_off(h); assert(off_calls==2 && power && held()==4); bluetooth=0;
    atomic_set(&h->power_cnt,2); sprd_hif_power_off(h); assert(off_calls==2 && held()==4);
    sprd_hif_power_off(h); assert(off_calls==3); all_back(4);

    /* a bus without the op, and one whose TX side was never set up */
    ops.tx_release=NULL; hand_over(2); expect_held=2; off(); assert(!sprd_hif_power_on(h) && held()==2);
    ops.tx_release=RELEASE; h->tx_mgmt=NULL; off(); assert(!sprd_hif_power_on(h) && held()==2);
    return 0;
}
''')

    def test_flush_with_the_bus_down_takes_the_lock_once_and_returns_the_credit(self):
        self.held_frames(r'''
static int start_marlin(int subsys) { return -1; }
int main(void) {
    setup(); hand_over(FRAMES); bus=WCN_BUS_DOWN; priv.hif.exit=1;
    tx_flush_data_txlist(&tx); all_back(FRAMES); assert(!sleeps);
    /* the bus is up: the frames may still come back, so it waits for them as before */
    hand_over(1); bus=WCN_BUS_UP; tx_flush_data_txlist(&tx); assert(held()==1 && sleeps==1000);
    return 0;
}
''')

    def test_a_flushed_message_does_not_keep_the_buffer_of_its_last_frame(self):
        self.held_frames(r'''
static int start_marlin(int subsys) { return -1; }
static struct sprd_msg *queue(struct sprd_buf_node *node) {
    struct sprd_msg *m=get_msg();
    if (node) m->node=node; else m->skb=(void *)&idle;   /* converted, or not yet */
    list_add_tail(&m->list,&tx.xmit_msg_list.to_send_list); return m;
}
int main(void) {
    static LIST_HEAD(used);
    setup();
    for (int i=0;i<FRAMES+7;i++) list_add_tail(&get_msg()->list,&used);   /* one left: the next frames all use it */
    /* converted, refused by the full ring, then flushed: its buffer goes back */
    struct sprd_buf_node *node=get_node(); struct sprd_msg *m=queue(node);
    sc2355_flush_tosendlist(&tx);
    assert(node->flag==SPRD_MEMORY_FREE && buffers.free_num==FRAMES);
    /* the chip now holds another frame in that buffer */
    while (buffers.head!=node) pcie_free_tx_buf(get_node());
    assert(get_node()==node);
    /* the same message, flushed before it was converted */
    assert(queue(NULL)==m); sc2355_flush_tosendlist(&tx);
    assert(node->flag==SPRD_MEMORY_ALLOC && buffers.free_num==FRAMES-1 && freed_skbs==1 && !refrees);
    assert(queue(NULL)==m); sc2355_flush_tosendlist(&tx);
    assert(node->flag==SPRD_MEMORY_ALLOC && freed_skbs==2 && !refrees);
    return 0;
}
''')


if __name__ == '__main__':
    unittest.main()
