"""U30 Air battery temperature as stock (patches 0030 and 0031, after dikeckaan/mu300-linux#584).

The reference is the U30 Air's stock module, not the PR: Android 13, kernel 5.4.254-android12-9,
lib/modules/sc27xx_fuel_gauge.ko (sha256 d21e3887fa9eec6fcf11d8eda66cb542f1c8ac3d0312071a55ef7421332dcf5d).
The stock_* functions below transcribe its sc27xx_fgu_get_temp (0x30e4) instruction by instruction: the current
(0x31a8-0x3218), the NTC compensation (0x3124-0x32d4), the voltage-temp-table lookup (0x32dc-0x3374) and the
ten-sample average (0x3394-0x34d0). The driver's get_temp, built from the patches (or taken from a prepared kernel:
MU300_TEST_KERNEL_SOURCE or the first argument), is compiled against a model of the ADC and the FGU current register
and must give the same numbers; without sprd,comp-resistance-mohm the same as 0006's get_temp. No device access.
"""
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


TOP = Path(__file__).resolve().parents[1]
PATCHES = TOP / 'upstream/patches'
DRIVER = 'drivers/power/supply/sc27xx_fuel_gauge.c'
BASE = PATCHES / '0006-power-sc27xx-fuel-gauge-add-UMP9620.patch'
COMPENSATION = PATCHES / '0030-power-sc27xx-fuel-gauge-U30-Air-NTC-current-compensation.patch'
AVERAGE = PATCHES / '0031-power-sc27xx-fuel-gauge-U30-Air-NTC-temperature-average.patch'

# the U30 Air's stock DT: its battery node's voltage-temp-table (NTC uV, 0.1 degC + 1000), and what its dtbo gives
# the FGU node
U30AIR_TABLE = [0x1848b1, 0x2ee, 0x17bb56, 0x320, 0x1712f0, 0x352, 0x16444c, 0x384, 0x154cae, 0x3b6, 0x142cc3, 0x3e8,
                0x12e6b7, 0x41a, 0x1180ec, 0x44c, 0x10043a, 0x47e, 0xe7b59, 0x4b0, 0xcf220, 0x4e2, 0xb736f, 0x514,
                0xa08a1, 0x546, 0x8b891, 0x578, 0x787ce, 0x5aa, 0x677a5, 0x5dc, 0x58891, 0x60e, 0x4b8b6, 0x640,
                0x4059e, 0x672, 0x360fe, 0x6a4, 0x2e034, 0x6d6]
CALIB = 4850        # sprd,calib-resistance-micro-ohms
COMP = 11           # sprd,comp-resistance-mohm
ADC = 663           # cur_1000ma_adc of a U30 Air-like calibration (4 * 4850 / 20000 of about 684)


def hunks(patch):
    """(old, new) text of each hunk: its context with the removed lines, and with the added ones"""
    out, old, new = [], None, None
    for line in patch.read_text().splitlines():
        if line.startswith('@@'):
            if old is not None:
                out.append(('\n'.join(old), '\n'.join(new)))
            old, new = [], []
        elif old is None or line.startswith(('--- ', '+++ ')):
            continue
        elif line.startswith('-'):
            old.append(line[1:])
        elif line.startswith('+'):
            new.append(line[1:])
        else:
            old.append(line[1:])
            new.append(line[1:])
    if old is not None:
        out.append(('\n'.join(old), '\n'.join(new)))
    return out


def new_side(patch):
    return '\n'.join(new for _, new in hunks(patch)) + '\n'


def function(source, name):
    m = re.search(r'(?m)^static (?:inline )?(?:int|bool) ' + name + r'\([^;{}]*\)\s*\{', source)
    assert m, name
    a = source.index('{', m.start())
    b, depth = a + 1, 1
    while depth:
        depth += (source[b] == '{') - (source[b] == '}')
        b += 1
    return source[m.start():b] + '\n'


