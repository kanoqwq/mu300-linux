"""The U30 Air's UFS host driver on both forms of the UFS core's power mode callback.

Linux 7.1 and 6.18.68 took the desired mode out of pwr_change_notify and copy it in the core; 7.0.y did not. The
driver's callback is compiled for kernels on both sides, assigned to the callback that kernel has, and run.

The second test makes each lookup of the driver's init fail in turn: the core calls ->exit() only after a successful
->init(), so init has to switch the vdd-mphy supply off itself.
"""
import unittest

from helpers import TOP
import test_wifi_tx_retry as retry

HOST = TOP / 'upstream/port/drivers/ufs/host'

# kernel: its core hands the desired mode to the driver
KERNELS = {(6, 18, 54): True, (6, 18, 67): True, (6, 18, 68): False, (7, 0, 14): True, (7, 1, 0): False,
           (7, 2, 8): False}

COMMON = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint32_t u32;
#define dev_err(...) ((void)0)
#define dev_warn(...) ((void)0)
#define pr_err(...) ((void)0)
'''

POWER = r'''
#define KERNEL_VERSION(a, b, c) (((a) << 16) + ((b) << 8) + (c))
#define UFS_HS_G4 4
#define PA_TXHSADAPTTYPE 0x15D4
#define UIC_ARG_MIB(a) ((a) << 16)
#define AUTO_H8_IDLE_TIME_10MS 0x1001
enum ufs_notify_change_status { PRE_CHANGE, POST_CHANGE };
struct ufs_pa_layer_attr { u32 gear_rx, gear_tx, lane_rx, lane_tx, pwr_rx, pwr_tx, hs_rate; };
struct ufs_hba { u32 ahit; };
#define ufshcd_is_auto_hibern8_supported(hba) false
static int adapt;
static int ufshcd_dme_set(struct ufs_hba *hba, u32 attr, u32 value)
{
	(void)hba;
	assert(attr == UIC_ARG_MIB(PA_TXHSADAPTTYPE) && value == 0);
	adapt++;
	return 0;
}
'''

POWER_MAIN = r'''
static int (*notify)(struct ufs_hba *, enum ufs_notify_change_status,
#if CORE_PASSES_DESIRED_MODE
		     const struct ufs_pa_layer_attr *,
#endif
		     struct ufs_pa_layer_attr *) = ufs_sprd_pwr_change_notify;

int main(void)
{
	struct ufs_hba hba = { 0 };

	for (u32 gear = 3; gear <= 4; gear++) {
		const struct ufs_pa_layer_attr desired = { gear, gear, 2, 2, 1, 1, 2 };
		struct ufs_pa_layer_attr final = { 0 };

		adapt = 0;
#if CORE_PASSES_DESIRED_MODE
		assert(notify(&hba, PRE_CHANGE, &desired, &final) == 0);
#else
		final = desired;
		assert(notify(&hba, PRE_CHANGE, &final) == 0);
#endif
		assert(!memcmp(&final, &desired, sizeof(final)));
		assert(adapt == (gear == UFS_HS_G4));
#if CORE_PASSES_DESIRED_MODE
		assert(notify(&hba, POST_CHANGE, NULL, &final) == 0);
#else
		assert(notify(&hba, POST_CHANGE, &final) == 0);
#endif
		assert(!memcmp(&final, &desired, sizeof(final)));
	}
	return 0;
}
'''

INIT = r'''
struct device_node;
struct device { struct device_node *of_node; };
struct platform_device { struct device dev; };
struct ufs_hba { struct device *dev; void *priv; u32 quirks, caps; };
#define __iomem
#define GFP_KERNEL 0
#define UFSHCD_QUIRK_BROKEN_UFS_HCI_VERSION 1
#define UFSHCD_QUIRK_DELAY_BEFORE_DME_CMDS 2
#define UFSHCD_CAP_CLK_GATING 1
#define UFSHCD_CAP_HIBERN8_WITH_CLK_GATING 2
#define UFSHCD_CAP_WB_EN 4
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((long)(intptr_t)(p))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define to_platform_device(d) ((struct platform_device *)(d))
#define ufshcd_set_variant(hba, host) ((hba)->priv = (host))
static int lookup, fail_at, supply;	/* the lookups after the supply is on, the one that fails, the supply */
static int found(void) { return ++lookup != fail_at; }
#define devm_kzalloc(dev, size, gfp) memset(&the_host, 0, size)
#define ufs_efuse_calib_data(pdev, name, data) ((void)(pdev), *(data) = 1, 0)
#define devm_regulator_get(dev, name) ((void *)&supply)
#define regulator_enable(r) (supply++, 0)
#define regulator_disable(r) ((void)supply--)
#define ufs_sprd_get_syscon_reg(np, reg, name) ((void)(reg), found() ? 0 : -EINVAL)
#define devm_clk_get(dev, name) ((void *)&supply)
#define clk_set_parent(clk, parent) ((void)0)
#define devm_reset_control_get(dev, name) (found() ? (void *)&supply : ERR_PTR(-ENODEV))
#define devm_ioremap(dev, at, size) ((void *)&supply)
'''

INIT_MAIN = r'''
int main(void)
{
	struct platform_device pdev = { { 0 } };
	struct ufs_hba hba = { .dev = &pdev.dev };

	assert(ufs_sprd_init(&hba) == 0 && supply == 1 && lookup == 8);
	for (fail_at = 1; fail_at <= 8; fail_at++) {
		lookup = supply = 0;
		assert(ufs_sprd_init(&hba) == -ENODEV && lookup == fail_at);
		assert(supply == 0);
	}
	return 0;
}
'''


def function(name):
    """the function with whatever stands between it and the function before it"""
    text = (HOST / 'ufs-sprd-qogirn6pro.c').read_text(encoding='utf-8')
    at = text.index(f'static int {name}(')
    return text[text.rindex('\n}\n', 0, at) + 3:text.index('\n}\n', at) + 3]


class UfsHostDriver(unittest.TestCase):
    run_c = retry.TxRetry.run_c

    def test_power_mode_callback_on_both_forms_of_the_core(self):
        for kernel, desired in KERNELS.items():
            with self.subTest(kernel='%d.%d.%d' % kernel):
                self.run_c(f'#define LINUX_VERSION_CODE {(kernel[0] << 16) + (kernel[1] << 8) + kernel[2]}\n'
                           f'#define CORE_PASSES_DESIRED_MODE {int(desired)}\n'
                           + COMMON + POWER + function('ufs_sprd_pwr_change_notify') + POWER_MAIN)

    def test_failed_init_switches_the_mphy_supply_off(self):
        self.run_c(COMMON + INIT + (HOST / 'ufs-sprd-qogirn6pro.h').read_text(encoding='utf-8')
                   + 'static struct ufs_sprd_host the_host;\n' + function('ufs_sprd_init') + INIT_MAIN)


if __name__ == '__main__':
    unittest.main()
