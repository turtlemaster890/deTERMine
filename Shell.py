import random
from collections.abc import Callable
from contextlib import contextmanager
from typing import Any, TypeVar, overload

import prompt_toolkit

from Access import AccessBuilder
from commands.Parser import Arg, Command, ParsedCommand, get_args, parse_commands
from Completer import TerminalCompleter
from Internals import File, Folder

T = TypeVar("T", File, Folder)


class StopExecution(Exception):
    pass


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
                "_mail",
                [
                    File(
                        "mail_0.txt",
                        [
                            "Re: Meeting tomorrow",
                            "Vance@vanguardsystems.com",
                            "Jace@vanguardsystems.com",
                            "jace, ",
                            "i don't know what Proof you think you've found, but i cAn aSSure you that i have no knoWledge Of any missing foldeR.",
                            "please stop trying to finD trouble where there IS none.",
                            "haVe A GoOd daY,",
                            "vance",
                        ],
                    )
                ],
                access=AccessBuilder.no_access(vanguard_shell.is_superuser),
            ),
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
                                # access=AccessBuilder.read_only(
                                #     vanguard_shell.is_superuser
                                # ),
                                access=AccessBuilder.default()
                                .write(lambda: False)
                                .read(
                                    lambda: vanguard_shell.is_superuser()
                                    or input("Enter password: ") == "VAGOY"
                                ),
                                # data={"password": "VAGOY"},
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
                            "2022-05-17 09:12:05 - User 'Vance' accessed /log/access.log",
                            "2022-05-21 10:15:32 - User 'Vance' switched to shell 'rocket'",
                        ],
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
                                        for _ in range(9998)
                                    ]
                                    + ["guest: login Vance a%gj@spd$%GD2D"]
                                    + ["Vance: sh rocket r0ck3t"],
                                    k=10000,
                                ),
                            ),
                            File(
                                "journal.log",
                                [
                                    "2022-05-13: I've set up a keylogger - Hopefully I can catch Vance's password and get into his account.",
                                    "2022-05-14: I think I got it! His password starts with a%gj",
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
                            "ł₦QɄłⱤɎ",
                            "anon@h389fhs4hgn.zy",
                            "yalpre@privateeyes.net",
                            "Hello,",
                            "I have an important case for you.",
                            "I have reason to believe that a high level employee",
                            "at Vanguard Industries has gone missing.",
                            "This is a very sensitive case, so don't tell anyone.",
                            "I've managed to get you acccess to a terminal of one of their computers -",
                            "The password for their guest account is 'password'.",
                            "You can access the terminal by running 'sh vanguard'.",
                            "Good luck.",
                        ],
                        data={
                            "responses": {
                                "I'm on it.": [
                                    "rn /_mail/mail_on_it mail_on_it.txt",
                                    "rr /_mail/mail_0.txt",
                                ],
                                "No thanks.": [
                                    "echo Goodbye then.",
                                    "rr /_mail/mail_0.txt",
                                ],
                            }
                        },
                    ),
                    File(
                        "mail_on_it",
                        [
                            "Re: Re: ł₦QɄłⱤɎ",
                            "anon@h389fhs4hgn.zy",
                            "yalpre@privateeyes.net",
                            "Hello,",
                            "Do you have any updates on the case? I need to know how much",
                            "the company has spent on space exploration.",
                        ],
                        data={
                            "responses": {
                                "$10000": [
                                    "echo That doesn't quite lign up with my calculations. Please check again.",
                                ],
                                "$1250": [
                                    "echo That doesn't quite lign up with my calculations. Please check again.",
                                ],
                                "$5000": [
                                    "rn /_mail/mail_rocket_hack mail_rocket_hack.txt",
                                    "rr /_mail/mail_on_it.txt",
                                ],
                            }
                        },
                    ),
                    File(
                        "mail_rocket_hack",
                        [
                            "Re: Re: Re: Re: ł₦QɄłⱤɎ",
                            "anon@h389fhs4hgn.zy",
                            "yalpre@privateeyes.net",
                            "Hello,",
                            "You've done well to find out how much the company has spent",
                            "on space exploration.",
                            "I have reason to believe that information about the company's employees",
                            "is being stored on a computer in their orbital rocket.",
                            "I need you to hack into the rocket's computer and find out what you can.",
                            "There might be something that could help you get into its terminal in the log",
                            "files on the Vanguard Industries computer.",
                            "Good luck.",
                        ],
                    ),
                ],
                access=AccessBuilder.no_access(home_shell.is_superuser),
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


shells: dict[str, Shell] = {
    "vanguard": vanguard_shell,
    "rocket": rocket_shell,
    "home": home_shell,
}

loaded_shell = home_shell