def macro(source, name):
    lines = source.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith('#define ' + name + '('))
    end = start
    while lines[end].endswith('\\'):
        end += 1
    return '\n'.join(lines[start:end + 1]) + '\n'


def kernel_macros(tree):
    """the tree's own DIV_ROUND_CLOSEST (7.x: an alias of the UAPI one) and DIV_S64_ROUND_CLOSEST"""
    math = (tree / 'include/linux/math.h').read_text()
    if '#define DIV_ROUND_CLOSEST(' in math:
        text = macro(math, 'DIV_ROUND_CLOSEST')
    else:
        assert '#define DIV_ROUND_CLOSEST __KERNEL_DIV_ROUND_CLOSEST' in math
        text = macro((tree / 'include/uapi/linux/const.h').read_text(), '__KERNEL_DIV_ROUND_CLOSEST') + \
            '#define DIV_ROUND_CLOSEST __KERNEL_DIV_ROUND_CLOSEST\n'
    return text + macro((tree / 'include/linux/math64.h').read_text(), 'DIV_S64_ROUND_CLOSEST')


def patched_get_temp():
    """0006's get_temp with the hunks of 0030 and 0031 that change it, as build.sh applies them"""
    text = function(new_side(BASE), 'sc27xx_fgu_get_temp') + '\n'     # and the empty line after it
    applied = []
    for patch in (COMPENSATION, AVERAGE):
        for old, new in hunks(patch):
            if text.count(old + '\n') == 1:
                text = text.replace(old + '\n', new + '\n')
                applied.append(patch.name[:4])
    return function(text, 'sc27xx_fgu_get_temp'), applied


# --- the stock module, instruction by instruction ----------------------------------------------------------------

def w(x):
    """a W register: the low 32 bits, signed"""
    x &= 0xffffffff
    return x - (1 << 32) if x & 0x80000000 else x


def x64(x):
    x &= (1 << 64) - 1
    return x - (1 << 64) if x >> 63 else x


def sdiv(a, b):
    """SDIV: towards zero (nothing here divides by zero)"""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def magic(value, multiplier, shift, wide=False):
    """SMULL (MUL for an X register) by the multiplier, ASR by the shift, plus the product's sign (LSR #63)"""
    product = x64((value if wide else w(value)) * multiplier)
    return w((product >> shift) + (1 if product < 0 else 0))


def stock_current(raw, cur_1000ma_adc):
    """0x31a8-0x3218: the current register (u32) to mA, x2"""
    x9 = (raw & 0xffffffff) * 1000
    x8 = cur_1000ma_adc
    w12 = (1 if x8 > 0 else 0) ^ (1 if x9 <= 0x7d0000 else 0)          # cset gt, cset ls (unsigned), eor
    x14 = w(x8 + (1 if w(x8) < 0 else 0)) >> 1                          # cinc lt, sbfx #1, #31
    if w12 == 0:
        x14 = -x14                                                      # cneg eq
    return w(sdiv(x64(x9 + x14 - 0x7d0000), x8))


def stock_compensate(mv, current, calib, comp):
    """0x3130, 0x31b4-0x31c8, 0x31d4-0x31ec, 0x321c-0x32d4: the NTC uV after the compensation"""
    w22 = w(mv * 1000)
    w13 = magic(w22, 0x66666667, 34)                                    # uv / 10
    w10 = magic(calib, 0x66666667, 34, wide=True)                       # calib_resist / 10 (ldrsw, mul x)
    w9 = w(comp * current)
    w10 = w(w10 * current)
    w9 = magic(w((-5 if w9 <= 0 else 5) + w9), 0x66666667, 34)          # resistance_vol
    w8 = magic(w((-500 if w10 <= 0 else 500) + w10), 0x10624dd3, 38)    # / 1000
    w12 = w(w13 - w9)
    w8 = w(w8 + w9)                                                     # calib_resistance_vol
    w12 = w(w8 * w12)
    w11 = (1 if w8 < 187500 else 0) ^ (1 if w12 < 1 else 0)
    w8 = w(187500 - w8)
    w10 = w(w(sdiv(w8, 2 if w11 else -2)) + w12)
    w8 = w(w(sdiv(w10, w8)) - w9)                                       # temp_vol - resistance_vol
    w21 = w(w8 * 10 + w22)                                              # madd
    return w21 if w21 >= 0 else 0                                       # bic w22, w21, w21, asr #31


