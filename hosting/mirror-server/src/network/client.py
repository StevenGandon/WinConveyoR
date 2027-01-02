from select import select
from signal import SIGINT, SIGTERM, signal
from socket import AF_INET, SOCK_STREAM, socket
from uuid import uuid4

from .handler import Handler
from .message import Message


class ClientSocket:
    def __init__(self, host = "127.0.0.1", port = 1674, *, socket_builder = lambda: socket(AF_INET, SOCK_STREAM)):
        self.running = False
        self.sessions = {}
        self.handler = Handler()

        try:
            self._socket: socket = socket_builder()
        except Exception as e:
            raise OSError(f"failed to create socket. ({e})") from e


        if (not self._socket or self._socket.fileno() < 0):
            raise OSError("failed to create socket (invalid object/fileno after creation).")

        try:
            self._socket.connect((host, port))
        except Exception as e:
            raise ConnectionError(f"failed to connect socket to {host}:{port}. ({e})") from e

        self.read = lambda *args, **kwargs: Client.read(self, *args, **kwargs)
        self.write = lambda *args, **kwargs: Client.write(self, *args, **kwargs)

    def get_id(self):
        return (0)

    def set_handler(self, handler):
        self.handler = handler

    def isopen(self):
        return (hasattr(self, "_socket") and self._socket and self._socket.fileno() >= 0)

    def _get_response(self):
        try:
            message = self.read()

        except BufferError:
            self.handler.error(self, self, "message size exceed.")
            return

        except ValueError:
            self.handler.error(self, self, "message does not start with a valid magic.")
            return

        except (ConnectionResetError, ConnectionError):
            self.close()
            return

        self.handler.message(self, self, message)

    def update(self):
        if (not self.isopen()):
            return

        for item in tuple(self.sessions.keys()):
            if (self.sessions[item].isopen()):
                continue
            self.sessions[item].close()
            print(f"destroying: sessions#{item}")
            del self.sessions[item]

    def events(self):
        if (not self.isopen()):
            return

        try:
            rlist, _, _ = select([self._socket.fileno()], [], [], 0)
        except Exception as e:
            print(f"failed to select sockets. ({e})")
            return

        for fd in rlist:
            if (fd == self._socket.fileno()):
                self._get_response()

    def run(self):
        if (not self.isopen()):
            return

        signal(SIGINT, lambda *args: self.close())
        signal(SIGTERM, lambda *args: self.close())

        self.running = True

        while (self.running):
            if (not self.isopen()):
                self.running = False
                break

            self.events()
            self.update()

    def close(self):
        for item in self.sessions.values():
            item.close()
        self.sessions.clear()

        if (self.isopen()):
            self._socket.close()
        self._socket = None

        self.running = False

    def __del__(self):
        self.close()

class Client:
    MAX_PAYLOAD_SIZE = 1024 * 1024 * 1024 * 2
    MAX_ANONYMOUS_PAYLOAD_SIZE = 1024 * 1024
    READ_TIMEOUT = 60
    SEND_CHUNK = 1024 * 256

    def __init__(self, _socket, address = ("??.??.??.??", -1), /, public_key = None):
        self._id = uuid4().int
        self._socket: socket = _socket

        self.address = address
        self._public_key = public_key
        self._busy = False

    def set_public_key(self, public_key):
        self._public_key = public_key

    def get_id(self):
        return (self._id)

    def get_fd(self):
        return (self._socket.fileno())

    def isopen(self):
        return (self._socket and self._socket.fileno() >= 0)

    @staticmethod
    def _recv_exact(_socket, size) -> bytes:
        content = bytearray()

        while (len(content) < size):
            chunk = _socket.recv(min(size - len(content), 65536))
            if (not chunk):
                raise ConnectionError("client disconnected.")
            content.extend(chunk)
        return (bytes(content))

    def read(self, encoding = "utf8", max_size = None) -> Message:
        if (not self.isopen()):
            raise ConnectionError("client disconnected.")

        max_size = Client.MAX_PAYLOAD_SIZE if max_size is None else max_size
        timeout = self._socket.gettimeout()

        # a peer that stops in the middle of a message must not hold the reader forever
        self._socket.settimeout(Client.READ_TIMEOUT)
        try:
            header = Client._recv_exact(self._socket, 14)
            payload_magic = int.from_bytes(header[:4], "big")
            payload_flags = int.from_bytes(header[4:6], "big") # for later
            payload_size = int.from_bytes(header[6:], "big")

            if (payload_magic != Message.MAGIC):
                raise ValueError("magic does not match message magic.")
            if (payload_size > max_size):
                raise BufferError("payload size received exceed max size.")

            payload_content = Client._recv_exact(self._socket, payload_size)
        finally:
            if (self.isopen()):
                self._socket.settimeout(timeout)

        return Message.from_recv(payload_magic, payload_flags, payload_content, encoding=encoding)

    def read_raw_to_file(self, size, filepath):
        remaining = size
        with open(filepath, "wb") as fp:
            while remaining > 0:
                chunk = self._socket.recv(min(remaining, 65536))
                if (not chunk):
                    raise ConnectionError("client disconnected.")
                fp.write(chunk)
                remaining -= len(chunk)

    def write(self, message: Message, on_progress = None):
        """on_progress(done, total) follows the bytes sent"""
        if (not self.isopen()):
            return

        has_key = hasattr(self, "_public_key") and self._public_key

        if (has_key):
            old = getattr(message, "PUBLIC_KEY", None)
            message.PUBLIC_KEY = self._public_key

        content = memoryview(message.to_bytes())
        for start in range(0, len(content), Client.SEND_CHUNK):
            self._socket.sendall(content[start:start + Client.SEND_CHUNK])
            if (on_progress):
                on_progress(min(start + Client.SEND_CHUNK, len(content)), len(content))

        if (has_key):
            message.PUBLIC_KEY = old

    def close(self):
        if (not self.isopen()):
            return

        self._socket.close()
        self._socket = None

    def __del__(self):
        self.close()
