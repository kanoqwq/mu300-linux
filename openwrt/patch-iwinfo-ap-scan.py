#!/usr/bin/env python3
"""Scan from a private P2P device while SC2355 is an AP; preserve the AP and its clients.

Applies to OpenWrt iwinfo f5dd57a8 (GPL-2.0). Its generic MASTER fast path
requests ACS from SC2355 firmware, not discovery of nearby BSSes.
"""
from pathlib import Path
import re

HELPERS = r'''
/* MU300: AP firmware scans return ACS, so use an owned discovery context. */
#include <poll.h>
#include <time.h>

static int nl80211_sprd_scan_device(const char *ifname)
{
	char path[PATH_MAX], target[PATH_MAX];
	ssize_t size;
	char *module;

	if (strlen(ifname) >= IFNAMSIZ || strchr(ifname, '/'))
		return 0;
	/* The netdev parent is a misc device; the PHY owns the platform driver. */
	snprintf(path, sizeof(path), "/sys/class/net/%s/phy80211/device/driver/module", ifname);
	size = readlink(path, target, sizeof(target) - 1);
	if (size < 0)
		return 0;
	target[size] = 0;
	module = strrchr(target, '/');
	return module && !strcmp(module + 1, "sprd_wlan_combo");
}

static int nl80211_sprd_wdev_cb(struct nl_msg *msg, void *arg)
{
	struct nlattr **attr = nl80211_parse(msg);

	if (attr[NL80211_ATTR_WDEV])
		*(uint64_t *)arg = nla_get_u64(attr[NL80211_ATTR_WDEV]);
	return NL_SKIP;
}

static int nl80211_sprd_wdev_request(uint64_t wdev, int cmd, int flags,
                                     int (*cb_func)(struct nl_msg *, void *),
                                     void *cb_arg)
{
	struct nl80211_msg_conveyor *req = nl80211_new(nls->nl80211, cmd, flags);

	if (!req)
		return -ENOMEM;
	NLA_PUT_U64(req->msg, NL80211_ATTR_WDEV, wdev);
	return nl80211_send(req, cb_func, cb_arg);

nla_put_failure:
	nl80211_free(req);
	return -ENOMEM;
}

/* The end of one wdev's scan, on a socket of its own that joins before the scan
 * starts: a scan that fails at once is not missed, and an event that overtakes
 * an acknowledgement on the request socket would be dropped there. */
struct nl80211_sprd_event {
	struct nl_sock *sock;
	struct nl_cb *cb;
	uint64_t wdev;
	int cmd;
};

static int nl80211_sprd_event_cb(struct nl_msg *msg, void *arg)
{
	struct nl80211_sprd_event *ev = arg;
	struct genlmsghdr *gnlh = nlmsg_data(nlmsg_hdr(msg));
	struct nlattr **attr = nl80211_parse(msg);

	if ((gnlh->cmd == NL80211_CMD_NEW_SCAN_RESULTS ||
	     gnlh->cmd == NL80211_CMD_SCAN_ABORTED) &&
	    attr[NL80211_ATTR_WDEV] &&
	    nla_get_u64(attr[NL80211_ATTR_WDEV]) == ev->wdev)
		ev->cmd = gnlh->cmd;
	return NL_SKIP;
}

static void nl80211_sprd_event_close(struct nl80211_sprd_event *ev)
{
	if (ev->cb)
		nl_cb_put(ev->cb);
	if (ev->sock)
		nl_socket_free(ev->sock);
}

static int nl80211_sprd_event_open(struct nl80211_sprd_event *ev, uint64_t wdev)
{
	struct nl80211_group_conveyor group = { .name = "scan", .id = -ENOENT };
	struct nl80211_msg_conveyor *req = nl80211_ctl(CTRL_CMD_GETFAMILY, 0);

	if (!req)
		return -1;
	NLA_PUT_STRING(req->msg, CTRL_ATTR_FAMILY_NAME, "nl80211");
	if (nl80211_send(req, nl80211_subscribe_cb, &group) || group.id < 0)
		return -1;
	ev->wdev = wdev;
	ev->sock = nl_socket_alloc();
	ev->cb = nl_cb_alloc(NL_CB_DEFAULT);
	if (!ev->sock || !ev->cb || genl_connect(ev->sock) ||
	    nl_socket_set_nonblocking(ev->sock) ||
	    nl_socket_add_membership(ev->sock, group.id))
		return -1;
	nl_cb_set(ev->cb, NL_CB_SEQ_CHECK, NL_CB_CUSTOM, nl80211_wait_seq_check, NULL);
	nl_cb_set(ev->cb, NL_CB_VALID, NL_CB_CUSTOM, nl80211_sprd_event_cb, ev);
	return 0;

nla_put_failure:
	nl80211_free(req);
	return -1;
}

/* The driver ends a scan the firmware does not answer after 8 seconds. */
static int nl80211_sprd_event_wait(struct nl80211_sprd_event *ev)
{
	struct pollfd pfd = { .fd = nl_socket_get_fd(ev->sock), .events = POLLIN };
	struct timespec start, now;
	int left;

	clock_gettime(CLOCK_MONOTONIC, &start);
	while (!ev->cmd)
	{
		clock_gettime(CLOCK_MONOTONIC, &now);
		left = 10000 - (int)(now.tv_sec - start.tv_sec) * 1000 -
		       (int)((now.tv_nsec - start.tv_nsec) / 1000000);
		if (left <= 0)
			return -1;
		if (poll(&pfd, 1, left) > 0)
			nl_recvmsgs(ev->sock, ev->cb);
	}
	return ev->cmd == NL80211_CMD_NEW_SCAN_RESULTS ? 0 : -1;
}

/* A scan that the AP itself or a station interface beside it starts leaves the
 * AP's clients without an uplink: the firmware goes on acknowledging their data
 * and hands none of it to the host until they associate again. A P2P device
 * beside an AP is a combination the driver declares, and its scan leaves them
 * alone. It has no netdev, so every request names the wdev. */
static int nl80211_sprd_ap_scan(const char *ifname, char *buf, int *len)
{
	struct nl80211_scanlist sl = { .e = (struct iwinfo_scanlist_entry *)buf };
	struct nl80211_sprd_event ev = { 0 };
	struct nl80211_msg_conveyor *req;
	char name[IFNAMSIZ];
	uint64_t wdev = 0;
	int rv = -1;

	*len = 0;
	snprintf(name, sizeof(name), "m3s%08x", (unsigned int)getpid());
	req = nl80211_msg(ifname, NL80211_CMD_NEW_INTERFACE, 0);
	if (!req)
		return -1;
	NLA_PUT_STRING(req->msg, NL80211_ATTR_IFNAME, name);
	NLA_PUT_U32(req->msg, NL80211_ATTR_IFTYPE, NL80211_IFTYPE_P2P_DEVICE);
	/* Kernel deletes the interface too if the caller dies during a scan. */
	NLA_PUT_FLAG(req->msg, NL80211_ATTR_SOCKET_OWNER);
	if (nl80211_send(req, nl80211_sprd_wdev_cb, &wdev) || !wdev)
		return -1;
	/* One P2P device runs at a time: the driver refuses to start a second. */
	if (!nl80211_sprd_event_open(&ev, wdev) &&
	    !nl80211_sprd_wdev_request(wdev, NL80211_CMD_START_P2P_DEVICE, 0, NULL, NULL))
	{
		if (!nl80211_sprd_wdev_request(wdev, NL80211_CMD_TRIGGER_SCAN, 0, NULL, NULL) &&
		    !nl80211_sprd_event_wait(&ev) &&
		    !nl80211_sprd_wdev_request(wdev, NL80211_CMD_GET_SCAN, NLM_F_DUMP,
		                               nl80211_get_scanlist_cb, &sl))
		{
			*len = sl.len * sizeof(struct iwinfo_scanlist_entry);
			rv = 0;
		}
		nl80211_sprd_wdev_request(wdev, NL80211_CMD_STOP_P2P_DEVICE, 0, NULL, NULL);
	}
	nl80211_sprd_event_close(&ev);
	nl80211_sprd_wdev_request(wdev, NL80211_CMD_DEL_INTERFACE, 0, NULL, NULL);
	return rv;

nla_put_failure:
	nl80211_free(req);
	return -1;
}

'''


