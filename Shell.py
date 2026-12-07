from __future__ import annotations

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


class ShellEnvironment:
    def __init__(self, root: Folder, users: dict[str, str]):
        self.root = root
        self.users = users
        self.commands: dict[str, Command] = {}


class Shell:
    def __init__(
        self,
        environment: ShellEnvironment,
        current_user: str = "",
        cwd: Folder | None = None,
        # users: dict[str, str] | None = None,
        # root: Folder | None = None,
    ):
        self.environment = environment

        self.superuser: bool = False
        self.elevation_depth: int = 0
        self.current_user: str = current_user

        # self.users: dict[str, str] = users if users else {}

        self.running: bool = True

        # self.commands: dict[str, Command] = {}

        # self.root: Folder = root if root is not None else Folder("", [])

        self.cwd: Folder = cwd if cwd else environment.root

    @property
    def root(self):
        return self.environment.root

    @root.setter
    def set_root(self, value: Folder):
        self.environment.root = value

    @property
    def users(self):
        return self.environment.users

    @property
    def commands(self):
        return self.environment.commands

    # def set_root(self, root: Folder):
    #     self.root = root
    #     self.cwd = root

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
        named_args: dict[tuple[str, ...] | str, Arg] | None = None,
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
            aliases = {}
            nargs = {}
            if named_args:
                for arg in named_args:
                    if isinstance(arg, tuple) and len(arg) > 1:
                        for alias in arg[1:]:
                            aliases[alias] = named_args[arg]
                        nargs[arg[0]] = named_args[arg]
                    elif isinstance(arg, tuple) and len(arg) == 1:
                        nargs[arg[0]] = named_args[arg]

            self.commands[name] = Command(
                name,
                func,
                description,
                usage,
                list(positional_args or []),
                dict(nargs or {}),  # type: ignore
                set(flags or set()),
                aliases,
            )
            return func

        return decorator

    def is_superuser(self) -> bool:
        return self.superuser or self.elevation_depth > 0 or self.current_user == "root"

    def is_superuser_takes_shell(self, shell: Shell) -> bool:
        return self.is_superuser()

    def _listdir(self, start: str) -> list[str]:
        res: list[str] = []
        search = self.cwd.retrieve_path(start, self.root, prefer=Folder)
        if not search:
            return res
        if isinstance(search, File):
            return []
        for content in search.contents:
            if content.can_view(self):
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
                if content.can_view(self)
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

    def combine_access(
        self, condition: Callable[[Shell], bool]
    ) -> Callable[[Shell], bool]:
        def combined_condition(shell: Shell) -> bool:
            return self.is_superuser() or condition(self)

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
        if isinstance(content, expected_type) and (
            bypass_access or content.can_view(self)
        ):
            return content
        return None

    def run_command(
        self,
        command: str,
        out: Callable[[str], Any] = print,
        piped: list[str] | None = None,
        input_func: Callable[[str], str] = input,
    ):
        cmd_prefix = command.split(" ")[0]

        if cmd_prefix in self.commands:
            self.commands[cmd_prefix].func(
                self, get_args(command), out, piped, input_func
            )
        else:
            out(f"Unknown command: {cmd_prefix}")

    def run_commands(
        self,
        parsed_commands: list[ParsedCommand],
        out: Callable[[str], Any] = print,
        input_func: Callable[[str], str] = input,
    ):
        output_buffer: list[str] = []
        input_buffer: list[str] = []
        try:
            for cmd in parsed_commands:
                if cmd.is_piped:
                    output_buffer.clear()
                    self._run_command(
                        cmd.command,
                        cmd.args,
                        output_buffer.append,
                        input_buffer,
                        input_func,
                    )
                    input_buffer = output_buffer.copy()
                else:
                    if cmd.output_file:
                        file = self.get(cmd.output_file, File)
                        if file:
                            new_lines: list[str] = []
                            self._run_command(
                                cmd.command,
                                cmd.args,
                                new_lines.append,
                                input_buffer,
                                input_func,
                            )

                            if cmd.append_output_file:
                                file.set_content(
                                    [*file.get_content(self), *new_lines], self
                                )
                            else:
                                file.set_content(new_lines, self)
                        else:
                            out(f"File {cmd.output_file} not found.")
                            raise StopExecution
                    else:
                        self._run_command(
                            cmd.command,
                            cmd.args,
                            out,
                            input_buffer if input_buffer else None,
                            input_func,
                        )
                    input_buffer = []
        except StopExecution as e:
            for line in output_buffer:
                out(line)
            raise StopExecution(e)
        except (ValueError, PermissionError) as e:
            out(e)  # type: ignore

    def _run_command(
        self,
        command: str,
        args: list[str],
        out: Callable[[str], Any],
        piped: list[str] | None = None,
        input_func: Callable[[str], str] = input,
    ):
        cmd_prefix = command.split(" ")[0]

        if cmd_prefix in self.commands:
            self.commands[cmd_prefix].func(self, args, out, piped, input_func)
        else:
            out(f"Unknown command: {cmd_prefix}")

    def subshell(self) -> Shell:
        return Shell(self.environment, self.current_user, self.cwd)

    def switch(self, new_shell: Shell):
        self.environment = new_shell.environment
        self.current_user = new_shell.current_user
        self.cwd = new_shell.cwd


