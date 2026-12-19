#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TX 1
#define RX 0
#define OK 0
#define HZ 100
#define DEFAULT_RATELIMIT_INTERVAL (5 * HZ)
#define INCR_RING_BUFF_INDX(i,n) (((i)+1)%(n))
typedef long long atomic64_t;
static atomic64_t edma_pending_full[32];
#define atomic64_inc(p) (++*(p))
#define atomic64_read(p) (*(p))
struct ratelimit_state {unsigned long start, interval; int used;};
#define DEFINE_RATELIMIT_STATE(name, period, burst) struct ratelimit_state name = {.interval=period}
static unsigned long jiffies;
static int infos, warnings, locked;
static int __ratelimit(struct ratelimit_state *s) {
    if (!s->used || jiffies-s->start >= s->interval) {s->used=1;s->start=jiffies;return 1;}
    return 0;
}
#define pr_info(...) (++infos)
#define pr_warn(...) (++warnings)
#define spin_lock_irqsave(p,f) do {assert(!locked);locked=1;(f)=0;} while(0)
#define spin_unlock_irqrestore(p,f) do {assert(locked);locked=0;} while(0)
struct entry {void *head, *tail;int num;};
struct edma_pending_q {int status, wt, rd, max;struct entry ring[4];struct {void *irq_spinlock_p;unsigned long flag;} lock;};
struct edma_info {struct {int inout;struct edma_pending_q pending_q;} chn_sw[32];};
static struct edma_info edma;
static struct edma_info *edma_info(void) {return &edma;}
static int fail, enqueue, complete, calls, first, pending[3];
static void *last_head;
static int edma_push_link(int chn, void *head, void *tail, int num);

/* PRODUCTION */

static int edma_push_link(int chn, void *head, void *tail, int num) {
    assert(!locked);calls++;last_head=head;
    if (enqueue) {
        int n=enqueue;enqueue=0;
        for(int i=0;i<n;i++)
            assert(edma_push_link_async(chn,&pending[i],&pending[i],1)==0);
    }
    if(complete) assert(edma_pending_q_flush(chn)==0);
    return fail;
}

int main(int argc, char **argv) {
    assert(argc==2);
    struct edma_pending_q *q=&edma.chn_sw[10].pending_q;
    edma.chn_sw[10].inout=TX;q->max=4;
    switch(atoi(argv[1])) {
    case 0:
        fail=-EIO;
        assert(edma_push_link_async(10,&first,&first,1)==-EIO);
        assert(q->status==0 && q->rd==q->wt && calls==1);
        fail=0;
        assert(edma_push_link_async(10,&first,&first,1)==0 && calls==2 && q->status==1);
        assert(edma_pending_q_flush(10)==0 && q->status==0);
        break;
    case 1:
        fail=-EIO;enqueue=1;
        assert(edma_push_link_async(10,&first,&first,1)==-EIO);
        assert(q->status==1 && q->rd==0 && q->wt==1 && calls==1);
        assert(q->ring[0].head==&pending[0] && q->ring[0].tail==&pending[0] && q->ring[0].num==1);
        fail=0;
        assert(edma_pending_q_flush(10)==0 && last_head==&pending[0] && calls==2);
        assert(q->status==1 && q->rd==q->wt);
        assert(edma_pending_q_flush(10)==0 && q->status==0);
        break;
    case 2: {
        assert(edma_push_link_async(10,&first,&first,1)==0);
        for(int i=0;i<3;i++) assert(edma_push_link_async(10,&pending[i],&pending[i],1)==0);
        struct edma_pending_q saved=*q;
        for(int i=0;i<12000;i++) {
            jiffies=i;
            assert(edma_push_link_async(10,&first,&first,1)==-EAGAIN);
            assert(!memcmp(q,&saved,sizeof(saved)));
        }
        assert(edma_pending_full[10]==12000 && calls==1 && infos==2 && warnings==0);
        for(int i=0;i<32;i++) if(i!=10) assert(edma_pending_full[i]==0);
        break;
    }
    case 3:
        complete=1;
        for(int i=0;i<10000;i++)
            assert(edma_push_link_async(10,&first,&first,1)==0 && q->status==0 && q->rd==q->wt);
        assert(calls==10000 && !edma_pending_full[10]);
        break;
    case 4:
        for(int cycle=0;cycle<10000;cycle++) {
            fail=-EIO;enqueue=3;
            assert(edma_push_link_async(10,&first,&first,1)==-EIO);
            assert(q->status==1 && (q->wt-q->rd+4)%4==3);
            fail=0;
            for(int i=0;i<3;i++) {
                assert(q->ring[q->rd].head==&pending[i]);
                assert(edma_pending_q_flush(10)==0 && last_head==&pending[i]);
            }
            assert(edma_pending_q_flush(10)==0 && q->status==0 && q->rd==q->wt);
        }
        assert(calls==40000 && !edma_pending_full[10]);
        break;
    case 5: {
        edma.chn_sw[10].inout=RX;q->status=7;
        struct edma_pending_q saved=*q;
        fail=-EIO;assert(edma_push_link_async(10,&first,&first,1)==-EIO);
        fail=0;assert(edma_push_link_async(10,&first,&first,1)==0);
        assert(calls==2 && !memcmp(q,&saved,sizeof(saved)));
        break;
    }
    default: assert(0);
    }
    assert(!locked);
    return 0;
}
