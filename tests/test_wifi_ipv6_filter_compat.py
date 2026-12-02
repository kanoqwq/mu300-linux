"""Compare old/new filters; only the erroneous IPv6 discard may change."""
import unittest

from helpers import TOP
from test_wifi_tx_logging import function
import test_wifi_tx_retry as retry

WLAN = retry.WLAN


class IPv6FilterCompatibility(unittest.TestCase):
    run_c = retry.TxRetry.run_c

    def test_original_behavior_and_repeated_peer_state_changes(self):
        old = function((TOP / 'tests/fixtures/wifi_ipv6_filter_before.c').read_text(),
                       'sprd_tx_filter_packet').replace('sprd_tx_filter_packet(', 'old_filter(', 1)
        current = function((WLAN / 'tx.c').read_text(), 'sprd_tx_filter_packet')
        self.run_c(r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <arpa/inet.h>
#include <linux/if_ether.h>
#define MORE_DEBUG 1
#define SPRD_HW_SC2355_PCIE 1
#define SPRD_MODE_AP 3
#define SPRD_MODE_P2P_GO 4
#define SPRD_MODE_STATION 5
#define SPRD_CIPHER_NONE 0
#define SPRD_NPI_NORMAL_ALL 0
#define SPRD_NPI_NORMAL_UNENCRYP 1
#define NETDEV_TX_OK 0
#define pr_info(...) ((void)0)
#define spin_lock_bh(...) ((void)0)
#define spin_unlock_bh(...) ((void)0)
struct sprd_hif {
    int hw_type; unsigned char skb_da[6];
    struct { int ip_acquired; } peer_entry[8];
    struct { int tx_arp_num,tx_multicast; } stats;
};
struct sprd_priv { struct sprd_hif hif; };
struct sprd_vif { struct sprd_priv *priv; int mode,prwise_crypto; };
struct net_device { struct sprd_vif *vif; };
struct sk_buff { unsigned char *data; };
static struct { int adap_lock,special_data_flag; } adap_info;
static int frees,commands,multicast_calls,ip_calls,mc_result,ip_result;
static void *netdev_priv(struct net_device *d) { return d->vif; }
static bool sc2355_is_group(const unsigned char *p) { return p[0]&1; }
static unsigned char sc2355_find_lut_index(struct sprd_hif *h,struct sprd_vif *v) {
    return sc2355_is_group(h->skb_da) ? (v->mode==SPRD_MODE_P2P_GO ? 5 : 4) : 6;
}
#define sc2355_pcie_find_lut_index sc2355_find_lut_index
#define dev_kfree_skb(s) (++frees)
static int sprd_xmit_data2cmd_wq(struct sk_buff *s,struct net_device *d) { commands++;return 0; }
// Isolate the changed classifier. Real downstream helpers run in the packet matrix test.
static int tx_mc_pkt(struct sk_buff *s,struct net_device *d) { multicast_calls++;return mc_result; }
static int tx_filter_ip_pkt(struct sk_buff *s,struct net_device *d) { ip_calls++;return ip_result; }
''' + old + '\n' + current + r'''
struct result { int ret,frees,commands,mc,ip; struct sprd_hif hif; };
static struct result run(int (*fn)(struct sk_buff *,struct net_device *),
                         struct sprd_hif initial,struct sk_buff *skb,struct net_device *dev) {
    frees=commands=multicast_calls=ip_calls=0;dev->vif->priv->hif=initial;
    struct result r={0};r.ret=fn(skb,dev);r.frees=frees;r.commands=commands;
    r.mc=multicast_calls;r.ip=ip_calls;r.hif=dev->vif->priv->hif;return r;
}
int main(void) {
    struct sprd_priv priv={0};struct sprd_vif vif={&priv,SPRD_MODE_AP,0};
    struct net_device dev={&vif};unsigned char packet[128]={0},before[128];
    struct sk_buff skb={packet};struct ethhdr *eth=(void *)packet;int changed=0;
    const int protocols[]={ETH_P_IP,ETH_P_IPV6,ETH_P_ARP,ETH_P_TDLS,ETH_P_PREAUTH,ETH_P_PAE};
    for (int bus=1;bus<=2;bus++)
    for (int mode=SPRD_MODE_AP;mode<=SPRD_MODE_STATION;mode++)
    for (int acquired=0;acquired<2;acquired++)
    for (int group=0;group<2;group++)
    for (int protocol=0;protocol<6;protocol++)
    for (int route=0;route<3;route++)
    for (int special=0;special<4;special++) {
        struct sprd_hif initial={.hw_type=bus};
        for (int i=0;i<8;i++) initial.peer_entry[i].ip_acquired=acquired;
        memset(packet,0,sizeof(packet));eth->h_dest[0]=group?0x33:0x02;
        eth->h_proto=htons(protocols[protocol]);vif.mode=mode;
        adap_info.special_data_flag=special;vif.prwise_crypto=special&1;
        mc_result=route!=0;ip_result=route==2;
        memcpy(before,packet,sizeof(packet));
        struct result a=run(old_filter,initial,&skb,&dev);
        assert(!memcmp(before,packet,sizeof(packet)));
        struct result b=run(sprd_tx_filter_packet,initial,&skb,&dev);
        assert(!memcmp(before,packet,sizeof(packet)) && !b.frees);
        assert(!memcmp(&a.hif,&b.hif,sizeof(a.hif)));
        if (a.frees) {
            changed++;
            assert(protocols[protocol]==ETH_P_IPV6 && !acquired && mode!=SPRD_MODE_STATION);
            assert(b.mc==1 && b.ip==(mc_result!=0));
            assert(b.ret==(mc_result ? ip_result : NETDEV_TX_OK));
        } else {
            assert(a.ret==b.ret && a.commands==b.commands && a.mc==b.mc && a.ip==b.ip);
        }
    }
    assert(changed>0);
    // Reconnection/static-IPv4/DHCP changes must never gate an associated peer's IPv6.
    vif.mode=SPRD_MODE_AP;eth->h_dest[0]=0x02;eth->h_proto=htons(ETH_P_IPV6);
    mc_result=ip_result=1;
    for (int i=0;i<200000;i++) {
        struct sprd_hif initial={.hw_type=1+(i&1)};
        initial.peer_entry[6].ip_acquired=(i>>1)&1;
        struct result b=run(sprd_tx_filter_packet,initial,&skb,&dev);
        assert(b.ret==1 && !b.frees && !b.commands && b.mc==1 && b.ip==1);
        assert(!memcmp(&initial.peer_entry,&b.hif.peer_entry,sizeof(initial.peer_entry)));
    }
    return 0;
}
''')


if __name__ == '__main__':
    unittest.main()
