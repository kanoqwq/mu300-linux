"""The U30 Air charges by its battery's temperature, as stock (patch 0032; docs/U30AIR-BATTERY-TEMP-20261222.zh-CN.md).

The driver's own code runs against a model of the charger's registers, the fuel gauge and the work queue: the code the
patch adds, or, with a prepared kernel (MU300_TEST_KERNEL_SOURCE or the first argument), that tree's functions together
with the ones that call them (the VBUS event, the OTG switch, the properties, both chips' current steps). The zones are
checked against a second implementation, written from the stock configuration (sqc_charger.conf, thermal_charge_zte.conf)
and the bounds of the disassembled programs. No device access.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TOP = Path(__file__).resolve().parents[1]
PATCH = TOP / 'upstream/patches/0032-power-bq256xx-charge-by-battery-temperature.patch'
DRIVER = 'drivers/power/supply/bq256xx_charger.c'
KERNEL = os.environ.get('MU300_TEST_KERNEL_SOURCE')
FIRST, LAST = ' * The battery\'s temperature. The stock firmware', 'static void bq2560x_temp_cleanup('

MODEL = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t u32; typedef uint8_t u8;
#define BIT(n) (1u << (n))
#define GENMASK(h, l) (((~0u) << (l)) & (~0u >> (31 - (h))))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define min(a, b) ((a) < (b) ? (a) : (b))
#define max(a, b) ((a) > (b) ? (a) : (b))
#define clamp(v, lo, hi) min(max(v, lo), hi)
#define clamp_t(t, v, lo, hi) clamp((t)(v), (t)(lo), (t)(hi))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define HZ 250
#define NOTIFY_OK 1
#define PSY_EVENT_PROP_CHANGED 7
enum { POWER_SUPPLY_CHARGE_TYPE_UNKNOWN, POWER_SUPPLY_CHARGE_TYPE_NONE, POWER_SUPPLY_CHARGE_TYPE_TRICKLE, POWER_SUPPLY_CHARGE_TYPE_FAST };
enum { POWER_SUPPLY_HEALTH_UNKNOWN, POWER_SUPPLY_HEALTH_GOOD, POWER_SUPPLY_HEALTH_COLD, POWER_SUPPLY_HEALTH_COOL,
       POWER_SUPPLY_HEALTH_WARM, POWER_SUPPLY_HEALTH_HOT, POWER_SUPPLY_HEALTH_OVERHEAT, POWER_SUPPLY_HEALTH_OVERVOLTAGE,
       POWER_SUPPLY_HEALTH_WATCHDOG_TIMER_EXPIRE, POWER_SUPPLY_HEALTH_UNSPEC_FAILURE, POWER_SUPPLY_HEALTH_SAFETY_TIMER_EXPIRE };
enum { POWER_SUPPLY_STATUS_UNKNOWN, POWER_SUPPLY_STATUS_CHARGING, POWER_SUPPLY_STATUS_DISCHARGING, POWER_SUPPLY_STATUS_NOT_CHARGING,
       POWER_SUPPLY_STATUS_FULL };
enum { POWER_SUPPLY_USB_TYPE_UNKNOWN, POWER_SUPPLY_USB_TYPE_SDP, POWER_SUPPLY_USB_TYPE_DCP, POWER_SUPPLY_USB_TYPE_CDP, POWER_SUPPLY_USB_TYPE_PD };
enum power_supply_property { POWER_SUPPLY_PROP_TEMP = 100, POWER_SUPPLY_PROP_STATUS, POWER_SUPPLY_PROP_HEALTH, POWER_SUPPLY_PROP_CHARGE_TYPE,
       POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX, POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT, POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE };
#define BQ256XX_CHARGER_CONTROL_0 1
#define BQ256XX_CHARGE_CURRENT_LIMIT 2
#define BQ256XX_BATTERY_VOLTAGE_LIMIT 4
#define BQ256XX_CHARGER_STATUS_0 8
#define BQ256XX_OTG_CONFIG BIT(5)
#define BQ256XX_CHG_CONFIG_MASK BIT(4)
#define BQ256XX_CHG_CONFIG_BIT_SHIFT 4
#define BQ256XX_PG_STAT_MASK BIT(2)
#define BQ256XX_ICHG_MASK 0x3f
#define BQ256XX_ICHG_STEP_uA 60000
#define BQ256XX_ICHG_MIN_uA 0
#define BQ256XX_ICHG_MAX_uA 3000000
#define BQ256XX_VBATREG_MASK 0xf8
#define BQ256XX_VBATREG_BIT_SHIFT 3
#define BQ2560X_VBATREG_MIN_uV 3856000
#define BQ2560X_VBATREG_OFFSET_uV 3856000
#define BQ2560X_VBATREG_STEP_uV 32000
#define BQ2560X_CHG_ICHG_MAX_uA 3000000
#define BQ256XX_VBUS_STAT_MASK 0xe0
#define BQ256XX_VBUS_STAT_NO_INPUT 0
#define BQ256XX_VBUS_STAT_USB_OTG 0xe0
#define BQ256XX_CHRG_STAT_MASK 0x18
#define BQ256XX_CHRG_STAT_NOT_CHRGING 0
#define BQ256XX_CHRG_STAT_CHRG_TERM 0x18
#define BQ256XX_CHRG_FAULT_INPUT 0x10
#define BQ256XX_CHRG_FAULT_THERM 0x20
#define BQ256XX_CHRG_FAULT_CST_EXPIRE 0x30
#define BQ256XX_NTC_FAULT_WARM 2
#define BQ256XX_NTC_FAULT_COOL 3
#define BQ256XX_NTC_FAULT_COLD 5
#define BQ256XX_NTC_FAULT_HOT 6
struct mutex { int held; };
struct work_struct { int unused; };
struct delayed_work { struct work_struct work; long due; };            /* -1: not queued */
struct notifier_block { int (*notifier_call)(struct notifier_block *, unsigned long, void *); };
struct power_supply_desc { const char *name; };
struct power_supply { const struct power_supply_desc *desc; };
union power_supply_propval { int intval; };
struct regulator_dev { void *data; };
struct usb_phy { void *edev; };
enum { EXTCON_USB = 1 };
struct bq256xx_state { u8 vbus_stat, chrg_stat; bool online; u8 wdt_fault, bat_fault, chrg_fault, ntc_fault; };
struct bq256xx_device;
struct bq256xx_chip_info {
    int (*bq256xx_set_ichg)(struct bq256xx_device *, int);
    int (*bq256xx_set_vbatreg)(struct bq256xx_device *, int);
    int (*bq256xx_set_charge_type)(struct bq256xx_device *, int);
    int (*bq256xx_set_iindpm)(struct bq256xx_device *, int);
    int (*bq256xx_get_ichg)(struct bq256xx_device *);
};
struct init_data { int ichg_max, vbatreg_max; };
struct bq256xx_device {
    int regmap; void *dev; struct mutex lock; struct power_supply *charger; const struct bq256xx_chip_info *chip_info;
    struct init_data init_data; bool bq2560x_chg, chg_off, pd_active, bc12_ready; int usb_type;
    struct delayed_work vbus_work; struct usb_phy *bc12_phy;
/* the fields the patch adds */
    int temp_zone, temp_heat, temp_misses; bool temp_input, temp_low_cv, temp_full; int ichg_user, vbatreg_user;
    struct notifier_block temp_nb; struct delayed_work temp_work;
};
static struct bq256xx_device bq;
static unsigned reg[16]; static int io_error, io_write_error, fail_write, writes, changes, warnings, infos, cycles;
static int battery = 250, gauge_error; static bool gauge_there = true;
static long now; static int system_power_efficient_wq;
static void mutex_lock(struct mutex *m) { assert(!m->held); m->held = 1; }
static void mutex_unlock(struct mutex *m) { assert(m->held); m->held = 0; }
static int regmap_read(int map, unsigned r, unsigned *v) { (void)map; if (io_error) return io_error; *v = reg[r]; return 0; }
static int regmap_update_bits(int map, unsigned r, unsigned mask, unsigned v)
{
    (void)map;
    if (io_error || io_write_error) return io_error ? io_error : io_write_error;
    if (fail_write && !--fail_write) return -EIO;                      /* the so-many-th write from now */
    if (r == BQ256XX_CHARGER_CONTROL_0 && (mask & v & ~reg[r] & BQ256XX_CHG_CONFIG_MASK)) cycles++;       /* the switch off and on: a new charge cycle */
    if (((reg[r] & ~mask) | (v & mask)) != reg[r]) { reg[r] = (reg[r] & ~mask) | (v & mask); writes++; }
    return 0;
}
static bool cable; static struct usb_phy phy = { &cable };              /* VBUS as the PHY's extcon sees it */
static int extcon_get_state(void *edev, unsigned id) { assert(edev == &cable && id == EXTCON_USB); return cable; }
static const struct power_supply_desc gauge_desc = { "sc27xx-fgu" }, other_desc = { "bq256xx-charger" };
static struct power_supply gauge = { &gauge_desc }, charger = { &other_desc };
static int gauge_refs;
static struct power_supply *power_supply_get_by_name(const char *n) { assert(!strcmp(n, "sc27xx-fgu")); if (!gauge_there) return NULL; gauge_refs++; return &gauge; }
static void power_supply_put(struct power_supply *p) { assert(p == &gauge); gauge_refs--; }
/* the gauge's own properties ask the charger with the gauge's lock held: never from under the charger's lock */
static int power_supply_get_property(struct power_supply *p, int psp, union power_supply_propval *v)
{
    assert(p == &gauge && psp == POWER_SUPPLY_PROP_TEMP && !bq.lock.held);
    if (gauge_error) return gauge_error;
    v->intval = battery; return 0;
}
static void power_supply_changed(struct power_supply *p) { assert(p == &charger && !bq.lock.held); changes++; }
static void power_supply_unreg_notifier(struct notifier_block *nb) { nb->notifier_call = NULL; }
static struct delayed_work *to_delayed_work(struct work_struct *w) { return container_of(w, struct delayed_work, work); }
static bool mod_delayed_work(int q, struct delayed_work *w, long d) { (void)q; bool was = w->due >= 0; w->due = now + d; return was; }
static bool queue_delayed_work(int q, struct delayed_work *w, long d) { (void)q; if (w->due >= 0) return false; w->due = now + d; return true; }
static bool cancel_delayed_work_sync(struct delayed_work *w) { bool was = w->due >= 0; w->due = -1; return was; }
#define dev_warn(d, ...) (warnings++, snprintf(message, sizeof(message), __VA_ARGS__))
#define dev_warn_ratelimited dev_warn
#define dev_info(d, ...) (infos++, snprintf(message, sizeof(message), __VA_ARGS__))
static char message[256];
static int bq2560x_chg_apply(struct bq256xx_device *bq);
'''

# what the chip does with the values, for a run without a kernel tree (the real functions replace it there)
CHIP = r'''
static int bq256xx_set_ichg_curr(struct bq256xx_device *b, int ichg)
{
    ichg = clamp(ichg, 0, b->init_data.ichg_max);
    return regmap_update_bits(b->regmap, BQ256XX_CHARGE_CURRENT_LIMIT, BQ256XX_ICHG_MASK, ichg / BQ256XX_ICHG_STEP_uA);
}
static int bq2560x_set_chrg_volt(struct bq256xx_device *b, int v)
{
    v = clamp(v, BQ2560X_VBATREG_MIN_uV, b->init_data.vbatreg_max);
    return regmap_update_bits(b->regmap, BQ256XX_BATTERY_VOLTAGE_LIMIT, BQ256XX_VBATREG_MASK,
                              (v - BQ2560X_VBATREG_OFFSET_uV) / BQ2560X_VBATREG_STEP_uV << BQ256XX_VBATREG_BIT_SHIFT);
}
static int bq256xx_set_charge_type(struct bq256xx_device *b, int type)
{
    if (type < POWER_SUPPLY_CHARGE_TYPE_NONE || type > POWER_SUPPLY_CHARGE_TYPE_FAST) return -EINVAL;
    return regmap_update_bits(b->regmap, BQ256XX_CHARGER_CONTROL_0, BQ256XX_CHG_CONFIG_MASK,
                              type == POWER_SUPPLY_CHARGE_TYPE_NONE ? 0 : BQ256XX_CHG_CONFIG_MASK);
}
'''

TESTS = r'''
static int ichg_uA(void) { return (reg[BQ256XX_CHARGE_CURRENT_LIMIT] & BQ256XX_ICHG_MASK) * BQ256XX_ICHG_STEP_uA; }
static int cv_uV(void) { return ((reg[4] & BQ256XX_VBATREG_MASK) >> 3) * BQ2560X_VBATREG_STEP_uV + BQ2560X_VBATREG_OFFSET_uV; }
static bool charging(void) { return reg[1] & BQ256XX_CHG_CONFIG_MASK; }
static int get_ichg(struct bq256xx_device *b) { (void)b; return ichg_uA(); }
static const struct bq256xx_chip_info info = { bq256xx_set_ichg_curr, bq2560x_set_chrg_volt, bq256xx_set_charge_type, NULL, get_ichg };
static void run(void) { assert(bq.temp_work.due >= 0 && bq.temp_work.due >= now); now = bq.temp_work.due; bq.temp_work.due = -1; bq2560x_temp_work(&bq.temp_work.work); assert(!gauge_refs); }
static void event(void) { bq.temp_nb.notifier_call(&bq.temp_nb, PSY_EVENT_PROP_CHANGED, &gauge); }
static void look(void) { mod_delayed_work(0, &bq.temp_work, 0); run(); }
static void unplug(void) { reg[8] = 0; cable = false; look(); assert(bq.temp_work.due < 0); }
static void plug(void) { reg[8] = 0x44; cable = true; look(); }
static void setup(void)
{
    memset(&bq, 0, sizeof(bq)); memset(reg, 0, sizeof(reg)); reg[1] = 0x1a | 0x80; reg[2] = 0x80; reg[4] = 0x01;
    bq.bq2560x_chg = bq.bc12_ready = true; bq.charger = &charger; bq.chip_info = &info; bq.temp_work.due = bq.vbus_work.due = -1; bq.bc12_phy = &phy; cable = false;
    bq.init_data.ichg_max = bq.ichg_user = 3000000; bq.init_data.vbatreg_max = bq.vbatreg_user = 4304000;
    bq.temp_zone = BQ2560X_TEMP_NONE; bq.temp_nb.notifier_call = bq2560x_temp_notifier;
    battery = 250; gauge_error = io_error = io_write_error = fail_write = cycles = 0; gauge_there = true; writes = changes = warnings = infos = 0;
}
/* The policy once more, from the stock configuration and written the other way round: a zone is kept while the
 * temperature is inside its widened range, else the plain bounds and one hysteresis decide. After a plug and for a
 * stopped battery only the plain bounds count. */
static int expect_zone(int z, int t)
{
    static const int low[] = { -10000, 10, 60, 110, 440, 490, 10000 };       /* cold, T0..T3, hot */
    int i;
    if (z == -2 || z == -1 || z == 4) { for (i = 0; !(t >= low[i] && t < low[i + 1]); i++) { } return i - 1; }
    i = z + 1;
    if (t >= low[i] - 10 && t < low[i + 1] + 10) return z;
    if (t >= low[i + 1] + 10) { for (i = 5; t < low[i] + 10; i--) { } return i - 1; }
    for (i = 0; t >= low[i + 1] - 10; i++) { }
    return i - 1;
}
static int expect_heat(int h, int t, bool plug)
{
    if (plug) return t > 470 ? 4 : t > 450 ? 3 : t > 430 ? 2 : t >= 410;    /* stock: the first from above 40 C (the user: 3 A up to 41) */
    static const int in[] = { 410, 440, 460, 480 }, out[] = { 390, 420, 440, 460 };
    int up = 0, down = 0, i;
    for (i = 0; i < 4; i++) { up += t >= in[i]; down += t > out[i]; }
    return h < up ? up : h > down ? down : h;
}
static void check(int z, int h, int user)
{
    static const int zone[] = { 400000, 1200000, 3000000, 2000000 }, heat[] = { 2000000, 1800000, 1600000, 800000 };
    int want = z >= 0 && z <= 3 ? zone[z] : 400000;
    if (h) want = min(want, heat[h - 1]);
    want = min(want, user);
    assert(charging() == (z != -1 && z != 4 && !bq.chg_off));
    assert(ichg_uA() == want / 60000 * 60000);
    assert(cv_uV() == (z == 3 ? 4112000 : 4304000));
}
static void sweep(int from, int to, int step, int *z, int *h)
{
    for (int t = from; step > 0 ? t <= to : t >= to; t += step) {
        *h = expect_heat(*h, t, *z == -2); *z = expect_zone(*z, t);
        battery = t; look();
        if (bq.temp_zone != *z || bq.temp_heat != *h) { fprintf(stderr, "%d: %d/%d, not %d/%d\n", t, bq.temp_zone, bq.temp_heat, *z, *h); abort(); }
        check(*z, *h, 3000000);
        assert(bq.temp_work.due == now + 15 * HZ);
    }
}
static void at(int t, int z) { battery = t; look(); if (bq.temp_zone != z) { fprintf(stderr, "at %d: %d, not %d\n", t, bq.temp_zone, z); abort(); } }
static void temperatures(void)
{
    int z, h;
    /* every tenth of a degree up and down, and jumps between any two */
    setup(); z = -2; h = 0; reg[8] = 0x44;
    sweep(-250, 750, 1, &z, &h); assert(z == 4 && h == 4); sweep(750, -250, -1, &z, &h); assert(z == -1 && !h);
    for (int a = -30; a <= 530; a += 7) for (int b = -30; b <= 530; b += 5) { sweep(a, a, 1, &z, &h); sweep(b, b, 1, &z, &h); }
    /* the stock bounds in plain numbers: at the plug, then with the hysteresis */
    static const struct { int t, z; } plugs[] = { { 9, -1 }, { 10, 0 }, { 59, 0 }, { 60, 1 }, { 109, 1 }, { 110, 2 }, { 439, 2 }, { 440, 3 }, { 489, 3 }, { 490, 4 } };
    for (unsigned i = 0; i < ARRAY_SIZE(plugs); i++) { unplug(); assert(bq.temp_zone == -2); battery = plugs[i].t; plug(); assert(bq.temp_zone == plugs[i].z); }
    unplug(); battery = 10; plug(); assert(bq.temp_zone == 0);
    at(0, 0); at(-1, -1); at(9, -1); at(10, 0); at(69, 0); at(70, 1); at(50, 1); at(49, 0); at(70, 1); at(119, 1); at(120, 2);
    at(100, 2); at(99, 1); at(120, 2); at(449, 2); at(450, 3); at(430, 3); at(429, 2); at(450, 3); at(499, 3); at(500, 4); at(490, 4); at(489, 3); at(499, 3); at(500, 4); at(470, 3);
    assert(bq.temp_heat == 4); at(461, 3); assert(bq.temp_heat == 4); at(460, 3); assert(bq.temp_heat == 3);
    /* a battery that is warm at the plug: its current at once, and still after ten minutes there */
    static const struct { int t, mA; } warm[] = { { 409, 3000 }, { 410, 1980 }, { 430, 1980 }, { 431, 1800 }, { 439, 1800 }, { 450, 1800 }, { 451, 1560 },
                                                  { 470, 1560 }, { 471, 780 }, { 489, 780 } };
    for (unsigned i = 0; i < ARRAY_SIZE(warm); i++) {
        unplug(); battery = warm[i].t; plug(); assert(ichg_uA() == warm[i].mA * 1000); for (int n = 0; n < 40; n++) run();
        assert(ichg_uA() == warm[i].mA * 1000 && charging());
    }
}
/* the supply: an unplug is what the cable's VBUS says, not power-good alone */
static void supply(void)
{
    /* a weak one that sags loses power-good for a while, without a VBUS event: nothing is forgotten, and the looks go on */
    for (int hot = 0; hot < 2; hot++) {
        setup(); battery = hot ? 530 : 250; plug(); assert(charging() == !hot);
        reg[8] = 0; for (int i = 0; i < 20; i++) { run(); assert(charging() == !hot && bq.temp_work.due == now + 15 * HZ); check(hot ? 4 : 2, hot ? 4 : 0, 3000000); }
        reg[8] = 0x44; run(); assert(charging() == !hot); battery = 560; run(); assert(!charging()); battery = -100; run(); assert(!charging());
        battery = 250; run(); check(2, 0, 3000000);
    }
    /* the plug's event may come before power-good (the chip looks for a poor source first) */
    setup(); cable = true; look(); check(2, 0, 3000000); reg[8] = 0x44; battery = 560; run(); assert(!charging());
    /* without VBUS and power-good: forgotten, no deadline; an event of the gauge looks once, and finds a supply that is there again */
    unplug(); assert(bq.temp_zone == -2); battery = 250; event(); assert(bq.temp_work.due == now); run(); assert(bq.temp_work.due < 0 && bq.temp_zone == -2 && ichg_uA() == 360000);
    reg[8] = 0x44; event(); run(); check(2, 0, 3000000); assert(bq.temp_work.due == now + 15 * HZ);
}
/* the chip's charge cycle: done near the voltage with little current; a new one 100 mV below it, or with the switch */
static void chip(int vbat_uV, int ibat_mA)
{
    static int seen; int st = reg[8] & 0x18;
    if (!charging()) st = 0;
    else if (cycles != seen || !st) st = 0x10;
    seen = cycles;
    if (st == 0x18 && vbat_uV < cv_uV() - 100000) st = 0x10;
    if (st == 0x10 && vbat_uV > cv_uV() - 100000 && ibat_mA < 300) st = 0x18;
    reg[8] = (reg[8] & ~0x18u) | st;
}
static bool done(void) { return (reg[8] & 0x18) == 0x18; }
static void cycle(void)
{
    int before;
    /* a warm battery's charge ends at 4.1 V: not full, and it goes on once the battery is cooler, wherever its voltage is */
    for (int v = 4110000; v <= 4290000; v += 20000) for (int fail = 0; fail <= 4; fail++) {
        setup(); battery = 400; plug(); chip(v, 2500); assert(!done() && !bq2560x_temp_early_end(&bq));
        battery = 455; run(); chip(v, 0); assert(done() && bq2560x_temp_early_end(&bq)); before = cycles; run(); run(); chip(v, 0);
        assert(done() && bq2560x_temp_early_end(&bq) && cycles == before);
        battery = 425; fail_write = fail; run();                        /* also when one of the writes fails */
        if (fail) run();
        fail_write = 0; assert(charging() && cv_uV() == 4304000 && cycles > before); chip(v, 2500); assert(!done()); before = cycles;
        run(); chip(4290000, 0); run(); assert(done() && !bq2560x_temp_early_end(&bq) && bq.temp_full && cycles == before);
    }
    /* one that was full before it became warm stays so, and needs no new cycle afterwards */
    setup(); battery = 250; plug(); chip(4290000, 200); assert(done()); before = cycles;
    battery = 455; run(); chip(4290000, 0); assert(done() && !bq2560x_temp_early_end(&bq)); run(); run(); assert(!bq2560x_temp_early_end(&bq));
    battery = 425; run(); chip(4290000, 0); assert(done() && cycles == before);
    /* until it has been charged again at the warm voltage */
    battery = 455; run(); chip(4000000, 1000); assert(!done()); run(); chip(4110000, 0); run(); assert(done() && bq2560x_temp_early_end(&bq));
    /* the chip keeps its state over a restart: the driver starts with the voltage it finds (bq256xx_hw_init; tests/bq256xx_stock_cv.py) */
    for (int warm = 0; warm < 2; warm++) {
        setup(); battery = 455; plug(); chip(4250000, 0); assert(done()); unsigned chg = reg[8];
        setup(); reg[1] |= 0x10; reg[4] = 0x71; reg[8] = chg; bq.temp_low_cv = true; before = cycles; cable = true; battery = warm ? 455 : 250; look();
        if (warm) { assert(done() && bq2560x_temp_early_end(&bq) && cycles == before); battery = 250; run(); }
        assert(cycles == before + 1 && cv_uV() == 4304000); run(); run(); assert(cycles == before + 1);
    }
    /* a stop: the chip may still say done for a moment, at the voltage that is set by then */
    setup(); battery = 455; plug(); chip(4110000, 0); run(); assert(done()); battery = 510; run(); assert(!charging() && done()); run(); assert(!bq.temp_full);
    battery = 455; run(); chip(4110000, 0); run(); assert(done() && bq2560x_temp_early_end(&bq));
    /* userspace's own lower voltage is the battery's full, warm or not */
    setup(); assert(!bq2560x_chg_set_user(&bq, &bq.vbatreg_user, 4112000)); battery = 455; plug(); chip(4110000, 0); assert(done() && !bq2560x_temp_early_end(&bq));
    /* a voltage between two of the chip's steps is no higher one at every look */
    assert(!bq2560x_chg_set_user(&bq, &bq.vbatreg_user, 4300000)); battery = 250; look(); before = cycles; run(); run(); assert(cycles == before && cv_uV() == 4272000);
}
static void user_choices(void)
{
    /* userspace's switch and the temperature's: charging only when both allow it, whichever came last */
    for (int order = 0; order < 2; order++) {
        setup(); reg[8] = 0x44; look(); assert(charging());
        if (order) { battery = 510; look(); assert(!bq2560x_chg_set_type(&bq, POWER_SUPPLY_CHARGE_TYPE_NONE)); }
        else { assert(!bq2560x_chg_set_type(&bq, POWER_SUPPLY_CHARGE_TYPE_NONE)); battery = 510; look(); }
        assert(!charging() && bq.chg_off);
        assert(!bq2560x_chg_set_type(&bq, POWER_SUPPLY_CHARGE_TYPE_FAST)); assert(!charging() && !bq.chg_off);  /* "Fast" does not start a hot one */
        assert(!bq2560x_chg_set_type(&bq, POWER_SUPPLY_CHARGE_TYPE_NONE)); battery = 250; look(); assert(!charging());  /* cooling down does not undo "N/A" */
        unplug(); plug(); assert(!charging());
        assert(!bq2560x_chg_set_type(&bq, POWER_SUPPLY_CHARGE_TYPE_TRICKLE)); assert(charging());
    }
    assert(bq2560x_chg_set_type(&bq, 9) == -EINVAL && !bq.chg_off);
    /* userspace's own limits: the temperature only lowers them, and they come back */
    setup(); reg[8] = 0x44; look();
    assert(!bq2560x_chg_set_user(&bq, &bq.ichg_user, 900000)); assert(ichg_uA() == 900000);
    battery = 30; look(); assert(ichg_uA() == 360000); battery = 460; look(); assert(ichg_uA() == 900000); check(3, 3, 900000);
    assert(!bq2560x_chg_set_user(&bq, &bq.vbatreg_user, 4208000)); assert(cv_uV() == 4112000);
    battery = 250; look(); assert(cv_uV() == 4208000 && ichg_uA() == 900000);
    /* also a voltage below the warm battery's: never raised to that */
    assert(!bq2560x_chg_set_user(&bq, &bq.vbatreg_user, 3984000)); battery = 460; look(); assert(cv_uV() == 3984000); battery = 250; look(); assert(cv_uV() == 3984000);
    /* a write that fails changes nothing that is remembered */
    io_write_error = -EIO; assert(bq2560x_chg_set_type(&bq, POWER_SUPPLY_CHARGE_TYPE_NONE) == -EIO && !bq.chg_off);
    assert(bq2560x_chg_set_user(&bq, &bq.ichg_user, 60000) == -EIO && bq.ichg_user == 900000);
}
static void no_reading(void)
{
    /* before the first one: the lowest current, charging; the gauge's arrival is an event */
    setup(); gauge_there = false; reg[8] = 0x44; look(); assert(charging() && ichg_uA() == 360000 && bq.temp_zone == -2 && !changes);
    gauge_there = true; event(); assert(bq.temp_work.due == now); run(); assert(ichg_uA() == 3000000 && changes == 1);
    /* a gap keeps the last decision for a minute, then the lowest current; the reading back restores it */
    gauge_error = -EIO; for (int i = 0; i < 4; i++) { run(); assert(ichg_uA() == 3000000); }
    run(); assert(ichg_uA() == 360000 && charging() && strstr(message, "no battery temperature") && strstr(message, "400 mA")); gauge_error = 0; run(); assert(ichg_uA() == 3000000);
    /* a warm battery keeps its lower voltage without one, and an ended charge does not start again */
    battery = 485; look(); chip(4110000, 0); gauge_error = -EIO; { int before = cycles; for (int i = 0; i < 12; i++) { run(); chip(4110000, 0); assert(cv_uV() == 4112000 && cycles == before && bq2560x_temp_early_end(&bq)); } }
    assert(ichg_uA() == 360000 && strstr(message, "400 mA")); gauge_error = 0; run(); check(3, 4, 3000000); assert(strstr(message, "up to 800 mA")); reg[8] = 0x44; battery = 250; look();
    /* a battery that was too hot or too cold stays off without one, and is forgotten with the supply */
    for (int t = -50; t <= 550; t += 600) {
        gauge_error = 0; battery = t; look(); assert(!charging());
        gauge_error = -EIO; warnings = 0; for (int i = 0; i < 9; i++) { run(); assert(!charging()); } assert(warnings == 1 && strstr(message, "stays stopped"));
        unplug(); assert(charging() && ichg_uA() == 360000); plug(); assert(charging() && ichg_uA() == 360000);
    }
}
static void events(void)
{
    /* no gauge at all: said once for a plug */
    setup(); gauge_there = false; plug(); for (int i = 0; i < 40; i++) run(); assert(warnings == 1 && strstr(message, "no battery temperature") && ichg_uA() == 360000);
    unplug(); plug(); for (int i = 0; i < 40; i++) run(); assert(warnings == 2);
    /* no supply: no deadline */
    setup(); reg[8] = 0; look(); assert(bq.temp_work.due < 0); event(); run(); assert(bq.temp_work.due < 0 && !changes);
    plug(); assert(bq.temp_work.due == now + 15 * HZ); event(); assert(bq.temp_work.due == now); run();
    { struct power_supply *p = &charger; long due = bq.temp_work.due; now++; bq.temp_nb.notifier_call(&bq.temp_nb, PSY_EVENT_PROP_CHANGED, p);
      bq.temp_nb.notifier_call(&bq.temp_nb, PSY_EVENT_PROP_CHANGED + 1, &gauge); assert(bq.temp_work.due == due); }
    /* one event for one decision, none while nothing changes: the charger's event makes the gauge's, which asks here again */
    changes = writes = 0; for (int i = 0; i < 100; i++) { event(); run(); } assert(!changes && !writes);
    battery = 505; event(); run(); assert(changes == 1); event(); run(); assert(changes == 1);
    /* the boost owns the switch: nothing is written, whatever the battery */
    setup(); reg[1] = (reg[1] & ~0x10) | 0x20; reg[8] = 0xe4; writes = 0; battery = 550; look(); assert(!writes && bq.temp_work.due < 0 && bq.temp_zone == -2);
    assert(!bq2560x_chg_set_type(&bq, POWER_SUPPLY_CHARGE_TYPE_NONE)); assert(!writes && bq.chg_off);
    /* a write that fails is made up for at the deadline, an unreadable chip is looked at again */
    setup(); reg[8] = 0x44; look(); battery = 550; io_write_error = -EIO; look(); assert(charging() && warnings); io_write_error = 0; run(); assert(!charging());
    io_error = -EIO; run(); assert(bq.temp_work.due == now + 15 * HZ && bq.temp_input); io_error = 0; run(); assert(!charging());
    setup(); io_error = -EIO; reg[8] = 0x44; look(); assert(bq.temp_work.due == now + 15 * HZ); io_error = 0; run(); assert(ichg_uA() == 3000000);
    bq2560x_temp_cleanup(&bq); assert(bq.temp_work.due < 0 && !bq.temp_nb.notifier_call);
}
static void health(void)
{
    static const int want[] = { POWER_SUPPLY_HEALTH_GOOD, POWER_SUPPLY_HEALTH_COLD, POWER_SUPPLY_HEALTH_COOL, POWER_SUPPLY_HEALTH_COOL,
                                POWER_SUPPLY_HEALTH_GOOD, POWER_SUPPLY_HEALTH_WARM, POWER_SUPPLY_HEALTH_HOT };
    setup();
    for (int z = -2; z <= 4; z++) {
        bq.temp_zone = z; assert(bq2560x_temp_health(&bq, POWER_SUPPLY_HEALTH_GOOD) == want[z + 2]);
        assert(bq2560x_temp_health(&bq, POWER_SUPPLY_HEALTH_OVERVOLTAGE) == POWER_SUPPLY_HEALTH_OVERVOLTAGE);
        /* the chip's TS pin may say it more mildly than a stop from here */
        for (int own = POWER_SUPPLY_HEALTH_COLD; own <= POWER_SUPPLY_HEALTH_HOT; own++)
            assert(bq2560x_temp_health(&bq, own) == ((z == -1 || z == 4) && (own == POWER_SUPPLY_HEALTH_COOL || own == POWER_SUPPLY_HEALTH_WARM) ? want[z + 2] : own));
    }
    bq.bq2560x_chg = false; bq.temp_zone = 3; bq.temp_low_cv = true;      /* any other bq256xx board */
    assert(bq2560x_temp_health(&bq, POWER_SUPPLY_HEALTH_GOOD) == POWER_SUPPLY_HEALTH_GOOD && !bq2560x_temp_early_end(&bq));
}
'''

# with a kernel tree: the callers
CALLERS = r'''
static int bq2560x_chg_pmic_type(struct bq256xx_device *b) { (void)b; return POWER_SUPPLY_USB_TYPE_DCP; }
static int bq2560x_chg_typec_iindpm(struct bq256xx_device *b, unsigned *stat) { (void)b; *stat = 0; return 0; }
static void *rdev_get_drvdata(struct regulator_dev *r) { return r->data; }
static int set_iindpm(struct bq256xx_device *b, int v) { (void)b; return v == 2000000 ? 0 : -EINVAL; }
static void *power_supply_get_drvdata(struct power_supply *p) { (void)p; return &bq; }
static int bq256xx_get_state(struct bq256xx_device *b, struct bq256xx_state *s)
{ (void)b; memset(s, 0, sizeof(*s)); s->vbus_stat = reg[8] & 0xe0; s->chrg_stat = reg[8] & 0x18; s->online = reg[8] & 4; return 0; }
'''
CALLER_TESTS = r'''
static int property(int psp) { union power_supply_propval v = { 0 }; assert(get_property(&charger, psp, &v) >= 0); return v.intval; }
static void write_property(int psp, int value) { union power_supply_propval v = { value }; assert(!set_property(&charger, psp, &v)); }
static void callers(void)
{
    static struct bq256xx_chip_info with_input; with_input = info; with_input.bq256xx_set_iindpm = set_iindpm;
    struct regulator_dev rdev = { &bq };
    /* a plug: on at once, from the temperature then */
    setup(); bq.chip_info = &with_input; reg[1] &= ~0x10; reg[2] = 0x86; reg[8] = 0x64;
    bq2560x_chg_detect(&bq); assert(charging() && bq.temp_work.due == now); run(); assert(ichg_uA() == 3000000);
    /* a VBUS event does not start a hot battery, nor does the boost's end */
    battery = 520; look(); bq2560x_chg_detect(&bq); assert(!charging() && strstr(message, "battery temperature")); run(); assert(!charging());
    assert(!bq2560x_otg_disable(&rdev)); assert(!charging());
    assert(property(POWER_SUPPLY_PROP_HEALTH) == POWER_SUPPLY_HEALTH_HOT && property(POWER_SUPPLY_PROP_STATUS) == POWER_SUPPLY_STATUS_NOT_CHARGING);
    /* the properties go through it */
    write_property(POWER_SUPPLY_PROP_CHARGE_TYPE, POWER_SUPPLY_CHARGE_TYPE_FAST); assert(!charging());
    write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT, 600000); assert(bq.ichg_user == 600000 && !charging());
    write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE, 4208000); assert(bq.vbatreg_user == 4208000);
    battery = 250; look(); assert(charging() && ichg_uA() == 600000 && cv_uV() == 4208000);
    /* what the charger is set to now, and the limit without the temperature */
    battery = 30; look(); assert(property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT) == 360000 && property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX) == 600000); battery = 250; look();
    write_property(POWER_SUPPLY_PROP_CHARGE_TYPE, POWER_SUPPLY_CHARGE_TYPE_NONE); assert(!charging() && bq.chg_off);
    write_property(POWER_SUPPLY_PROP_CHARGE_TYPE, POWER_SUPPLY_CHARGE_TYPE_FAST); assert(charging());
    /* limits as the charger can take them */
    write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT, 9000000); assert(property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX) == 3000000 && ichg_uA() == 3000000);
    write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE, 9000000); assert(bq.vbatreg_user == 4304000); write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE, 0); assert(bq.vbatreg_user == 3856000);
    write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT, -1); assert(!bq.ichg_user); write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT, 3000000); write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE, 4304000);
    /* done charging: full at the battery's voltage, also when it warms afterwards, not at the warm one's */
    reg[8] = 0x7c; assert(property(POWER_SUPPLY_PROP_STATUS) == POWER_SUPPLY_STATUS_FULL && property(POWER_SUPPLY_PROP_HEALTH) == POWER_SUPPLY_HEALTH_GOOD);
    battery = 460; look(); assert(property(POWER_SUPPLY_PROP_STATUS) == POWER_SUPPLY_STATUS_FULL && property(POWER_SUPPLY_PROP_HEALTH) == POWER_SUPPLY_HEALTH_WARM);
    reg[8] = 0x74; look(); assert(property(POWER_SUPPLY_PROP_STATUS) == POWER_SUPPLY_STATUS_CHARGING);
    reg[8] = 0x7c; assert(property(POWER_SUPPLY_PROP_STATUS) == POWER_SUPPLY_STATUS_NOT_CHARGING); look(); assert(property(POWER_SUPPLY_PROP_STATUS) == POWER_SUPPLY_STATUS_NOT_CHARGING);
    /* the plug that goes */
    reg[8] = 0; bq2560x_chg_detect(&bq); run(); assert(bq.temp_zone == -2 && bq.temp_work.due < 0);
    /* the SGM41513's own steps: never above the limit, and as close as it gets */
    static struct bq256xx_chip_info sgm; sgm = info; sgm.bq256xx_set_ichg = sgm41513_set_ichg_curr;
    static const struct { int t, want; } steps[] = { { 30, 400000 }, { 80, 1200000 }, { 250, 3000000 }, { 415, 2000000 }, { 445, 1800000 }, { 465, 1600000 }, { 485, 800000 } };
    setup(); bq.chip_info = &sgm; reg[8] = 0x64;
    for (unsigned i = 0; i < ARRAY_SIZE(steps); i++) { battery = steps[i].t; look(); int got = sgm41513_ichg_uA(reg[2] & 0x3f); assert(got <= steps[i].want && got >= steps[i].want * 9 / 10); }
    /* any other bq256xx board: straight to its chip, as before */
    setup(); bq.bq2560x_chg = false; write_property(POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT, 1200000); assert(ichg_uA() == 1200000 && bq.ichg_user == 3000000);
    write_property(POWER_SUPPLY_PROP_CHARGE_TYPE, POWER_SUPPLY_CHARGE_TYPE_NONE); assert(!charging() && !bq.chg_off);
}
'''


def policy(text):
    """the policy's own code: from its comment to its last function"""
    return '/*\n' + text[text.index(FIRST):text.index('\n}\n', text.index(LAST)) + 3]


