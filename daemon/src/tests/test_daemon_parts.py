"""The parts of the daemon on their own; tests/integration/test_daemon.py runs the whole program."""
import sys
from os import environ
from os.path import abspath, dirname, join
from random import Random
from threading import Event
from time import monotonic, sleep

import pytest

sys.path.insert(0, abspath(join(dirname(__file__), "..", "..")))

from src.cache import Cache, CacheSchema, CacheService  # noqa: E402
from src.scheduler import Job, Pool, Task, TaskScheduler  # noqa: E402
from src.settings import Settings, SettingsError  # noqa: E402
from src.watcher import (  # noqa: E402
    CHANGES_ENV,
    PATH_ENV,
    WatchedFolder,
    _compare,
    _snapshot,
)

WAIT_TIMEOUT = 15
VALUES = {"none": None, "yes": True, "count": -2 ** 70, "ratio": 0.5, "text": "é\n", "raw": b"\x00\xff",
          "list": [1, [2, "x"]], "table": {"a": {"b": [None]}, 3: False}}


class Thing:
    def __init__(self, name: str, content=None):
        self.name = name
        self.content = content


def service() -> CacheService:
    cache = CacheService()
    cache.register(Thing, CacheSchema("name", {"content": dict}), Cache({"content": None}))
    return cache


@pytest.fixture
def cache_file(tmp_path) -> str:
    path = str(tmp_path / "daemon.cache")
    cache = service()
    cache.store(Thing("one", VALUES))
    cache.store(Thing("two", {}))
    cache.save(path)
    return path


# ── Cache ──

def test_cache_is_found_again(cache_file):
    cache = service()
    one, unknown = Thing("one"), Thing("three", {"old": 1})

    assert cache.load(cache_file)
    assert cache.apply(one) and one.content == VALUES
    assert not cache.apply(unknown) and unknown.content is None
    cache.forget(Thing, "one")
    assert not cache.apply(one)


def test_cache_is_a_copy():
    cache = service()
    thing = Thing("one", {"list": [1]})
    cache.store(thing)
    thing.content["list"].append(2)
    cache.apply(thing)
    assert thing.content == {"list": [1]}


def test_cache_without_file(tmp_path):
    assert not service().load(str(tmp_path / "missing"))


def test_cache_refuses_other_types():
    with pytest.raises(TypeError):
        service().store(Thing("one", "not a dict"))
    with pytest.raises(TypeError):
        service().store(Thing(["not", "a", "key"], {}))
    with pytest.raises(ValueError):
        CacheSchema("name", {"name": str})


def test_damaged_cache_is_an_error_the_daemon_ignores(cache_file, tmp_path):
    """the daemon starts with an empty cache on RuntimeError; anything else would stop it"""
    with open(cache_file, "rb") as fp:
        content = fp.read()
    damaged = str(tmp_path / "damaged")
    random = Random(1)
    versions = [content[:size] for size in range(len(content))]
    versions += [
        content[:i] + bytes([value]) + content[i + 1 :]
        for i in range(len(content))
        for value in (0, 6, 7, random.randrange(256))
    ]

    for version in versions:
        with open(damaged, "wb") as fp:
            fp.write(version)
        try:
            service().load(damaged)
        except RuntimeError:
            pass


# ── Jobs ──

def finish(pool: Pool):
    limit = monotonic() + WAIT_TIMEOUT
    while (pool.jobs or pool.running):
        assert monotonic() < limit
        pool.update_pool()
        sleep(0.001)


def test_jobs_run_one_after_the_other():
    order = []
    pool = Pool([Job(lambda _, i=i: order.append(i)) for i in range(5)], concurrent_threads=1)
    finish(pool)
    assert order == list(range(5))
    assert len(pool.results) == 5


def test_limit_of_simultaneous_jobs():
    release = Event()
    pool = Pool([Job(lambda _: release.wait(WAIT_TIMEOUT)) for _ in range(4)], concurrent_threads=2)
    for _ in range(5):
        pool.update_pool()
    assert len(pool.running) == 2 and len(pool.jobs) == 2
    release.set()
    finish(pool)
    assert len(pool.results) == 4


