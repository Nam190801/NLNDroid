import base64
import json
import re
import select
import socket
import socketserver
import ssl
import struct
import threading
import time
import urllib.parse
from typing import NamedTuple, Optional


PROXY_MODES = {
    'Không dùng': 'none',
    'HTTP': 'http',
    'SOCKS5': 'socks5',
}
PROXY_MODE_LABELS = {value: label for label, value in PROXY_MODES.items()}


class ProxySpec(NamedTuple):
    scheme: str  # 'http' or 'socks5'
    host: str
    port: int
    username: str = ''
    password: str = ''

    def emulator_url(self):
        host_fmt = f'[{self.host}]' if ':' in self.host else self.host
        if self.username:
            user = urllib.parse.quote(self.username, safe='')
            pwd = urllib.parse.quote(self.password, safe='')
            return f'http://{user}:{pwd}@{host_fmt}:{self.port}'
        return f'http://{host_fmt}:{self.port}'

    def redacted_label(self):
        auth = f'{self.username}@' if self.username else ''
        return f'{self.scheme}://{auth}{self.host}:{self.port}'


def parse_proxy(raw_text, default_scheme='http') -> Optional[ProxySpec]:
    text = (raw_text or '').strip()
    if not text:
        return None
    scheme = default_scheme if default_scheme in ('http', 'socks5') else 'http'

    if '://' in text:
        parsed = urllib.parse.urlparse(text)
        raw_scheme = (parsed.scheme or '').lower()
        if raw_scheme in ('http', 'https'):
            scheme = 'http'
        elif raw_scheme in ('socks5', 'socks5h', 'socks'):
            scheme = 'socks5'
        else:
            raise ValueError('Chỉ hỗ trợ proxy giao thức HTTP hoặc SOCKS5.')
        host = (parsed.hostname or '').strip()
        port = parsed.port
        username = urllib.parse.unquote(parsed.username or '')
        password = urllib.parse.unquote(parsed.password or '')
    elif '@' in text:
        creds, addr = text.rsplit('@', 1)
        if ':' in creds:
            username, password = creds.split(':', 1)
        else:
            username, password = creds, ''
        host, port = _split_host_port(addr)
    else:
        parts = text.split(':', 3)
        if len(parts) == 2:
            host, port = parts[0].strip(), _parse_port(parts[1])
            username, password = '', ''
        elif len(parts) == 4:
            host, port = parts[0].strip(), _parse_port(parts[1])
            username, password = parts[2], parts[3]
        else:
            raise ValueError('Định dạng proxy không hợp lệ. Dùng: ip:port hoặc ip:port:user:pass')

    if not host or any(ch.isspace() for ch in host) or not re.fullmatch(r'[0-9A-Za-z._:-]+', host):
        raise ValueError('Địa chỉ máy chủ proxy không hợp lệ.')
    if port is None or not 1 <= port <= 65535:
        raise ValueError('Cổng proxy phải nằm trong khoảng 1–65535.')
    return ProxySpec(scheme, host, port, username, password)


def _parse_port(raw):
    text = raw.strip()
    if not text.isdigit():
        raise ValueError('Cổng proxy phải là số nguyên (1–65535).')
    port = int(text)
    if not 1 <= port <= 65535:
        raise ValueError('Cổng proxy phải nằm trong khoảng 1–65535.')
    return port


def _split_host_port(addr):
    addr = addr.strip()
    if addr.startswith('[') and ']:' in addr:
        host, port_s = addr[1:].split(']:', 1)
        return host.strip(), _parse_port(port_s)
    if ':' not in addr:
        raise ValueError('Thiếu cổng proxy (:port).')
    host, port_s = addr.rsplit(':', 1)
    return host.strip(), _parse_port(port_s)


def _recv_exact(sock, length):
    buf = bytearray()
    while len(buf) < length:
        chunk = sock.recv(length - len(buf))
        if not chunk:
            raise ConnectionError('Proxy đã đóng kết nối đột ngột.')
        buf.extend(chunk)
    return bytes(buf)