# class Subshell:
#     def __init__(self, shell: Shell):
#         self.shell = shell
#         self.original_shell = shell
#         self.cwd = shell.cwd

#     def run(self):
#         self.shell.run()

vanguard_env = ShellEnvironment(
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
                access=AccessBuilder.no_access(lambda s: s.is_superuser()),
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
                                    lambda s: s.is_superuser()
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
                                    lambda s: s.is_superuser()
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
                                .write(lambda s: False)
                                .read(
                                    lambda s: s.is_superuser()
                                    or input("Enter password: ") == "VAGOY"
                                ),
                                # data={"password": "VAGOY"},
                            )
                        ],
                        access=AccessBuilder.no_access(lambda s: s.is_superuser()),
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
                                .write(lambda s: False)
                                .read(lambda s: False),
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
                            lambda s: s.combine_access(
                                lambda s: s.current_user == "Jace"
                            )(s)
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
                            lambda s: s.combine_access(
                                lambda s: s.current_user == "Vance"
                            )(s)
                        ),
                    ),
                ],
            ),
        ],
        access=AccessBuilder.no_access(lambda s: s.current_user in s.users),
    ),
    {
        "Jace": "jace_123",
        "Vance": "a%gj@spd$%GD2D",
        "guest": "password",
        "root": "VanguardSystems",
    },
)

# vanguard_shell = Shell(
#     "temp-628",
#     {
#         "Jace": "jace_123",
#         "Vance": "a%gj@spd$%GD2D",
#         "guest": "password",
#         "root": "VanguardSystems",
#     },
# )

vanguard_shell = Shell(vanguard_env, current_user="temp-628")