def test_crash_of_a_job_is_reported():
    pool = Pool([Job(lambda _: 1 / 0, name="bad")])
    finish(pool)
    result = pool.fetch_finish()
    assert result.status_crash and result.name == "bad" and "division" in result.cout[0]
    assert pool.fetch_finish() is None


def test_closing_waits_for_the_running_job_and_forgets_the_others():
    done = []
    pool = Pool([Job(lambda _: (sleep(0.1), done.append(1))), Job(lambda _: done.append(2))], concurrent_threads=1)
    pool.update_pool()
    pool.close()
    assert done == [1] and not pool.jobs and not pool.running


def test_quick_jobs_do_not_race_with_the_pool():
    pool = Pool([Job(lambda _: None) for _ in range(500)], concurrent_threads=5)
    while (pool.jobs or pool.running):
        pool.update_pool()
    assert len(pool.results) == 500


def test_task_is_not_started_twice():
    release = Event()
    pool = Pool([])
    task = Task(lambda output: (release.wait(WAIT_TIMEOUT), output.write("done\n")), "slow", pool, max_instances=1)
    scheduler = TaskScheduler(1)
    scheduler.add_task(task)

    for _ in range(3):
        scheduler.tick(False)
    assert len(pool.jobs) == 1
    release.set()
    finish(pool)
    assert task.logs == ["done\n"]
    scheduler.tick(False)
    assert len(pool.jobs) == 1


def test_crash_of_a_task_is_in_its_log():
    pool = Pool([])
    task = Task(lambda output: (output.write("before\n"), 1 / 0), "bad", pool)
    task.run()
    finish(pool)
    assert task.logs[0].startswith("before\nbad crashed: ZeroDivisionError")


# ── Settings ──

def settings(tmp_path, content: str) -> Settings:
    path = tmp_path / "daemon.conf"
    path.write_text(content, encoding="utf-8")
    return Settings.from_file(str(path))


def test_settings(tmp_path):
    read = settings(tmp_path, '\ufeff{"interval": 5, "auto_clean": true}')      # Notepad adds the mark
    assert read.interval == 5.0 and read.auto_clean and read.auto_verify and not read.auto_update


@pytest.mark.parametrize("content", [
    "", "[]", '{"interval": 0}', '{"interval": true}', '{"interval": "5"}', '{"auto_clean": 1}', '{"from_file": 1}',
    '{"interval": NaN}', '{"interval": Infinity}'])
def test_wrong_settings(tmp_path, content):
    with pytest.raises(SettingsError):
        settings(tmp_path, content)


# ── Watched folders ──

def test_changes_of_a_folder(tmp_path):
    (tmp_path / "sub").mkdir()
    for name in ("kept", "changed", "sub/deleted"):
        (tmp_path / name).write_text("x")
    before = _snapshot(str(tmp_path))
    (tmp_path / "changed").write_text("longer")
    (tmp_path / "sub" / "deleted").unlink()
    (tmp_path / "new").write_text("")
    assert _compare(before, _snapshot(str(tmp_path))) == ["added new", "deleted sub/deleted", "modified changed"]
    assert _snapshot(str(tmp_path / "missing")) == {}


@pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX shell")
def test_command_of_a_folder(tmp_path):
    logs = []
    folder = WatchedFolder("tool:1.0", str(tmp_path), f"sh -c 'echo \"${PATH_ENV} ${CHANGES_ENV}\"; exit 3'")

    folder.poll(logs.append)
    (tmp_path / "new").write_text("")
    limit = monotonic() + WAIT_TIMEOUT
    while (not any("status" in line for line in logs)):
        assert monotonic() < limit, logs
        folder.poll(logs.append)
    assert any(f"{tmp_path} added new" in line for line in logs)
    assert any("ended with status 3" in line for line in logs)
    assert PATH_ENV not in environ


def test_command_that_does_not_exist(tmp_path):
    logs = []
    folder = WatchedFolder("tool:1.0", str(tmp_path), "this-program-does-not-exist")
    folder.poll(logs.append)
    (tmp_path / "new").write_text("")
    folder.poll(logs.append)
    folder.poll(logs.append)
    assert sum("cannot run" in line for line in logs) == 1
