
#include <arpa/inet.h>
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#define SPRD_MODE_STATION 1
#define SPRD_MODE_AP 2
#define SPRD_MODE_P2P_GO 3
#define ETH_HLEN 14
#define ETH_P_IP 0x0800
#define ETH_P_IPV6 0x86dd
#define ETH_P_ARP 0x0806
#define ETH_P_802_2 0x0004
#define ETH_P_802_3 0x0001
#define GFP_ATOMIC 0
#define likely(x) (x)
struct net_device {int unused;};
struct ethhdr {unsigned char dest[6],source[6];unsigned short h_proto;};
struct sk_buff {
 unsigned char *head,*data;unsigned int len,mac_header,network_header;
 unsigned short protocol;struct net_device *dev;
};
static unsigned char copy_data[256],expected[80];
static struct sk_buff copied;
static unsigned short expected_protocol;
static unsigned int bad,forwarded,delivered,copies,fail_copy;
static void skb_reset_mac_header(struct sk_buff *s){s->mac_header=s->data-s->head;}
static void skb_reset_network_header(struct sk_buff *s){s->network_header=s->data-s->head;}
static void *skb_push(struct sk_buff *s,int n){s->data-=n;s->len+=n;return s->data;}
static unsigned short eth_type_trans(struct sk_buff *s,struct net_device *d){
 s->dev=d;skb_reset_mac_header(s);struct ethhdr *eth=(void *)s->data;
 unsigned short protocol=ntohs(eth->h_proto);s->data+=ETH_HLEN;s->len-=ETH_HLEN;
 if(protocol>=0x0600)return htons(protocol);
 return htons(s->data[0]==0xff && s->data[1]==0xff?ETH_P_802_3:ETH_P_802_2);
}
static void dev_queue_xmit(struct sk_buff *s){
 assert(s->dev && s->len==sizeof(expected));
 assert(!memcmp(s->data,expected,sizeof(expected)));
 if(s->protocol!=htons(expected_protocol) || s->head+s->mac_header!=s->data ||
    s->head+s->network_header!=s->data+ETH_HLEN)bad++;
 forwarded++;
}
static struct sk_buff *pskb_copy(struct sk_buff *s,int flags){
 (void)flags;copies++;if(fail_copy)return NULL;
 memcpy(copy_data,s->head,sizeof(copy_data));copied=*s;
 copied.head=copy_data;copied.data=copy_data+(s->data-s->head);return &copied;
}
/* HELPER */
static void run(int mode,int uc,int bc,unsigned short protocol,int offset,int llc){
 unsigned char data[256];memset(data,0x31,sizeof(data));
 struct ethhdr *eth=(void *)(data+offset);eth->h_proto=htons(protocol);
 data[offset+ETH_HLEN]=data[offset+ETH_HLEN+1]=llc?0xff:0xaa;
 expected_protocol=protocol>=0x0600?protocol:llc?ETH_P_802_3:ETH_P_802_2;
 struct net_device dev,*ndev=&dev;
 struct sk_buff original={.head=data,.data=data+offset,.len=80},*skb=&original,*tx_skb;
 struct {int mode;} value={mode},*vif=&value;
 struct {int uc_w2w_flag,bc_mc_w2w_flag;} flags={uc,bc},*msdu_desc=&flags;
 memcpy(expected,skb->data,sizeof(expected));forwarded=delivered=copies=0;
/* BRANCH */
  delivered++;
 }
 bool ap=mode==SPRD_MODE_AP || mode==SPRD_MODE_P2P_GO;
 assert(forwarded==(ap && (uc || (bc && protocol!=ETH_P_IP && protocol!=ETH_P_IPV6 && !fail_copy))));
 assert(delivered==!(ap && uc));
 assert(copies==(ap && !uc && bc && protocol!=ETH_P_IP && protocol!=ETH_P_IPV6));
 if(delivered){assert(skb->data==data+offset && skb->len==80);assert(!memcmp(skb->data,expected,80));}
}
int main(void){
 unsigned short protocols[]={ETH_P_IP,ETH_P_IPV6,ETH_P_ARP,0x8100,0x88a8,48};
 for(int m=1;m<=3;m++)for(int u=0;u<2;u++)for(int b=0;b<2;b++)
 for(int p=0;p<6;p++)for(int o=16;o<=48;o+=16)for(int l=0;l<2;l++){
  fail_copy=0;run(m,u,b,protocols[p],o,l);
  fail_copy=1;run(m,u,b,protocols[p],o,l);
 }
 printf("invalid forwarded metadata=%u\n",bad);return bad?1:0;
}
