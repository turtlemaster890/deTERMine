from typing import TYPE_CHECKING

from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document

from commands.Parser import Arg

if TYPE_CHECKING:
    from Shell import Shell


class TerminalCompleter(Completer):
    def __init__(self, shell: Shell, *args, **kwargs):
        self.shell = shell
        super().__init__(*args, **kwargs)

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
            candidates = spec.complete(current_token, self.shell) if spec else []
            return [(c, -len(current_token)) for c in candidates]

        if completed_tokens and completed_tokens[-1].startswith("-"):
            flag_name = completed_tokens[-1][1:]
            spec = command.named_arg_aliases.get(flag_name)
            candidates = spec.complete(current_token, self.shell) if spec else []
            return [(c, -len(current_token)) for c in candidates]

        if current_token.startswith("--"):
            flag_candidates = [
                f"--{name}"
                for name in list(command.named_args.keys()) + list(command.flags)
                if f"--{name}".startswith(current_token)
            ]
            return [(c, -len(current_token)) for c in flag_candidates]

        if current_token.startswith("-"):
            alias_candidates = [
                f"-{alias}"
                for alias in list(command.named_arg_aliases)
                + [flag for flag in command.flags if len(flag) == 1]
                if f"-{alias}".startswith(current_token)
            ]
            return [(c, -len(current_token)) for c in alias_candidates]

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
            if tok.startswith("-"):
                alias_name = tok[1:]
                if alias_name in command.named_arg_aliases:
                    spec = command.named_arg_aliases[alias_name]
                    if isinstance(spec, Arg) and i + 1 < len(completed_tokens):
                        i += 2
                        continue
                if alias_name in command.flags:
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
            pos_spec.complete(current_token, self.shell)
            if pos_spec
            else self.shell._complete_path(current_token)
        )

        return [(c, -len(current_token)) for c in candidates]

    def get_completions(self, document: Document, complete_event):
        line_before = document.current_line_before_cursor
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
