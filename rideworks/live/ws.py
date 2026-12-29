"""Minimal RFC6455 WebSocket client built on the standard library only.

RideWorks deliberately avoids adding a WebSocket runtime dependency: the HUD
must install on a plain Windows Python with no third-party packages. This module
implements only the client-side subset Sauce for Zwift uses:

* the opening HTTP/1.1 handshake with ``Sec-WebSocket-Accept`` verification;
* text, binary, ping, pong and close frames;
* client-to-server masking;
* **fragmented message reassembly**, because Sauce writes each event as three
  frames (``fin=false``, ``fin=false``, ``fin=true``) to reuse a precomputed
  JSON wrapper.

``permessage-deflate`` is intentionally *not* offered, so Sauce never compresses
and no zlib extension is needed.

The framing functions operate on a buffered reader, so they are unit-testable
against an in-memory stream without a socket.
"""

import base64
import hashlib
import os
import socket
import struct

GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA
MAX_PAYLOAD = 8 * 1024 * 1024


class ProtocolError(Exception):
    """The peer violated the WebSocket protocol or the handshake failed."""


class ConnectionClosed(Exception):
    """The peer closed the connection cleanly."""


def accept_key(key):
    """Return the ``Sec-WebSocket-Accept`` value for a client key."""
    if not isinstance(key, str):
        raise ProtocolError('WebSocket key must be text')
    digest = hashlib.sha1((key + GUID).encode('ascii')).digest()
    return base64.b64encode(digest).decode('ascii')


def _mask(payload, key):
    return bytes(byte ^ key[index % 4] for index, byte in enumerate(payload))


def encode_frame(opcode, payload=b'', *, mask=True, fin=True):
    """Encode one frame. Client frames are masked; server frames are not."""
    if not isinstance(payload, (bytes, bytearray)):
        raise ProtocolError('Payload must be bytes')
    payload = bytes(payload)
    first = (0x80 if fin else 0x00) | (opcode & 0x0F)
    length = len(payload)
    mask_bit = 0x80 if mask else 0x00
    if length < 126:
        header = struct.pack('!BB', first, mask_bit | length)
    elif length < 65536:
        header = struct.pack('!BBH', first, mask_bit | 126, length)
    else:
        header = struct.pack('!BBQ', first, mask_bit | 127, length)
    if not mask:
        return header + payload
    key = os.urandom(4)
    return header + key + _mask(payload, key)


def _read_exactly(stream, count):
    chunks = bytearray()
    while len(chunks) < count:
        block = stream.read(count - len(chunks))
        if not block:
            raise ConnectionClosed('WebSocket connection ended')
        chunks.extend(block)
    return bytes(chunks)


def read_frame(stream):
    """Read one frame. Returns ``(fin, opcode, payload_bytes)``.

    Server-to-client frames must be unmasked; a masked frame is a protocol
    error. Control frames must not be fragmented and must be short.
    """
    header = _read_exactly(stream, 2)
    first, second = header[0], header[1]
    fin = bool(first & 0x80)
    if first & 0x70:
        raise ProtocolError('Reserved WebSocket bits set')
    opcode = first & 0x0F
    masked = bool(second & 0x80)
    length = second & 0x7F
    if length == 126:
        length = struct.unpack('!H', _read_exactly(stream, 2))[0]
    elif length == 127:
        length = struct.unpack('!Q', _read_exactly(stream, 8))[0]
    if length > MAX_PAYLOAD:
        raise ProtocolError('WebSocket frame exceeds the accepted size')
    if masked:
        raise ProtocolError('Server frames must not be masked')
    if opcode >= OP_CLOSE and (not fin or length > 125):
        raise ProtocolError('Invalid control frame')
    payload = _read_exactly(stream, length) if length else b''
    return fin, opcode, payload


class Fragments:
    """Reassemble a message from consecutive frames."""

    def __init__(self):
        self._opcode = None
        self._buffer = bytearray()

    def feed(self, fin, opcode, payload):
        """Return the complete message bytes, or ``None`` while incomplete.

        Raises :class:`ProtocolError` for an unexpected continuation.
        """
        if opcode == OP_CONT:
            if self._opcode is None:
                raise ProtocolError('Continuation frame without a start')
            self._buffer.extend(payload)
        else:
            if self._opcode is not None:
                raise ProtocolError('New data frame before the previous message finished')
            self._opcode = opcode
            self._buffer = bytearray(payload)
        if not fin:
            return None
        message = bytes(self._buffer)
        opcode, self._opcode = self._opcode, None
        self._buffer = bytearray()
        return opcode, message


