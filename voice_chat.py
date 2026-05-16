"""
Voice chat engine — peer-to-peer audio over a dedicated TCP socket on VOICE_PORT.

Architecture
------------
A second server socket (port 1113) accepts voice connections independently of
the text chat server.  When a client calls /voice the following happens:

  1. Client opens a TCP connection to VOICE_PORT and sends a JSON handshake:
       {"action": "voice_join", "name": "<username>"}
  2. VoiceServer stores the socket keyed by username.
  3. When a voice frame arrives the server looks up the sender's chat group
     (shared Group object) and fans the raw audio bytes out to every other
     member that also has a voice socket registered.

Client side
-----------
  VoiceClient.start()  — spawns capture thread + playback thread
  VoiceClient.stop()   — tears everything down cleanly

Audio format: 16-bit PCM, mono, 16 kHz, 100 ms frames (~3200 bytes/frame).
Requires: pip install sounddevice numpy
"""

import socket
import threading
import json
import struct

from chat_utils import VOICE_PORT, CHAT_IP, SIZE_SPEC, mysend_binary, myrecv_binary

# Audio parameters
SAMPLE_RATE  = 16000
CHANNELS     = 1
DTYPE        = 'int16'
FRAME_MS     = 100                          # milliseconds per capture chunk
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_MS / 1000)  # 1600 samples


# ── Voice Server ──────────────────────────────────────────────────────────────

class VoiceServer:
    """Runs inside the main server process on a separate thread."""

    def __init__(self, group):
        self.group = group                    # shared chat_group.Group instance
        self.name2sock: dict = {}             # username → voice socket
        self.sock2name: dict = {}
        self.all_sockets: list = []
        self._lock = threading.Lock()
        self._running = False

        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_sock.bind((CHAT_IP, VOICE_PORT))
        self.server_sock.listen(10)

    def start(self):
        self._running = True
        t = threading.Thread(target=self._accept_loop, daemon=True)
        t.start()

    def _accept_loop(self):
        import select as _sel
        while self._running:
            readable, _, _ = _sel.select([self.server_sock] + list(self.sock2name.keys()), [], [], 1.0)
            for s in readable:
                if s is self.server_sock:
                    conn, _ = self.server_sock.accept()
                    threading.Thread(target=self._handshake, args=(conn,), daemon=True).start()
                else:
                    self._recv_and_relay(s)

    def _handshake(self, conn):
        try:
            raw = myrecv_binary(conn)
            if not raw:
                conn.close()
                return
            msg = json.loads(raw.decode())
            if msg.get("action") != "voice_join":
                conn.close()
                return
            name = msg["name"]
            conn.setblocking(True)
            with self._lock:
                self.name2sock[name] = conn
                self.sock2name[conn] = name
        except Exception as e:
            print(f"[voice] handshake error: {e}")
            conn.close()

    def _recv_and_relay(self, s):
        try:
            data = myrecv_binary(s)
            if not data:
                self._remove(s)
                return
            with self._lock:
                sender = self.sock2name.get(s)
                if not sender:
                    return
                # get all peers in the same chat group
                try:
                    peers = self.group.list_me(sender)[1:]  # skip self
                except Exception:
                    peers = []
                for peer in peers:
                    peer_sock = self.name2sock.get(peer)
                    if peer_sock:
                        try:
                            mysend_binary(peer_sock, data)
                        except Exception:
                            pass
        except Exception:
            self._remove(s)

    def _remove(self, s):
        with self._lock:
            name = self.sock2name.pop(s, None)
            if name:
                self.name2sock.pop(name, None)
        try:
            s.close()
        except Exception:
            pass

    def remove_user(self, name: str):
        with self._lock:
            sock = self.name2sock.pop(name, None)
            if sock:
                self.sock2name.pop(sock, None)
                try:
                    sock.close()
                except Exception:
                    pass


# ── Voice Client ──────────────────────────────────────────────────────────────

class VoiceClient:
    """Opens a second TCP connection to the voice server and streams audio."""

    def __init__(self, server_ip: str, username: str, on_status=None):
        self.server_ip = server_ip
        self.username = username
        self.on_status = on_status or (lambda msg: None)
        self._sock: socket.socket | None = None
        self._running = False

    def start(self) -> bool:
        try:
            import sounddevice as sd  # noqa: F401
            import numpy as np        # noqa: F401
        except ImportError:
            self.on_status("Voice unavailable — run: pip install sounddevice numpy")
            return False

        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._sock.connect((self.server_ip, VOICE_PORT))
            handshake = json.dumps({"action": "voice_join", "name": self.username}).encode()
            mysend_binary(self._sock, handshake)
        except Exception as e:
            self.on_status(f"Voice connection failed: {e}")
            return False

        self._running = True
        threading.Thread(target=self._capture_loop, daemon=True).start()
        threading.Thread(target=self._playback_loop, daemon=True).start()
        self.on_status("🎙 Voice chat started — /voiceoff to stop")
        return True

    def stop(self):
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self.on_status("🔇 Voice chat ended")

    def _capture_loop(self):
        import sounddevice as sd
        import numpy as np

        def _callback(indata, frames, time_info, status):
            if self._running and self._sock:
                raw = indata.copy().astype('int16').tobytes()
                try:
                    mysend_binary(self._sock, raw)
                except Exception:
                    self._running = False

        try:
            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype=DTYPE,
                blocksize=FRAME_SAMPLES,
                callback=_callback,
            ):
                while self._running:
                    sd.sleep(FRAME_MS)
        except Exception as e:
            self.on_status(f"[voice] capture error: {e}")

    def _playback_loop(self):
        import sounddevice as sd
        import numpy as np

        try:
            with sd.OutputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype=DTYPE,
                blocksize=FRAME_SAMPLES,
            ) as stream:
                while self._running:
                    try:
                        data = myrecv_binary(self._sock)
                        if not data:
                            break
                        samples = np.frombuffer(data, dtype='int16')
                        stream.write(samples)
                    except Exception:
                        break
        except Exception as e:
            self.on_status(f"[voice] playback error: {e}")
