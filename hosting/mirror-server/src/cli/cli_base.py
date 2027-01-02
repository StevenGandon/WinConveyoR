import sys
from os.path import commonprefix
from signal import SIGINT, SIGTERM, signal

from ..common.clock import Clock
from ..common.terminal import Style, pad, text_width
from ..common.user_input import init_terminal, non_blocking_read, uninit_terminal
from ..network.client import ClientSocket
from ..network.message import Message
from ..network.message_json import JSONMessage
from ..network.security import PrivateSecurityKey, PublicSecurityKey
from .command import CLICommand


class HandlerClient:
    def __init__(self, cli):
        self.cli = cli

    def error(self, client, server, e):
        self.cli.display(self.cli.style.error(f"error with server: {e}"))

    def message(self, client, server, message: Message):
        self.cli.display(f"message from server: {message.content}")

class NetworkCLICommand:
    def __init__(self, command: CLICommand, /, need_login: bool = False):
        self.command: CLICommand = command
        self.need_login: bool = need_login

class NetworkCLI:
    def __init__(self , host = "127.0.0.1", port = 1674, /, clock = Clock(), fps = 60):
        self.style = Style.detect(sys.stdout)
        self._old_attrs = init_terminal()

        self.client: ClientSocket = ClientSocket(host, port)
        self.client.set_handler(HandlerClient(self))

        self.active_session = None

        self.running = False
        self.buffer = bytearray()

        self.history = [""]

        self.prompt_base = f"{self.style.cyan('>>>')} "
        self.prompt_session = f"[{self.style.green('$session_id')}]{self.prompt_base}"
        self.prompt = self.prompt_base
        self.cursor = 0
        self.history_cursor = 0

        self.commands = {}
        self._drawn = None      # line on the screen, None once something else was written

        self.clock = clock
        self.tick = fps

        self.delta_time = 0

    def add_command(self, command: CLICommand, need_login: bool = False):
        self.commands[command.name] = NetworkCLICommand(command, need_login=need_login)

    def handle_input(self, inputs):
        if (not inputs):
            return

        command, *args = inputs.split()

        if (command in ("help", "?")):
            self.show_help()
            return

        if (command not in self.commands):
            self.fail(f"command not found '{command}', type help for the list.")
            return

        if (self.commands[command].need_login):
            if (not self.active_session):
                self.fail("this command needs a session: use connect or user first.")
                return
            args = [str(self.active_session)] + args

        return (self.commands[command].command.run_command(self, args))

    def show_help(self):
        lines = []

        for name, item in self.commands.items():
            left = f"{self.style.cyan(name)} {item.command.usage()}".rstrip()
            lines.append((left, item.command.description))
        width = max(text_width(left) for left, _ in lines)
        print("\n".join(f"  {pad(left, width)}  {self.style.dim(description)}".rstrip() for left, description in lines))

    def succeed(self, text: str):
        print(self.style.ok(text))

    def fail(self, text: str):
        print(self.style.error(text))

    def open_session(self, session_id: int):
        """makes it the active one; its whole number is only useful to switch_session"""
        self.active_session = session_id
        self.prompt = self.prompt_session.replace("$session_id", f"{session_id:x}"[:8])

    def leave_session(self):
        self.active_session = None
        self.prompt = self.prompt_base

    def _complete(self):
        """Tab: the end of the name of the command"""
        typed = self.buffer.decode(errors="replace")
        names = [name for name in ("help", *self.commands) if name.startswith(typed)]

        if (not typed or not names or self.cursor < len(self.buffer)):
            return
        if (len(names) == 1):
            self.buffer = bytearray(f"{names[0]} ".encode())
        else:
            self.display(self.style.dim("  ".join(names)))
            self.buffer = bytearray(commonprefix(names).encode())
        self.cursor = len(self.buffer)

    def user_input(self):
        val = non_blocking_read()

        if (val is None):
            return

        if (val == b"\n" or val == b"\r"):
            print("\r\n", end="", flush=True)
            self.cursor = 0
            value = self.buffer.decode(errors='replace')
            self.buffer.clear()
            self.history_cursor = 0
            self.history[-1] = value
            self.history.append("")
            self.handle_input(value.strip())
            self._drawn = None
            return

        if (val == b"\t"):
            self._complete()
            return

        if (val == b"\x1b"):
            seq = non_blocking_read()

            if (seq != b"["):
                return

            action = non_blocking_read()

            if (action == b"D" and self.cursor > 0):
                self.cursor -= 1

            if (action == b"C" and self.cursor < len(self.buffer)):
                self.cursor += 1

            if (action == b"A" and self.history_cursor < len(self.history) - 1):
                if (self.history_cursor == 0):
                    self.history[-1] = self.buffer.decode()
                self.history_cursor += 1
                self.buffer = bytearray(self.history[len(self.history) - 1 - self.history_cursor].encode())
                self.cursor = len(self.buffer)

            if (action == b"B" and self.history_cursor > 0):
                if (self.history_cursor == 0):
                    self.history[-1] = self.buffer.decode()
                self.history_cursor -= 1
                self.buffer = bytearray(self.history[len(self.history) - 1 - self.history_cursor].encode())
                self.cursor = len(self.buffer)

            if (action == b"3" and non_blocking_read() == b"~" and self.cursor < len(self.buffer)):
                self.buffer.pop(self.cursor)

        if (val == b"\xe0"):
            direction = non_blocking_read()

            if (direction == b"K" and self.cursor > 0):
                self.cursor -= 1

            if (direction == b"M" and self.cursor < len(self.buffer)):
                self.cursor += 1

            if (direction == b"S" and self.cursor < len(self.buffer)):
                self.buffer.pop(self.cursor)

            if (direction == b"H" and self.history_cursor < len(self.history) - 1):
                if (self.history_cursor == 0):
                    self.history[-1] = self.buffer.decode()
                self.history_cursor += 1
                self.buffer = bytearray(self.history[len(self.history) - 1 - self.history_cursor].encode())
                self.cursor = len(self.buffer)

            if (direction == b"P" and self.history_cursor > 0):
                if (self.history_cursor == 0):
                    self.history[-1] = self.buffer.decode()
                self.history_cursor -= 1
                self.buffer = bytearray(self.history[len(self.history) - 1 - self.history_cursor].encode())
                self.cursor = len(self.buffer)

        if ((val == b"\x08" or val == b"\x7f") and self.cursor > 0):
            self.buffer.pop(self.cursor - 1)
            self.cursor -= 1

        try:
            decoded = val.decode()
        except Exception:
            return

        if (decoded.isprintable()):
            if (self.cursor == len(self.buffer)):
                self.buffer.extend(val)
            else:
                self.buffer.insert(self.cursor, val[0])
            self.cursor += 1

    def display(self, message):
        print(f"\r\033[K{message}")
        self._drawn = None

    def draw(self):
        text = self.buffer.decode(errors="replace")
        behind = len(self.buffer) - self.cursor
        line = f"\r{self.prompt}{text}\033[K" + (f"\033[{behind}D" if behind else "")

        # called at each frame: a line that did not change is not written again
        if (line != self._drawn):
            print(line, end="", flush=True)
            self._drawn = line

    def update(self):
        self.client.update()

    def events(self):
        self.user_input()
        self.client.events()

        if (not self.client.isopen()):
            self.display(self.style.error("Lost connection to the server."))

            self.running = False

        return self.running

    def run(self, private_key: PrivateSecurityKey = None):
        signal(SIGINT, lambda *args: self.close())
        signal(SIGTERM, lambda *args: self.close())

        self.running = True

        if (private_key is not None):
            self.client.write(
                JSONMessage(
                    {"action": "init_rsa", "data": {"key": PublicSecurityKey.generate(private_key).to_string()}}
                )
            )
            Message.PRIVATE_KEY = private_key

            try:
                message = JSONMessage.from_message(self.client.read())
            except ConnectionError as e:
                self.fail(f"lost connection to server during security initialisation. ({e})")
                return
            except Exception as e:
                self.fail(f"failed to get and parse server security initialisation response. ({e})")
                return

            if (
                "code" not in message.content
                or "action" not in message.content
                or "data" not in message.content
                or message.content["code"] != 0
                or message.content["action"] != "init_rsa"
            ):
                raise ConnectionError("security initialisation with server failed")


        self.client.write(JSONMessage({"action": "hello", "data": {}}))

        try:
            message = JSONMessage.from_message(self.client.read())
        except ConnectionError as e:
            self.fail(f"lost connection to server during handcheck. ({e})")
            return
        except Exception as e:
            self.fail(f"failed to get and parse server handcheck response. ({e})")
            return

        if (
            "code" not in message.content
            or "action" not in message.content
            or "data" not in message.content
            or message.content["code"] != 0
            or message.content["action"] != "hello"
        ):
            raise ConnectionError("handcheck with server failed")

        if ("msg" in message.content["data"]):
            print(self.style.dim(message.content["data"]["msg"]))
        print(f"Type {self.style.cyan('help')} for the commands, {self.style.cyan('quit')} to leave.")

        while (self.running):
            if (not self.events()):
                break
            self.update()
            self.draw()

            self.delta_time = self.clock.tick(self.tick)

    def close(self):
        if (hasattr(self, "client") and self.client):
            self.client.close()
        uninit_terminal(self._old_attrs)
        self.running = False

    def __del__(self):
        self.close()