def added(patch):
    """the block the patch adds, as one text (a diff may take the comment's first line from the one after it)"""
    return policy('\n'.join(l[1:] for l in patch.read_text(encoding='utf-8').splitlines() if l.startswith('+') and not l.startswith('+++')))


def function(source, name):
    m = re.search(r'(?m)^static (?:inline )?[a-z_ ]+ \*?' + name + r'\([^;{}]*\)\s*\{', source)
    assert m, name
    a = source.index('{', m.start())
    b, depth = a + 1, 1
    while depth:
        depth += (source[b] == '{') - (source[b] == '}')
        b += 1
    return source[m.start():b] + '\n'


def cases(source, function_name, renamed, names):
    """FUNCTION's switch, reduced to the property cases NAMES, as RENAMED"""
    body = function(source, function_name)
    head, rest = body.split('\tswitch (', 1)
    out = [head.replace(function_name, renamed), '\tswitch (', rest[:rest.index('\n') + 1]]
    for name in names:
        a = rest.index(f'\tcase POWER_SUPPLY_PROP_{name}:')
        b = min((rest.index(e, a + 9) for e in ('\n\tcase POWER_SUPPLY_PROP_', '\n\tdefault:') if e in rest[a + 9:]), default=len(rest))
        out.append(rest[a:b] + '\n')
    return ''.join(out) + '\tdefault:\n\t\treturn -EINVAL;\n\t}\n\treturn ret;\n}\n'


