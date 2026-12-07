from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from Shell import Shell


class AccessBuilder:
    def __init__(self):
        self._read: Callable[[Shell], bool] = lambda s: True
        self._write: Callable[[Shell], bool] = lambda s: True
        self._view: Callable[[Shell], bool] = lambda s: True

    def read(self, method: Callable[[Shell], bool]) -> Self:
        self._read = method
        return self

    def write(self, method: Callable[[Shell], bool]) -> Self:
        self._write = method
        return self

    def view(self, method: Callable[[Shell], bool]) -> Self:
        self._view = method
        return self

    @classmethod
    def default(cls) -> Self:
        return cls()

    @classmethod
    def no_access(cls, superuser: Callable[[Shell], bool] = lambda s: False) -> Self:
        return cls().read(superuser).write(superuser).view(superuser)

    @classmethod
    def read_only(cls, superuser: Callable[[Shell], bool] = lambda s: False) -> Self:
        return cls().read(lambda s: True).write(superuser).view(lambda s: True)

    @classmethod
    def superuser_only(
        cls, superuser: Callable[[Shell], bool] = lambda s: False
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
