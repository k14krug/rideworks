"""A minimal synthetic Sauce for Zwift WebSocket server for HUD verification.

It speaks just enough of the real protocol to exercise the RideWorks Live client
end to end: it completes the RFC6455 handshake, acknowledges the subscribe
request, and pushes ``athlete/watching/v2`` events as three fragmented frames
(``fin=false``, ``fin=false``, ``fin=true``), exactly as Sauce does. All values
are synthetic; no real Sauce, Zwift or credentials are involved.
"""
import json
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from rideworks.live import ws


def event_payload(sequence, *, power, heartrate, cadence, speed_kmh, distance_m, climbing_m, grade, seconds,
                  avg, np, kj, elapsed, athlete_id=42):
    return {
        'version': 2,
        'athleteId': athlete_id,
        'age': 40,
        'state': {'power': power, 'heartrate': heartrate, 'cadence': cadence, 'speed': speed_kmh,
                  'distance': distance_m, 'climbing': climbing_m, 'grade': grade, 'time': seconds},
        'athlete': {'weight': 77, 'ftp': 186},
        'stats': {'elapsedTime': elapsed, 'power': {'avg': avg, 'np': np, 'kj': kj}},
    }


def send_message(sock, text, *, fragments=3):
    """Send a JSON message, optionally split across frames like Sauce does."""
    data = text.encode('utf-8')
    if fragments <= 1:
        sock.sendall(ws.encode_frame(ws.OP_TEXT, data, mask=False, fin=True))
        return
    size = max(1, len(data) // fragments)
    parts = [data[index:index + size] for index in range(0, len(data), size)]
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        opcode = ws.OP_TEXT if index == 0 else ws.OP_CONT
        sock.sendall(ws.encode_frame(opcode, part, mask=False, fin=last))


class SauceStub:
    def __init__(self, host='127.0.0.1', port=1080, *, interval=0.35, new_session=False):
        self.host = host
        self.port = port
        self.interval = interval
        self.new_session = new_session
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((host, port))
        self.server.listen(4)
        self._stop = threading.Event()
        self._thread = None
        self._connection = None
        self.frames_sent = 0

    def start(self):
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self

    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            self._connection = client
            threading.Thread(target=self._serve_client, args=(client,), daemon=True).start()

    def _serve_client(self, client):
        try:
            self._handshake(client)
        except Exception:
            client.close()
            return
        stream = client.makefile('rb')
        # The client sends one masked subscribe request first.
        try:
            ws.read_frame(stream)
        except Exception:
            pass
        client.sendall(ws.encode_frame(ws.OP_TEXT, json.dumps(
            {'type': 'response', 'success': True, 'uid': 1, 'data': None}).encode('utf-8'), mask=False))
        sequence = 0
        distance = 0.0
        while not self._stop.is_set():
            sequence += 1
            distance += 30.0
            payload = event_payload(
                sequence, power=200 + (sequence % 40), heartrate=140 + (sequence % 8),
                cadence=88 + (sequence % 4), speed_kmh=33.4, distance_m=distance,
                climbing_m=sequence * 0.5, grade=0.03, seconds=sequence,
                avg=210, np=232, kj=sequence * 0.2, elapsed=sequence + 1)
            if self.new_session and sequence == 8:
                distance = 0.0
            try:
                send_message(client, json.dumps({'type': 'event', 'success': True, 'uid': 2, 'data': payload}))
                self.frames_sent += 1
            except OSError:
                return
            self._stop.wait(self.interval)

    def _handshake(self, client):
        request = b''
        while b'\r\n\r\n' not in request:
            block = client.recv(1024)
            if not block:
                raise ConnectionError('client closed')
            request += block
        header = {}
        for line in request.split(b'\r\n')[1:]:
            if not line:
                continue
            name, _, value = line.decode('latin-1').partition(':')
            header[name.strip().lower()] = value.strip()
        key = header.get('sec-websocket-key')
        if not key:
            raise ValueError('missing key')
        response = ('HTTP/1.1 101 Switching Protocols\r\n'
                    'Upgrade: websocket\r\nConnection: Upgrade\r\n'
                    f'Sec-WebSocket-Accept: {ws.accept_key(key)}\r\n\r\n')
        client.sendall(response.encode('ascii'))

    def stop(self):
        self._stop.set()
        if self._connection is not None:
            try:
                self._connection.close()
            except OSError:
                pass
        try:
            self.server.close()
        except OSError:
            pass


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 1080
    stub = SauceStub(port=port).start()
    print(f'synthetic Sauce on ws://127.0.0.1:{port}/api/ws/events', flush=True)
    try:
        while True:
            time.sleep(1)
            print(f'frames sent: {stub.frames_sent}', flush=True)
    except KeyboardInterrupt:
        stub.stop()