# vanguard_shell.set_root(
#     Folder(
#         "",
#         [
#             Folder(
#                 "_mail",
#                 [
#                     File(
#                         "mail_0.txt",
#                         [
#                             "Re: Meeting tomorrow",
#                             "Vance@vanguardsystems.com",
#                             "Jace@vanguardsystems.com",
#                             "jace, ",
#                             "i don't know what Proof you think you've found, but i cAn aSSure you that i have no knoWledge Of any missing foldeR.",
#                             "please stop trying to finD trouble where there IS none.",
#                             "haVe A GoOd daY,",
#                             "vance",
#                         ],
#                     )
#                 ],
#                 access=AccessBuilder.no_access(lambda s: s.is_superuser()),
#             ),
#             Folder(
#                 "Desktop",
#                 [
#                     # File("observation.txt", ["Hello, World!"]),
#                     Folder(
#                         "executables",
#                         [
#                             File(
#                                 "list.ex",
#                                 ["ls"],
#                                 access=AccessBuilder.read_only(
#                                     lambda s: s.is_superuser()
#                                 ),
#                             ),
#                             File(
#                                 "cleanup.ex",
#                                 [
#                                     "rn /Desktop/finances _rm",
#                                     "lock /Desktop/_rm jace_123",
#                                     "rm /Desktop/_rm",
#                                     "echo 'Cleanup complete.'",
#                                 ],
#                                 access=AccessBuilder.read_only(
#                                     lambda s: s.is_superuser()
#                                 ),
#                             ),
#                         ],
#                     ),
#                     Folder(
#                         "_rm",
#                         [
#                             File(
#                                 "budget.txt",
#                                 [
#                                     "Neurological research: $1000",
#                                     "Space exploration: $5000",
#                                     "Bribes: $10000",
#                                 ],
#                                 # access=AccessBuilder.read_only(
#                                 #     vanguard_shell.is_superuser
#                                 # ),
#                                 access=AccessBuilder.default()
#                                 .write(lambda s: False)
#                                 .read(
#                                     lambda s: s.is_superuser()
#                                     or input("Enter password: ") == "VAGOY"
#                                 ),
#                                 # data={"password": "VAGOY"},
#                             )
#                         ],
#                         access=AccessBuilder.no_access(lambda s: s.is_superuser()),
#                         data={"password": "jace_123"},
#                     ),
#                     File(
#                         "Employee_Records.txt",
#                         [
#                             "Jace - Senior Researcher",
#                             "Vance - Head of Security",
#                         ],
#                     ),
#                 ],
#             ),
#             Folder(
#                 "log",
#                 [
#                     File(
#                         "access.log",
#                         [
#                             "2022-05-15 13:47:22 - User 'Jace' accessed /Desktop/finances",
#                             "2022-05-17 09:12:05 - User 'Vance' accessed /log/access.log",
#                             "2022-05-21 10:15:32 - User 'Vance' switched to shell 'rocket'",
#                         ],
#                     ),
#                     File(
#                         "error.log",
#                         [
#                             "2022-05-16 11:23:45 - Jace> sudo ex /Desktop/executables/cleanup.ex: rm: Access denied."
#                         ],
#                     ),
#                     File(
#                         "comms.log",
#                         [
#                             "Jace > Vance: Hey, my home account got hacked. Can you help me out?",
#                             "Vance > Jace: Come on! You need to stop using the same password for everything.",
#                         ],
#                     ),
#                 ],
#             ),
#             Folder(
#                 "Home",
#                 [
#                     Folder(
#                         "Jace",
#                         [
#                             File(
#                                 "keylogger.ex",
#                                 [],
#                                 access=AccessBuilder.default()
#                                 .write(lambda s: False)
#                                 .read(lambda s: False),
#                             ),
#                             File(
#                                 "keylogger.log",
#                                 random.sample(
#                                     [
#                                         f"{random.choice(['Jace', 'Vance', 'guest'])}: {''.join(random.choice('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ') for _ in range(random.randint(10, 50)))}"
#                                         for _ in range(9998)
#                                     ]
#                                     + ["guest: login Vance a%gj@spd$%GD2D"]
#                                     + ["Vance: sh rocket r0ck3t"],
#                                     k=10000,
#                                 ),
#                             ),
#                             File(
#                                 "journal.log",
#                                 [
#                                     "2022-05-13: I've set up a keylogger - Hopefully I can catch Vance's password and get into his account.",
#                                     "2022-05-14: I think I got it! His password starts with a%gj",
#                                 ],
#                             ),
#                         ],
#                         access=AccessBuilder.no_access(
#                             lambda s: s.combine_access(
#                                 lambda s: s.current_user == "Jace"
#                             )(s)
#                         ),
#                     ),
#                     Folder(
#                         "Vance",
#                         [
#                             File(
#                                 "note.txt",
#                                 [
#                                     "This is the end of the game so far. Congratulations, you won!"
#                                 ],
#                             )
#                         ],
#                         access=AccessBuilder.no_access(
#                             lambda s: s.combine_access(
#                                 lambda s: s.current_user == "Vance"
#                             )(s)
#                         ),
#                     ),
#                 ],
#             ),
#         ],
#         access=AccessBuilder.no_access(
#             lambda s: s.current_user in s.users
#         ),
#     )
# )

