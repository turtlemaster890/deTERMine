from __future__ import annotations

# from asyncio import Event
from collections.abc import Callable
from threading import Event, Thread

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.filters import has_completions, has_focus
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Float, Layout, Window
from prompt_toolkit.layout.containers import (
    DynamicContainer,
    FloatContainer,
    HSplit,
    VSplit,
)
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.margins import ScrollbarMargin
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.mouse_events import MouseEventType

import Shell
from commands.Parser import parse_commands
from Completer import TerminalCompleter
from Shell import StopExecution


class ClickableBufferControl(BufferControl):
    def __init__(self, *args, on_mouse=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._on_mouse = on_mouse

    def mouse_handler(self, mouse_event):
        if self._on_mouse is not None:
            self._on_mouse(mouse_event)
        return super().mouse_handler(mouse_event)


class MiniTerminal:
    def __init__(
        self,
        title: str,
        shell: Shell.Shell,
        on_focus: Callable[[MiniTerminal], None],
        app: Desktop | None = None,
        # focus_filter: Filter,
    ):
        self.title = title
        self.shell = shell
        self.on_focus = on_focus
        # self.focus_filter = focus_filter

        if app:
            self.app = app

        self.output_buffer = Buffer(read_only=True)
        self.input_buffer = Buffer(
            multiline=False,
            accept_handler=self._handle_accept,
            completer=TerminalCompleter(self.shell),
            complete_while_typing=True,
        )

        self.input_request: tuple[str, Event, list[str]] | None = None

        self.output_control = ClickableBufferControl(
            buffer=self.output_buffer,
            focusable=False,
            on_mouse=self._on_any_mouse_event,
        )
        self.input_control = ClickableBufferControl(
            buffer=self.input_buffer, focusable=True, on_mouse=self._on_any_mouse_event
        )

        self.container = FloatContainer(
            content=HSplit(
                [
                    Window(
                        height=1,
                        content=FormattedTextControl(self._title_fragments),  # type: ignore
                        style="class:titlebar",
                    ),
                    Window(
                        content=self.output_control,
                        right_margins=[ScrollbarMargin(display_arrows=True)],
                        wrap_lines=True,
                        # mouse_handler=self._on_any_mouse_event
                    ),
                    VSplit(
                        [
                            Window(
                                # width=3,
                                dont_extend_width=True,
                                content=FormattedTextControl(
                                    lambda: [
                                        (
                                            "class:prompt",
                                            (
                                                self.input_request[0]
                                                if self.input_request is not None
                                                else f"[{self.shell.current_user}] {self.shell.cwd.path}> "
                                            ),
                                            self._on_any_mouse_event,
                                        )
                                    ]
                                ),
                                # mouse_handler=self._on_any_mouse_event
                            ),
                            Window(height=1, content=self.input_control),
                        ]
                    ),
                ],
                style="class:window-border",
            ),
            floats=[
                Float(
                    xcursor=True,
                    ycursor=True,
                    content=CompletionsMenu(
                        # menu_filter,
                        max_height=10,
                        scroll_offset=1,
                        extra_filter=has_focus(self.input_control),
                    ),
                    # mouse_handler=self._on_any_mouse_event
                )
            ],
        )
        self.append_line(f"[{self.title}] Ready. Type a command.")

    def _title_fragments(self):
        def focus_click(mouse_event):
            if mouse_event.event_type == MouseEventType.MOUSE_DOWN:
                self.on_focus(self)

        return [("class:titlebar-text", f" {self.title} ", focus_click)]

    def _on_any_mouse_event(self, mouse_event):
        if mouse_event.event_type == MouseEventType.MOUSE_DOWN:
            self.on_focus(self)

        return NotImplemented

    def append_line(self, text: str):
        new_text = (
            (self.output_buffer.text + "\n" + text) if self.output_buffer.text else text
        )
        self.output_buffer.set_document(
            Document(text=new_text, cursor_position=len(new_text)),
            bypass_readonly=True,
        )

    def _handle_accept(self, buff: Buffer) -> bool:
        cmd = buff.text.strip()

        if self.input_request is not None:
            self.submit_input(buff.text)
            return False

        if cmd:
            self.append_line(f"$ {cmd}")

            def execute():
                try:
                    out: list[str] = []
                    self.shell.run_commands(
                        parse_commands(cmd),
                        out.append,
                        self.get_input,
                    )

                    if out:
                        self.append_line("\n".join(out))

                except StopExecution as e:
                    self.append_line(f"Error: {e}")

            Thread(target=execute, daemon=True).start()

        return False

    def get_input(self, prompt: str = "") -> str:
        event = Event()
        result: list[str] = []

        self.input_request = (prompt, event, result)
        self.input_buffer.reset()
        self.on_focus(self)

        self.invalidate()

        event.wait()

        self.input_request = None
        self.invalidate()

        return result[0]

    def submit_input(self, value: str):
        if self.input_request is None:
            return

        _, event, result = self.input_request
        result.append(value)
        event.set()

    def invalidate(self):
        if hasattr(self, "app"):
            self.app.invalidate()


def build_tiled_grid(containers: list, max_cols: int = 2):
    """Arrange window containers into halves (2), quads (4), or multi-row grids."""
    if not containers:
        return HSplit([])
    if len(containers) == 1:
        return containers[0]

    # Chunk containers into rows of `max_cols` (2 gives halves for 2, quads for 4)
    rows = []
    for i in range(0, len(containers), max_cols):
        row_items = containers[i : i + max_cols]
        if len(row_items) == 1:
            rows.append(row_items[0])
        else:
            rows.append(
                VSplit(
                    row_items,
                    padding=1,
                    padding_char="│",
                    padding_style="class:divider",
                )
            )

    if len(rows) == 1:
        return rows[0]

    return HSplit(
        rows,
        padding=1,
        padding_char="─",
        padding_style="class:divider",
    )


# class FocusedFilter(Filter):
#     def __init__(self, terminal: MiniTerminal, desktop: Desktop):
#         self.terminal = terminal
#         self.desktop = desktop

#     def __call__(self) -> bool:
#         return self.terminal == self.desktop.current_terminal


class Desktop(Application):
    def __init__(
        self, shells: list[Shell.Shell], default_shell: Shell.Shell, *args, **kwargs
    ):
        self.default_shell = default_shell
        self.terminals = []
        for shell in shells:
            self.terminals.append(
                MiniTerminal(
                    f"Terminal {len(self.terminals) + 1}",
                    shell,
                    self._on_terminal_focus,
                    # FocusedFilter(),
                )
            )

        self.current_terminal_index = 0

        self._grid = build_tiled_grid([t.container for t in self.terminals])
        self.root_container = DynamicContainer(lambda: self._grid)

        kb = KeyBindings()

        @kb.add("tab", filter=~has_completions, eager=True)
        def switch_terminal(event):
            self.current_terminal_index = (self.current_terminal_index + 1) % len(
                self.terminals
            )
            self._focus_terminal_at(self.current_terminal_index)

        @kb.add("c-q", eager=True)
        def quit_app(event):
            self.exit()

        @kb.add("c-\\", eager=True)
        def new_terminal(event):
            self.terminals.append(
                MiniTerminal(
                    f"Terminal {len(self.terminals) + 1}",
                    self.default_shell.subshell(),
                    self._on_terminal_focus,
                    # FocusedFilter(self.default_shell),
                )
            )
            self.update_layout()

        @kb.add("c-]", eager=True)
        def close_terminal(event):
            if len(self.terminals) > 1:
                del self.terminals[self.current_terminal_index]
                self.current_terminal_index = self.current_terminal_index % len(
                    self.terminals
                )
                self._focus_terminal_at(self.current_terminal_index)
                self.update_layout()

        super().__init__(
            layout=Layout(self.root_container),
            key_bindings=kb,
            mouse_support=True,
            full_screen=True,
            **kwargs,
        )

        for terminal in self.terminals:
            terminal.app = self

    def update_layout(self):
        self._grid = build_tiled_grid([t.container for t in self.terminals])
        self.invalidate()

    @property
    def current_terminal(self) -> MiniTerminal:
        return self.terminals[self.current_terminal_index]

    def _on_terminal_focus(self, terminal: MiniTerminal):
        self._focus_terminal_at(self.terminals.index(terminal))

    def _focus_terminal_at(self, index: int):
        self.current_terminal_index = index % len(self.terminals)
        self.layout.focus(self.terminals[self.current_terminal_index].input_control)
        self.invalidate()


if __name__ == "__main__":
    shell1 = Shell.vanguard_shell
    shell2 = Shell.home_shell

    desktop = Desktop([shell1, shell2], default_shell=Shell.home_shell)
    desktop.run()
