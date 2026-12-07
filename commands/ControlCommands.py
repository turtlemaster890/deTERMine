from collections.abc import Callable
from typing import Any

import Shell
from Access import access
from commands.applications.Mail import MailApplication
from commands.Commands import (
    unified_cmd,
)
from commands.Parser import Arg, CommandArg, OptionsArg, StringArg, has_flag, parse_args
from desktop import Desktop
from Shell import (
    StopExecution,
    existing_shells,
    shells,
    vanguard_shell,
)


@vanguard_shell.cmd(
    "filter",
    "Filter the output of a command by a keyword",
    "filter <keyword> [--exact | -e]",
    positional_args=[StringArg(vanguard_shell, "keyword", "Keyword to filter by")],
    named_args={
        ("--exact", "-e"): Arg(vanguard_shell, "exact", "Filter for an exact match"),
    },
)
def filter_output(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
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


# @vanguard_shell.cmd("su", "Toggle superuser mode")
@unified_cmd("su", "Toggle superuser mode")
# @access(lambda: input("Enter superuser password: ") == "root")
def toggle_superuser(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if not shell.superuser and input_func("Enter superuser password: ") != "root":
        # out("Incorrect password.")
        raise StopExecution("Incorrect password.")
    shell.superuser = not shell.superuser
    out(f"Superuser mode {'enabled' if shell.superuser else 'disabled'}.")


@unified_cmd(
    "sudo",
    "Run a command with superuser privileges",
    "sudo <command>",
    positional_args=lambda shell: [CommandArg(shell, "command", "Command to run")],
)
@access(lambda: input("Enter superuser password: ") == "root")
def sudo(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if len(args) < 1:
        # out("Missing command.")
        raise StopExecution("Missing command.")
    with shell.elevated():
        shell._run_command(args[0], args[1:], out, piped)


@vanguard_shell.cmd(
    "for",
    "Run a command for each line of input",
    "for <command>",
    positional_args=[CommandArg(vanguard_shell, "command", "Command to run")],
)
def for_each_line(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if len(args) < 1:
        # out("Missing command.")
        raise StopExecution("Missing command.")

    command = args[0]
    args = args[1:]

    for line in piped or []:
        shell._run_command(command, args, out, [line])


@unified_cmd(
    "help",
    "Show this help message",
    "help [command]",
    positional_args=lambda shell: [
        CommandArg(shell, "command", "Command to show help for")
    ],
)
def help(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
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
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if len(args) < 1:
        # out("Missing username.")
        raise StopExecution("Missing username.")

    username = args[0]
    password = args[1] if len(args) > 1 else input_func("Enter password: ")
    if username in shell.users and shell.users[username] == password:
        shell.current_user = username
        out(f"Logged in as {username}.")
    else:
        # out("Invalid username or password.")
        raise StopExecution("Invalid username or password.")


@vanguard_shell.cmd("users", "List all users")
def list_users(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    out("Users:")
    for user in shell.users:
        out(f"- {user}")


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
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if len(args) < 1:
        # out("Missing shell name.")
        raise StopExecution("Missing shell name.")

    shell_name = args[0]

    password: str | None = None
    if len(args) > 1:
        password = args[1]
    if shell_name in shells:
        shell_to_load = shells[shell_name]
        if shell.environment == shell_to_load.environment:
            # out(f"Shell {shell_name} already loaded.")
            raise StopExecution(f"Shell {shell_name} already loaded.")
        if existing_shells[shell_to_load] is not None:
            password = password or input_func(
                f"Enter password for shell {shell_name}: "
            )
            if password != existing_shells[shell_to_load]:
                # out("Incorrect password.")
                raise StopExecution("Incorrect password.")
        # Shell.loaded_shell = shells[shell_name]
        shell.switch(shells[shell_name])
        out(f"Switched to {shell_name} shell.")
    else:
        # out(f"Shell {shell_name} not found.")
        raise StopExecution(f"Shell {shell_name} not found.")


@unified_cmd(
    "mail",
    "Open the mail application",
    "mail",
)
def open_mail(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    mail_app = MailApplication(shell)
    mail_app.run()


@unified_cmd(
    "dt",
    "Open the desktop application",
)
def open_desktop(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    desktop_app = Desktop([shell.subshell()], shell)
    desktop_app.run()


def register():
    pass
