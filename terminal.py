from __future__ import annotations

import os
import random
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, TypeVar, overload

import prompt_toolkit
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document

from Internals import AccessBuilder, File, Folder

running: bool = True


def access(condition: Callable[[], bool]):
    def decorator(func: Callable[..., Any]):
        def wrapper(*args, **kwargs):
            if condition():
                return func(*args, **kwargs)
            else:
                raise PermissionError("Access denied.")

        return wrapper

    return decorator


def command_is(command: str, prefix: str) -> bool:
    if command.startswith(prefix + " "):
        return True
    return command == prefix


def get_args(command: str) -> list[str]:
    return command.split(" ")[1:]


def parse_args(
    args: list[str],
    allowed_flags: set[str] | None = None,
    value_flags: set[str] | None = None,
) -> tuple[set[str], dict[str, str], list[str]]:
    flags: set[str] = set()
    flag_values: dict[str, str] = {}
    positional_args: list[str] = []
    after_double_dash = False
    value_flags = value_flags or set()

    def validate(name: str, prefix: str) -> None:
        if allowed_flags is not None and name not in allowed_flags:
            raise ValueError(f"Unknown option: {prefix}{name}")

    i = 0

    while i < len(args):
        arg = args[i]

        if after_double_dash:
            positional_args.append(arg)
            i += 1
            continue
        if arg == "--":
            after_double_dash = True
            i += 1
            continue

        if arg.startswith("--") and len(arg) > 2:
            body = arg[2:]
            if "=" in body:
                name, val = body.split("=", 1)
                validate(name, "--")
                if name not in value_flags:
                    raise ValueError(f"Option --{name} does not take a value.")
                flag_values[name] = val
            else:
                name = body
                if name in value_flags:
                    if i + 1 < len(args):
                        flag_values[name] = args[i + 1]
                        i += 1
                    else:
                        raise ValueError(f"Option --{name} requires a value.")
                else:
                    validate(name, "--")
                    flags.add(name)
        elif arg.startswith("-") and len(arg) > 1:
            body = arg[1:]
            if "=" in body:
                name, val = body.split("=", 1)
                validate(name, "-")
                if name not in value_flags:
                    raise ValueError(f"Option -{name} does not take a value.")
                flag_values[name] = val
            else:
                if body in value_flags:
                    if i + 1 < len(args):
                        flag_values[body] = args[i + 1]
                        i += 1
                    else:
                        raise ValueError(f"Option -{body} requires a value.")
                else:
                    for char in body:
                        validate(char, "-")
                        if char in value_flags:
                            raise ValueError(f"Option -{char} requires a value.")
                        flags.add(char)
        else:
            positional_args.append(arg)
        i += 1
    return flags, flag_values, positional_args


def has_flag(flags: set[str], flag: set[str]) -> bool:
    return any(f in flags for f in flag)


T = TypeVar("T", File, Folder)


@dataclass
class Command:
    name: str
    func: Callable[[Shell, list[str], Callable[[str], Any], list[str] | None], Any]
    description: str = ""
    usage: str | None = None
    positional_args: list[Arg] = field(default_factory=list)
    named_args: dict[str, Arg] = field(default_factory=dict)
    flags: set[str] = field(default_factory=set)

    def __post_init__(self):
        if self.usage is None:
            self.usage = self.name