def stock_lookup(table, uv):
    """0x32dc-0x3374: pairs of uV and temperature + 1000, falling"""
    pairs = list(zip(table[0::2], table[1::2]))
    if uv > pairs[0][0]:
        return pairs[0][1] - 1000
    for i in range(1, len(pairs)):
        if uv > pairs[i][0]:
            (x1, y1), (x0, y0) = pairs[i - 1], pairs[i]
            return w(sdiv(w((y1 - y0) * (uv - x0)), w(x1 - x0)) + y0) - 1000
    return pairs[-1][1] - 1000


def stock_reading(mv, raw, calib=CALIB, comp=COMP, cur_1000ma_adc=ADC):
    return stock_lookup(U30AIR_TABLE, stock_compensate(mv, stock_current(raw, cur_1000ma_adc), calib, comp))


class StockAverage:
    """0x3394-0x34d0, from what the probe leaves (slot 0 at -500, index 0)"""
    def __init__(self):
        self.buff = [-500] + [0] * 9
        self.index = 0

    def add(self, temp):
        if self.buff[0] == -500:
            self.buff = [temp] * 10
        if self.index >= 10:
            self.index, slot = 1, 0
        else:
            slot, self.index = self.index, self.index + 1
        self.buff[slot] = temp
        rest = w(sum(self.buff) - min(self.buff) - max(self.buff))
        return w(rest + 7 if rest < 0 else rest) >> 3                    # add #7 if negative, asr #3


def pr584_compensate(uv, current, calib, comp):
    """#584's 0039 as submitted: the two drops truncated"""
    resistance_vol = sdiv(current * comp, 10)
    calib_resistance_vol = sdiv(current * sdiv(calib, 10), 1000) + resistance_vol
    n, d = (sdiv(uv, 10) - resistance_vol) * calib_resistance_vol, 187500 - calib_resistance_vol
    temp_vol = sdiv(n + sdiv(d, 2), d) if (n > 0) == (d > 0) else sdiv(n - sdiv(d, 2), d)
    return max(temp_vol * 10 + uv - resistance_vol * 10, 0)


# --- the driver's code, compiled against a model ------------------------------------------------------------------

