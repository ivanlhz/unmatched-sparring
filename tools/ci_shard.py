"""GitHub Actions only: distribute whole test files over isolated runners."""
from collections import Counter
import os

import pytest


def assignments(counts, n):
    """Greedy balance by collected tests, deterministic irrespective of order."""
    loads = [0] * n
    slot = {}
    for path, size in sorted(counts.items(), key=lambda row: (-row[1], row[0])):
        i = min(range(n), key=lambda j: (loads[j], j))
        slot[path] = i
        loads[i] += size
    return slot, loads


def pytest_addoption(parser):
    group = parser.getgroup("ci shards")
    group.addoption("--ci-shard", type=int, default=0)
    group.addoption("--ci-shards", type=int, default=1)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    n, i = config.getoption("--ci-shards"), config.getoption("--ci-shard")
    if n < 1 or not 0 <= i < n:
        raise pytest.UsageError("require 0 <= --ci-shard < --ci-shards")
    if n == 1:
        return

    def path(item):
        return os.path.relpath(item.path, config.rootpath).replace(os.sep, "/")

    keys = [path(item) for item in items]
    slot, loads = assignments(Counter(keys), n)
    selected, deselected = [], []
    for item, name in zip(items, keys):
        (selected if slot[name] == i else deselected).append(item)
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)
    terminal = config.pluginmanager.getplugin("terminalreporter")
    if terminal:
        terminal.write_line(f"CI shard {i + 1}/{n}: {loads[i]} of {sum(loads)} tests")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.failed:
        # Keep the identity even if the runner reaches its overall limit before
        # pytest can print its failure summary. No test output or secrets here.
        terminal = item.config.pluginmanager.getplugin("terminalreporter")
        if terminal:
            terminal.write_line(f"FAILED {item.nodeid} ({report.when})")
    return report
