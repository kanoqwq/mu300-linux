"""Scanning beside SC2355's access point: the iwinfo library's P2P device with all its cleanup paths, compiled, and the
iwinfo command, which asks for that scan instead of making the access point scan."""
from pathlib import Path
import re
import runpy
import shutil
import shlex
import subprocess
import tempfile
import unittest

from helpers import TOP, ucode

patch = runpy.run_path(str(TOP/'openwrt/patch-iwinfo-ap-scan.py'))

HEAD = r'''
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include <limits.h>
#include <time.h>
#define IFNAMSIZ 16
#define NLM_F_DUMP 0x300
#define NL_SKIP 1
enum { NL80211_CMD_NEW_INTERFACE = 1, NL80211_CMD_DEL_INTERFACE, NL80211_CMD_START_P2P_DEVICE, NL80211_CMD_STOP_P2P_DEVICE,
       NL80211_CMD_TRIGGER_SCAN, NL80211_CMD_GET_SCAN, NL80211_CMD_NEW_SCAN_RESULTS, NL80211_CMD_SCAN_ABORTED };
enum { CTRL_CMD_GETFAMILY = 90 };
enum { NL80211_ATTR_IFNAME = 1, NL80211_ATTR_IFTYPE, NL80211_ATTR_SOCKET_OWNER, NL80211_ATTR_WDEV, CTRL_ATTR_FAMILY_NAME, NL80211_ATTR_MAX };
enum { NL80211_IFTYPE_STATION = 2, NL80211_IFTYPE_P2P_DEVICE = 10 };
#define WDEV 0x100000003ULL      /* (the wiphy's number is in the upper half) */
struct iwinfo_scanlist_entry { char bytes[16]; };
struct nlattr { uint64_t value; };
struct genlmsghdr { int cmd; };
struct nl_msg { int cmd; struct genlmsghdr header; uint64_t wdev; };
struct nl80211_msg_conveyor { struct nl_msg *msg; };
struct nl80211_group_conveyor { const char *name; int id; };
struct nl_sock { int used; };
struct nl_cb { int (*valid)(struct nl_msg *, void *); void *arg; int unordered; };
enum { NL_CB_DEFAULT, NL_CB_CUSTOM, NL_CB_VALID, NL_CB_SEQ_CHECK };
static struct { void *nl80211; } state, *nls = &state;
static struct nl_msg message;
static struct nl80211_msg_conveyor req = { &message };
static int open_messages, fail_cmd, no_wdev, attribute_failure, allocation_failure;
static unsigned int owned, created, started, scanning, dumped, joined;
static const char *module;
static int test_getpid(void) { return 42; }
#define getpid test_getpid
static ssize_t test_readlink(const char *path, char *out, size_t size) {
    assert(strstr(path,"/sys/class/net/wlan0/phy80211/device/driver/module"));
    if (!module) return -1;
    size_t n=strlen(module); if(n>size)n=size;memcpy(out,module,n);return n;
}
#define readlink test_readlink
static struct nl80211_msg_conveyor *open_message(int cmd) {
    assert(!open_messages);               /* the library's conveyor is one static object */
    if (allocation_failure == cmd) return NULL;
    message.cmd=cmd;++open_messages;return &req;
}
static struct nl80211_msg_conveyor *nl80211_msg(const char *name, int cmd, int flags) {
    assert(!strcmp(name,"wlan0") && cmd==NL80211_CMD_NEW_INTERFACE && !flags);   /* the AP is only named here */
    return open_message(cmd);
}
static struct nl80211_msg_conveyor *nl80211_new(void *family, int cmd, int flags) {
    assert(cmd!=NL80211_CMD_NEW_INTERFACE && flags==(cmd==NL80211_CMD_GET_SCAN?NLM_F_DUMP:0));
    return open_message(cmd);
}
#define NLA_PUT_STRING(m,k,s) do { if(attribute_failure==(k))goto nla_put_failure;assert(!strcmp(s,(k)==NL80211_ATTR_IFNAME?"m3s0000002a":"nl80211")); } while(0)
#define NLA_PUT_U32(m,k,v) do { assert((k)==NL80211_ATTR_IFTYPE && (v)==NL80211_IFTYPE_P2P_DEVICE); } while(0)
#define NLA_PUT_FLAG(m,k) do { assert((k)==NL80211_ATTR_SOCKET_OWNER);owned=1; } while(0)
#define NLA_PUT_U64(m,k,v) do { if(attribute_failure==(k))goto nla_put_failure;assert((k)==NL80211_ATTR_WDEV && (v)==WDEV); } while(0)
static struct nlattr wdev_attr, *reply[NL80211_ATTR_MAX + 1];
static struct nlattr **nl80211_parse(struct nl_msg *msg) { wdev_attr.value=msg->wdev;reply[NL80211_ATTR_WDEV]=msg->wdev?&wdev_attr:NULL;return reply; }
static uint64_t nla_get_u64(struct nlattr *a) { return a->value; }
static struct nl_msg *nlmsg_hdr(struct nl_msg *m) { return m; }
static struct genlmsghdr *nlmsg_data(struct nl_msg *m) { m->header.cmd=m->cmd;return &m->header; }
static struct nl80211_msg_conveyor *nl80211_ctl(int cmd, int flags) { assert(cmd==CTRL_CMD_GETFAMILY && !flags);return open_message(cmd); }
static int no_group;
static int nl80211_subscribe_cb(struct nl_msg *msg, void *arg) {
    struct nl80211_group_conveyor *g=arg;assert(!strcmp(g->name,"scan"));if(!no_group)g->id=7;return NL_SKIP;
}
static int nl80211_send(struct nl80211_msg_conveyor *r, int (*cb)(struct nl_msg *, void *), void *arg) {
    int cmd=r->msg->cmd;--open_messages;r->msg->wdev=0;
    if (cmd==fail_cmd) return -EBUSY;
    switch (cmd) {
    case CTRL_CMD_GETFAMILY: cb(r->msg,arg);break;
    case NL80211_CMD_NEW_INTERFACE: assert(owned && !created);created=1;r->msg->wdev=no_wdev?0:WDEV;cb(r->msg,arg);break;
    case NL80211_CMD_START_P2P_DEVICE: assert(created && !started);started=1;break;
    case NL80211_CMD_TRIGGER_SCAN: assert(started && !scanning && joined);scanning=1;break;     /* (joined first) */
    case NL80211_CMD_GET_SCAN: assert(started && !scanning);++dumped;((struct nl80211_scanlist *)arg)->len=3;break;
    case NL80211_CMD_STOP_P2P_DEVICE: assert(started);started=0;break;
    case NL80211_CMD_DEL_INTERFACE: assert(created && !started && !joined);created=0;break;
    default: assert(0);
    }
    return 0;
}
static void nl80211_free(struct nl80211_msg_conveyor *r) { --open_messages; }
static int nl80211_get_scanlist_cb(struct nl_msg *msg, void *arg) { return NL_SKIP; }
static int nl80211_wait_seq_check(struct nl_msg *msg, void *arg) { return 0; }
/* the event socket: the messages of EVENTS come one at a time, each after its delay on the fake clock */
struct event { int delay_ms, cmd; uint64_t wdev; };
static const struct event *events;
static struct nl_sock event_socket;
static struct nl_cb event_cb;
static int socket_failure, sockets, callbacks, clock_ms, polls;
enum { NO_SOCKET = 1, NO_CALLBACK, NO_CONNECTION, NO_NONBLOCKING, NO_MEMBERSHIP };
static struct nl_sock *nl_socket_alloc(void) { if(socket_failure==NO_SOCKET)return NULL;++sockets;return &event_socket; }
static void nl_socket_free(struct nl_sock *s) { assert(s==&event_socket);--sockets;joined=0; }
static struct nl_cb *nl_cb_alloc(int kind) { if(socket_failure==NO_CALLBACK)return NULL;++callbacks;memset(&event_cb,0,sizeof(event_cb));return &event_cb; }
static void nl_cb_put(struct nl_cb *cb) { assert(cb==&event_cb);--callbacks; }
static int genl_connect(struct nl_sock *s) { return socket_failure==NO_CONNECTION?-1:0; }
static int nl_socket_set_nonblocking(struct nl_sock *s) { return socket_failure==NO_NONBLOCKING?-1:0; }
static int nl_socket_add_membership(struct nl_sock *s, int group) { assert(group==7 && !scanning);if(socket_failure==NO_MEMBERSHIP)return -1;joined=1;return 0; }
static int nl_socket_get_fd(struct nl_sock *s) { return 5; }
static int nl_cb_set(struct nl_cb *cb, int type, int kind, int (*f)(struct nl_msg *, void *), void *arg) {
    if(type==NL_CB_VALID){cb->valid=f;cb->arg=arg;}else{assert(type==NL_CB_SEQ_CHECK);cb->unordered=1;}return 0;
}
static int test_clock(int id, struct timespec *t) { t->tv_sec=1000+clock_ms/1000;t->tv_nsec=clock_ms%1000*1000000L;return 0; }
#define clock_gettime test_clock
#include <poll.h>
static int test_poll(struct pollfd *p, nfds_t n, int timeout) {
    assert(n==1 && p->fd==5 && p->events==POLLIN && timeout>0 && timeout<=10000 && ++polls<50);
    if(!events || !events->cmd || events->delay_ms>timeout){clock_ms+=timeout;return 0;}
    clock_ms+=events->delay_ms;return 1;
}
#define poll test_poll
static int nl_recvmsgs(struct nl_sock *s, struct nl_cb *cb) {
    struct nl_msg m={.cmd=events->cmd,.wdev=events->wdev};++events;assert(joined && cb->unordered);
    if(m.wdev==WDEV)scanning=0;
    return cb->valid(&m,cb->arg);
}
'''
CASES = r'''
static int run(int *len) {
    char buf[64];owned=created=started=scanning=dumped=joined=0;clock_ms=990;polls=0;*len=99;
    int ret=nl80211_sprd_ap_scan("wlan0",buf,len);
    assert(!open_messages && !sockets && !callbacks);return ret;
}
int main(void) {
    int len;
    static const struct event done[]={{1800,NL80211_CMD_NEW_SCAN_RESULTS,WDEV},{0}};
    module="../../module/sprd_wlan_combo";assert(nl80211_sprd_scan_device("wlan0"));
    module="../../module/other";assert(!nl80211_sprd_scan_device("wlan0"));
    module=NULL;assert(!nl80211_sprd_scan_device("wlan0"));
    assert(!nl80211_sprd_scan_device("../../wlan0"));
    assert(!nl80211_sprd_scan_device("interface-name-too-long"));
    events=done;assert(!run(&len) && len==3*(int)sizeof(struct iwinfo_scanlist_entry) && dumped==1 && !created && !started);
    /* the scans of other interfaces, and other events, do not end this one */
    static const struct event others[]={{10,NL80211_CMD_NEW_SCAN_RESULTS,WDEV+1},{10,NL80211_CMD_SCAN_ABORTED,0},{10,NL80211_CMD_TRIGGER_SCAN,WDEV},{900,NL80211_CMD_NEW_SCAN_RESULTS,WDEV},{0}};
    events=others;assert(!run(&len) && len && polls==4);
    /* an aborted scan has no results; one that never ends is given up, and everything is removed */
    static const struct event aborted[]={{8000,NL80211_CMD_SCAN_ABORTED,WDEV},{0}};
    events=aborted;assert(run(&len)==-1 && !len && !dumped && !created && !started);
    static const struct event busy[]={{4000,NL80211_CMD_NEW_SCAN_RESULTS,WDEV+1},{4000,NL80211_CMD_NEW_SCAN_RESULTS,WDEV+1},{4000,NL80211_CMD_NEW_SCAN_RESULTS,WDEV+1},{0}};
    events=NULL;assert(run(&len)==-1 && !len && !dumped && !created && !started && clock_ms-990==10000);
    events=busy;assert(run(&len)==-1 && !len && !dumped && !created && !started && clock_ms-990==10000);
    /* every failure removes what was there by then */
    static const int commands[]={NL80211_CMD_NEW_INTERFACE,CTRL_CMD_GETFAMILY,NL80211_CMD_START_P2P_DEVICE,NL80211_CMD_TRIGGER_SCAN,NL80211_CMD_GET_SCAN};
    for (unsigned int i=0;i<sizeof(commands)/sizeof(*commands);++i) {
        events=done;fail_cmd=commands[i];assert(run(&len)==-1 && !len && !created && !started && !dumped);fail_cmd=0;
        events=done;allocation_failure=commands[i];assert(run(&len)==-1 && !len && !created && !started && !dumped);allocation_failure=0;
    }
    for (socket_failure=NO_SOCKET;socket_failure<=NO_MEMBERSHIP;++socket_failure) assert(run(&len)==-1 && !len && !created && !started && !scanning);
    socket_failure=0;no_group=1;assert(run(&len)==-1 && !len && !created && !started);no_group=0;
    no_wdev=1;assert(run(&len)==-1 && !len && !started);no_wdev=0;      /* (the socket's end removes it) */
    attribute_failure=NL80211_ATTR_IFNAME;assert(run(&len)==-1 && !len && !created);attribute_failure=0;
    attribute_failure=CTRL_ATTR_FAMILY_NAME;assert(run(&len)==-1 && !len && !created);attribute_failure=0;
    attribute_failure=NL80211_ATTR_WDEV;assert(run(&len)==-1 && !len && !started);attribute_failure=0;
    return 0;
}
'''