def open_socks5_tunnel(spec: ProxySpec, target_host: str, target_port: int, timeout=15) -> socket.socket:
    sock = socket.create_connection((spec.host, spec.port), timeout=timeout)
    try:
        # Greeting: version 5, auth methods (no-auth, optionally username/password)
        if spec.username:
            sock.sendall(b'\x05\x02\x00\x02')
        else:
            sock.sendall(b'\x05\x01\x00')
        ver, method = _recv_exact(sock, 2)
        if ver != 5:
            raise RuntimeError('Máy chủ không phải SOCKS5 hợp lệ.')
        if method == 0xFF:
            raise RuntimeError('Proxy SOCKS5 từ chối phương thức xác thực.')
        if method == 0x02:
            u = spec.username.encode('utf-8')
            p = spec.password.encode('utf-8')
            if len(u) > 255 or len(p) > 255:
                raise RuntimeError('Tài khoản hoặc mật khẩu proxy quá dài.')
            sock.sendall(bytes([1, len(u)]) + u + bytes([len(p)]) + p)
            auth_ver, auth_status = _recv_exact(sock, 2)
            if auth_ver != 1 or auth_status != 0:
                raise RuntimeError('Sai tài khoản hoặc mật khẩu proxy SOCKS5.')
        elif method != 0x00:
            raise RuntimeError(f'Proxy SOCKS5 yêu cầu phương thức xác thực không hỗ trợ ({method}).')

        # CONNECT request using DOMAINNAME (ATYP=0x03) so DNS resolves remotely on proxy (no DNS leak)
        host_bytes = target_host.encode('idna')
        if len(host_bytes) > 255:
            raise RuntimeError('Tên miền đích quá dài.')
        req = b'\x05\x01\x00\x03' + bytes([len(host_bytes)]) + host_bytes + struct.pack('!H', target_port)
        sock.sendall(req)

        rep_ver, rep_code, _rsv, atyp = _recv_exact(sock, 4)
        if rep_ver != 5 or rep_code != 0:
            raise RuntimeError(f'Proxy SOCKS5 không kết nối được tới {target_host}:{target_port} (mã {rep_code}).')
        if atyp == 1:
            _recv_exact(sock, 4 + 2)
        elif atyp == 3:
            alen = _recv_exact(sock, 1)[0]
            _recv_exact(sock, alen + 2)
        elif atyp == 4:
            _recv_exact(sock, 16 + 2)
        return sock
    except BaseException:
        sock.close()
        raise


def _relay_bidirectional(client_sock, remote_sock):
    sockets = (client_sock, remote_sock)
    try:
        while True:
            readable, _, errored = select.select(sockets, (), sockets, 30)
            if errored or not readable:
                break
            for src in readable:
                dst = remote_sock if src is client_sock else client_sock
                data = src.recv(32768)
                if not data:
                    return
                dst.sendall(data)
    except OSError:
        pass


class _SocksBridgeServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, spec: ProxySpec):
        self.spec = spec
        super().__init__(('127.0.0.1', 0), _BridgeHandler)


class _BridgeHandler(socketserver.BaseRequestHandler):
    def handle(self):
        client = self.request
        client.settimeout(20)
        remote = None
        try:
            header_buf = bytearray()
            while b'\r\n\r\n' not in header_buf:
                chunk = client.recv(4096)
                if not chunk:
                    return
                header_buf.extend(chunk)
                if len(header_buf) > 65536:
                    return
            head_end = header_buf.index(b'\r\n\r\n') + 4
            head_bytes = bytes(header_buf[:head_end])
            extra_body = bytes(header_buf[head_end:])
            lines = head_bytes.decode('latin-1').split('\r\n')
            if not lines or len(lines[0].split(' ')) < 3:
                return
            method, target, version = lines[0].split(' ', 2)

            if method.upper() == 'CONNECT':
                host, port = _split_host_port(target)
                remote = open_socks5_tunnel(self.server.spec, host, port, timeout=15)
                client.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                if extra_body:
                    remote.sendall(extra_body)
            else:
                parsed = urllib.parse.urlparse(target)
                host = parsed.hostname
                port = parsed.port or (443 if parsed.scheme == 'https' else 80)
                if not host:
                    for hdr in lines[1:]:
                        if hdr.lower().startswith('host:'):
                            host_val = hdr.split(':', 1)[1].strip()
                            if ':' in host_val and not host_val.endswith(']'):
                                host, port = _split_host_port(host_val)
                            else:
                                host = host_val.strip('[]')
                            break
                if not host:
                    return
                path = parsed.path or '/'
                if parsed.query:
                    path += '?' + parsed.query
                remote = open_socks5_tunnel(self.server.spec, host, port, timeout=15)
                out_lines = [f'{method} {path} {version}']
                for hdr in lines[1:]:
                    if not hdr:
                        continue
                    low = hdr.lower()
                    if low.startswith('proxy-connection:') or low.startswith('proxy-authorization:'):
                        continue
                    out_lines.append(hdr)
                rebuilt = ('\r\n'.join(out_lines) + '\r\n\r\n').encode('latin-1')
                remote.sendall(rebuilt + extra_body)

            client.settimeout(None)
            remote.settimeout(None)
            _relay_bidirectional(client, remote)
        except Exception:
            try:
                client.sendall(b'HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n')
            except OSError:
                pass
        finally:
            if remote is not None:
                try:
                    remote.close()
                except OSError:
                    pass