KERNEL_MACROS = r'''
#define DIV_ROUND_CLOSEST(x, divisor)(			\
{							\
	typeof(x) __x = x;				\
	typeof(divisor) __d = divisor;			\
	(((typeof(x))-1) > 0 ||				\
	 ((typeof(divisor))-1) > 0 ||			\
	 (((__x) > 0) == ((__d) > 0))) ?		\
		(((__x) + ((__d) / 2)) / (__d)) :	\
		(((__x) - ((__d) / 2)) / (__d));	\
}							\
)
#define DIV_S64_ROUND_CLOSEST(dividend, divisor)(	\
{							\
	s64 __x = (dividend);				\
	s32 __d = (divisor);				\
	((__x > 0) == (__d > 0)) ?			\
		div_s64((__x + (__d / 2)), __d) :	\
		div_s64((__x - (__d / 2)), __d);	\
}							\
)
'''
FIXP = r'''
static inline int fixp_linear_interpolate(int x0, int y0, int x1, int y1, int x)
{
	if (y0 == y1 || x == x0)
		return y0;
	if (x1 == x0 || x == x1)
		return y1;

	return y0 + ((y1 - y0) * (x - x0) / (x1 - x0));
}
'''
# mainline's, which no MU300 patch changes (with a prepared kernel, the tree's own)
CURRENT = r'''
static int sc27xx_fgu_adc_to_current(struct sc27xx_fgu_data *data, s64 adc)
{
	return DIV_S64_ROUND_CLOSEST(adc * 1000, data->cur_1000ma_adc);
}
static int sc27xx_fgu_get_current(struct sc27xx_fgu_data *data, int *val)
{
	int ret, cur;

	ret = regmap_read(data->regmap, data->base + SC27XX_FGU_CURRENT, &cur);
	if (ret)
		return ret;
	*val = sc27xx_fgu_adc_to_current(data, cur - SC27XX_FGU_CUR_BASIC_ADC);
	return 0;
}
'''
HEADER = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32; typedef int32_t s32; typedef int64_t s64;
static inline s64 div_s64(s64 a, s32 b) { return a / b; }
#define max(a, b) ((a) > (b) ? (a) : (b))
#define min(a, b) ((a) < (b) ? (a) : (b))
#define SC27XX_FGU_CURRENT 0x2c
#define SC27XX_FGU_CUR_BASIC_ADC 8192
#define SC27XX_FGU_TEMP_BUFF_CNT %(count)d
struct channel { int id; };
struct sc27xx_fgu_data {
	int regmap; u32 base; struct channel *channel; u32 *vt_table; int vt_len; int comp_resistance;
	int calib_resist; int cur_1000ma_adc; int temp_buff[SC27XX_FGU_TEMP_BUFF_CNT]; int temp_buff_index;
	bool temp_buff_filled; int bat_temp;
};
static int mv, iio_error, iio_reads, raw, regmap_error, regmap_reads;
static int iio_read_channel_processed(struct channel *channel, int *val)
{ assert(channel->id == 6); iio_reads++; *val = mv; return iio_error ? iio_error : 1; }
static int regmap_read(int map, unsigned int reg, void *val)
{ assert(map == 7 && reg == 0x800 + 0x2c); regmap_reads++; *(int *)val = raw; return regmap_error; }
'''
MAIN = r'''
static u32 table[64];
int main(void)
{
	struct channel bat_temp = { 6 };
	struct sc27xx_fgu_data d = { .regmap = 7, .base = 0x800, .channel = &bat_temp, .vt_table = table };
	char op[8];
	int a, b, ret, t, i;

	while (scanf("%7s", op) == 1) {
		if (!strcmp(op, "cfg")) {		/* comp calib cur_1000ma_adc pairs table... */
			assert(scanf("%d %d %d %d", &d.comp_resistance, &d.calib_resist, &d.cur_1000ma_adc, &d.vt_len) == 4);
			for (i = 0; i < 2 * d.vt_len; i++)
				assert(scanf("%u", &table[i]) == 1);
		} else if (!strcmp(op, "err")) {	/* ADC error, current register error */
			assert(scanf("%d %d", &iio_error, &regmap_error) == 2);
		} else if (!strcmp(op, "comp")) {	/* uv current */
			assert(scanf("%d %d", &a, &b) == 2);
			printf("%d\n", ump9620_fgu_ntc_compensate(&d, a, b));
		} else if (!strcmp(op, "t") || !strcmp(op, "old") || !strcmp(op, "ocv")) {	/* mv raw */
			assert(scanf("%d %d", &mv, &raw) == 2);
			iio_reads = regmap_reads = 0;
			t = -12345;
			ret = op[0] == 't' ? sc27xx_fgu_get_temp(&d, &t) :
			      op[0] == 'o' && op[1] == 'l' ? old_get_temp(&d, &t) : sc27xx_fgu_get_ocv_temp(&d, &t);
			printf("%d %d %d %d %d %d %d\n", ret, ret ? -12345 : t, iio_reads, regmap_reads,
			       d.temp_buff_filled, d.temp_buff_index, d.bat_temp);
		} else if (!strcmp(op, "buf")) {
			for (i = 0; i < SC27XX_FGU_TEMP_BUFF_CNT; i++)
				printf("%d ", d.temp_buff[i]);
			printf("\n");
		} else {
			return 2;
		}
	}
	return 0;
}
'''


def kernel_source():
    path = os.environ.get('MU300_TEST_KERNEL_SOURCE')
    return Path(path) if path else None


def cfg(comp, calib=CALIB, cur_1000ma_adc=ADC, table=U30AIR_TABLE):
    return 'cfg %d %d %d %d %s' % (comp, calib, cur_1000ma_adc, len(table) // 2, ' '.join(map(str, table)))


@unittest.skipUnless(shutil.which('cc'), 'C compiler required')
class StockTemperature(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = kernel_source()
        old = function(new_side(BASE), 'sc27xx_fgu_get_temp').replace('sc27xx_fgu_get_temp', 'old_get_temp')
        cls.rebuilt, cls.applied = patched_get_temp()
        if tree:
            source = (tree / DRIVER).read_text()
            get_temp = function(source, 'sc27xx_fgu_get_temp')
            macros = kernel_macros(tree)
            fixp = function((tree / 'include/linux/fixp-arith.h').read_text(), 'fixp_linear_interpolate')
            current = function(source, 'sc27xx_fgu_adc_to_current') + function(source, 'sc27xx_fgu_get_current')
        else:
            source = new_side(COMPENSATION) + new_side(AVERAGE)
            get_temp, macros, fixp, current = cls.rebuilt, KERNEL_MACROS, FIXP, CURRENT
        cls.source, cls.get_temp = source, get_temp
        cls.count = int(re.search(r'(?m)^#define SC27XX_FGU_TEMP_BUFF_CNT\s+(\d+)$', source).group(1))
        code = (HEADER % {'count': cls.count} + macros + fixp + current +
                function(source, 'ump9620_fgu_ntc_compensate') + function(source, 'ump9620_fgu_average_temp') +
                'static int sc27xx_fgu_get_temp(struct sc27xx_fgu_data *data, int *temp);\n' +
                function(source, 'sc27xx_fgu_get_ocv_temp') + get_temp + old + MAIN)
        cls.directory = tempfile.TemporaryDirectory()
        path = Path(cls.directory.name)
        (path / 'temp.c').write_text(code)
        # -fwrapv: the kernel's -fno-strict-overflow
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Werror', '-fwrapv', str(path / 'temp.c'), '-o',
                        str(path / 'temp')], check=True)
        cls.binary = path / 'temp'

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def driver(self, commands):
        result = subprocess.run([str(self.binary)], input='\n'.join(commands) + '\n', capture_output=True,
                                text=True, check=True)
        return [list(map(int, line.split())) for line in result.stdout.splitlines()]

    def test_the_patches_change_get_temp_in_two_places(self):
        # one hunk of each: the compensation before the table, the average after it
        self.assertEqual(['0030', '0031'], self.applied)
        self.assertLess(self.rebuilt.index('ump9620_fgu_ntc_compensate('), self.rebuilt.index('for (i = 0;'))
        self.assertGreater(self.rebuilt.index('ump9620_fgu_average_temp('), self.rebuilt.index('*temp -= 1000;'))
        if kernel_source():
            self.assertEqual(self.rebuilt, self.get_temp)

    def test_the_current_is_the_one_stock_computes(self):
        # through get_temp: the stock module's own register-to-mA conversion, at several calibrations
        rng = random.Random(1)
        for adc in (ADC, 512, 1000, 1370):
            commands, expected, stock = [cfg(COMP, cur_1000ma_adc=adc)], [], StockAverage()
            for _ in range(400):
                mv, raw = rng.randrange(150, 1650), rng.randrange(8192 - 3300, 8192 + 3300)
                expected.append(stock.add(stock_reading(mv, raw, cur_1000ma_adc=adc)))
                commands.append('t %d %d' % (mv, raw))
            self.assertEqual(expected, [line[1] for line in self.driver(commands)], adc)

    def test_compensation_is_the_stock_arithmetic(self):
        rng = random.Random(584)
        cases = [(mv, current) for mv in range(0, 1900, 37) for current in range(-5000, 5001, 61)]
        cases += [(rng.randrange(0, 1900), rng.randrange(-5000, 5001)) for _ in range(3000)]
        configs = [(COMP, CALIB)] + [(rng.randrange(1, 40), rng.randrange(1000, 20000)) for _ in range(6)]
        for comp, calib in configs:
            commands = [cfg(comp, calib)] + ['comp %d %d' % (mv * 1000, current) for mv, current in cases]
            expected = [stock_compensate(mv, current, calib, comp) for mv, current in cases]
            self.assertEqual(expected, [line[0] for line in self.driver(commands)], (comp, calib))
        # no current, no change; and what #584 measured on a U30 Air (552 mV at 1.37 A charging)
        self.assertEqual([518000, 543220], [line[0] for line in self.driver(
            [cfg(COMP), 'comp 518000 0', 'comp 552000 1370'])])

    def test_rounding_is_stock_not_the_truncation_of_pr584(self):
        commands, expected, differ = [cfg(COMP)], [], 0
        for current in range(-3000, 3001, 7):
            for mv in (300, 518, 552, 900, 1400):
                stock = stock_compensate(mv, current, CALIB, COMP)
                differ += stock != pr584_compensate(mv * 1000, current, CALIB, COMP)
                expected.append(stock)
                commands.append('comp %d %d' % (mv * 1000, current))
        self.assertGreater(differ, 1000)
        self.assertEqual(expected, [line[0] for line in self.driver(commands)])

    def test_readings_and_their_average_follow_stock(self):
        rng = random.Random(9620)
        stock, commands, expected = StockAverage(), [cfg(COMP)], []
        mv, raw = 520, 8192
        for step in range(1500):
            # a slow drift, steps of the charge current (#584's case) and now and then a jump of the NTC
            mv = min(max(mv + rng.choice((-3, -1, 0, 0, 1, 3)) + (rng.choice((-60, 60)) if step % 97 == 0 else 0),
                         120), 1650)
            if step % 41 == 0:
                raw = 8192 + rng.choice((0, 0, 900, 1000, -300, -2000))
            expected.append(stock.add(stock_reading(mv, raw)))
            commands.append('t %d %d' % (mv, raw))
        got = self.driver(commands)
        self.assertEqual(expected, [line[1] for line in got])
        self.assertEqual([[0, 1, 1]] * len(got), [[line[0], line[2], line[3]] for line in got])
        self.assertEqual([line[1] for line in got], [line[6] for line in got])

    def test_the_first_reading_fills_the_buffer_and_the_ring_wraps(self):
        voltages = range(400, 400 + 12 * 25, 25)
        temps = [stock_reading(mv, 8192) for mv in voltages]
        out = self.driver([cfg(COMP), 'buf'] + [c for mv in voltages for c in ('t %d 8192' % mv, 'buf')])
        self.assertEqual(10, self.count)
        self.assertEqual([0] * 10, out[0])                             # nothing before a reading
        self.assertEqual([temps[0]] * 10, out[2])                      # the first fills all ten
        self.assertEqual([1, 1], out[1][4:6])
        self.assertEqual(temps[10:12] + temps[2:10], out[24])          # the eleventh and twelfth replace the oldest
        stock = StockAverage()
        self.assertEqual([stock.add(t) for t in temps], [line[1] for line in out[1::2]])

    def test_negative_averages_divide_towards_zero(self):
        # below 0 degC: stock's add #7 / asr #3 is C's division, not a shift of the sum
        voltages = (1500, 1560, 1590, 1450, 1200, 1540, 1210, 1580)
        stock, expected, inexact = StockAverage(), [], 0
        for mv in voltages:
            expected.append(stock.add(stock_reading(mv, 8192)))
            rest = sum(stock.buff) - min(stock.buff) - max(stock.buff)
            inexact += rest < 0 and rest % 8 != 0                      # where >> 3 alone would be one lower
            self.assertEqual(sdiv(rest, 8), expected[-1])
        self.assertGreater(inexact, 2)
        self.assertEqual(expected, [line[1] for line in self.driver([cfg(COMP)] + ['t %d 8192' % mv
                                                                                  for mv in voltages])])

    def test_without_the_property_get_temp_is_0006s(self):
        commands = [cfg(0)]
        for mv in list(range(0, 2000, 3)) + [3000, 1590, 1592]:
            for raw in (8192, 12000, 2000):
                commands += ['t %d %d' % (mv, raw), 'old %d %d' % (mv, raw)]
        out = self.driver(commands)
        for new, old in zip(out[0::2], out[1::2]):
            self.assertEqual(old[:2], new[:2])
            self.assertEqual([1, 0, 0, 0, 0], new[2:])                  # no current read, nothing averaged
        # a "bat-temp" that is a temperature already (no voltage-temp-table): as before, even with the property
        out = self.driver([cfg(COMP, table=[]), 't 253 9000', 'old 253 9000'])
        self.assertEqual([[0, 253, 1, 0, 0, 0, 0]] * 2, out)

    def test_errors_return_and_leave_the_average(self):
        out = self.driver([cfg(COMP), 't 520 9000', 'err -5 0', 't 700 9000', 'err 0 -110', 't 700 9000',
                           'err 0 0', 'buf', 'ocv 0 0'])
        first = stock_reading(520, 9000)
        self.assertEqual([0, first, 1, 1, 1, 1, first], out[0])
        self.assertEqual([-5, -12345, 1, 0, 1, 1, first], out[1])     # the ADC failed: no current read
        self.assertEqual([-110, -12345, 1, 1, 1, 1, first], out[2])   # the current failed: nothing added
        self.assertEqual([first] * 10, out[3])
        self.assertEqual([0, first, 0, 0], out[4][:4])

    def test_the_ocv_takes_the_last_average_and_adds_nothing(self):
        out = self.driver([cfg(COMP), 'ocv 520 9000', 'buf', 't 900 9000', 'ocv 300 4000', 'ocv 1300 12000',
                           'buf'])
        first, second = stock_reading(520, 9000), stock_reading(900, 9000)
        stock = StockAverage()
        average = [stock.add(first), stock.add(second)][1]
        self.assertEqual([0, first, 1, 1, 1, 1, first], out[0])       # nothing yet: a reading, which fills
        self.assertEqual([first] * 10, out[1])
        self.assertEqual([0, average, 1, 1, 1, 2, average], out[2])
        self.assertEqual([[0, average, 0, 0, 1, 2, average]] * 2, out[3:5])   # the last average, no reading
        self.assertEqual([first, second] + [first] * 8, out[5])
        # without the property the OCV reads the temperature each time, as before
        out = self.driver([cfg(0), 'ocv 520 9000', 'ocv 700 9000'])
        self.assertEqual([[1, 0], [1, 0]], [line[2:4] for line in out])
        self.assertNotEqual(out[0][1], out[1][1])

    def test_probe_reads_the_property_as_optional(self):
        probe = function(self.source, 'sc27xx_fgu_probe') if kernel_source() else self.source
        lines = probe.splitlines()
        i = next(i for i, l in enumerate(lines) if '"sprd,comp-resistance-mohm"' in l)
        self.assertEqual(['\tif (device_property_read_u32(dev, "sprd,comp-resistance-mohm", &data->comp_resistance))',
                          '\t\tdata->comp_resistance = 0;'], lines[i:i + 2])
        if kernel_source():
            self.assertLess(probe.index('"sprd,calib-resistance-micro-ohms"'), probe.index(lines[i]))
            ocv = function(self.source, 'sc27xx_fgu_get_vbat_ocv')
            self.assertIn('sc27xx_fgu_get_ocv_temp(data, &temp)', ocv)
            self.assertNotIn('sc27xx_fgu_get_temp(', ocv)


if __name__ == '__main__':
    if len(sys.argv) > 1 and not sys.argv[1].startswith('-'):
        os.environ['MU300_TEST_KERNEL_SOURCE'] = sys.argv.pop(1)
    unittest.main()
