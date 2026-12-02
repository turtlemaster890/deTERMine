from collections.abc import Callable
from typing import Any, Self


class AccessBuilder:
    def __init__(self):
        self._read: Callable[[], bool] = lambda: True
        self._write: Callable[[], bool] = lambda: True
        self._view: Callable[[], bool] = lambda: True

    def read(self, method: Callable[[], bool]) -> Self:
        self._read = method
        return self

    def write(self, method: Callable[[], bool]) -> Self:
        self._write = method
        return self

    def view(self, method: Callable[[], bool]) -> Self:
        self._view = method
        return self

    @classmethod
    def default(cls) -> Self:
        return cls()

    @classmethod
    def no_access(cls, superuser: Callable[[], bool] = lambda: False) -> Self:
        return cls().read(superuser).write(superuser).view(superuser)

    @classmethod
    def read_only(cls, superuser: Callable[[], bool] = lambda: False) -> Self:
        return cls().read(lambda: True).write(superuser).view(lambda: True)

    @classmethod
    def superuser_only(
        cls, superuser: Callable[[], bool] = lambda: False
    ) -> Self:
        return cls().read(superuser).write(superuser).view(superuser)

def access(condition: Callable[[], bool]):
    def decorator(func: Callable[..., Any]):
        def wrapper(*args, **kwargs):
            if condition():
                return func(*args, **kwargs)
            else:
                raise PermissionError("Access denied.")

        return wrapper

    return decorator