class LocalSocksBridge:
    def __init__(self, spec: ProxySpec):
        self.spec = spec
        self._server = None
        self._thread = None

    def start(self) -> str:
        self._server = _SocksBridgeServer(self.spec)
        port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return f'http://127.0.0.1:{port}'

    def stop(self):
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except OSError:
                pass


def _http_get_over_socket(sock, host, path):
    req = (
        f'GET {path} HTTP/1.1\r\n'
        f'Host: {host}\r\n'
        'User-Agent: NLNDroid-ProxyCheck/1.0\r\n'
        'Accept: application/json\r\n'
        'Connection: close\r\n\r\n'
    ).encode('ascii')
    sock.sendall(req)
    chunks = []
    while True:
        part = sock.recv(8192)
        if not part:
            break
        chunks.append(part)
    raw = b''.join(chunks)
    sep = raw.find(b'\r\n\r\n')
    if sep == -1:
        raise RuntimeError('Phản hồi từ proxy không hợp lệ.')
    status_line = raw[:sep].split(b'\r\n', 1)[0].decode('latin-1', 'replace')
    body = raw[sep + 4:].decode('utf-8', 'replace').strip()
    if ' 407 ' in status_line:
        raise RuntimeError('Proxy yêu cầu xác thực (sai user hoặc mật khẩu).')
    if ' 200 ' not in status_line:
        raise RuntimeError(f'Proxy trả về lỗi: {status_line}')
    return body


def _proxy_ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def test_proxy(spec: ProxySpec, timeout=8):
    started = time.monotonic()
    target_host = 'ipwho.is'
    target_path = '/'
    tls_context = _proxy_ssl_context()

    if spec.scheme == 'socks5':
        raw_sock = open_socks5_tunnel(spec, target_host, 443, timeout=timeout)
        try:
            raw_sock.settimeout(timeout)
            with tls_context.wrap_socket(raw_sock, server_hostname=target_host) as tls_sock:
                tls_sock.settimeout(timeout)
                body = _http_get_over_socket(tls_sock, target_host, target_path)
        finally:
            raw_sock.close()
    else:
        raw_sock = socket.create_connection((spec.host, spec.port), timeout=timeout)
        try:
            raw_sock.settimeout(timeout)
            auth_header = ''
            if spec.username:
                token = base64.b64encode(f'{spec.username}:{spec.password}'.encode('utf-8')).decode('ascii')
                auth_header = f'Proxy-Authorization: Basic {token}\r\n'
            connect_req = (
                f'CONNECT {target_host}:443 HTTP/1.1\r\n'
                f'Host: {target_host}:443\r\n'
                f'{auth_header}'
                'User-Agent: NLNDroid-ProxyCheck/1.0\r\n'
                'Proxy-Connection: close\r\n\r\n'
            ).encode('ascii')
            raw_sock.sendall(connect_req)
            resp_buf = bytearray()
            while b'\r\n\r\n' not in resp_buf:
                part = raw_sock.recv(4096)
                if not part:
                    break
                resp_buf.extend(part)
                if len(resp_buf) > 16384:
                    raise RuntimeError('Phản hồi CONNECT từ proxy quá dài.')
            sep = resp_buf.find(b'\r\n\r\n')
            if sep == -1:
                raise RuntimeError('Không nhận được phản hồi CONNECT hợp lệ từ proxy.')
            status_line = bytes(resp_buf[:sep]).split(b'\r\n', 1)[0].decode('latin-1', 'replace')
            if ' 407 ' in status_line:
                raise RuntimeError('Proxy HTTP báo sai tài khoản hoặc mật khẩu (407).')
            if ' 200 ' not in status_line:
                raise RuntimeError(f'Proxy HTTP từ chối kết nối HTTPS: {status_line}')
            with tls_context.wrap_socket(raw_sock, server_hostname=target_host) as tls_sock:
                tls_sock.settimeout(timeout)
                body = _http_get_over_socket(tls_sock, target_host, target_path)
        finally:
            raw_sock.close()

    latency_ms = max(1, int(round((time.monotonic() - started) * 1000)))
    # Handle chunked transfer encoding if present
    json_start = body.find('{')
    json_end = body.rfind('}')
    if json_start == -1 or json_end == -1:
        raise RuntimeError('Proxy đã kết nối nhưng không đọc được IP đầu ra.')
    data = json.loads(body[json_start:json_end + 1])
    ip = str(data.get('ip') or data.get('query') or '').strip()
    country = str(data.get('country_code') or data.get('countryCode') or '').strip()
    conn = data.get('connection') if isinstance(data.get('connection'), dict) else {}
    isp = str(conn.get('isp') or data.get('isp') or '').strip()
    return {'ip': ip, 'country': country, 'isp': isp, 'latency_ms': latency_ms}