class Patch(unittest.TestCase):
    @unittest.skipUnless(shutil.which('sh'), 'Requires a POSIX shell')
    def test_container_rootfs_shell_parses(self):
        source = (TOP/'openwrt/build-rootfs.sh').read_text()
        start = source.index("/bin/sh -eu -c '")
        def body(text):
            lexer = shlex.shlex(text[start:], posix=True)
            lexer.whitespace_split = True
            lexer.commenters = ''
            return [next(lexer) for _ in range(4)][3]
        result = subprocess.run(['sh','-n'], input=body(source), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        broken = source.replace('echo "AP scan library missing from rootfs"',
                                "echo 'AP scan library missing from rootfs'")
        self.assertNotEqual(subprocess.run(['sh','-n'], input=body(broken), text=True,
                                          capture_output=True).returncode, 0)

    def test_dispatch_is_explicit_and_idempotent(self):
        original = patch['SCANLIST'] + '''

static int nl80211_get_scanlist(const char *ifname, char *buf, int *len)
{
\t/* WPA supplicant */
\treturn 0;
}
static int nl80211_get_freqlist_cb(void) { return 0; }
'''
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'iwinfo_nl80211.c';path.write_text(original)
            patch['apply'](d);first=path.read_text();patch['apply'](d)
            self.assertEqual(path.read_text(),first)
            # Upgrade an earlier generated helper without duplicating dispatch: the one that scanned from a station,
            # and one that differs only in a line.
            station=first[:first.index('static int nl80211_sprd_wdev_cb(')]+(
                'static int nl80211_sprd_ap_scan(const char *ifname, char *buf, int *len)\n{\n\treturn -1;\n}\n\n')+first[first.index('static int nl80211_get_scanlist('):]
            # (with its own dispatch, which knew the interface by its name only)
            dispatch=station.index('\t/* Explicit SC2355 AP backend')
            station=station[:dispatch]+'\t/* Explicit SC2355 AP backend; do not fall back to AP teardown. */\n\tif (nl80211_sprd_scan_device(ifname))\n\t\treturn nl80211_sprd_ap_scan(ifname, buf, len);\n\n'+station[station.index('\t/* WPA supplicant */',dispatch):]
            path.write_text(station)
            patch['apply'](d)
            self.assertEqual(path.read_text(),first)
            path.write_text(first.replace('/phy80211/device/driver/module', '/device/driver/module'))
            patch['apply'](d)
            self.assertEqual(path.read_text(),first)
            # another function among the helpers is not this patch's own work: refused
            path.write_text(first.replace('static int nl80211_sprd_scan_device(', 'static int other(void) { return 0; }\nstatic int nl80211_sprd_scan_device(', 1).replace(
                '/phy80211/device/driver/module', '/device/driver/module'))
            self.assertRaises(ValueError,patch['apply'],d)
            # a newer iwinfo limits the list: the helper has to set that limit first, or it returns no network at all
            limited=original.replace('\tint len;\n','\tint len;\n\tint max;\n',1)
            self.assertNotEqual(limited,original)
            path.write_text(limited)
            self.assertRaises(ValueError,patch['apply'],d)
            self.assertEqual(path.read_text(),limited)
            self.assertIn('mode == IWINFO_OPMODE_MASTER',first)
            self.assertIn('return nl80211_sprd_ap_scan(res, buf, len);',first)
            self.assertEqual(first.count('Explicit SC2355 AP backend'),1)
            helper=patch['HELPERS']
            self.assertNotIn('iwinfo_ifdown(ifname)',helper)
            self.assertNotIn('nl80211_hostapd_hup',helper)
            # the AP's clients lose their uplink to a scan that the AP or a station interface starts
            self.assertNotIn('NL80211_IFTYPE_STATION',helper)
            self.assertIn('NL80211_IFTYPE_P2P_DEVICE',helper)
            self.assertIn('NL80211_ATTR_SOCKET_OWNER',helper)

    @unittest.skipUnless(shutil.which('cc'),'Requires a native C compiler')
    def test_owned_interface_and_failure_paths(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'test.c';exe=Path(d)/'test'
            source.write_text(patch['SCANLIST']+HEAD+patch['HELPERS']+CASES)
            subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
                            str(source),'-o',str(exe)],check=True)
            subprocess.run([str(exe)],check=True)


