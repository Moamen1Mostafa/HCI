"""
A minimal WebSocket server written directly on top of Python's `socket`
module (RFC 6455). It lets the browser UI talk to the hub without any
third-party package, and shows the socket programming end to end:

  1. TCP accept()
  2. HTTP "Upgrade: websocket" handshake (Sec-WebSocket-Accept = SHA1 + base64)
  3. Frame decoding (FIN bit, opcode, mask, payload length) and encoding
"""
import base64
import hashlib
import json
import socket
import struct
import threading

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
SEND_TIMEOUT = 3.0  # a client that stops reading (frozen tab, test script) is dropped instead of blocking the hub


class WSClient:
    def __init__(self, conn: socket.socket, addr):
        self.conn = conn
        self.addr = addr
        self.lock = threading.Lock()
        self.alive = True

    # ---------- sending ----------
    def send_json(self, msg: dict):
        self.send_text(json.dumps(msg, ensure_ascii=False))

    def send_text(self, text: str):
        if not self.alive:
            return
        payload = text.encode("utf-8")
        header = bytearray([0x81])  # FIN + text frame
        n = len(payload)
        if n < 126:
            header.append(n)
        elif n < 65536:
            header.append(126)
            header += struct.pack("!H", n)
        else:
            header.append(127)
            header += struct.pack("!Q", n)
        try:
            with self.lock:
                self.conn.sendall(bytes(header) + payload)
        except OSError:  # includes socket.timeout: the client stopped reading
            self.close()

    def _send_control(self, opcode, payload=b""):
        try:
            with self.lock:
                self.conn.sendall(bytes([0x80 | opcode, len(payload)]) + payload)
        except OSError:
            self.alive = False

    # ---------- receiving ----------
    def _recv_exact(self, n):
        data = b""
        while len(data) < n:
            try:
                chunk = self.conn.recv(n - len(data))
            except socket.timeout:
                if not self.alive:
                    raise ConnectionError("closed")
                continue  # nothing to read yet: keep waiting (the timeout is only there for sends)
            if not chunk:
                raise ConnectionError("closed")
            data += chunk
        return data

    def recv_message(self):
        """Returns a text message, or None when the connection closes."""
        fragments = b""
        while True:
            b1, b2 = self._recv_exact(2)
            fin = b1 & 0x80
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b"\x00\x00\x00\x00"
            data = bytearray(self._recv_exact(length))
            for i in range(length):
                data[i] ^= mask[i % 4]

            if opcode == 0x8:  # close
                self._send_control(0x8)
                return None
            if opcode == 0x9:  # ping -> pong
                self._send_control(0xA, bytes(data))
                continue
            if opcode == 0xA:  # pong
                continue
            fragments += bytes(data)
            if fin:
                return fragments.decode("utf-8", errors="replace")

    def close(self):
        self.alive = False
        try:
            self.conn.close()
        except OSError:
            pass


def handshake(conn: socket.socket) -> bool:
    request = b""
    while b"\r\n\r\n" not in request:
        chunk = conn.recv(1024)
        if not chunk:
            return False
        request += chunk
    headers = {}
    for line in request.decode("latin-1").split("\r\n")[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    key = headers.get("sec-websocket-key")
    if not key:
        return False
    accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
    )
    conn.sendall(response.encode())
    return True


class WebSocketServer:
    def __init__(self, host, port, on_connect, on_message, on_disconnect):
        self.host, self.port = host, port
        self.on_connect = on_connect
        self.on_message = on_message
        self.on_disconnect = on_disconnect

    def serve_forever(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(8)
        print(f"[hub] WebSocket server on ws://{self.host}:{self.port}")
        while True:
            conn, addr = srv.accept()
            threading.Thread(target=self._client, args=(conn, addr), daemon=True).start()

    def _client(self, conn, addr):
        try:
            if not handshake(conn):
                conn.close()
                return
        except OSError:
            return
        conn.settimeout(SEND_TIMEOUT)
        client = WSClient(conn, addr)
        self.on_connect(client)
        try:
            while client.alive:
                text = client.recv_message()
                if text is None:
                    break
                try:
                    self.on_message(client, json.loads(text))
                except json.JSONDecodeError:
                    pass
        except (ConnectionError, OSError):
            pass
        finally:
            client.close()
            self.on_disconnect(client)
