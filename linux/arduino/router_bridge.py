"""Minimal client for the UNO Q arduino-router (MessagePack-RPC over a Unix socket).

Drop-in for the API used by resq_main.py:
    b = Bridge()
    b.provide("name", func)          # MCU / other clients can call func
    b.connect(timeout=5) -> bool
    b.call("name", *args, timeout=1.0) -> result
    b.notify("name", *args)

Message formats (msgpack arrays):
    request      [0, msgid, method, params]
    response     [1, msgid, error, result]
    notification [2, method, params]
Methods are registered with the router through the "$/register" request.
Requires: pip install msgpack
"""
import socket
import threading

import msgpack

SOCKET_PATH = "/var/run/arduino-router.sock"


class Bridge:
    def __init__(self, path=SOCKET_PATH):
        self.path = path
        self.sock = None
        self.handlers = {}
        self.pending = {}            # msgid -> [Event, error, result]
        self.msgid = 0
        self.lock = threading.Lock()
        self.send_lock = threading.Lock()

    # ---------- public API ----------
    def provide(self, name, func):
        self.handlers[name] = func
        if self.sock:
            self._register(name)

    def connect(self, timeout=5):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(timeout)
            s.connect(self.path)
            s.settimeout(None)
        except OSError:
            return False
        self.sock = s
        threading.Thread(target=self._reader, daemon=True).start()
        try:
            for name in list(self.handlers):
                self._register(name, timeout)
        except Exception as e:
            print(f"[bridge] register failed: {e}")
        return True

    def call(self, method, *params, timeout=5.0):
        if not self.sock:
            raise ConnectionError("not connected")
        with self.lock:
            self.msgid = (self.msgid + 1) & 0x7FFFFFFF
            mid = self.msgid
            slot = [threading.Event(), None, None]
            self.pending[mid] = slot
        self._send([0, mid, method, list(params)])
        if not slot[0].wait(timeout):
            self.pending.pop(mid, None)
            raise TimeoutError(f"{method}: no response in {timeout}s")
        if slot[1] is not None:
            raise RuntimeError(f"{method}: {slot[1]}")
        return slot[2]

    def notify(self, method, *params):
        self._send([2, method, list(params)])

    # ---------- internals ----------
    def _register(self, name, timeout=5.0):
        self.call("$/register", name, timeout=timeout)

    def _send(self, msg):
        data = msgpack.packb(msg, use_bin_type=True)
        with self.send_lock:
            self.sock.sendall(data)

    def _reader(self):
        unpacker = msgpack.Unpacker(raw=False)
        while True:
            try:
                chunk = self.sock.recv(4096)
            except OSError:
                chunk = b""
            if not chunk:
                print("[bridge] router connection closed")
                self.sock = None
                for slot in self.pending.values():
                    slot[1] = "connection closed"
                    slot[0].set()
                return
            unpacker.feed(chunk)
            for msg in unpacker:
                self._handle(msg)

    def _handle(self, msg):
        kind = msg[0]
        if kind == 1:                                   # response
            _, mid, err, result = msg
            slot = self.pending.pop(mid, None)
            if slot:
                slot[1], slot[2] = err, result
                slot[0].set()
        elif kind == 0:                                 # request for us
            _, mid, method, params = msg
            threading.Thread(target=self._serve, args=(mid, method, params), daemon=True).start()
        elif kind == 2:                                 # notification for us
            _, method, params = msg
            func = self.handlers.get(method)
            if func:
                threading.Thread(target=func, args=tuple(params), daemon=True).start()

    def _serve(self, mid, method, params):
        func = self.handlers.get(method)
        if func is None:
            self._send([1, mid, f"method not found: {method}", None])
            return
        try:
            self._send([1, mid, None, func(*params)])
        except Exception as e:
            self._send([1, mid, str(e), None])
