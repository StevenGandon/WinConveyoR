from uuid import uuid4

from .job import Job
from .pool import Pool, get_default_pool


class TextIOLocal:
    def __init__(self, encoding = "utf-8", errors = "strict") -> None:
        self.closed: bool = False
        self.buffer: bytearray = bytearray()
        self.encoding = encoding
        self.errors = errors
        self.line_buffering = True
        self.mode = "rw"

        self.name = "LocalIO"

        self.file: bytearray = bytearray()

    def detach(self):
        return (None)

    def fileno(self) -> int:
        return (-0xd)

    def isatty(self) -> bool:
        return (False)

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return True

    def close(self) -> None:
        self.closed = True

    def read(self, size: int = -1) -> str:
        if (len(self.buffer)):
            self.flush()

        value = bytes(self.file).decode(self.encoding, errors=self.errors)

        return value if size == -1 else value[:size]

    def write(self, s: str) -> int:
        self.buffer.extend(s.encode(self.encoding, errors=self.errors))

        if ('\n' in s):
            self.flush()
        return (len(s))

    def flush(self) -> None:
        self.file.extend(bytes(self.buffer))
        self.buffer = bytearray()

class Task:
    def __init__(self, task_callback = print, name: str = None, pool: Pool = None, max_instances: int = -1):
        self.pool = (pool if pool else get_default_pool())
        self.callback = task_callback
        self.name = (name if name else f"task@{hex(id(self))}")
        self.instance_idx: dict = {}
        self.max_instances = max_instances

        self.logs: list = []

    def _end_task_instance(self, cout: list, instance_id: int):
        self.logs.append(''.join(map(str, cout)))

        del self.instance_idx[instance_id]

    def _start_task_instance(self, cout: list):
        output = TextIOLocal()

        try:
            self.callback(output)
        except Exception as e:
            output.write(f"{self.name} crashed: {type(e).__name__}: {e}\n")
        cout.append(output.read().replace('\r\n', '\n'))

    def run(self):
        if (self.max_instances != -1 and len(self.instance_idx) >= self.max_instances):
            return

        instance_id = uuid4().int
        job: Job = Job(
            callback=self._start_task_instance,
            name=f"{self.name}#0~",
            on_end=lambda cout, x=instance_id: self._end_task_instance(cout, x))
        job.name = f"{self.name}#{job.id}"

        self.pool.add_job(job)
        self.instance_idx[instance_id] = job

class TaskScheduler:
    def __init__(self, tick_rate: int = 60):
        self.tasks: list = []
        self.tick_rate = tick_rate

    def add_task(self, task: Task):
        self.tasks.append(task)

    def tick(self, sleep_until_next_refresh: bool = True):
        from time import sleep

        for item in self.tasks:
            item.run()

        if (sleep_until_next_refresh):
            sleep(self.tick_rate)