rocket_env = ShellEnvironment(
    Folder(
        "",
        [
            Folder(
                "system",
                [
                    File(
                        "launch-2022-03-15.log",
                        [
                            "2022-03-15 13:47:22 - Rocket launch in T-minus 10 minutes.",
                            "2022-03-15 13:48:22 - Rocket launch in T-minus 9 minutes.",
                            "2022-03-15 13:49:22 - Rocket launch in T-minus 8 minutes.",
                            "2022-03-15 13:50:22 - Rocket launch in T-minus 7 minutes.",
                            "2022-03-15 13:51:22 - Rocket launch in T-minus 6 minutes.",
                            "2022-03-15 13:52:22 - Rocket launch in T-minus 5 minutes.",
                            "2022-03-15 13:53:22 - Rocket launch in T-minus 4 minutes.",
                            "2022-03-15 13:54:22 - Rocket launch in T-minus 3 minutes.",
                            "2022-03-15 13:55:22 - Rocket launch in T-minus 2 minutes.",
                            "2022-03-15 13:56:22 - Rocket launch in T-minus 1 minute.",
                            "2022-03-15 13:57:22 - Rocket launch in T-minus 0 minutes.",
                            "2022-03-15 13:57:23 - Engine ignition.",
                            "2022-03-15 13:57:56 - Rocket has achieved lift-off.",
                            "2022-03-15 13:58:22 - Rocket has cleared tower.",
                            "2022-03-15 14:02:46 - Critical engine failure. Rocket is losing altitude.",
                            "2022-03-15 14:08:46 - Log system failure.",
                        ],
                    ),
                    File(
                        "launch-2022-03-29.log",
                        [
                            "2022-03-29 13:42:35 - Rocket launch in T-minus 10 minutes.",
                            "2022-03-29 13:43:35 - Rocket launch in T-minus 9 minutes.",
                            "2022-03-29 13:44:35 - Rocket launch in T-minus 8 minutes.",
                            "2022-03-29 13:45:35 - Rocket launch in T-minus 7 minutes.",
                            "2022-03-29 13:46:35 - Rocket launch in T-minus 6 minutes.",
                            "2022-03-29 13:47:35 - Rocket launch in T-minus 5 minutes.",
                            "2022-03-29 13:48:35 - Rocket launch in T-minus 4 minutes.",
                            "2022-03-29 13:49:35 - Rocket launch in T-minus 3 minutes.",
                            "2022-03-29 13:50:35 - Rocket launch in T-minus 2 minutes.",
                            "2022-03-29 13:51:35 - Rocket launch in T-minus 1 minute.",
                            "2022-03-29 13:52:35 - Rocket launch in T-minus 0 minutes.",
                            "2022-03-29 13:52:36 - Engine ignition.",
                            "2022-03-29 13:53:09 - Rocket has achieved lift-off.",
                            "2022-03-29 13:53:35 - Rocket has cleared tower.",
                            "2022-03-29 13:57:59 - Critical status check complete. All systems nominal.",
                            "2022-03-29 14:03:59 - Rocket has reached orbit. All systems nominal.",
                            "2022-03-30 12:25:47 - Rocket has reached maximum altitude. Preparing release of payload.",
                            "2022-03-30 12:30:35 - Payload release complete. Satellite shell has been deployed. All systems nominal.",
                            "2022-03-30 12:35:35 - Rocket has begun descent. All systems nominal.",
                            "2022-03-30 12:40:35 - Rocket has reached re-entry altitude. All systems nominal.",
                            "2022-03-30 12:45:35 - Rocket has landed. All systems nominal.",
                        ],
                    ),
                    File(
                        "system.info",
                        [
                            "VANGUARD ORBITAL RESEARCH PLATFORM",
                            "----------------------------------",
                            "",
                            "Platform ID: ORP-01",
                            "Operator: Vanguard Industries",
                            "System Version: 3.4.2",
                            "Operating Mode: ORBITAL",
                            "Connection: LIMITED",
                            "",
                            "This terminal provides access to onboard",
                            "operations and research records.",
                            "",
                            "Unauthorized access is strictly prohibited.",
                        ],
                    ),
                    File(
                        "status.log",
                        [
                            "2022-05-20 08:00:00 - System startup complete.",
                            "2022-05-20 08:00:04 - Life support: NOMINAL",
                            "2022-05-20 08:00:05 - Communications: NOMINAL",
                            "2022-05-20 08:00:06 - Personnel database: ONLINE",
                            "2022-05-21 10:15:32 - Remote session initialized.",
                            "2022-05-21 10:15:34 - Session priveleges: ELEVATED",
                        ],
                    ),
                ],
            ),
            Folder(
                "mission",
                [
                    File(
                        "overview.txt",
                        [
                            "MISSION OVERVIEW",
                            "----------------",
                            "",
                            "Platform: ORP-01",
                            "Mission: Orbital Research Initiative",
                            "Operator: Vanguard Industries",
                            "",
                            "The platform supports long-term research",
                            "operations conducted in low Earth orbit.",
                        ],
                    )
                ],
            ),
            Folder("system", []),
            Folder(
                "maintenance",
                [
                    File(
                        "diagnostics.log",
                        [
                            "ORP-01 ENGINEERING DIAGNOSTICS",
                            "------------------------------",
                            "",
                            "2022-05-18 08:00:00 - Routine diagnostics initiated.",
                            "2022-05-18 08:00:04 - Power systems: NOMINAL",
                            "2022-05-18 08:00:06 - Environmental systems: NOMINAL",
                            "2022-05-18 08:00:09 - Research equipment: NOMINAL",
                            "",
                            "2022-05-19 23:41:12 - Auxiliary research unit activated.",
                            "2022-05-19 23:41:13 - Authorization: ACCEPTED",
                            "2022-05-19 23:41:14 - Scheduled opetation: NONE",
                            "",
                            "2022-05-19 23:58:42 - Auxiliary research unit deactivated.",
                            "",
                            "2022-05-20 08:00:00 - Routine diagnostics initiated.",
                            "2022-05-20 08:00:04 - All systems nominal.",
                        ],
                    )
                ],
            ),
            Folder(
                "comms",
                [
                    File(
                        "headquarters.log",
                        [
                            "VANGUARD HEADQUARTERS",
                            "ORP-01 COMMUNICATIONS RECORD",
                            "----------------------------",
                            "",
                            "[2022-05-17 14:22:08]",
                            "Source: VANGUARD-HQ",
                            "Destination: ORP-01",
                            "Type: ADMINISTATIVE",
                            "Subject: Routine equipment review",
                            "",
                            "Attention ORP-01 crew,",
                            "Please be advised that a routine review of onboard research equipment",
                            "will be conducted on 2022-05-18 at 08:00 UTC. Ensure that all equipment is properly secured and operational.",
                            "Report any anomalies to Vanguard Headquarters immediately.",
                            "",
                            "---------------------------------------------------------",
                            "",
                            "[2022-05-19 16:04:31]",
                            "Source: VANGUARD-HQ",
                            "Destination: ORP-01",
                            "Type: SYSTEMS",
                            "Subject: Authorization update",
                            "",
                            "Remote administrative authorizaiton renewed.",
                            "",
                            "---------------------------------------------------------",
                            "",
                            "[2022-05-20 09:15:44]",
                            "Source: VANGUARD-HQ",
                            "Destination: ORP-01",
                            "Type: DATA MANAGEMENT",
                            "Subject: Research synchronization",
                            "",
                            "Additional data synchronization requested.",
                            "",
                            "Classification: INTERNAL",
                            "Authorization: VANGUARD-HQ",
                        ],
                    )
                ],
            ),
            Folder(
                "research",
                [
                    File(
                        "research.info",
                        [
                            "VANGUARD INDUSTRIES",
                            "PROJECT HELIOS",
                            "RESEARCH INFORMATION",
                            "--------------------",
                            "",
                            "Program ID: HELIOS",
                            "Platform: ORP-01",
                            "Classification: RESTRICTED",
                            "Status: ACTIVE",
                            "",
                            "OVERVIEW",
                            "--------",
                            "",
                            "Project HELIOS is a long-term orbital research",
                            "initiative operated by Vanguard Industries.",
                            "",
                            "The initiative investigates the behaviour of",
                            "advanced materials, biological samples, and",
                            "autonomous systems under extended microgravity",
                            "conditions.",
                            "",
                            "RESEARCH DIVISIONS",
                            "------------------",
                            "",
                            "HLS-001: Material Stability",
                            "HLS-002: Biological Response",
                            "HLS-003: Adaptive Systems",
                            "",
                            "DATA MANAGEMENT",
                            "---------------",
                            "",
                            "All experimental data is stored lcoally aboard",
                            "ORP-01 and periodically synchronized with",
                            "Vanguard headquarters.",
                            "Any unauthorized access to research data is strictly prohibited,",
                            "and violators will be subject to disciplinary action.",
                        ],
                    ),
                    Folder(
                        "HLS-001",
                        [
                            File(
                                "overview.txt", ["Material Stability Research Division"]
                            ),
                        ],
                    ),
                    Folder("HLS-002", []),
                    Folder("HLS-003", []),
                ],
            ),
        ],
    ),
    {"vanguard": "", "root": "vanguard"},
)

