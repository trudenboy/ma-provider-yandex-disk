"""Root conftest: standalone-only test shims, kept out of the upstream tests/ export."""

from __future__ import annotations

import asyncio
import contextlib
import sys
import types
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import patch


def _install_hass_client_stub() -> None:
    """Stub the unused Home Assistant client imported transitively by MA."""
    if "hass_client" in sys.modules:
        return

    package = types.ModuleType("hass_client")
    package.__path__ = []
    package.HomeAssistantClient = object  # type: ignore[attr-defined]

    exceptions = types.ModuleType("hass_client.exceptions")
    exceptions.BaseHassClientError = type(  # type: ignore[attr-defined]
        "BaseHassClientError", (Exception,), {}
    )

    utils = types.ModuleType("hass_client.utils")
    for name in ("base_url", "get_auth_url", "get_token", "get_websocket_url"):
        setattr(utils, name, lambda *_args, **_kwargs: None)

    sys.modules.update(
        {
            "hass_client": package,
            "hass_client.exceptions": exceptions,
            "hass_client.utils": utils,
        }
    )


@contextlib.contextmanager
def _virtual_loop_clock() -> Iterator[Callable[[float], None]]:
    """Advance the event loop clock only while no runnable work or executor task is active."""
    loop = asyncio.get_running_loop()
    now = loop.time()
    real_select = loop._selector.select  # type: ignore[attr-defined]
    real_run_in_executor = loop.run_in_executor
    busy = 0

    def _done(_future: asyncio.Future[Any]) -> None:
        nonlocal busy
        busy -= 1

    def _run_in_executor(executor: Any, func: Callable[..., Any], *args: Any) -> Any:
        nonlocal busy
        busy += 1
        future = real_run_in_executor(executor, func, *args)
        future.add_done_callback(_done)
        return asyncio.shield(future)

    def _time() -> float:
        return now

    def _advance(seconds: float) -> None:
        nonlocal now
        now += seconds

    def _select(timeout: float | None = None) -> Any:
        nonlocal now
        if timeout and not busy:
            now += timeout
            timeout = 0
        return real_select(timeout)

    with (
        patch.object(loop, "run_in_executor", _run_in_executor),
        patch.object(loop, "time", _time),
        patch.object(loop._selector, "select", _select),  # type: ignore[attr-defined]
    ):
        yield _advance


def _install_tests_common_stub() -> None:
    """Provide ``tests.common.virtual_loop_clock`` when running outside ``music-assistant/server``."""
    if "tests.common" in sys.modules:
        return

    module = types.ModuleType("tests.common")
    module.virtual_loop_clock = _virtual_loop_clock  # type: ignore[attr-defined]
    sys.modules["tests.common"] = module
    if "tests" in sys.modules:
        sys.modules["tests"].common = module  # type: ignore[attr-defined]


_install_hass_client_stub()
_install_tests_common_stub()
