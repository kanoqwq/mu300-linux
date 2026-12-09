"""The U30 Air's PCIe WCN firmware gets the regulatory domain again after each power-on.

R0.1/R0.2 on a U30 Air: OpenWrt's mac80211.sh runs `iw reg set CN` while no
interface is up, so the WCN chip is powered off, sc2355_reg_notify's firmware
command fails, and the identical country hostapd sets later is not notified
again: the firmware ran the whole boot without CN. The domain cfg80211 applied
is now kept and sent after the next firmware open on PCIe. The module build
compiles this; the on-device check is the "regulatory domain CN restored" line.
"""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

DRIVER = Path(__file__).resolve().parents[1] / 'upstream/modules/sprd_wlan_combo'


def function(source, name):
    start = source.index(name + '(')
    start = source.rindex('\n', 0, start)
    body = source.index('\n{', start)
    depth, i = 0, body + 1
    while True:
        if source[i] == '{':
            depth += 1
        elif source[i] == '}':
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
        i += 1


class RegdomRestore(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'requires host C compiler')
    def test_real_callbacks_across_open_country_changes_and_failures(self):
        notify=function((DRIVER/'sc2355/init.c').read_text(), 'static void sc2355_reg_notify')
        opened=function((DRIVER/'sc2355/cmdevt.c').read_text(), 'int sc2355_open_fw')
        freed=function((DRIVER/'common/cfg80211.c').read_text(), 'void sprd_core_free')
        prelude=r'''
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <stdarg.h>
#include <errno.h>
#include <assert.h>
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned u32;
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define NUM_NL80211_BANDS 1
#define NL80211_BAND_2GHZ 0
#define IEEE80211_CHAN_DISABLED 1
#define MHZ_TO_KHZ(x) ((x)*1000)
#define GFP_KERNEL 0
#define IS_ERR(x) 0
#define SPRD_HW_SC2355_PCIE 1
#define SPRD_HW_SC2355_SDIO 2
#define CMD_OPEN 3
struct ieee80211_freq_range { u32 start_freq_khz,end_freq_khz,max_bandwidth_khz; };
struct ieee80211_power_rule { u32 max_eirp; };
struct ieee80211_reg_rule { struct ieee80211_freq_range freq_range; struct ieee80211_power_rule power_rule; u32 flags,dfs_cac_ms; };
struct sprd_reg_rule { struct ieee80211_freq_range freq_range; struct ieee80211_power_rule power_rule; u32 flags,dfs_cac_ms; };
struct sprd_ieee80211_regdomain { char alpha2[2]; u32 n_reg_rules; struct sprd_reg_rule reg_rules[]; };
struct ieee80211_channel { u32 flags,center_freq; };
struct ieee80211_supported_band { unsigned n_channels; struct ieee80211_channel *channels; };
struct sprd_priv;
struct wiphy { struct sprd_priv *priv; struct ieee80211_supported_band *bands[1]; };
struct sprd_channel_list { int unused; };
struct sprd_priv { struct wiphy *wiphy; struct { int hw_type; } hif; u8 *last_regdom; u32 last_regdom_len; struct sprd_channel_list ch_2g4_info,ch_5g_without_dfs_info,ch_5g_dfs_info; int scan_timer,cmd; };
struct regulatory_request { char alpha2[2]; int initiator,user_reg_hint_type; };
struct sprd_vif { int mode; u8 ctx_id; };
struct cmd_open { int mode; u8 mac[6]; int reserved; };
struct sprd_msg { u8 data[128]; };
static int alloc_fail,open_fail,open_result,reg_result,reg_calls,live,wfa_cap;
static char last_country[2]; static struct sprd_msg msg;
static void log_fmt(const char *fmt,...) { (void)fmt; }
#define wiphy_info(w,...) log_fmt(__VA_ARGS__)
#define wiphy_err(w,...) log_fmt(__VA_ARGS__)
#define wiphy_dbg(w,...) log_fmt(__VA_ARGS__)
#define pr_err(...) log_fmt(__VA_ARGS__)
static void *kzalloc(size_t n,int flags) { (void)flags;if(alloc_fail)return NULL;void *p=calloc(1,n);if(p)live++;return p; }
static void kfree(void *p) { if(p)live--;free(p); }
static struct sprd_priv *wiphy_priv(struct wiphy *w) { return w->priv; }
static const struct ieee80211_reg_rule rule={ {2400000,2500000,40000},{2000},0,0 };
static const struct ieee80211_reg_rule *freq_reg_info(struct wiphy *w,u32 f) { (void)w;(void)f;return &rule; }
static void save_chan_info(struct sprd_priv *p,u32 b,u32 flags,int f) { (void)p;(void)b;(void)flags;(void)f; }
static void sc2355_fcc_match_country(struct sprd_priv *p,char *a) { (void)p;(void)a; }
static int sc2355_set_regdom(struct sprd_priv *p,u8 *rd,u32 len) { (void)p;assert(len>=sizeof(struct sprd_ieee80211_regdomain));reg_calls++;memcpy(last_country,((struct sprd_ieee80211_regdomain *)rd)->alpha2,2);return reg_result; }
static struct sprd_msg *get_cmdbuf(struct sprd_priv *p,struct sprd_vif *v,size_t n,int cmd) { (void)p;(void)v;(void)n;(void)cmd;return open_fail?NULL:&msg; }
static int send_cmd_recv_rsp(struct sprd_priv *p,struct sprd_msg *m,u8 *ctx,u16 *len) { (void)p;(void)m;(void)ctx;(void)len;return open_result; }
static void cfg80211_deinit_work(struct sprd_priv *p) { (void)p; }
static void timer_shutdown_sync(int *t) { (void)t; }
static void sprd_cmd_deinit(struct sprd_priv *p) { (void)p; }
static void wiphy_free(struct wiphy *w) { (void)w; }
'''
        checks=r'''
int main(void) {
 struct sprd_priv p={0};struct wiphy w={.priv=&p};p.wiphy=&w;p.hif.hw_type=SPRD_HW_SC2355_PCIE;
 struct ieee80211_channel channel={.center_freq=2412};struct ieee80211_supported_band band={1,&channel};w.bands[0]=&band;
 struct regulatory_request request={.alpha2={'C','N'}};struct sprd_vif vif={0};u8 mac[6]={0};
 assert(!sc2355_open_fw(&p,&vif,mac) && reg_calls==0);
 reg_result=-EIO;sc2355_reg_notify(&w,&request);assert(p.last_regdom && live==1 && reg_calls==1);
 reg_result=0;assert(!sc2355_open_fw(&p,&vif,mac));assert(reg_calls==2 && !memcmp(last_country,"CN",2));
 for(int i=0;i<100;i++) assert(!sc2355_open_fw(&p,&vif,mac));
 request.alpha2[0]='J';request.alpha2[1]='P';sc2355_reg_notify(&w,&request);assert(live==1);
 assert(!sc2355_open_fw(&p,&vif,mac) && !memcmp(last_country,"JP",2));
 int before=reg_calls;open_result=-EIO;assert(sc2355_open_fw(&p,&vif,mac)==-EIO && reg_calls==before);open_result=0;
 open_fail=1;assert(sc2355_open_fw(&p,&vif,mac)==-ENOMEM && reg_calls==before);open_fail=0;
 alloc_fail=1;sc2355_reg_notify(&w,&request);assert(reg_calls==before && live==1);alloc_fail=0;
 p.hif.hw_type=SPRD_HW_SC2355_SDIO;assert(!sc2355_open_fw(&p,&vif,mac) && reg_calls==before);
 p.hif.hw_type=SPRD_HW_SC2355_PCIE;reg_result=-EIO;assert(!sc2355_open_fw(&p,&vif,mac));
 sprd_core_free(&p);assert(!live && !p.last_regdom);sprd_core_free(NULL);return 0;
}
'''
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'regdom.c';binary=Path(directory)/'regdom'
            source.write_text(prelude+notify+'\n'+opened+'\n'+freed+'\n'+checks)
            subprocess.run(['cc','-std=gnu11','-Wall','-Werror','-fsanitize=address,undefined',str(source),'-o',str(binary)],check=True,capture_output=True)
            subprocess.run([str(binary)],check=True,capture_output=True)

    def test_reg_notify_keeps_the_domain_it_built(self):
        notify = function((DRIVER / 'sc2355/init.c').read_text(encoding='utf-8'), 'static void sc2355_reg_notify')
        self.assertIn('priv->last_regdom = (u8 *)rd;', notify)
        self.assertIn('priv->last_regdom_len = rd_size;', notify)
        self.assertIn('kfree(priv->last_regdom);', notify)
        self.assertNotRegex(notify, r'kfree\(rd\);\s*}\s*$')

    def test_open_fw_sends_it_again_only_after_a_pcie_power_on(self):
        source = (DRIVER / 'sc2355/cmdevt.c').read_text(encoding='utf-8')
        open_fw = function(source, 'int sc2355_open_fw')
        resend = open_fw.index('sc2355_set_regdom(priv, priv->last_regdom, priv->last_regdom_len)')
        self.assertLess(open_fw.index('ret = send_cmd_recv_rsp(priv, msg, &vif->ctx_id, &rlen);'), resend)
        self.assertLess(open_fw.index('if (ret)\n\t\treturn ret;'), resend)
        self.assertIn('priv->hif.hw_type == SPRD_HW_SC2355_PCIE && priv->last_regdom', open_fw)
        self.assertRegex(open_fw, r'regulatory domain %c%c restored')

    def test_the_kept_domain_is_freed_with_the_driver(self):
        free = function((DRIVER / 'common/cfg80211.c').read_text(encoding='utf-8'), 'void sprd_core_free')
        self.assertIn('kfree(priv->last_regdom);', free)
        common = (DRIVER / 'common/common.h').read_text(encoding='utf-8')
        self.assertRegex(common, r'struct sprd_priv \{[^}]*u8 \*last_regdom;\s*u32 last_regdom_len;')


if __name__ == '__main__':
    unittest.main()