class Shell:
    def __init__(
        self,
        current_user: str = "",
        users: dict[str, str] | None = None,
        root: Folder | None = None,
    ):
        self.superuser: bool = False
        self.elevation_depth: int = 0
        self.current_user: str = current_user

        self.users: dict[str, str] = users if users else {}

        self.running: bool = True

        self.commands: dict[str, Command] = {}

        self.root: Folder = root if root is not None else Folder("", [])

        self.cwd: Folder = self.root

    def set_root(self, root: Folder):
        self.root = root
        self.cwd = root

    def run(self):
        self.running = True
        session = prompt_toolkit.PromptSession(completer=TerminalCompleter(self))
        while self.running:
            command = session.prompt(
                f"[{self.current_user}] {self.cwd.path[:-1] if len(self.cwd.path) > 1 else self.cwd.path}> "
            )
            commands = parse_commands(command)
            self.run_commands(commands)

    def cmd(
        self,
        name: str,
        description: str = "",
        usage: str | None = None,
        positional_args: list[Arg] | None = None,
        named_args: dict[str, Arg] | None = None,
        flags: set[str] | None = None,
    ):

        def decorator(
            func: Callable[
                [Shell, list[str], Callable[[str], Any], list[str] | None], Any
            ],
        ):
            self.commands[name] = Command(
                name,
                func,
                description,
                usage,
                list(positional_args or []),
                dict(named_args or {}),
                set(flags or set()),
            )
            return func

        return decorator

    def is_superuser(self) -> bool:
        return self.superuser or self.elevation_depth > 0 or self.current_user == "root"

    def _listdir(self, start: str) -> list[str]:
        res: list[str] = []
        search = self.cwd.retrieve_path(start, self.root, prefer=Folder)
        if not search:
            return res
        if isinstance(search, File):
            return []
        for content in search.contents:
            if content.can_view():
                res.append(content.name)

        return res

    def _complete_path(self, path: str | None = None) -> list[str]:
        if not path:
            return self._listdir(".")

        is_abs = path.startswith("/")
        split_path = path.split("/")
        rest = split_path.pop()
        base_path = "/".join(split_path)

        if is_abs:
            tmp = base_path if base_path else "/"
            prefix = f"{base_path}/" if base_path else "/"
        else:
            tmp = base_path if base_path else "."
            prefix = f"{base_path}/" if base_path else ""

        res = [
            f"{prefix}{content}"
            for content in self._listdir(tmp)
            if content.startswith(rest)
        ]

        if len(res) > 1 or not self.cwd.retrieve_path(path, self.root):
            return res

        search = self.cwd.retrieve_path(path, self.root)
        if isinstance(search, Folder):
            normalized_base = path.rstrip("/")
            child_prefix = f"{normalized_base}/" if normalized_base else "/"
            return [
                f"{child_prefix}{content.name}"
                for content in search.contents
                if content.can_view()
            ]
        return [f"{path} "]

    @contextmanager
    def elevated(self, active: bool = True):
        if not active:
            yield
            return
        self.elevation_depth += 1
        try:
            yield
        finally:
            self.elevation_depth -= 1

    def combine_access(self, condition: Callable[[], bool]) -> Callable[[], bool]:
        def combined_condition() -> bool:
            return self.is_superuser() or condition()

        return combined_condition

    @overload
    def get(
        self,
        name: str,
        expected_type: type[T],
        make_if_not_found: bool = False,
        bypass_access: bool = False,
    ) -> T | None: ...

    @overload
    def get(
        self,
        name: str,
        expected_type: type[File | Folder],
        make_if_not_found: bool = False,
        bypass_access: bool = False,
    ) -> File | Folder | None: ...

    def get(
        self,
        name: str,
        expected_type: type[T | (File | Folder)],
        make_if_not_found: bool = False,
        bypass_access: bool = False,
    ) -> T | File | Folder | None:
        content = self.cwd.retrieve_path(
            name,
            self.root,
            make_if_not_found,
            prefer=expected_type if expected_type is not (File | Folder) else None,
        )
        if isinstance(content, expected_type) and (bypass_access or content.can_view()):
            return content
        return None

    def run_command(
        self,
        command: str,
        out: Callable[[str], Any] = print,
        piped: list[str] | None = None,
    ):
        cmd_prefix = command.split(" ")[0]

        if cmd_prefix in self.commands:
            self.commands[cmd_prefix].func(self, get_args(command), out, piped)
        else:
            out(f"Unknown command: {cmd_prefix}")

    def run_command_piping(self, command: str, out: Callable[[str], Any] = print):
        cmd_list = command.split(";")
        for cmd in cmd_list:
            cmds = split_pipes_and_strings(cmd)
            output_buffer: list[str] = []
            for i, c in enumerate(cmds):
                if i == len(cmds) - 1:
                    subcmds = c.split(">>")
                    if len(subcmds) > 1:
                        file = self.get(subcmds[1].strip(), File)
                        if file:
                            self.run_command(
                                subcmds[0].strip(), file.content.append, output_buffer
                            )
                        else:
                            out(f"File {subcmds[1].strip()} not found.")
                    else:
                        subcmds = c.split(">")
                        if len(subcmds) > 1:
                            file = self.get(subcmds[1].strip(), File)
                            if file:
                                file.content.clear()
                                self.run_command(
                                    subcmds[0].strip(),
                                    file.content.append,
                                    output_buffer,
                                )
                            else:
                                out(f"File {subcmds[1].strip()} not found.")
                        else:
                            self.run_command(c.strip(), out, output_buffer)

                else:
                    output_buffer.clear()
                    self.run_command(c.strip(), output_buffer.append, output_buffer)

    def run_commands(self, parsed_commands: list[ParsedCommand]):
        output_buffer: list[str] = []
        input_buffer: list[str] = []
        try:
            for cmd in parsed_commands:
                if cmd.is_piped:
                    output_buffer.clear()
                    self._run_command(
                        cmd.command, cmd.args, output_buffer.append, input_buffer
                    )
                    input_buffer = output_buffer.copy()
                else:
                    if cmd.output_file:
                        file = self.get(cmd.output_file, File)
                        if file:
                            new_lines: list[str] = []
                            self._run_command(
                                cmd.command, cmd.args, new_lines.append, input_buffer
                            )

                            if cmd.append_output_file:
                                file.content = [*file.content, *new_lines]
                            else:
                                file.content = new_lines
                        else:
                            print(f"File {cmd.output_file} not found.")
                            raise StopExecution
                    else:
                        self._run_command(
                            cmd.command,
                            cmd.args,
                            print,
                            input_buffer if input_buffer else None,
                        )
                    input_buffer = []
        except StopExecution as e:
            for line in output_buffer:
                print(line)
            raise StopExecution(e)
        except (ValueError, PermissionError) as e:
            print(e)

    def _run_command(
        self,
        command: str,
        args: list[str],
        out: Callable[[str], Any],
        piped: list[str] | None = None,
    ):
        cmd_prefix = command.split(" ")[0]

        if cmd_prefix in self.commands:
            self.commands[cmd_prefix].func(self, args, out, piped)
        else:
            out(f"Unknown command: {cmd_prefix}")