# wifi-scripts' iwinfo.uc where the patch changes it, as the release has it; the results are counted instead of parsed
COMMAND = """'use strict';

import * as nl80211 from 'nl80211';
import * as libubus from 'ubus';
import { readfile, stat } from "fs";

let wifi_devices = json(readfile('/usr/share/wifi_devices.json'));
let ubus = libubus.connect();
let interfaces;
export let ifaces = {};

export function update() {
	interfaces = nl80211.request(nl80211.const.NL80211_CMD_GET_INTERFACE, nl80211.const.NLM_F_DUMP);

	ifaces = {};
	for (let k, v in interfaces) {
		let iface = ifaces[v.ifname] = v;

		iface.mode = 'Master';
	}
};

function scan_extension(ext, cell) {
};

export function scan(dev) {
	const rsn_cipher = [ 'NONE', 'WEP-40', 'TKIP', 'WRAP', 'CCMP', 'WEP-104', 'AES-OCB', 'CKIP', 'GCMP', 'GCMP-256', 'CCMP-256' ];
	const SCAN_FLAG_AP = (1<<2);

	let params = {
		dev,
		scan_flags: SCAN_FLAG_AP,
		scan_ssids: [ '' ],
	};

	let res = nl80211.request(nl80211.const.NL80211_CMD_TRIGGER_SCAN, 0, params);
	if (res === false) {
		printf("Unable to trigger scan: " + nl80211.error() + "\\n");
		exit(1);
	}

	res = nl80211.waitfor([
		nl80211.const.NL80211_CMD_NEW_SCAN_RESULTS,
		nl80211.const.NL80211_CMD_SCAN_ABORTED
	], 5000);

	if (!res) {
		printf("Netlink error while awaiting scan results: " + nl80211.error() + "\\n");
		exit(1);
	} else if (res.cmd == nl80211.const.NL80211_CMD_SCAN_ABORTED) {
		printf("Scan aborted by kernel\\n");
		exit(1);
	}

	let scan = nl80211.request(nl80211.const.NL80211_CMD_GET_SCAN, nl80211.const.NLM_F_DUMP, { dev });
	return length(scan);
};
"""
# what the two modules are asked, in order; UBUS answers rpcd's scan (null: no such object)
NL80211 = """'use strict';
let last;
export const NLM_F_DUMP = 768;
const c = { NL80211_CMD_TRIGGER_SCAN: 'trigger', NL80211_CMD_GET_SCAN: 'get', NL80211_CMD_GET_INTERFACE: 'interfaces', NL80211_CMD_NEW_SCAN_RESULTS: 'results', NL80211_CMD_SCAN_ABORTED: 'aborted', NLM_F_DUMP };
export { c as 'const' };
export function error() { return 'nl80211 error'; };
export function request(cmd, flags, params) { if (cmd == 'interfaces') return [ { wdev: 3, iftype: 10 }, { ifname: 'wlan0', iftype: 3 } ]; printf("%s %s\\n", cmd, params.dev); return cmd == 'get' ? [ 1, 2, 3 ] : null; };
export function waitfor(list, timeout) { printf("wait\\n"); return { cmd: 'results' }; };
"""
UBUS = """'use strict';
export function connect() { return { error: () => 'Not found', call: function(o, m, a) { printf("ubus %s %s %J\\n", o, m, a); return ANSWER; } }; };
"""


