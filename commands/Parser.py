from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from terminal import Shell


@dataclass
class ParsedCommand:
    command: str
    args: list[str]
    output_file: str | None = None
    append_output_file: bool = False
    is_piped: bool = False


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


@dataclass
class Arg:
    shell: Shell.Shell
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


@dataclass
class Command:
    name: str
    func: Callable[
        [Shell.Shell, list[str], Callable[[str], Any], list[str] | None], Any
    ]
    description: str = ""
    usage: str | None = None
    positional_args: list[Arg] = field(default_factory=list)
    named_args: dict[str, Arg] = field(default_factory=dict)
    flags: set[str] = field(default_factory=set)

    def __post_init__(self):
        if self.usage is None:
            self.usage = self.name


def has_flag(flags: set[str], flag: set[str]) -> bool:
    return any(f in flags for f in flag)


def get_args(command: str) -> list[str]:
    return command.split(" ")[1:]


def command_is(command: str, prefix: str) -> bool:
    if command.startswith(prefix + " "):
        return True
    return command == prefix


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