class TerminalCompleter(Completer):
    def __init__(self, shell: Shell):
        self.shell = shell

    def _complete_segment_args(
        self, cmd_name: str, arg_tokens: list[str], has_trailing_space: bool
    ) -> list[tuple[str, int]]:
        command = self.shell.commands.get(cmd_name)
        if not command:
            current_arg = (
                "" if has_trailing_space else (arg_tokens[-1] if arg_tokens else "")
            )
            return [
                (c, -len(current_arg)) for c in self.shell._complete_path(current_arg)
            ]

        current_token = (
            "" if has_trailing_space else (arg_tokens[-1] if arg_tokens else "")
        )
        completed_tokens = arg_tokens if has_trailing_space else arg_tokens[:-1]

        if completed_tokens and completed_tokens[-1].startswith("--"):
            flag_name = completed_tokens[-1][2:]
            spec = command.named_args.get(flag_name)
            candidates = spec.complete(current_token) if spec else []
            return [(c, -len(current_token)) for c in candidates]

        if current_token.startswith("--"):
            flag_candidates = [
                f"--{name}"
                for name in list(command.named_args.keys()) + list(command.flags)
                if f"--{name}".startswith(current_token)
            ]
            return [(c, -len(current_token)) for c in flag_candidates]

        pos_index = 0
        i = 0
        while i < len(completed_tokens):
            tok = completed_tokens[i]
            if tok.startswith("--"):
                flag_name = tok[2:]
                if flag_name in command.named_args and i + 1 < len(completed_tokens):
                    i += 2
                    continue
                if flag_name in command.flags:
                    i += 1
                    continue
                i += 1
                continue
            pos_index += 1
            i += 1

        pos_spec = (
            command.positional_args[pos_index]
            if pos_index < len(command.positional_args)
            else None
        )
        candidates = (
            pos_spec.complete(current_token)
            if pos_spec
            else self.shell._complete_path(current_token)
        )

        return [(c, -len(current_token)) for c in candidates]

    def get_completions(self, document: Document, complete_event):
        line_before = document.text_before_cursor
        segment = line_before.rsplit("|", 1)[1] if "|" in line_before else line_before

        stripped = segment.lstrip(" ")
        has_trailing_space = segment.endswith(" ")
        parts = stripped.split(" ") if stripped else []

        if not parts or (len(parts) == 1 and not has_trailing_space):
            current_cmd = parts[0] if parts else ""
            for cmd in self.shell.commands:
                if cmd.startswith(current_cmd):
                    yield Completion(text=cmd, start_position=-len(current_cmd))
            return

        cmd_name = parts[0]
        arg_tokens = parts[1:] if len(parts) > 1 else []

        if has_trailing_space and arg_tokens and arg_tokens[-1] == "":
            arg_tokens.pop()

        for text, start_pos in self._complete_segment_args(
            cmd_name, arg_tokens, has_trailing_space
        ):
            yield Completion(text=text, start_position=start_pos)


@dataclass
class Arg:
    shell: Shell
    name: str
    description: str = ""

    def validate(self, value: str) -> bool:
        return True

    def complete(self, value: str) -> list[str]:
        return []


@dataclass
class PathArg(Arg):
    def validate(self, value: str) -> bool:
        return self.shell.cwd.retrieve_path(value, self.shell.root) is not None

    def complete(self, value: str) -> list[str]:
        return self.shell._complete_path(value)


@dataclass
class OptionsArg(Arg):
    options: list[str] = field(default_factory=list)

    def validate(self, value: str) -> bool:
        return value in self.options

    def complete(self, value: str) -> list[str]:
        return [opt for opt in self.options if opt.startswith(value)]


@dataclass
class StringArg(Arg):
    pass


@dataclass
class CommandArg(Arg):
    def validate(self, value: str) -> bool:
        return value in self.shell.commands

    def complete(self, value: str) -> list[str]:
        return [cmd for cmd in self.shell.commands if cmd.startswith(value)]


class StopExecution(Exception):
    pass


vanguard_shell = Shell(
    "temp-628",
    {
        "Jace": "jace_123",
        "Vance": "a%gj@spd$%GD2D",
        "guest": "password",
        "root": "VanguardSystems",
    },
)
vanguard_shell.set_root(
    Folder(
        "",
        [
            Folder(
                "Desktop",
                [
                    # File("observation.txt", ["Hello, World!"]),
                    Folder(
                        "executables",
                        [
                            File(
                                "list.ex",
                                ["ls"],
                                access=AccessBuilder.read_only(
                                    vanguard_shell.is_superuser
                                ),
                            ),
                            File(
                                "cleanup.ex",
                                [
                                    "rn /Desktop/finances _rm",
                                    "lock /Desktop/_rm jace_123",
                                    "rm /Desktop/_rm",
                                    "echo 'Cleanup complete.'",
                                ],
                                access=AccessBuilder.read_only(
                                    vanguard_shell.is_superuser
                                ),
                            ),
                        ],
                    ),
                    Folder(
                        "_rm",
                        [
                            File(
                                "budget.txt",
                                [
                                    "Neurological research: $1000",
                                    "Space exploration: $5000",
                                    "Bribes: $10000",
                                ],
                                access=AccessBuilder.read_only(
                                    vanguard_shell.is_superuser
                                ),
                            )
                        ],
                        access=AccessBuilder.no_access(vanguard_shell.is_superuser),
                        data={"password": "jace_123"},
                    ),
                    File(
                        "Employee_Records.txt",
                        [
                            "Jace - Senior Researcher",
                            "Vance - Head of Security",
                        ],
                    ),
                ],
            ),
            Folder(
                "log",
                [
                    File(
                        "access.log",
                        [
                            "2022-05-15 13:47:22 - User 'Jace' accessed /Desktop/finances",
                            "",
                            "2022-05-17 09:12:05 - User 'Vance' accessed /log/access.log",
                        ],
                        # access=AccessBuilder.default()
                        # .read(combine_access(lambda: input("Enter password: ") == "12345"))
                        # .write(is_superuser),
                    ),
                    File(
                        "error.log",
                        [
                            "2022-05-16 11:23:45 - Jace> sudo ex /Desktop/executables/cleanup.ex: rm: Access denied."
                        ],
                    ),
                    File(
                        "comms.log",
                        [
                            "Jace > Vance: Hey, my home account got hacked. Can you help me out?",
                            "Vance > Jace: Come on! You need to stop using the same password for everything.",
                        ],
                    ),
                ],
            ),
            Folder(
                "Home",
                [
                    Folder(
                        "Jace",
                        [
                            File(
                                "keylogger.ex",
                                [],
                                access=AccessBuilder.default()
                                .write(lambda: False)
                                .read(lambda: False),
                            ),
                            File(
                                "keylogger.log",
                                random.sample(
                                    [
                                        f"{random.choice(['Jace', 'Vance', 'guest'])}: {''.join(random.choice('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ') for _ in range(random.randint(10, 50)))}"
                                        for _ in range(9999)
                                    ]
                                    + ["guest: login Vance a%gj@spd$%GD2D"],
                                    k=10000,
                                ),
                            ),
                            File(
                                "journal.log",
                                [
                                    "2022-05-13: I've set up a keylogger - Hopefully I can catch Vance's password and get into his account.",
                                    "2022-05-14: I think I got it! His password is a%gj",
                                    "End of log.",
                                ],
                            ),
                        ],
                        access=AccessBuilder.no_access(
                            vanguard_shell.combine_access(
                                lambda: vanguard_shell.current_user == "Jace"
                            )
                        ),
                    ),
                    Folder(
                        "Vance",
                        [
                            File(
                                "note.txt",
                                [
                                    "This is the end of the game so far. Congratulations, you won!"
                                ],
                            )
                        ],
                        access=AccessBuilder.no_access(
                            vanguard_shell.combine_access(
                                lambda: vanguard_shell.current_user == "Vance"
                            )
                        ),
                    ),
                ],
            ),
        ],
        access=AccessBuilder.no_access(
            lambda: vanguard_shell.current_user in vanguard_shell.users
        ),
    )
)