def program(kernel=None):
    if not kernel:
        return MODEL + CHIP + added(PATCH) + TESTS + 'int main(void) { temperatures(); supply(); cycle(); user_choices(); no_reading(); events(); health(); return 0; }\n'
    source = (Path(kernel) / DRIVER).read_text(encoding='utf-8')
    if 'bq2560x_temp_work' not in source:           # prepared before this patch: a copy with it
        with tempfile.TemporaryDirectory(prefix='bq-temp-') as d:
            (Path(d) / DRIVER).parent.mkdir(parents=True)
            shutil.copy(Path(kernel) / DRIVER, Path(d) / DRIVER)
            subprocess.run(['patch', '-p1', '--fuzz=0', '-s', '-i', str(PATCH)], cwd=d, check=True)
            source = (Path(d) / DRIVER).read_text(encoding='utf-8')
    block = policy(source)
    assert block == added(PATCH), 'the tree has another version of the block'
    sgm = re.findall(r'(?m)^static const int sgm41513_ichg_\w+\[\] = \{[^;]*;\n', source)
    return ''.join((MODEL, *(function(source, n) for n in ('bq256xx_set_ichg_curr', 'bq2560x_set_chrg_volt', 'bq256xx_set_charge_type')),
                    *sgm, function(source, 'sgm41513_ichg_uA'), function(source, 'sgm41513_set_ichg_curr'), block, CALLERS,
                    function(source, 'bq2560x_chg_detect'), function(source, 'bq2560x_otg_disable'),
                    cases(source, 'bq256xx_set_charger_property', 'set_property', ('CONSTANT_CHARGE_VOLTAGE', 'CONSTANT_CHARGE_CURRENT', 'CHARGE_TYPE')),
                    cases(source, 'bq256xx_get_charger_property', 'get_property', ('STATUS', 'HEALTH', 'CONSTANT_CHARGE_CURRENT_MAX', 'CONSTANT_CHARGE_CURRENT')), TESTS, CALLER_TESTS,
                    'int main(void) { temperatures(); supply(); cycle(); user_choices(); no_reading(); events(); health(); callers(); return 0; }\n'))