# What the helper fills in for the results. iwinfo b6c917f9 adds a limit, and one left at 0 drops every network.
SCANLIST = 'struct nl80211_scanlist {\n\tstruct iwinfo_scanlist_entry *e;\n\tint len;\n};'


def apply(root):
    path = Path(root)/'iwinfo_nl80211.c'
    source = path.read_text()
    if HELPERS in source:
        return
    if source.count(SCANLIST) != 1:
        raise ValueError('Unexpected pinned iwinfo scan list: adapt nl80211_sprd_ap_scan() to it')
    anchor = 'static int nl80211_get_scanlist(const char *ifname, char *buf, int *len)'
    marker = '/* MU300: AP firmware scans return ACS, so use an owned discovery context. */'
    if marker in source:
        first = source.index(marker)
        last = source.index(anchor, first)
        # (the reused build directory: whatever an earlier version of this file put there, and nothing else)
        functions = re.findall(r'^static [^(=;{]*?(\w+)\(', source[first:last], re.M)
        if source.count(marker) != 1 or not functions or not all(name.startswith('nl80211_sprd_') for name in functions):
            raise ValueError('Unexpected previously generated AP scan helpers')
        source = source[:first].removesuffix('\n') + source[last:]
    begin = source.index(anchor)
    end = source.index('\nstatic int nl80211_get_freqlist_cb(', begin)
    body = source[begin:end]
    old, dispatch = '\t/* WPA supplicant */', '\t/* Explicit SC2355 AP backend'
    if dispatch in body:
        body = body[:body.index(dispatch)] + body[body.index(old):]
    new = dispatch + '''; do not fall back to AP teardown. The
\t * caller may name the PHY or its section instead of the interface. */
\tres = if_nametoindex(ifname) ? (char *)ifname : nl80211_phy2ifname(ifname);
\tif (res && !nl80211_get_mode(res, &mode) && mode == IWINFO_OPMODE_MASTER &&
\t    nl80211_sprd_scan_device(res))
\t\treturn nl80211_sprd_ap_scan(res, buf, len);

''' + old
    if body.count(old) != 1 or source.count(anchor) != 1:
        raise ValueError('Unexpected pinned iwinfo scan implementation')
    body = body.replace(old, new, 1)
    path.write_text(source[:begin] + HELPERS + body + source[end:])


if __name__ == '__main__':
    import sys
    apply(sys.argv[1])
