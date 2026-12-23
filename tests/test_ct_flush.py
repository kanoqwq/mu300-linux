"""Exercise ct-flush ctnetlink framing, address matching, and error handling offline."""
import errno
import importlib.machinery
import importlib.util
import ipaddress
import socket
import struct
import unittest

from helpers import TOP

CT_FLUSH = TOP / 'openwrt/overlay/opt/mu300/bin/ct-flush'
NLA_F_NESTED = 0x8000


def load_ct_flush():
    loader = importlib.machinery.SourceFileLoader('ct_flush_mod', str(CT_FLUSH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def nla(attr_type, payload, nested=False):
    raw_type = attr_type | (NLA_F_NESTED if nested else 0)
    length = 4 + len(payload)
    pad = ((length + 3) & ~3) - length
    return struct.pack('=HH', length, raw_type) + payload + b'\0' * pad


def ct_tuple(mod, family, src, dst, sport=41641, dport=40942, proto=17):
    src_b = ipaddress.ip_address(src).packed
    dst_b = ipaddress.ip_address(dst).packed
    if family == socket.AF_INET:
        ip_attr = nla(mod.CTA_TUPLE_IP,
                      nla(mod.CTA_IP_V4_SRC, src_b) + nla(mod.CTA_IP_V4_DST, dst_b),
                      nested=True)
    else:
        ip_attr = nla(mod.CTA_TUPLE_IP,
                      nla(mod.CTA_IP_V6_SRC, src_b) + nla(mod.CTA_IP_V6_DST, dst_b),
                      nested=True)
    proto_attr = nla(2, nla(1, struct.pack('!B', proto)) + nla(2, struct.pack('!H', sport)) +
                     nla(3, struct.pack('!H', dport)), nested=True)
    return ip_attr + proto_attr


def ct_entry_msg(mod, seq, family, orig, reply, ct_id=None, zone=None):
    attrs = (nla(mod.CTA_TUPLE_ORIG, ct_tuple(mod, family, *orig), nested=True) +
             nla(mod.CTA_TUPLE_REPLY, ct_tuple(mod, family, *reply), nested=True))
    if zone is not None:
        attrs += nla(mod.CTA_ZONE, struct.pack('!H', zone))
    if ct_id is not None:
        attrs += nla(mod.CTA_ID, struct.pack('!I', ct_id))
    body = struct.pack('=BBH', family, mod.NFNETLINK_V0, 0) + attrs
    return mod.build_msg(mod.CT_GET_TYPE, 0x0002, seq, body)


class FakeNetlinkSocket:
    def __init__(self, mod, dump_by_family, delete_errors=None):
        self.mod = mod
        self.dump_by_family = dump_by_family
        self.delete_errors = list(delete_errors or [])
        self.sent = []
        self.queue = []
        self.closed = False
        self.bound = None
        self.timeout = None

    def setsockopt(self, level, opt, val):
        pass

    def settimeout(self, timeout):
        self.timeout = timeout

    def bind(self, addr):
        self.bound = addr

    def sendto(self, data, addr):
        self.sent.append((data, addr))
        length, msg_type, flags, seq, pid = struct.unpack_from('=IHHII', data, 0)
        body = data[16:length]
        family = body[0]
        if msg_type == self.mod.CT_GET_TYPE:
            entries = self.dump_by_family.get(family, [])
            chunks = [ct_entry_msg(self.mod, seq, family, *e) for e in entries]
            chunks.append(self.mod.build_msg(self.mod.NLMSG_DONE, 0, seq, struct.pack('=i', 0)))
            self.queue.append(b''.join(chunks))
        elif msg_type == self.mod.CT_DEL_TYPE:
            err = self.delete_errors.pop(0) if self.delete_errors else 0
            self.queue.append(self.mod.build_msg(self.mod.NLMSG_ERROR, 0, seq, struct.pack('=i', -err)))
        return len(data)

    def recv(self, size):
        return self.queue.pop(0) if self.queue else b''

    def close(self):
        self.closed = True


class CtFlushTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_ct_flush()

    def test_parse_targets_strips_prefix_and_rejects_invalid(self):
        targets = self.mod.parse_targets(['10.3.58.4/8', '2408:8459:d010:6b::1/64', '10.3.58.4'])
        self.assertEqual(targets[socket.AF_INET], {ipaddress.IPv4Address('10.3.58.4').packed})
        self.assertEqual(targets[socket.AF_INET6], {ipaddress.IPv6Address('2408:8459:d010:6b::1').packed})
        for bad in ('', 'not-an-ip', '999.1.2.3'):
            with self.assertRaises(ValueError):
                self.mod.parse_targets([bad])

    def test_flushes_both_local_and_nat_entries_leaving_unrelated_flows_intact(self):
        v4_entries = [
            # Local router socket (Tailscale on old WAN IPv4)
            (('10.3.58.4', '112.97.193.64', 41641, 41429, 17),
             ('112.97.193.64', '10.3.58.4', 41429, 41641, 17), 101, 0),
            # NAT/MASQUERADE LAN client flow whose reply dst is the old WAN IPv4
            (('192.168.77.200', '1.1.1.1', 51234, 443, 17),
             ('1.1.1.1', '10.3.58.4', 443, 51234, 17), 102, None),
            # Active flow on replacement WAN IPv4 (must stay untouched)
            (('10.3.58.9', '1.1.1.1', 41641, 3478, 17),
             ('1.1.1.1', '10.3.58.9', 3478, 41641, 17), 103, None),
        ]
        v6_entries = [
            # Local router IPv6 UDP flow on departed prefix
            (('2408:8459:d010:6b:200:ff:fe00:0', '2408:8459:d071:772::1', 41641, 41658, 17),
             ('2408:8459:d071:772::1', '2408:8459:d010:6b:200:ff:fe00:0', 41658, 41641, 17), 201, None),
            # NAT66 LAN client flow whose reply dst is the departed WAN IPv6
            (('2408:8459:d010:6b::cafe', '2606:4700::1111', 50000, 443, 17),
             ('2606:4700::1111', '2408:8459:d010:6b:200:ff:fe00:0', 443, 50000, 17), 202, 7),
            # Unrelated active IPv6 flow on new prefix (must stay untouched)
            (('2408:8459:d099:1::2', '2606:4700::1111', 41641, 3478, 17),
             ('2606:4700::1111', '2408:8459:d099:1::2', 3478, 41641, 17), 203, None),
        ]
        fake = FakeNetlinkSocket(self.mod, {socket.AF_INET: v4_entries, socket.AF_INET6: v6_entries})
        targets = self.mod.parse_targets(['10.3.58.4', '2408:8459:d010:6b:200:ff:fe00:0/64'])
        deleted = self.mod.flush_addresses(targets, sock_factory=lambda: fake)
        self.assertEqual(deleted, 4)
        self.assertTrue(fake.closed)
        self.assertEqual(fake.bound, (0, 0))
        dels = [data for data, _ in fake.sent if struct.unpack_from('=H', data, 4)[0] == self.mod.CT_DEL_TYPE]
        self.assertEqual(len(dels), 4)
        ids = []
        zones = []
        for pkt in dels:
            for attr_type, payload, _ in self.mod.iter_attrs(pkt[20:]):
                if attr_type == self.mod.CTA_ID:
                    ids.append(struct.unpack('!I', payload)[0])
                elif attr_type == self.mod.CTA_ZONE:
                    zones.append(struct.unpack('!H', payload)[0])
        self.assertEqual(ids, [101, 102, 201, 202])
        self.assertEqual(zones, [0, 7])

    def test_enoent_during_delete_is_ignored_and_real_errors_raise(self):
        v4_entries = [
            (('10.0.0.1', '1.1.1.1', 41641, 3478, 17),
             ('1.1.1.1', '10.0.0.1', 3478, 41641, 17), 1, None),
            (('10.0.0.1', '8.8.8.8', 41641, 3478, 17),
             ('8.8.8.8', '10.0.0.1', 3478, 41641, 17), 2, None),
        ]
        fake = FakeNetlinkSocket(self.mod, {socket.AF_INET: v4_entries}, delete_errors=[errno.ENOENT, 0])
        deleted = self.mod.flush_addresses(self.mod.parse_targets(['10.0.0.1']), sock_factory=lambda: fake)
        self.assertEqual(deleted, 1)

        fake_err = FakeNetlinkSocket(self.mod, {socket.AF_INET: v4_entries}, delete_errors=[errno.EPERM])
        with self.assertRaises(OSError) as ctx:
            self.mod.flush_addresses(self.mod.parse_targets(['10.0.0.1']), sock_factory=lambda: fake_err)
        self.assertEqual(ctx.exception.errno, errno.EPERM)

    def test_build_and_packaging_stage_ct_flush(self):
        build = (TOP / 'openwrt/build-rootfs.sh').read_text()
        self.assertIn('$R/opt/mu300/bin/ct-flush', build)
        tf = (TOP / 'tools/build-openwrt-tf-magisk.sh').read_text()
        self.assertIn('./opt/mu300/bin/ct-flush', tf)


if __name__ == '__main__':
    unittest.main()