rocket_shell = Shell("vanguard", {"vanguard": "", "root": "vanguard"})
rocket_shell.set_root(Folder("", [File("Hi.txt", ["Hi"])]))


home_shell = Shell("home", {"home": "", "root": "home"})
home_shell.set_root(
    Folder(
        "",
        [
            Folder(
                "_mail",
                [
                    File(
                        "mail_0.txt",
                        [
                            "Re: Meeting tomorrow",
                            "Vance@vanguardsystems.com",
                            "Jace@vanguardsystems.com",
                            "Hey Jace, just a reminder about the meeting tomorrow.",
                        ],
                    )
                ],
                access=AccessBuilder.no_access(),
            )
        ],
    )
)


existing_shells: dict[Shell, str | None] = {
    vanguard_shell: None,
    rocket_shell: "r0ck3t",
    # home_shell: "HHeLiBeBCNOFNeNaMgAlSiPSClArKCa"
    home_shell: "home",
}


loaded_shell = vanguard_shell


def unified_cmd(
    name: str,
    description: str = "",
    usage: str | None = None,
    positional_args: Callable[[Shell], list[Arg]] | None = None,
    named_args: Callable[[Shell], dict[str, Arg]] | None = None,
    flags: set[str] | None = None,
):
    def decorator(
        func: Callable[[Shell, list[str], Callable[[str], Any], list[str] | None], Any],
    ):
        for shell in existing_shells:
            shell.cmd(
                name,
                description,
                usage,
                positional_args(shell) if positional_args else None,
                named_args(shell) if named_args else None,
                flags,
            )(func)
        return func

    return decorator


