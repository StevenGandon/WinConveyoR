from concurrent.futures import ThreadPoolExecutor
from os import name as os_name
from select import select
from signal import SIGINT, SIGTERM, signal
from socket import AF_INET, SO_REUSEADDR, SOCK_STREAM, SOL_SOCKET, socket

from ..common.clock import Clock
from .client import Client
from .handler import Handler


class Server:
    def __init__(
        self,
        host="0.0.0.0",
        port=1674,
        *,
        socket_builder=lambda: socket(AF_INET, SOCK_STREAM),
        clock=Clock(),
        tick=64,
        max_workers=16,
    ):
        self.running = False
        self.clients = {}
        self.sessions = {}
        self.handler = Handler()
        self.clock = clock
        self.tick = tick
        self.delta_time = 0
        self._executor = ThreadPoolExecutor(max_workers=max_workers)

        try:
            self._socket: socket = socket_builder()
        except Exception as e:
            raise OSError(f"failed to create socket. ({e})") from e


        if (not self._socket or self._socket.fileno() < 0):
            raise OSError("failed to create socket (invalid object/fileno after creation).")

        # restart at once after a stop (Windows does it already, and the option means something else there)
        if (os_name == "posix"):
            self._socket.setsockopt(SOL_SOCKET, SO_REUSEADDR, 1)

        try:
            self._socket.bind((host, port))
        except Exception as e:
            raise ConnectionError(f"failed to bind socket on {host}:{port}. ({e})") from e


    def set_handler(self, handler):
        self.handler = handler

    def isopen(self):
        return (hasattr(self, "_socket") and self._socket and self._socket.fileno() >= 0)

    def _payload_limit(self, client: Client):
        # packages are only uploaded inside a session
        if (any(item.client is client for item in tuple(self.sessions.values()))):
            return (Client.MAX_PAYLOAD_SIZE)
        return (Client.MAX_ANONYMOUS_PAYLOAD_SIZE)

    def _serve(self, client: Client):
        try:
            self._handle(client)
        except Exception as e:
            print(f"client#{client.get_id()}: {e}", flush=True)
            client.close()
        finally:
            client._busy = False

    def _handle(self, client: Client):
        try:
            message = client.read(max_size=self._payload_limit(client))

        except BufferError:
            self.handler.error(client, self, "message size exceed.")
            client.close()
            return

        except ValueError:
            self.handler.error(client, self, "message does not start with a valid magic.")
            client.close()
            return

        except (ConnectionError, TimeoutError):
            client.close()
            return

        self.handler.message(client, self, message)

    def update(self):
        if (not self.isopen()):
            return

        for item in tuple(self.clients.keys()):
            if (self.clients[item].isopen()):
                continue
            self.clients[item].close()
            print(f"destroying: client#{item}", flush=True)
            del self.clients[item]

        for item in tuple(self.sessions.keys()):
            if (self.sessions[item].isopen()):
                continue
            self.sessions[item].close()
            print(f"destroying: sessions#{item}")
            del self.sessions[item]

    def events(self):
        if (not self.isopen()):
            return

        available_clients = [item for item in self.clients.values() if item.isopen() and not item._busy]

        try:
            rlist, _, xlist = select([self._socket.fileno(), *[item.get_fd() for item in available_clients]], [], [], 0)
        except Exception as e:
            print(f"failed to select sockets. ({e})")
            return

        for fd in rlist:
            if (fd == self._socket.fileno()):
                socket, address = self._socket.accept()
                client = Client(socket, address)

                self.clients[client.get_id()] = client
                print(f"creating: client#{client.get_id()} {address[0]}", flush=True)
            else:
                for client in available_clients:
                    if (fd != client.get_fd()):
                        continue
                    # read and answered in a worker: a slow client must not block the others
                    client._busy = True
                    self._executor.submit(self._serve, client)

    def run(self, backlog = 5):
        if (not self.isopen()):
            return

        try:
            self._socket.listen(backlog)
        except Exception as e:
            raise ConnectionError(f"socket failed to listen. ({e})") from e

        signal(SIGINT, lambda *args: self.close())
        signal(SIGTERM, lambda *args: self.close())

        self.running = True

        while (self.running):
            if (not self.isopen()):
                self.running = False
                break

            self.events()
            self.update()
            self.delta_time = self.clock.tick(self.tick)

    def close(self):
        self._executor.shutdown(cancel_futures=True)

        for item in self.clients.values():
            item.close()

        for item in self.sessions.values():
            item.close()

        self.clients.clear()
        self.sessions.clear()

        if (self.isopen()):
            self._socket.close()
        self._socket = None

        self.running = False

    def __del__(self):
        self.close()
