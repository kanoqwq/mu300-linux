#!/usr/bin/env python3
"""Run inside an isolated test container against its loopback uhttpd only."""
import concurrent.futures
import socket
import ssl
import sys
import time

ADDRESS = ('127.0.0.1', 18080)
TLS = False


def connect(payload):
    sock = socket.create_connection(ADDRESS, timeout=5)
    if TLS:
        sock=ssl._create_unverified_context().wrap_socket(sock, server_hostname='localhost')
    sock.sendall(payload)
    return sock


def request(path='/', body=b'', extra=b''):
    return (b'POST ' if body else b'GET ')+path.encode()+b' HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n'+extra+(b'Content-Length: '+str(len(body)).encode()+b'\r\n' if body else b'')+b'\r\n'+body


def response(sock):
    data = b''
    try:
        while True:
            part = sock.recv(65536)
            if not part:
                return data
            data += part
    except ConnectionResetError:
        return data
    finally:
        sock.close()


def health():
    assert b'http-healthy' in response(connect(request())), 'static HTTP unavailable'


def partial(body=b'{', framing=b'Content-Length: 999\r\n'):
    return connect(b'POST /ubus HTTP/1.1\r\nHost: localhost\r\n'+framing+b'\r\n'+body)


def run(mode):
    global ADDRESS, TLS
    if mode == 'tls':
        ADDRESS=('127.0.0.1',18443);TLS=True
        run('timeouts')
        print('PASS HTTPS partial-body timeouts and normal TLS response',flush=True)
        return
    if mode == 'old':
        sock = partial()
        time.sleep(3.2)
        sock.settimeout(.25)
        try:
            sock.recv(8192)
            raise AssertionError('negative control unexpectedly closed the partial POST')
        except socket.timeout:
            pass
        finally:
            sock.close()
        print('ROUND 1 PASS official build retains partial POST beyond network_timeout=2', flush=True)
        return
    if mode == 'timeouts':
        cases = [(b'', b'Content-Length: 999\r\n'),
                 (b'{', b'Content-Length: 999\r\n'),
                 (b'5\r\nx', b'Transfer-Encoding: chunked\r\n'),
                 (b'0\r\nX-Trailer: incomplete', b'Transfer-Encoding: chunked\r\n')]
        sockets = [partial(body, framing) for body, framing in cases]
        started = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor() as pool:
            replies = list(pool.map(response, sockets))
        elapsed = time.monotonic()-started
        assert 1.2 < elapsed < 4.8, elapsed
        health()
        print(f'ROUND 2 PASS fixed-length/chunked/headers-only/trailer stalls close in {elapsed:.2f}s; HTTP healthy', flush=True)
    elif mode == 'uploads':
        # Total upload lasts longer than network_timeout; progress keeps it alive.
        sock = connect(b'POST /cgi-bin/upload HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Length: 196608\r\n\r\n')
        for _ in range(6):
            sock.sendall(b'x'*32768)
            time.sleep(.6)
        reply = response(sock)
        assert b'196608' in reply, reply
        # A completed request must release the body deadline before CGI runs.
        reply = response(connect(request('/cgi-bin/delayed', b'{}')))
        assert b'delayed-healthy' in reply, reply
        # Fully framed chunked ubus request is processed (possibly JSON error), not stalled.
        reply = response(connect(b'POST /ubus HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n'))
        assert b'HTTP/1.1' in reply, reply
        health()
        print('ROUND 3 PASS progressing upload > timeout, delayed CGI after complete body, complete chunked POST', flush=True)
    elif mode == 'exhaustion':
        # Fill all 32 connection slots, then queue a healthy request behind them.
        for cycle in range(8):
            sockets = [partial() for _ in range(32)]
            healthy = connect(request())
            started = time.monotonic()
            reply = response(healthy)
            assert b'http-healthy' in reply, (cycle, reply)
            assert time.monotonic()-started < 4.8
            for sock in sockets:
                sock.close()
            health()
        print('ROUND 4 PASS 8 full-capacity stalls (256 clients), queued HTTP recovers without restart', flush=True)
    elif mode == 'sse':
        sock = connect(b'GET /ubus/subscribe/fixture.events HTTP/1.1\r\nHost: localhost\r\n\r\n')
        first = sock.recv(8192)
        assert b'200 OK' in first, first
        time.sleep(3.2)
        # The SSE timer/lease is distinct from the 2s body deadline.
        sock.settimeout(.25)
        try:
            assert sock.recv(8192) != b'', 'SSE was closed by body deadline'
        except socket.timeout:
            pass
        finally:
            sock.close()
        health()
        print('ROUND 5 PASS SSE remains connected beyond body deadline; static HTTP available', flush=True)
    else:
        raise ValueError(mode)


if __name__ == '__main__':
    run(sys.argv[1])