# @vanguard_shell.cmd("exit", "Exit the terminal")
# @rocket_shell.cmd("exit", "Exit the terminal")
@unified_cmd("exit", "Exit the terminal")
def exit_terminal(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    shell.running = False


# @vanguard_shell.cmd(
#     "cd",
#     "Change the current directory",
#     "cd <folder_name>",
#     positional_args=[PathArg(vanguard_shell, "folder", "Target folder")],
# )
# @rocket_shell.cmd(
#     "cd",
#     "Change the current directory",
#     "cd <folder_name>",
#     positional_args=[PathArg(rocket_shell, "folder", "Target folder")],
# )
@unified_cmd(
    "cd",
    "Change the current directory",
    "cd <folder_name>",
    positional_args=lambda shell: [PathArg(shell, "folder", "Target folder")],
)
def change_directory(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if piped:
        folder_name = piped[0]
    else:
        if len(args) < 1:
            out("Missing folder name.")
            raise StopExecution
        folder_name = args[0]
    next_folder = shell.get(folder_name, Folder)
    if next_folder is not None:
        shell.cwd = next_folder
        log_access(shell, f"accessed {next_folder.path}")
    else:
        out(f"Folder {folder_name} not found.")
        raise StopExecution


# @vanguard_shell.cmd("ls", "List the contents of the current directory")
# @rocket_shell.cmd("ls", "List the contents of the current directory")
@unified_cmd("ls", "List the contents of the current directory")
def list_contents(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if shell.current_user not in shell.users:
        out("Access denied.")
        raise StopExecution
    for content in shell.cwd.contents:
        if content.can_view():
            out(content.name)


def log_access(shell: Shell, message: str, path: str = "/log/access.log"):
    access_log = shell.get(path, File, bypass_access=True)
    if access_log is not None:
        access_log.content.append(
            f"{datetime.now().strftime("%Y-%m-%d %H:%M:%S")} - {message}"
        )


# @vanguard_shell.cmd(
#     "rd",
#     "Print out the contents of a file",
#     "rd <file_name>",
#     positional_args=[PathArg(vanguard_shell, "file", "Target file")],
# )
# @rocket_shell.cmd(
#     "rd",
#     "Print out the contents of a file",
#     "rd <file_name>",
#     positional_args=[PathArg(rocket_shell, "file", "Target file")],
# )
@unified_cmd(
    "rd",
    "Print out the contents of a file",
    "rd <file_name>",
    positional_args=lambda shell: [PathArg(shell, "file", "Target file")],
)
def read_file(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if piped:
        file_name = piped[0]
    else:
        if len(args) < 1:
            # out("Missing file name.")
            raise StopExecution("Missing file name.")
        file_name = args[0]
    file = shell.get(file_name, File)
    if file is not None:
        log_access(shell, f"User '{shell.current_user}' accessed {file.path}")
        file.for_line(out)
    else:
        # out(f"File {file_name} not found.")
        raise StopExecution(f"File {file_name} not found.")


@vanguard_shell.cmd(
    "rn",
    "Rename a file or folder",
    "rn <old_name> <new_name>",
    positional_args=[
        PathArg(vanguard_shell, "old", "Target file or folder"),
        StringArg(vanguard_shell, "new", "New name"),
    ],
)
def rename(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) < 1:
        # out("Missing original name.")
        raise StopExecution("Missing original name.")
    if len(args) < 2:
        # out("Missing new name.")
        raise StopExecution("Missing new name.")

    old_name = args[0]
    new_name = args[1]

    content = shell.get(old_name, File | Folder)
    if content is None:
        # out(f"File or folder {old_name} not found.")
        raise StopExecution(f"File or folder {old_name} not found.")

    conflict = shell.get(
        content.path.removesuffix(content.name) + new_name,
        File | Folder,
        bypass_access=True,
    )
    if conflict is not None:
        # out(f"A file or folder with name {new_name} already exists.")
        raise StopExecution(f"A file or folder with name {new_name} already exists.")

    log_access(
        shell, f"User '{shell.current_user}' renamed {content.path} to {new_name}"
    )
    content.update_name(new_name)


@vanguard_shell.cmd(
    "rm",
    "Delete a file or folder",
    "rm <name>",
    positional_args=[PathArg(vanguard_shell, "name", "Target file or folder")],
)
@access(lambda: False)
def _delete(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    pass


@vanguard_shell.cmd(
    "ex",
    "Execute a file",
    "ex <file_name>",
    positional_args=[PathArg(vanguard_shell, "file", "Target file")],
)
def execute_file(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if piped:
        file_name = piped[0]
    else:
        if len(args) < 1:
            # out("Missing file name.")
            raise StopExecution("Missing file name.")
        file_name = args[0]

    file = shell.get(file_name, File)
    if file is None:
        # out(f"File {file_name} not found.")
        raise StopExecution(f"File {file_name} not found.")

    log_access(shell, f"User '{shell.current_user}' accessed {file.path}")
    content = file.content
    # file.for_line(lambda line: shell.run_commands(parse_commands(line)))
    for line in content:
        try:
            shell.run_commands(parse_commands(line))
        except StopExecution as e:
            raise StopExecution(f"{line}: {e}")


@vanguard_shell.cmd(
    "echo",
    "Print a message to the output buffer",
    "echo <message>",
    positional_args=[StringArg(vanguard_shell, "message", "Message to print")],
)
def echo(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if piped:
        message = " ".join(piped)
    else:
        if len(args) < 1:
            # out("Missing message.")
            raise StopExecution("Missing message.")
        message = " ".join(args)
    out(message)


@unified_cmd(
    "find",
    "Find files or folders by name",
    "find <name> [--exact | -e] [--type | -t <file|folder>]",
    positional_args=lambda shell: [StringArg(shell, "name", "Name to search for")],
    named_args=lambda shell: {
        "type": OptionsArg(
            shell,
            "type",
            "Filter results by type (file or folder)",
            ["file", "folder"],
        ),
    },
    flags={"exact", "e"},
)
def find(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    flags, flag_values, positional_args = parse_args(
        args, {"exact", "e"}, {"type", "t"}
    )

    search = positional_args[0] if positional_args else ""

    results = shell.cwd.find(search, has_flag(flags, {"exact", "e"}))

    searchType = flag_values.get("type") or flag_values.get("t")
    if searchType:
        if searchType not in {"file", "folder"}:
            # out(f"Invalid type: {searchType}. Must be 'file' or 'folder'.")
            raise StopExecution(
                f"Invalid type: {searchType}. Must be 'file' or 'folder'."
            )

        results = [
            result
            for result in results
            if (isinstance(result, File) and searchType == "file")
            or (isinstance(result, Folder) and searchType == "folder")
        ]

    for result in results:
        if result.can_view():
            out(result.path)
    log_access(shell, f"User '{shell.current_user}' searched for {search}")


@vanguard_shell.cmd("pwd", "Print the current working directory")
def print_working_directory(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    out(shell.cwd.path)


@vanguard_shell.cmd(
    "path",
    "Print the full path of a file or folder",
    "path <name>",
    positional_args=[PathArg(vanguard_shell, "name", "Target file or folder")],
)
def print_path(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if piped:
        name = piped[0]
    else:
        if len(args) < 1:
            # out("Missing name.")
            raise StopExecution("Missing name.")
        name = args[0]

    content = shell.get(name, File | Folder)
    if content is None:
        # out(f"File or folder {name} not found.")
        raise StopExecution(f"File or folder {name} not found.")
    else:
        out(content.path)


@vanguard_shell.cmd(
    "filter",
    "Filter the output of a command by a keyword",
    "filter <keyword> [--exact | -e]",
    positional_args=[StringArg(vanguard_shell, "keyword", "Keyword to filter by")],
    named_args={
        "exact": Arg(vanguard_shell, "exact", "Filter for an exact match"),
    },
)
def filter_output(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if piped is None:
        # out("No input to filter.")
        raise StopExecution("No input to filter.")

    # if len(args) < 1:
    #     out("Missing keyword.")
    #     raise StopExecution

    flags, _, positional_args = parse_args(args, {"exact", "e"})

    keyword = " ".join(positional_args) if positional_args else ""
    if has_flag(flags, {"exact", "e"}):
        for line in piped:
            if line == keyword:
                out(line)
    else:
        for line in piped:
            if keyword in line:
                out(line)


@vanguard_shell.cmd(
    "mk",
    "Create a new file",
    "mk <file_name>",
    positional_args=[PathArg(vanguard_shell, "file", "Target file")],
)
def create_file(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if not shell.is_superuser():
        # out("Access denied.")
        raise StopExecution("Access denied.")
    if len(args) < 1:
        # out("Missing file name.")
        raise StopExecution("Missing file name.")
    file_name = args[0]

    conflict = shell.get(file_name, File)
    if conflict is not None:
        # out(f"A file named {file_name} already exists.")
        raise StopExecution(f"A file named {file_name} already exists.")

    path = "/".join(file_name.split("/")[:-1])
    parent = shell.get(path, Folder, True) if path else shell.cwd
    if parent is None:
        # out(f"Parent folder {path} not found.")
        raise StopExecution(f"Parent folder {path} not found.")

    new_file = File(file_name.split("/")[-1], [])
    parent.add_content(new_file)
    log_access(shell, f"User '{shell.current_user}' created file {args[0]}")


@vanguard_shell.cmd(
    "mkdir",
    "Create a new folder",
    "mkdir <folder_name>",
    positional_args=[PathArg(vanguard_shell, "folder", "Target folder")],
)
def create_folder(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) < 1:
        # out("Missing folder name.")
        raise StopExecution("Missing folder name.")

    folder_name = args[0]

    conflict = shell.get(folder_name, Folder)
    if conflict is not None:
        # out(f"A folder named {folder_name} already exists.")
        raise StopExecution(f"A folder named {folder_name} already exists.")

    path = "/".join(folder_name.split("/")[:-1])
    parent = shell.get(path, Folder, True) if path else shell.cwd
    if parent is None:
        # out(f"Parent folder {path} not found.")
        raise StopExecution(f"Parent folder {path} not found.")

    new_folder = Folder(folder_name.split("/")[-1], [])
    parent.add_content(new_folder)


@vanguard_shell.cmd("su", "Toggle superuser mode")
# @access(lambda: input("Enter superuser password: ") == "root")
def toggle_superuser(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if not shell.superuser and input("Enter superuser password: ") != "root":
        # out("Incorrect password.")
        raise StopExecution("Incorrect password.")
    shell.superuser = not shell.superuser
    out(f"Superuser mode {'enabled' if shell.superuser else 'disabled'}.")


@vanguard_shell.cmd(
    "sudo",
    "Run a command with superuser privileges",
    "sudo <command>",
    positional_args=[StringArg(vanguard_shell, "command", "Command to run")],
)
@access(lambda: input("Enter superuser password: ") == "root")
def sudo(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) < 1:
        # out("Missing command.")
        raise StopExecution("Missing command.")
    with shell.elevated():
        shell._run_command(args[0], args[1:], out, piped)


notes: list[str] = [
    "There seems to be a guest account on the system - We've discovered that the password is 'password'. For a high tech company, they sure are bad at security.",
]


@vanguard_shell.cmd(
    "note",
    "Take a note",
    "note <note_content>",
    positional_args=[StringArg(vanguard_shell, "content", "Content of the note")],
)
def note(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) < 1:
        # out("Missing note content.")
        raise StopExecution("Missing note content.")
    notes.append(" ".join(args))


@vanguard_shell.cmd("notes", "List all notes")
def list_notes(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(notes) == 0:
        out("No notes found.")
    else:
        for i, note in enumerate(notes, start=1):
            out(f"{i}. {note}")


@vanguard_shell.cmd(
    "lock",
    "Lock a file or folder",
    "lock <name> [password]",
    positional_args=[
        PathArg(vanguard_shell, "name", "Target file or folder"),
        StringArg(vanguard_shell, "password", "Password to lock with"),
    ],
)
def lock(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if not shell.is_superuser():
        # out("Access denied.")
        raise StopExecution("Access denied.")
    if len(args) < 1:
        # out("Missing name.")
        raise StopExecution("Missing name.")

    name = args[0]
    password = args[1] if len(args) > 1 else None

    content = shell.get(name, File | Folder)
    if content is None:
        # out(f"File or folder {name} not found.")
        raise StopExecution(f"File or folder {name} not found.")

    if content.data.get("password"):
        # out(f"File or folder {name} is already locked.")
        raise StopExecution(f"File or folder {name} is already locked.")

    content.access.view(shell.is_superuser)
    content.data["password"] = password or input("Enter password to lock: ")


@vanguard_shell.cmd(
    "unlock",
    "Unlock a file or folder",
    "unlock <name> [password]",
    positional_args=[
        PathArg(vanguard_shell, "name", "Target file or folder"),
        StringArg(vanguard_shell, "password", "Password to unlock with"),
    ],
)
def unlock(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) < 1:
        # out("Missing name.")
        raise StopExecution("Missing name.")

    name = args[0]
    password = args[1] if len(args) > 1 else input("Enter password to unlock: ")

    content = shell.get(name, File | Folder, bypass_access=True)
    if content is None:
        # out(f"File or folder {name} not found.")
        raise StopExecution(f"File or folder {name} not found.")

    if not content.data.get("password"):
        # out(f"File or folder {name} is not locked.")
        raise StopExecution("File or folder {name} is not locked.")

    if content.data.get("password") != password:
        # out(f"Incorrect password for {name}.")
        raise StopExecution("Incorrect password for {name}.")

    content.data["password"] = None
    content.access = content.access.view(lambda: True)


@vanguard_shell.cmd(
    "for",
    "Run a command for each line of input",
    "for <command>",
    positional_args=[CommandArg(vanguard_shell, "command", "Command to run")],
)
def for_each_line(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) < 1:
        # out("Missing command.")
        raise StopExecution("Missing command.")

    command = args[0]
    args = args[1:]

    for line in piped or []:
        shell._run_command(command, args, out, [line])


# @vanguard_shell.cmd(
#     "help",
#     "Show this help message",
#     "help [command]",
#     positional_args=[CommandArg(vanguard_shell, "command", "Command to show help for")],
# )
# @rocket_shell.cmd(
#     "help",
#     "Show this help message",
#     "help [command]",
#     positional_args=[CommandArg(rocket_shell, "command", "Command to show help for")],
# )
@unified_cmd(
    "help",
    "Show this help message",
    "help [command]",
    positional_args=lambda shell: [
        CommandArg(shell, "command", "Command to show help for")
    ],
)
def help(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) > 0:
        command_name = args[0]
        if command_name in shell.commands:
            command = shell.commands[command_name]
            out(f"{command.name}: {command.description} ({command.usage})")
        else:
            out(f"Unknown command: {command_name}")
    else:
        out("Available commands:")
        for command in shell.commands.values():
            out(f"{command.name}: {command.description} ({command.usage})")
        out("")


@vanguard_shell.cmd(
    "login",
    "Login as a user",
    "login <username> [password]",
    positional_args=[
        OptionsArg(
            vanguard_shell,
            "username",
            "Username",
            options=list(vanguard_shell.users.keys()),
        ),
        StringArg(vanguard_shell, "password", "Password"),
    ],
)
def login(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    if len(args) < 1:
        # out("Missing username.")
        raise StopExecution("Missing username.")

    username = args[0]
    password = args[1] if len(args) > 1 else input("Enter password: ")
    if username in shell.users and shell.users[username] == password:
        shell.current_user = username
        out(f"Logged in as {username}.")
    else:
        # out("Invalid username or password.")
        raise StopExecution("Invalid username or password.")


@vanguard_shell.cmd("users", "List all users")
def list_users(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    out("Users:")
    for user in shell.users:
        out(f"- {user}")


class WindowBuilder:
    def __init__(self, width: int, height: int, title: str, center_title: bool = True):
        self.width = width
        self.height = height
        self.title = title
        self.content: list[str] = []
        self.content.append("┌" + "─" * (width - 2) + "┐")
        self.content.append(
            "│"
            + (title.center(width - 2) if center_title else title.ljust(width - 2))
            + "│"
        )
        # self.content.append("├" + "─" * (width - 2) + "┤")

    def add_section(self, section_title: str | None = None, center: bool = True):
        self.content.append("├" + "─" * (self.width - 2) + "┤")
        if section_title is not None:
            self.content.append(
                "│"
                + (
                    section_title.center(self.width - 2)
                    if center
                    else section_title.ljust(self.width - 2)
                )
                + "│"
            )

    def add_line(self, line: str, center: bool = False):
        self.content.append(
            "│"
            + (line.center(self.width - 2) if center else line.ljust(self.width - 2))
            + "│"
        )

    def build(self) -> list[str]:
        self.content.append("└" + "─" * (self.width - 2) + "┘")
        return self.content


@home_shell.cmd(
    "mail",
    "Launch the mail client",
)
def mail_client(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    mail_folder = shell.get("_mail", Folder, bypass_access=True)
    if mail_folder is None:
        raise StopExecution("An unexpected error occurred.")

    while True:
        width = 80
        height = 20
        builder = WindowBuilder(width, height, "Mail Client")
        builder.add_section("Inbox")

        for i, content in enumerate(mail_folder.contents):
            if isinstance(content, File) and i < height - 4:
                builder.add_line(f" {i} │ {content.content[0]}")

        for line in builder.build():
            out(line)

        while True:
            user_input = input(
                "Enter the number of the email to read (or 'q' to exit): "
            )
            if user_input.lower() == "q":
                return
            try:
                index = int(user_input)
                if 0 <= index < len(mail_folder.contents):
                    email = mail_folder.contents[index]
                    if isinstance(email, File):
                        email_builder = WindowBuilder(
                            width, height, f"Email: {email.content[0]}"
                        )
                        email_builder.add_section(f"From: {email.content[1]}")
                        email_builder.add_line(f"To: {email.content[2]}", center=True)
                        email_builder.add_section()
                        for line in email.content[3:]:
                            email_builder.add_line(line)
                        print("\n".join(email_builder.build()))
                        input("Press Enter to return to the mail client...")
                        break
                    else:
                        out("Invalid selection.")
                else:
                    out("Invalid selection.")
            except ValueError:
                out("Invalid input.")


shells: dict[str, Shell] = {
    "vanguard": vanguard_shell,
    "rocket": rocket_shell,
    "home": home_shell,
}


# @vanguard_shell.cmd(
#     "sh",
#     "Change shell",
#     "sh <shell_name>",
#     positional_args=[
#         OptionsArg(
#             vanguard_shell, "shell_name", "Shell name", options=list(shells.keys())
#         )
#     ],
# )
# @rocket_shell.cmd(
#     "sh",
#     "Change shell",
#     "sh <shell_name>",
#     positional_args=[
#         OptionsArg(
#             rocket_shell, "shell_name", "Shell name", options=list(shells.keys())
#         )
#     ],
# )
@unified_cmd(
    "sh",
    "Switch host shell",
    "sh <shell_name> [password]",
    positional_args=lambda shell: [
        OptionsArg(shell, "shell_name", "Shell name", options=list(shells.keys())),
        StringArg(shell, "password", "Password for the shell"),
    ],
)
def change_shell(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
):
    global loaded_shell
    if len(args) < 1:
        # out("Missing shell name.")
        raise StopExecution("Missing shell name.")

    shell_name = args[0]

    password: str | None = None
    if len(args) > 1:
        password = args[1]
    if shell_name in shells:
        shell_to_load = shells[shell_name]
        if loaded_shell == shell_to_load:
            # out(f"Shell {shell_name} already loaded.")
            raise StopExecution(f"Shell {shell_name} already loaded.")
        if existing_shells[shell_to_load] is not None:
            password = password or input(f"Enter password for shell {shell_name}: ")
            if password != existing_shells[shell_to_load]:
                # out("Incorrect password.")
                raise StopExecution("Incorrect password.")
        loaded_shell = shells[shell_name]
        out(f"Switched to {shell_name} shell.")
    else:
        # out(f"Shell {shell_name} not found.")
        raise StopExecution(f"Shell {shell_name} not found.")


def split_pipes_and_strings(command: str) -> list[str]:
    out: list[str] = []
    in_string = False
    current_output = ""
    for char in command:
        if char == '"':
            in_string = not in_string
            continue
        elif char == "|" and not in_string:
            out.append(current_output)
            current_output = ""
            continue
        current_output += char
    out.append(current_output)
    return out


@dataclass
class ParsedCommand:
    command: str
    args: list[str]
    output_file: str | None = None
    append_output_file: bool = False
    is_piped: bool = False


def parse_commands(commands: str) -> list[ParsedCommand]:
    parsed_commands: list[ParsedCommand] = []
    current_command = ""
    in_string = False
    escape_next = False
    current_args: list[str] = []
    in_command = True
    current_arg = ""
    output_file: str | None = None
    in_output_file = False
    append_output_file = False
    for i, char in enumerate(commands):
        if escape_next:
            if in_output_file:
                output_file = (output_file or "") + char
            elif in_command:
                current_command += char
            else:
                current_arg += char
            escape_next = False
            continue
        if char == '"':
            in_string = not in_string
            continue
        if char == "\\":
            escape_next = True
            continue
        if char == " " and not in_string:
            if in_command and current_command:
                in_command = False
                continue
            elif not in_output_file:
                if current_arg:
                    current_args.append(current_arg)
                    current_arg = ""
                continue
            else:
                if output_file is not None:
                    in_output_file = False
                continue
        if char == ">" and not in_string:
            if i > 0 and commands[i - 1] == ">":
                append_output_file = True
                continue
            else:
                if current_arg:
                    current_args.append(current_arg)
                    current_arg = ""
                in_output_file = True
                output_file = None
                continue

        if char == "|" and not in_string:
            if output_file is not None:
                print("Error: Cannot pipe after redirecting output to a file.")
                return []
            if current_arg:
                current_args.append(current_arg)
                current_arg = ""
            parsed_commands.append(
                ParsedCommand(
                    current_command, current_args, output_file, append_output_file, True
                )
            )
            current_command = ""
            output_file = None
            current_args = []
            in_command = True
            in_output_file = False
            append_output_file = False
            continue

        if char == ";" and not in_string:
            if current_arg:
                current_args.append(current_arg)
                current_arg = ""
            parsed_commands.append(
                ParsedCommand(
                    current_command,
                    current_args,
                    output_file,
                    append_output_file,
                    False,
                )
            )
            current_command = ""
            output_file = None
            current_args = []
            in_command = True
            in_output_file = False
            append_output_file = False
            continue

        if in_output_file:
            output_file = (output_file or "") + char
        elif in_command:
            current_command += char
        else:
            current_arg += char

    if current_arg:
        current_args.append(current_arg)
    if current_command:
        parsed_commands.append(
            ParsedCommand(
                current_command, current_args, output_file, append_output_file, False
            )
        )
    return parsed_commands


def run_shell():
    history = prompt_toolkit.history.InMemoryHistory()
    session = prompt_toolkit.PromptSession(history=history)
    while loaded_shell.running:
        user_input = ""
        try:
            prompt = f"[{loaded_shell.current_user}] {loaded_shell.cwd.path}> "
            user_input = session.prompt(
                prompt,
                completer=TerminalCompleter(loaded_shell),
            )
            loaded_shell.run_commands(parse_commands(user_input))
        except StopExecution as e:
            print(f"Error: {e}")
            log_access(
                loaded_shell,
                f"{loaded_shell.current_user}> {user_input}: {e}",
                path="/log/error.log",
            )
        except KeyboardInterrupt:
            print("\nExiting terminal.")
            break
        except Exception as e:
            print(f"Error: {e}")


if __name__ == "__main__":
    os.system("cls||clear")
    print(
        "We've gained access to the terminal of a high level computer at Vanguard Industries.\nOne of their employees, Jace, has gone missing - see if you can find any useful information. We've left you a note to get started. Good luck!"
    )
    # vanguard_shell.run()
    run_shell()
    # print(
    #     parse_commands(
    #         'echo "Hello, World!" ; echo "This is a test." > output.txt ; echo "Done."'
    #     )
    # )