rocket_shell = Shell(rocket_env, current_user="vanguard")
# rocket_shell = Shell("vanguard", {"vanguard": "", "root": "vanguard"})
# rocket_shell.set_root(
#     Folder(
#         "",
#         [
#             Folder(
#                 "system",
#                 [
#                     File(
#                         "launch-2022-03-15.log",
#                         [
#                             "2022-03-15 13:47:22 - Rocket launch in T-minus 10 minutes.",
#                             "2022-03-15 13:48:22 - Rocket launch in T-minus 9 minutes.",
#                             "2022-03-15 13:49:22 - Rocket launch in T-minus 8 minutes.",
#                             "2022-03-15 13:50:22 - Rocket launch in T-minus 7 minutes.",
#                             "2022-03-15 13:51:22 - Rocket launch in T-minus 6 minutes.",
#                             "2022-03-15 13:52:22 - Rocket launch in T-minus 5 minutes.",
#                             "2022-03-15 13:53:22 - Rocket launch in T-minus 4 minutes.",
#                             "2022-03-15 13:54:22 - Rocket launch in T-minus 3 minutes.",
#                             "2022-03-15 13:55:22 - Rocket launch in T-minus 2 minutes.",
#                             "2022-03-15 13:56:22 - Rocket launch in T-minus 1 minute.",
#                             "2022-03-15 13:57:22 - Rocket launch in T-minus 0 minutes.",
#                             "2022-03-15 13:57:23 - Engine ignition.",
#                             "2022-03-15 13:57:56 - Rocket has achieved lift-off.",
#                             "2022-03-15 13:58:22 - Rocket has cleared tower.",
#                             "2022-03-15 14:02:46 - Critical engine failure. Rocket is losing altitude.",
#                             "2022-03-15 14:08:46 - Log system failure.",
#                         ],
#                     ),
#                     File(
#                         "launch-2022-03-29.log",
#                         [
#                             "2022-03-29 13:42:35 - Rocket launch in T-minus 10 minutes.",
#                             "2022-03-29 13:43:35 - Rocket launch in T-minus 9 minutes.",
#                             "2022-03-29 13:44:35 - Rocket launch in T-minus 8 minutes.",
#                             "2022-03-29 13:45:35 - Rocket launch in T-minus 7 minutes.",
#                             "2022-03-29 13:46:35 - Rocket launch in T-minus 6 minutes.",
#                             "2022-03-29 13:47:35 - Rocket launch in T-minus 5 minutes.",
#                             "2022-03-29 13:48:35 - Rocket launch in T-minus 4 minutes.",
#                             "2022-03-29 13:49:35 - Rocket launch in T-minus 3 minutes.",
#                             "2022-03-29 13:50:35 - Rocket launch in T-minus 2 minutes.",
#                             "2022-03-29 13:51:35 - Rocket launch in T-minus 1 minute.",
#                             "2022-03-29 13:52:35 - Rocket launch in T-minus 0 minutes.",
#                             "2022-03-29 13:52:36 - Engine ignition.",
#                             "2022-03-29 13:53:09 - Rocket has achieved lift-off.",
#                             "2022-03-29 13:53:35 - Rocket has cleared tower.",
#                             "2022-03-29 13:57:59 - Critical status check complete. All systems nominal.",
#                             "2022-03-29 14:03:59 - Rocket has reached orbit. All systems nominal.",
#                             "2022-03-30 12:25:47 - Rocket has reached maximum altitude. Preparing release of payload.",
#                             "2022-03-30 12:30:35 - Payload release complete. Satellite shell has been deployed. All systems nominal.",
#                             "2022-03-30 12:35:35 - Rocket has begun descent. All systems nominal.",
#                             "2022-03-30 12:40:35 - Rocket has reached re-entry altitude. All systems nominal.",
#                             "2022-03-30 12:45:35 - Rocket has landed. All systems nominal.",
#                         ],
#                     ),
#                     File(
#                         "system.info",
#                         [
#                             "VANGUARD ORBITAL RESEARCH PLATFORM",
#                             "----------------------------------",
#                             "",
#                             "Platform ID: ORP-01",
#                             "Operator: Vanguard Industries",
#                             "System Version: 3.4.2",
#                             "Operating Mode: ORBITAL",
#                             "Connection: LIMITED",
#                             "",
#                             "This terminal provides access to onboard",
#                             "operations and research records.",
#                             "",
#                             "Unauthorized access is strictly prohibited.",
#                         ],
#                     ),
#                     File(
#                         "status.log",
#                         [
#                             "2022-05-20 08:00:00 - System startup complete.",
#                             "2022-05-20 08:00:04 - Life support: NOMINAL",
#                             "2022-05-20 08:00:05 - Communications: NOMINAL",
#                             "2022-05-20 08:00:06 - Personnel database: ONLINE",
#                             "2022-05-21 10:15:32 - Remote session initialized.",
#                             "2022-05-21 10:15:34 - Session priveleges: ELEVATED",
#                         ],
#                     ),
#                 ],
#             ),
#             Folder(
#                 "mission",
#                 [
#                     File(
#                         "overview.txt",
#                         [
#                             "MISSION OVERVIEW",
#                             "----------------",
#                             "",
#                             "Platform: ORP-01",
#                             "Mission: Orbital Research Initiative",
#                             "Operator: Vanguard Industries",
#                             "",
#                             "The platform supports long-term research",
#                             "operations conducted in low Earth orbit.",
#                         ],
#                     )
#                 ],
#             ),
#             Folder("system", []),
#             Folder(
#                 "maintenance",
#                 [
#                     File(
#                         "diagnostics.log",
#                         [
#                             "ORP-01 ENGINEERING DIAGNOSTICS",
#                             "------------------------------",
#                             "",
#                             "2022-05-18 08:00:00 - Routine diagnostics initiated.",
#                             "2022-05-18 08:00:04 - Power systems: NOMINAL",
#                             "2022-05-18 08:00:06 - Environmental systems: NOMINAL",
#                             "2022-05-18 08:00:09 - Research equipment: NOMINAL",
#                             "",
#                             "2022-05-19 23:41:12 - Auxiliary research unit activated.",
#                             "2022-05-19 23:41:13 - Authorization: ACCEPTED",
#                             "2022-05-19 23:41:14 - Scheduled opetation: NONE",
#                             "",
#                             "2022-05-19 23:58:42 - Auxiliary research unit deactivated.",
#                             "",
#                             "2022-05-20 08:00:00 - Routine diagnostics initiated.",
#                             "2022-05-20 08:00:04 - All systems nominal.",
#                         ],
#                     )
#                 ],
#             ),
#             Folder(
#                 "comms",
#                 [
#                     File(
#                         "headquarters.log",
#                         [
#                             "VANGUARD HEADQUARTERS",
#                             "ORP-01 COMMUNICATIONS RECORD",
#                             "----------------------------",
#                             "",
#                             "[2022-05-17 14:22:08]",
#                             "Source: VANGUARD-HQ",
#                             "Destination: ORP-01",
#                             "Type: ADMINISTATIVE",
#                             "Subject: Routine equipment review",
#                             "",
#                             "Attention ORP-01 crew,",
#                             "Please be advised that a routine review of onboard research equipment",
#                             "will be conducted on 2022-05-18 at 08:00 UTC. Ensure that all equipment is properly secured and operational.",
#                             "Report any anomalies to Vanguard Headquarters immediately.",
#                             "",
#                             "---------------------------------------------------------",
#                             "",
#                             "[2022-05-19 16:04:31]",
#                             "Source: VANGUARD-HQ",
#                             "Destination: ORP-01",
#                             "Type: SYSTEMS",
#                             "Subject: Authorization update",
#                             "",
#                             "Remote administrative authorizaiton renewed.",
#                             "",
#                             "---------------------------------------------------------",
#                             "",
#                             "[2022-05-20 09:15:44]",
#                             "Source: VANGUARD-HQ",
#                             "Destination: ORP-01",
#                             "Type: DATA MANAGEMENT",
#                             "Subject: Research synchronization",
#                             "",
#                             "Additional data synchronization requested.",
#                             "",
#                             "Classification: INTERNAL",
#                             "Authorization: VANGUARD-HQ",
#                         ],
#                     )
#                 ],
#             ),
#             Folder(
#                 "research",
#                 [
#                     File(
#                         "research.info",
#                         [
#                             "VANGUARD INDUSTRIES",
#                             "PROJECT HELIOS",
#                             "RESEARCH INFORMATION",
#                             "--------------------",
#                             "",
#                             "Program ID: HELIOS",
#                             "Platform: ORP-01",
#                             "Classification: RESTRICTED",
#                             "Status: ACTIVE",
#                             "",
#                             "OVERVIEW",
#                             "--------",
#                             "",
#                             "Project HELIOS is a long-term orbital research",
#                             "initiative operated by Vanguard Industries.",
#                             "",
#                             "The initiative investigates the behaviour of",
#                             "advanced materials, biological samples, and",
#                             "autonomous systems under extended microgravity",
#                             "conditions.",
#                             "",
#                             "RESEARCH DIVISIONS",
#                             "------------------",
#                             "",
#                             "HLS-001: Material Stability",
#                             "HLS-002: Biological Response",
#                             "HLS-003: Adaptive Systems",
#                             "",
#                             "DATA MANAGEMENT",
#                             "---------------",
#                             "",
#                             "All experimental data is stored lcoally aboard",
#                             "ORP-01 and periodically synchronized with",
#                             "Vanguard headquarters.",
#                             "Any unauthorized access to research data is strictly prohibited,",
#                             "and violators will be subject to disciplinary action.",
#                         ],
#                     ),
#                     Folder(
#                         "HLS-001",
#                         [
#                             File(
#                                 "overview.txt", ["Material Stability Research Division"]
#                             ),
#                         ],
#                     ),
#                     Folder("HLS-002", []),
#                     Folder("HLS-003", []),
#                 ],
#             ),
#         ],
#     )
# )