@unittest.skipUnless(shutil.which('patch'), 'requires GNU patch')
class Command(unittest.TestCase):
    PATCH = TOP / 'openwrt/patches/wifi-scripts-ap-scan.patch'

    def patched(self, d):
        path = Path(d) / 'usr/share/ucode/iwinfo.uc'
        path.parent.mkdir(parents=True)
        path.write_text(COMMAND, encoding='utf-8', newline='\n')
        # (the hunks' line numbers are the whole file's: they apply at an offset here)
        r = subprocess.run(['patch', '--batch', '--fuzz=0', '--no-backup-if-mismatch', '-p1', '-d', str(d), '-i', str(self.PATCH)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return path

    def test_patch_applies_and_the_build_uses_it(self):
        with tempfile.TemporaryDirectory() as d:
            text = self.patched(d).read_text(encoding='utf-8')
        self.assertEqual(text.count('NL80211_CMD_TRIGGER_SCAN'), 1)
        build = (TOP / 'openwrt/build-rootfs.sh').read_text(encoding='utf-8')
        self.assertIn('-v "$TOP/openwrt/patches/wifi-scripts-ap-scan.patch":/in/wifi-scripts-ap-scan.patch:ro', build)
        apply = 'patch --batch --fuzz=0 -d $R -p1 -i /in/wifi-scripts-ap-scan.patch'
        self.assertLess(build.index('cp -a /in/overlay/. $R/'), build.index(apply))
        self.assertLess(build.index(apply), build.index('cd $R && tar -czf'))
        marker = re.search(r'grep -q "(if \(sprd_ap[^"]*)" \$R/usr/share/ucode/iwinfo.uc \|\|', build)[1]
        self.assertEqual(text.count(marker), 1)

    @unittest.skipUnless(ucode(), 'requires ucode')
    def test_only_the_chips_own_access_point_goes_through_rpcd(self):
        with tempfile.TemporaryDirectory() as d:
            path, lib = self.patched(d), Path(d) / 'lib'
            net = Path(d) / 'net'
            for dev, driver in (('wlan0', 'sprd_wlan_combo'), ('wlan1', 'aic8800_fdrv')):
                (net / dev / 'phy80211/device/driver').mkdir(parents=True)
                (net / dev / 'phy80211/device/driver/module').symlink_to(f'../../../../module/{driver}')
            text = path.read_text(encoding='utf-8')
            self.assertEqual(text.count('/sys/class/net/'), 1)
            lib.mkdir()
            (lib / 'iwinfo_test.uc').write_text(text.replace('/sys/class/net/', str(net) + '/').replace("json(readfile('/usr/share/wifi_devices.json'))", '{}'), encoding='utf-8')
            (lib / 'nl80211.uc').write_text(NL80211, encoding='utf-8')
            direct = lambda dev: [f'trigger {dev}', 'wait', f'get {dev}', '3']
            for dev, mode, answer, want, code in (
                    ('wlan0', 'Master', '{ results: [ {} ] }', ['ubus iwinfo scan { "device": "wlan0" }', 'get wlan0', '3'], 0),
                    # rpcd's answer to a scan that failed: not the networks of an earlier one
                    ('wlan0', 'Master', '{ results: [] }', ['ubus iwinfo scan { "device": "wlan0" }', 'No scan results'], 1),
                    ('wlan0', 'Master', 'null', ['ubus iwinfo scan { "device": "wlan0" }', 'No scan results: Not found'], 1),
                    ('wlan0', 'Client', 'null', direct('wlan0'), 0),      # the station of scan mode scans itself
                    ('wlan1', 'Master', 'null', direct('wlan1'), 0),      # another driver's access point as before
                    # (update() lists the interfaces: the P2P device of a scan that runs is not one of them)
                    ('wlan0', 'update', '{ results: [ {} ] }', ['ubus iwinfo scan { "device": "wlan0" }', 'get wlan0', '3'], 0),
                    ('wlan9', None, 'null', direct('wlan9'), 0)):         # no such interface: nl80211 says so
                with self.subTest(dev=dev, mode=mode, answer=answer):
                    (lib / 'ubus.uc').write_text(UBUS.replace('ANSWER', answer), encoding='utf-8')
                    program = f"import * as i from 'iwinfo_test'; " + (
                        "i.update(); " if mode == 'update' else f"i.ifaces['{dev}'] = {{ mode: '{mode}' }}; " if mode else '') + f"printf('%d\\n', i.scan('{dev}'));"
                    r = subprocess.run(ucode() + ['-L', f'{lib}/*.uc', '-e', program], capture_output=True, text=True, timeout=20)
                    self.assertEqual((r.stdout.splitlines(), r.returncode), (want, code), r.stderr)


if __name__=='__main__':
    unittest.main()
