from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from Internals import File
from Shell import Shell, existing_shells

from .Parser import Arg


def unified_cmd(
    name: str,
    description: str = "",
    usage: str | None = None,
    positional_args: Callable[[Shell], Sequence[Arg]] | None = None,
    named_args: Callable[[Shell], dict[tuple[str, ...] | str, Arg]] | None = None,
    flags: set[str] | None = None,
):
    def decorator(
        func: Callable[
            [
                Shell,
                list[str],
                Callable[[str], Any],
                list[str] | None,
                Callable[[str], str],
            ],
            Any,
        ],
    ):
        for shell in existing_shells:
            shell.cmd(
                name,
                description,
                usage,
                list(positional_args(shell)) if positional_args else None,
                named_args(shell) if named_args else None,
                flags,
            )(func)
        return func

    return decorator


def log_access(shell: Shell, message: str, path: str = "/log/access.log"):
    access_log = shell.get(path, File, bypass_access=True)
    if access_log is not None:
        access_log.get_content(shell).append(
            f"{datetime.now().strftime("%Y-%m-%d %H:%M:%S")} - {message}"
        )