home_env = ShellEnvironment(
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
                                    # "echo Goodbye then.",
                                    "rr /_mail/mail_0.txt",
                                ],
                            }
                        },
                    ),
                    File(
                        "mail_on_it",
                        [
                            "Updates",
                            "anon@h389fhs4hgn.zy",
                            "yalpre@privateeyes.net",
                            "Hello,",
                            "Do you have any updates on the case? I need to know how much",
                            "the company has spent on space exploration.",
                        ],
                        data={
                            "responses": {
                                "$10000": [
                                    # "echo That doesn't quite lign up with my calculations. Please check again.",
                                ],
                                "$1250": [
                                    # "echo That doesn't quite lign up with my calculations. Please check again.",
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
                            "Task 2",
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
                access=AccessBuilder.no_access(lambda s: s.is_superuser()),
            )
        ],
    ),
    {"home": "", "root": "home"},
)

home_shell = Shell(home_env, current_user="home")
# home_shell = Shell("home", {"home": "", "root": "home"})
# home_shell.set_root(
#     Folder(
#         "",
#         [
#             Folder(
#                 "_mail",
#                 [
#                     File(
#                         "mail_0.txt",
#                         [
#                             "ł₦QɄłⱤɎ",
#                             "anon@h389fhs4hgn.zy",
#                             "yalpre@privateeyes.net",
#                             "Hello,",
#                             "I have an important case for you.",
#                             "I have reason to believe that a high level employee",
#                             "at Vanguard Industries has gone missing.",
#                             "This is a very sensitive case, so don't tell anyone.",
#                             "I've managed to get you acccess to a terminal of one of their computers -",
#                             "The password for their guest account is 'password'.",
#                             "You can access the terminal by running 'sh vanguard'.",
#                             "Good luck.",
#                         ],
#                         data={
#                             "responses": {
#                                 "I'm on it.": [
#                                     "rn /_mail/mail_on_it mail_on_it.txt",
#                                     "rr /_mail/mail_0.txt",
#                                 ],
#                                 "No thanks.": [
#                                     # "echo Goodbye then.",
#                                     "rr /_mail/mail_0.txt",
#                                 ],
#                             }
#                         },
#                     ),
#                     File(
#                         "mail_on_it",
#                         [
#                             "Updates",
#                             "anon@h389fhs4hgn.zy",
#                             "yalpre@privateeyes.net",
#                             "Hello,",
#                             "Do you have any updates on the case? I need to know how much",
#                             "the company has spent on space exploration.",
#                         ],
#                         data={
#                             "responses": {
#                                 "$10000": [
#                                     # "echo That doesn't quite lign up with my calculations. Please check again.",
#                                 ],
#                                 "$1250": [
#                                     # "echo That doesn't quite lign up with my calculations. Please check again.",
#                                 ],
#                                 "$5000": [
#                                     "rn /_mail/mail_rocket_hack mail_rocket_hack.txt",
#                                     "rr /_mail/mail_on_it.txt",
#                                 ],
#                             }
#                         },
#                     ),
#                     File(
#                         "mail_rocket_hack",
#                         [
#                             "Task 2",
#                             "anon@h389fhs4hgn.zy",
#                             "yalpre@privateeyes.net",
#                             "Hello,",
#                             "You've done well to find out how much the company has spent",
#                             "on space exploration.",
#                             "I have reason to believe that information about the company's employees",
#                             "is being stored on a computer in their orbital rocket.",
#                             "I need you to hack into the rocket's computer and find out what you can.",
#                             "There might be something that could help you get into its terminal in the log",
#                             "files on the Vanguard Industries computer.",
#                             "Good luck.",
#                         ],
#                     ),
#                 ],
#                 access=AccessBuilder.no_access(home_shell.is_superuser),
#             )
#         ],
#     )
# )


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

# loaded_shell = home_shell
