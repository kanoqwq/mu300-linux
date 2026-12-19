"""The USB 3 lanes follow the plug in host mode on the F50 (#54; ZhuChen-22120201's f50-cc-orientation):
upstream/port/drivers/usb/phy/phy-sprd-ums9620-ssphy.c reads the partner's CC pin from the PMIC's Type-C block at a
switch to host (again 6 s later when the block has not attached yet) and sets the TCA's lanes from it. Init and device
mode keep the AON's USB_SW, as before; the switch back to device puts back what init set. On by default only on the F50.

The real functions are compiled with a fake TCA, PMIC and AON. No device is touched; this does not replace a dock
plugged both ways round on a real F50."""
import shutil
import unittest

from helpers import TOP
from test_u30air_bc12 import compile_and_run, function

SSPHY = TOP / 'upstream/port/drivers/usb/phy/phy-sprd-ums9620-ssphy.c'

HARNESS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) (((1U<<((h)-(l)+1))-1)<<(l))
#define READ_ONCE(x) (x)
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define to_delayed_work(p) container_of(p,struct delayed_work,work)
#define dev_info(d, ...) (++logs)
typedef unsigned int u32;
static int logs;
#define SC27XX_TYPEC_STATUS		0x1c
#define SC27XX_TYPEC_STATE_MASK		GENMASK(4, 0)
#define SC27XX_TYPEC_ATTACHED_SNK	2
#define SC27XX_TYPEC_ATTACHED_SRC	5
#define SC2730_TYPEC_DBG1		0x60
#define TYPEC_CC1_DFP_CHECK		BIT(7)
#define TYPEC_CC2_DFP_CHECK		BIT(3)
#define TYPEC_CC1_UFP_CON		BIT(0)
#define CC_LATE_MS 6000
/* the registers set_vbus() writes besides the lanes: not looked at here */
#define REG_ANLG_PHY_G0L_ANALOG_USB20_USB20_TRIMMING 1
#define REG_AON_APB_OTG_PHY_CTRL 2
#define REG_ANLG_PHY_G0L_ANALOG_USB20_REG_SEL_CFG_0 3
#define REG_ANLG_PHY_G0L_ANALOG_USB20_USB20_UTMI_CTL2 4
#define REG_ANLG_PHY_G0L_ANALOG_USB20_USB20_UTMI_CTL1 5
#define MASK_AON_APB_USB2_PHY_IDDIG 1
#define BIT_ANLG_PHY_G0L_DBG_SEL_ANALOG_USB20_USB20_DMPULLDOWN 1
#define BIT_ANLG_PHY_G0L_DBG_SEL_ANALOG_USB20_USB20_DPPULLDOWN 2
#define BIT_ANLG_PHY_G0L_ANALOG_USB20_USB20_DMPULLDOWN 1
#define BIT_ANLG_PHY_G0L_ANALOG_USB20_USB20_DPPULLDOWN 2
#define BIT_ANLG_PHY_G0L_ANALOG_USB20_USB20_RESERVED 0x300
struct work_struct {int unused;};
struct delayed_work {struct work_struct work;};
struct usb_phy {int unused;};
struct sprd_ssphy {
    struct usb_phy phy;void *dev;unsigned char *base;int pmic_map,ana_map,aon_map;void *pmic,*ana_g0l,*aon_apb;
    int dpdm_lock,inited;bool is_host,bc12_enabled;
    u32 typec_base;bool lanes_f50,lanes_init_normal,lanes_moved,lanes_cc;
    struct delayed_work lanes_work;u32 host_eye_pattern,device_eye_pattern;
};
static int cc_orient = -1;
static bool cc_invert = true;
static unsigned char tca[0x20];
static u32 typec_status,typec_dbg1,tca_writes;
static int pmic_reads,pmic_fail;
static bool scheduled;
static unsigned long scheduled_ms;
static u32 readl_relaxed(unsigned char *a){u32 v;memcpy(&v,a,4);return v;}
static void writel_relaxed(u32 v,unsigned char *a){memcpy(a,&v,4);if(a==tca+0x14)++tca_writes;}
static int regmap_read(void *map,u32 reg,u32 *val){
    ++pmic_reads;if(pmic_fail)return -5;
    assert(map!=NULL);
    if(reg==0x380+SC27XX_TYPEC_STATUS)*val=typec_status;
    else if(reg==0x380+SC2730_TYPEC_DBG1)*val=typec_dbg1;
    else assert(0);
    return 0;
}
static int regmap_write(void *m,u32 r,u32 v){(void)m;(void)r;(void)v;return 0;}
static int regmap_update_bits(void *m,u32 r,u32 k,u32 v){(void)m;(void)r;(void)k;(void)v;return 0;}
static int atomic_read(int *p){return *p;}
static void mutex_lock(int *p){assert(!*p);*p=1;}
static void mutex_unlock(int *p){assert(*p);*p=0;}
static unsigned long msecs_to_jiffies(unsigned long n){return n;}
static bool schedule_delayed_work(struct delayed_work *w,unsigned long d){(void)w;scheduled=true;scheduled_ms=d;return true;}
static bool cancel_delayed_work(struct delayed_work *w){(void)w;scheduled=false;return true;}
static void sprd_ssphy_bc12_role(struct sprd_ssphy *p){(void)p;assert(0);}
'''

MAIN = r'''
static struct sprd_ssphy phy;
static bool lanes_normal(void){
    u32 t=readl_relaxed(tca+0x14),s=readl_relaxed(tca+0x18);
    assert(((t>>2)&1)==((s>>2)&1));          /* TCPC and SYSMODE agree */
    assert((t&(BIT(0)|BIT(1)|BIT(4)))==(BIT(0)|BIT(1)|BIT(4))&&!(t&BIT(3)));
    return t&BIT(2);
}
/* a board after init: init set the lanes from USB_SW (normal or flipped) */
static void boot(bool f50,bool init_normal){
    memset(&phy,0,sizeof(phy));memset(tca,0,sizeof(tca));
    phy.base=tca;phy.pmic=&phy.pmic_map;phy.ana_g0l=&phy.ana_map;phy.aon_apb=&phy.aon_map;
    phy.typec_base=0x380;phy.lanes_f50=f50;phy.inited=1;
    phy.lanes_init_normal=init_normal;sprd_ssphy_tca_lanes(&phy,init_normal);
    typec_status=0;typec_dbg1=0;tca_writes=0;pmic_reads=0;pmic_fail=0;scheduled=false;logs=0;
}
/* the partner: we are the source (host, DFP) on CC1 or CC2 */
static void partner(int cc){typec_status=SC27XX_TYPEC_ATTACHED_SRC;typec_dbg1=cc==1?TYPEC_CC1_DFP_CHECK:TYPEC_CC2_DFP_CHECK;}
static void host(void){assert(sprd_ssphy_set_vbus(&phy.phy,1)==0);assert(phy.is_host);}
static void device(void){assert(sprd_ssphy_set_vbus(&phy.phy,0)==0);assert(!phy.is_host);}
static void late(void){assert(scheduled&&scheduled_ms==6000);scheduled=false;sprd_ssphy_lanes_work(&phy.lanes_work.work);}
int main(void){
    /* the TCA writes are ZTE's: TCPC 0x17 normal, 0x13 flipped, SYSMODE bit 2 with it */
    boot(true,true);assert(readl_relaxed(tca+0x14)==0x17&&readl_relaxed(tca+0x18)==BIT(2));
    boot(true,false);assert(readl_relaxed(tca+0x14)==0x13&&readl_relaxed(tca+0x18)==0);

    /* F50, default: CC2 is the normal side, CC1 the flipped one (cc_invert) */
    for(int cc=1;cc<=2;cc++)for(int init=0;init<2;init++){
        boot(true,init);partner(cc);host();
        assert(lanes_normal()==(cc==2)&&phy.lanes_cc&&!scheduled);
        assert(phy.lanes_moved==((cc==2)!=init));
        assert(tca_writes==(unsigned)((cc==2)!=init));   /* written only when it changes */
        /* back to device: what init set, whatever host mode did */
        device();assert(lanes_normal()==init&&!phy.lanes_moved&&!phy.lanes_cc);
    }
    /* we are the sink (a powered dock can be the source): CC1 has its own bit, CC2 is its absence */
    boot(true,true);typec_status=SC27XX_TYPEC_ATTACHED_SNK;typec_dbg1=TYPEC_CC1_UFP_CON;host();assert(!lanes_normal());
    boot(true,false);typec_status=SC27XX_TYPEC_ATTACHED_SNK;typec_dbg1=0;host();assert(lanes_normal());
    /* cc_invert off: CC1 is the normal side */
    cc_invert=false;boot(true,true);partner(2);host();assert(!lanes_normal());cc_invert=true;

    /* the block not attached yet at the switch: nothing changes now, the CC pin 6 s later */
    boot(true,true);host();assert(lanes_normal()&&!phy.lanes_cc&&!tca_writes&&scheduled);
    partner(1);late();assert(!lanes_normal()&&phy.lanes_cc&&phy.lanes_moved);
    device();assert(lanes_normal());
    /* still nothing 6 s later: the lanes stay as init set them */
    boot(true,false);host();late();assert(!lanes_normal()&&!tca_writes&&!phy.lanes_cc);
    /* a PMIC read error is "not attached" */
    boot(true,true);partner(1);pmic_fail=1;host();assert(lanes_normal()&&!tca_writes&&scheduled);
    /* back to device before the late look: it does nothing */
    boot(true,true);host();assert(scheduled);device();assert(!scheduled);
    partner(1);sprd_ssphy_lanes_work(&phy.lanes_work.work);assert(lanes_normal()&&!tca_writes);
    /* not inited yet at the switch: only the late look */
    boot(true,true);phy.inited=0;partner(1);host();assert(!pmic_reads&&!tca_writes&&scheduled);
    phy.inited=1;late();assert(!lanes_normal());
    /* no Type-C block in the device tree: the PMIC is never read */
    boot(true,true);phy.typec_base=0;partner(1);host();assert(!pmic_reads&&!tca_writes);

    /* the U30 Air and the V50 (not an F50), default: nothing read, nothing written, nothing scheduled */
    for(int cc=1;cc<=2;cc++)for(int init=0;init<2;init++){
        boot(false,init);partner(cc);host();
        assert(lanes_normal()==init&&!pmic_reads&&!tca_writes&&!scheduled&&!logs);
        device();assert(lanes_normal()==init&&!tca_writes&&!logs);
    }
    /* cc_orient=0 turns it off on the F50; cc_orient=1 on elsewhere */
    cc_orient=0;boot(true,true);partner(1);host();assert(lanes_normal()&&!pmic_reads&&!scheduled);
    cc_orient=1;boot(false,true);partner(1);host();assert(!lanes_normal());device();assert(lanes_normal());
    /* cc_orient turned off while in host mode: the late look does nothing, device mode still restores */
    cc_orient=-1;boot(true,true);host();cc_orient=0;partner(1);late();assert(lanes_normal());
    cc_orient=1;boot(false,true);partner(1);host();cc_orient=0;device();assert(lanes_normal());
    puts("PASS");
    return 0;
}
'''


class Lanes(unittest.TestCase):
    def setUp(self):
        self.drv = SSPHY.read_text()

    @unittest.skipUnless(shutil.which('cc'), 'needs a C compiler')
    def test_the_lanes(self):
        code = ''.join(function(self.drv, sig) for sig in (
            'static void sprd_ssphy_tca_lanes(', 'static bool sprd_ssphy_cc_orient(', 'static bool sprd_ssphy_cc1(',
            'static void sprd_ssphy_host_lanes(', 'static void sprd_ssphy_lanes_work(',
            'static int sprd_ssphy_set_vbus('))
        compile_and_run(self, HARNESS + code + MAIN)

    def test_defaults(self):
        self.assertIn('static int cc_orient = -1;', self.drv)
        self.assertIn('static bool cc_invert = true;', self.drv)
        self.assertIn('return mode < 0 ? phy->lanes_f50 : mode > 0;', function(self.drv, 'static bool sprd_ssphy_cc_orient('))

    def test_the_f50_as_mu300_device_tells_it(self):
        # no charger policy node (U30 Air) and no AW9523B (V50): rootfs/.../mu300-device's rule
        f50 = function(self.drv, 'static bool sprd_ssphy_is_f50(')
        self.assertIn('"awinic,aw9523b"', f50)
        self.assertIn('return !np && !sprd_ssphy_has_battery();', f50)
        device = (TOP / 'rootfs/overlay/opt/mu300/bin/mu300-device').read_text()
        self.assertIn('charger_policy_service', device)
        self.assertIn('aw9523b_led@5b', device)
        probe = function(self.drv, 'static int sprd_ssphy_probe(')
        self.assertIn('phy->lanes_f50 = sprd_ssphy_is_f50();', probe)
        # the work exists before usb_add_phy_dev() hands the PHY to dwc3
        self.assertLess(probe.index('INIT_DELAYED_WORK(&phy->lanes_work'), probe.index('usb_add_phy_dev'))

    def test_init_keeps_usb_sw(self):
        # init: the lanes from USB_SW on every board, as before (#355: a flip with no redriver loses device mode)
        init = function(self.drv, 'static int sprd_ssphy_init(')
        self.assertIn('phy->lanes_init_normal = !(reg & BIT(10));', init)
        self.assertIn('sprd_ssphy_tca_lanes(phy, phy->lanes_init_normal);', init)
        self.assertNotIn('sprd_ssphy_host_lanes', init)
        self.assertNotIn('sprd_ssphy_cc1', init)

    def test_never_a_boot_gate(self):
        # nothing new can fail or defer the probe
        probe = function(self.drv, 'static int sprd_ssphy_probe(')
        self.assertEqual(probe.count('EPROBE_DEFER'), 3)
        self.assertNotIn('return', '\n'.join(l for l in probe.splitlines() if 'lanes' in l or 'typec_base' in l))
        for name in ('sprd_ssphy_typec_base', 'sprd_ssphy_is_f50'):
            self.assertIn(name, probe)

    def test_the_work_is_stopped(self):
        for sig in ('static void sprd_ssphy_shutdown_device(', 'static void sprd_ssphy_remove('):
            self.assertIn('cancel_delayed_work_sync(&phy->lanes_work);', function(self.drv, sig))


if __name__ == '__main__':
    unittest.main()