def build_and_run(code, expect=0):
    with tempfile.TemporaryDirectory(prefix='bq-temp-') as d:
        (Path(d) / 't.c').write_text(code, encoding='utf-8')
        r = subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unused-function', '-fsanitize=undefined',
                            '-fno-sanitize-recover', '-o', f'{d}/t', f'{d}/t.c'], capture_output=True, text=True)
        if r.returncode:
            raise AssertionError(r.stderr[:6000])
        r = subprocess.run([f'{d}/t'], capture_output=True, text=True, timeout=60)
        return r.returncode, r.stderr


@unittest.skipUnless(shutil.which('cc') and sys.platform == 'linux', 'a C compiler on Linux')
class ChargeTemperature(unittest.TestCase):
    def test_the_patchs_code_follows_the_stock_policy(self):
        self.assertEqual((0, ''), build_and_run(program()))

    @unittest.skipUnless(KERNEL, 'MU300_TEST_KERNEL_SOURCE, a prepared kernel')
    def test_a_prepared_kernel_with_the_callers(self):
        self.assertEqual((0, ''), build_and_run(program(KERNEL)))

    def test_a_wrong_policy_is_found(self):
        """each of these changes to the driver's code fails the run above"""
        code = program()
        for name, old, new in (
                ('a bound', '{ 10, 60, 110, 440, 490 }', '{ 10, 60, 110, 450, 490 }'),
                ('the hysteresis', '#define BQ2560X_TEMP_HYST\t10', '#define BQ2560X_TEMP_HYST\t9'),
                ('a heat step', '{ 400, 430, 450, 470 }', '{ 400, 430, 460, 470 }'),
                ('the warm voltage', '#define BQ2560X_TEMP_WARM_CV_uV\t4112000', '#define BQ2560X_TEMP_WARM_CV_uV\t4144000'),
                ('"Fast" starts a hot battery', '!READ_ONCE(bq->chg_off) && !bq2560x_temp_stopped(bq->temp_zone)', '!READ_ONCE(bq->chg_off)'),
                ('cooling down undoes "N/A"', '!READ_ONCE(bq->chg_off) && !bq2560x_temp_stopped(bq->temp_zone)', '!bq2560x_temp_stopped(bq->temp_zone)'),
                ('the boost is overwritten', 'if (ret || (ctrl0 & BQ256XX_OTG_CONFIG))\n\t\treturn ret;', 'if (ret)\n\t\treturn ret;'),
                ('no deadline', 'if (input || unread)', 'if (unread)'),
                ('no power-good is an unplug', ' || extcon_get_state(bq->bc12_phy->edev, EXTCON_USB) > 0);', ');'),
                ('a stopped battery keeps the hysteresis', 'zone == BQ2560X_TEMP_NONE || bq2560x_temp_stopped(zone)) {', 'zone == BQ2560X_TEMP_NONE) {'),
                ('a warm plug waits for the hysteresis', '(plug && heat ? 1 : BQ2560X_TEMP_HYST)', 'BQ2560X_TEMP_HYST'),
                ('no new cycle after the warm end', 'if (!on || (bq->temp_low_cv && !low_cv && !bq->temp_full)) {', 'if (!on) {'),
                ('a new cycle for a full battery', 'bq->temp_low_cv && !low_cv && !bq->temp_full', 'bq->temp_low_cv && !low_cv'),
                ('done although switched off', '(ctrl0 & BQ256XX_CHG_CONFIG_MASK) &&', 'true &&'),
                ('the zone in place of the voltage set', '(!bq->temp_low_cv || bq->temp_full));', '(bq->temp_zone != BQ2560X_TEMP_T3 || bq->temp_full));'),
                ('the warm end is full', '(!bq->temp_low_cv || bq->temp_full));', 'true);'),
                ('full is forgotten when it warms', '(!bq->temp_low_cv || bq->temp_full));', '!bq->temp_low_cv);'),
                ('a gap forgets a stop or the lower voltage', '\t\tbq->temp_misses++;', '\t\tif (++bq->temp_misses > BQ2560X_TEMP_MISSES)\n\t\t\tzone = BQ2560X_TEMP_NONE;'),
                ('a gap keeps the current', 'bq->temp_misses > BQ2560X_TEMP_MISSES ?', 'false ?'),
                ('a lower voltage of userspace is raised', 'min(bq->vbatreg_user, BQ2560X_TEMP_WARM_CV_uV)', 'BQ2560X_TEMP_WARM_CV_uV'),
                ('the chip hides a stop', '(health == POWER_SUPPLY_HEALTH_COOL || health == POWER_SUPPLY_HEALTH_WARM)', 'false'),
                ('the unplug is forgotten', '\tif (!input) {\n\t\tzone = BQ2560X_TEMP_NONE;', '\tif (!input) {')):
            with self.subTest(name):
                self.assertEqual(1, code.count(old), old)
                self.assertNotEqual(0, build_and_run(code.replace(old, new))[0])


if __name__ == '__main__':
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir():
        KERNEL = sys.argv.pop(1)
        print(build_and_run(program(KERNEL)), 'the driver of', KERNEL)
        sys.exit(build_and_run(program(KERNEL))[0])
    unittest.main()
