import os

from prompt_toolkit.application import Application
from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.layout import (
    Container,
    FormattedTextControl,
    HSplit,
    Layout,
    VSplit,
    Window,
)
from prompt_toolkit.lexers import Lexer
from prompt_toolkit.styles import Style

from commands.Parser import parse_commands
from Internals import File, Folder
from Shell import Shell, StopExecution


class LineHighlightLexer(Lexer):
    def __init__(self, line_numbers: list[int] | int):
        self.line_numbers = (
            line_numbers if isinstance(line_numbers, list) else [line_numbers]
        )

    def lex_document(self, document: Document):  # type: ignore
        def get_line(lineno: int) -> str:
            if lineno in self.line_numbers:
                return "class:highlight"
            return ""

        return get_line


class MailApplication(Application):
    def __init__(self, shell: Shell):
        self.shell = shell

        self._mail = shell.get("/_mail", Folder, bypass_access=True)
        if self._mail is None:
            raise StopExecution("An unexpected error occurred.")

        self.current_mail_index = 0

        self.response_index = 0

        kb = KeyBindings()

        @kb.add("tab")
        def next_email_(event: KeyPressEvent):
            self.current_mail_index = (self.current_mail_index + 1) % len(self.mail)
            self.refresh_layout()

        @kb.add("s-tab")
        def previous_email_(event: KeyPressEvent):
            self.current_mail_index = (self.current_mail_index - 1) % len(self.mail)
            self.refresh_layout()

        @kb.add("c-q")
        def exit_(event: KeyPressEvent):
            event.app.exit()

        @kb.add("down")
        def next_response_(event: KeyPressEvent):
            current_email = self.current_email
            if current_email and current_email.data.get("responses"):
                responses = current_email.data["responses"]
                self.response_index = (self.response_index + 1) % len(responses)
                self.refresh_layout()

        @kb.add("up")
        def previous_response_(event: KeyPressEvent):
            current_email = self.current_email
            if current_email and current_email.data.get("responses"):
                responses = current_email.data["responses"]
                self.response_index = (self.response_index - 1) % len(responses)
                self.refresh_layout()

        @kb.add("enter")
        def send_response_(event: KeyPressEvent):
            current_email = self.current_email
            if current_email and current_email.data.get("responses"):
                responses: dict[str, list[str]] = current_email.data["responses"]
                response = responses[list(responses.keys())[self.response_index]]

                with self.shell.elevated():
                    for line in response:
                        self.shell.run_commands(parse_commands(line))
            self.refresh_layout()

        root_container = self.get_view()

        style = Style.from_dict({"highlight": "bg: #36782c"})

        super().__init__(
            layout=Layout(root_container),
            key_bindings=kb,
            style=style,
            full_screen=True,
        )

    def refresh_layout(self):
        self.layout = Layout(self.get_view())

    def get_view(self) -> VSplit:
        control_hints = FormattedTextControl(
            text="Tab: Next Email\nShift+Tab: Previous Email\nUp/Down: Navigate Responses\nEnter: Send Response\nCtrl+Q: Exit",
            show_cursor=False,
        )
        emails = FormattedTextControl(text=self.get_email_list, show_cursor=False)
        return VSplit(
            [
                HSplit(
                    [
                        Window(content=control_hints, dont_extend_height=True),
                        Window(height=1, char="─"),
                        Window(
                            content=emails,
                            width=30,
                            # style="bg:#1a4213"
                        ),
                    ]
                ),
                Window(width=1, char="│"),
                self.get_current_email_content(),
            ]
        )

    @property
    def mail(self) -> list[File]:
        if self._mail is None:
            raise StopExecution("An unexpected error occurred.")
        files = [
            content
            for content in self._mail.contents
            if isinstance(content, File) and content.extension == "txt"
        ]
        return files

    @property
    def current_email(self) -> File | None:
        if not self.mail:
            return None
        return self.mail[self.current_mail_index]

    def get_current_email_content(self) -> Container:
        current_email = self.current_email
        if not self.mail or current_email is None:
            return Window(
                FormattedTextControl(text="No emails available.", show_cursor=False)
            )
        if current_email.data.get("responses"):
            responses: dict[str, list[str]] = current_email.data["responses"]
            response_options = "Responses:\n" + "\n".join(
                f"{'--> ' if self.response_index == i else '    '}{i + 1}. {resp}"
                for i, resp in enumerate(responses.keys())
            )
            return HSplit(
                [
                    VSplit(
                        [
                            Window(width=1),
                            Window(
                                FormattedTextControl(
                                    text="\n".join(
                                        current_email.get_content(self.shell)
                                    ),
                                    show_cursor=False,
                                )
                            ),
                        ]
                    ),
                    Window(height=1, char="─"),
                    VSplit(
                        [
                            Window(width=1),
                            Window(
                                FormattedTextControl(
                                    text=response_options, show_cursor=False
                                ),
                                dont_extend_height=True,
                            ),
                        ]
                    ),
                ]
            )
        return Window(
            FormattedTextControl(
                text="\n".join(current_email.get_content(self.shell)), show_cursor=False
            )
        )

    def get_email_list(self) -> FormattedText:
        if not self.mail:
            return FormattedText([("class:highlight", "No emails available.")])
        email_list = []
        for i, email in enumerate(self.mail):
            # prefix = "-> " if i == self.current_mail_index else "   "
            # email_list.append(f"{prefix}{i}: {email.content[0]}")
            email_list.append(
                (
                    "class:highlight" if i == self.current_mail_index else "",
                    f"{i}: {email.get_content(self.shell)[0]}"
                    + ("\n" if i < len(self.mail) - 1 else ""),
                )
            )
        return FormattedText(email_list)

    def run(self, *args, **kwargs):
        os.system("cls||clear")
        try:
            super().run(*args, **kwargs)
        finally:
            os.system("cls||clear")
