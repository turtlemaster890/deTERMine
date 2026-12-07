from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import prompt_toolkit

import commands.ControlCommands
import commands.FileCommands
import Shell
from commands.Commands import log_access, unified_cmd
from commands.Parser import StringArg, parse_commands
from Completer import TerminalCompleter
from Shell import (
    StopExecution,
    vanguard_shell,
)

running: bool = True

commands.ControlCommands.register()
commands.FileCommands.register()


@unified_cmd("exit", "Exit the terminal")
def exit_terminal(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    shell.running = False


# @vanguard_shell.cmd(
#     "echo",
#     "Print a message to the output buffer",
#     "echo <message>",
#     positional_args=[StringArg(vanguard_shell, "message", "Message to print")],
# )
@unified_cmd(
    "echo",
    "Print a message to the output buffer",
    "echo <message>",
    positional_args=lambda shell: [StringArg(shell, "message", "Message to print")],
)
def echo(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if piped:
        message = " ".join(piped)
    else:
        if len(args) < 1:
            # out("Missing message.")
            raise StopExecution("Missing message.")
        message = " ".join(args)
    out(message)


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
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if len(args) < 1:
        # out("Missing note content.")
        raise StopExecution("Missing note content.")
    notes.append(" ".join(args))


@vanguard_shell.cmd("notes", "List all notes")
def list_notes(
    shell: Shell.Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if len(notes) == 0:
        out("No notes found.")
    else:
        for i, note in enumerate(notes, start=1):
            out(f"{i}. {note}")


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


# @home_shell.cmd(
#     "mail",
#     "Launch the mail client",
# )
# def mail_client(
#     shell: Shell.Shell,
#     args: list[str],
#     out: Callable[[str], Any],
#     piped: list[str] | None = None,
# ):
#     mail_folder = shell.get("_mail", Folder, bypass_access=True)
#     if mail_folder is None:
#         raise StopExecution("An unexpected error occurred.")

#     while True:
#         width = 80
#         height = 20
#         builder = WindowBuilder(width, height, "Mail Client")
#         builder.add_section("Inbox")

#         mails: list[File] = []

#         for i, content in enumerate(
#             [
#                 file
#                 for file in mail_folder.contents
#                 if isinstance(file, File) and file.name.endswith(".txt")
#             ]
#         ):
#             if i < height - 4:
#                 mails.append(content)
#                 builder.add_line(f" {i} │ {content.content[0]}")

#         for line in builder.build():
#             out(line)

#         while True:
#             user_input = input(
#                 "Enter the number of the email to read (or 'q' to exit): "
#             )
#             if user_input.lower() == "q":
#                 return
#             try:
#                 index = int(user_input)
#                 if 0 <= index < len(mails):
#                     email = mails[index]
#                     if isinstance(email, File):
#                         email_builder = WindowBuilder(
#                             width, height, f"Email: {email.content[0]}"
#                         )
#                         email_builder.add_section(f"From: {email.content[1]}")
#                         email_builder.add_line(f"To: {email.content[2]}", center=True)
#                         email_builder.add_section()
#                         for line in email.content[3:]:
#                             email_builder.add_line(line)
#                         print("\n".join(email_builder.build()))
#                         if "responses" in email.data:
#                             print("\nResponses:")
#                             responses: list[str] = list(email.data["responses"].keys())
#                             for i, response in enumerate(responses, start=1):
#                                 print(f"{i}. {response}")
#                             response_input = input(
#                                 "Enter the number of the response to send (or 'q' to exit): "
#                             )
#                             if response_input.lower() == "q":
#                                 break
#                             try:
#                                 response_index = int(response_input) - 1
#                                 if 0 <= response_index < len(responses):
#                                     response = responses[response_index]
#                                     print(f"Response sent: {response}")
#                                     mail_folder.add_content(
#                                         File(
#                                             f"mail_{len(mails)}.txt",
#                                             [
#                                                 f"Re: {email.content[0]}",
#                                                 email.content[2],
#                                                 email.content[1],
#                                                 response,
#                                             ],
#                                         )
#                                     )
#                                     with shell.elevated():
#                                         for line in email.data["responses"][response]:
#                                             shell.run_commands(parse_commands(line))
#                                     break
#                                 else:
#                                     out("Invalid selection.")
#                             except ValueError:
#                                 out("Invalid input.")
#                         else:
#                             input("Press Enter to return to the mail client...")
#                             break
#                     else:
#                         out("Invalid selection.")
#                 else:
#                     out("Invalid selection.")
#             except ValueError:
#                 out("Invalid input.")


shell = Shell.home_shell.subshell()


def run_shell():
    history = prompt_toolkit.history.InMemoryHistory()
    session = prompt_toolkit.PromptSession(history=history)
    while shell.running:
        user_input = ""
        try:
            prompt = f"[{shell.current_user}] {shell.cwd.path}> "
            user_input = session.prompt(
                prompt,
                completer=TerminalCompleter(shell),
            )
            shell.run_commands(parse_commands(user_input))
        except StopExecution as e:
            print(f"Error: {e}")
            log_access(
                shell,
                f"{shell.current_user}> {user_input}: {e}",
                path="/log/error.log",
            )
        except KeyboardInterrupt:
            print("\nExiting terminal.")
            break
        # except Exception as e:
        #     print(f"Error: {e}")


if __name__ == "__main__":
    # file = File("test.txt", ["This is a test file.", "It has multiple lines."])
    # editor = FileEditor(file)
    # editor.run()

    os.system("cls||clear")
    print("You have new mail! Type 'mail' to check your inbox.")
    run_shell()
    # desktop = Desktop([Shell.vanguard_shell, Shell.home_shell], default_shell=Shell.home_shell)
    # desktop.run()