def handshake(sock, host, path):
    """Perform the client handshake on a connected socket."""
    key = base64.b64encode(os.urandom(16)).decode('ascii')
    request = (
        f'GET {path} HTTP/1.1\r\n'
        f'Host: {host}\r\n'
        'Upgrade: websocket\r\n'
        'Connection: Upgrade\r\n'
        f'Sec-WebSocket-Key: {key}\r\n'
        'Sec-WebSocket-Version: 13\r\n'
        '\r\n'
    )
    sock.sendall(request.encode('ascii'))
    stream = sock.makefile('rb')
    status = stream.readline()
    if not status.startswith(b'HTTP/1.1 101'):
        raise ProtocolError(f'WebSocket upgrade rejected: {status.decode("latin-1").strip()!r}')
    headers = {}
    while True:
        line = stream.readline()
        if line in (b'\r\n', b'\n', b''):
            break
        name, _, value = line.decode('latin-1').partition(':')
        headers[name.strip().lower()] = value.strip()
    if headers.get('upgrade', '').lower() != 'websocket':
        raise ProtocolError('Missing WebSocket upgrade confirmation')
    if headers.get('sec-websocket-accept') != accept_key(key):
        raise ProtocolError('Invalid WebSocket accept key')
    if 'sec-websocket-extensions' in headers:
        raise ProtocolError('Unexpected negotiated WebSocket extension')
    return stream


class Connection:
    """A blocking WebSocket connection with reassembled text messages."""

    def __init__(self, url, *, timeout=10.0, header=None):
        self.url = url
        self.timeout = timeout
        self._sock = None
        self._stream = None
        self._fragments = Fragments()
        self._closed = False
        self._header = header
        self._connect()

    def _connect(self):
        from urllib.parse import urlsplit
        parts = urlsplit(self.url)
        if parts.scheme not in ('ws', 'wss'):
            raise ProtocolError('WebSocket URL must use ws:// or wss://')
        if parts.scheme == 'wss':
            raise ProtocolError('wss:// needs TLS, which this client does not provide; use Sauce HTTPS only if TLS is configured')
        host, port = parts.hostname, parts.port or 80
        if not host:
            raise ProtocolError('WebSocket URL needs a host')
        path = parts.path or '/'
        if parts.query:
            path += '?' + parts.query
        self._sock = socket.create_connection((host, port), timeout=self.timeout)
        self._sock.settimeout(self.timeout)
        self._stream = handshake(self._sock, f'{host}:{port}' if port != 80 else host, path)

    def send_text(self, text):
        if self._closed:
            raise ConnectionClosed('WebSocket is closed')
        if self._header is not None:
            raise ProtocolError('Client headers beyond the handshake are not supported')
        self._sock.sendall(encode_frame(OP_TEXT, text.encode('utf-8')))

    def recv(self):
        """Return the next text message, or handle control frames internally."""
        while True:
            fin, opcode, payload = read_frame(self._stream)
            if opcode in (OP_PING, OP_PONG, OP_CLOSE):
                if opcode == OP_PING:
                    self._sock.sendall(encode_frame(OP_PONG, payload))
                elif opcode == OP_CLOSE:
                    self._closed = True
                    raise ConnectionClosed('WebSocket closed by peer')
                continue
            result = self._fragments.feed(fin, opcode, payload)
            if result is None:
                continue
            message_opcode, message = result
            if message_opcode == OP_CLOSE:
                self._closed = True
                raise ConnectionClosed('WebSocket closed by peer')
            if message_opcode == OP_BINARY:
                continue
            return message.decode('utf-8')

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self._sock.sendall(encode_frame(OP_CLOSE, b'\x03\xe8'))
        except OSError:
            pass
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        finally:
            if self._stream is not None:
                try:
                    self._stream.close()
                except OSError:
                    pass
            try:
                self._sock.close()
            except OSError:
                pass
