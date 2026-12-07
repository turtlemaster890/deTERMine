import os

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import Completer
from prompt_toolkit.document import Document
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.layout import (
    BufferControl,
    Float,
    FloatContainer,
    FormattedTextControl,
    HSplit,
    Layout,
    Window,
)
from prompt_toolkit.layout.margins import NumberedMargin, ScrollbarMargin
from prompt_toolkit.layout.menus import CompletionsMenu

from Completer import TerminalCompleter
from Internals import File
from Shell import Shell


class FileEditor(Application):
    def __init__(self, file: File, shell: Shell):
        self.file = file
        self.shell = shell

        completer: Completer | None = None

        extension = file.extension
        # print(extension, shell)
        # raise StopExecution(extension, shell)
        if extension == "ex" and shell is not None:
            completer = TerminalCompleter(shell)

        # self.clipboard = InMemoryClipboard()

        self.context_window = FormattedTextControl()

        kb = KeyBindings()

        @kb.add("c-s")
        def save_(event: KeyPressEvent):
            self.file.set_content(event.app.current_buffer.text.splitlines(), shell)
            self.context_window.text = f"Saved {self.file.name}."

        @kb.add("c-q")
        def exit_(event: KeyPressEvent):
            event.app.exit()

        @kb.add("c-c")
        def copy_(event: KeyPressEvent):
            buf = event.app.current_buffer
            if buf.selection_state:
                # selected_text = buf.document.text[
                #     buf.selection_state.original_cursor_position : buf.cursor_position
                # ]
                event.app.clipboard.set_data(buf.copy_selection())
            else:
                selected_line = buf.document.current_line + "\n"
                event.app.clipboard.set_text(selected_line)
            self.context_window.text = "Copied."

        @kb.add("c-p", eager=True)
        def paste_(event: KeyPressEvent):
            buf = event.app.current_buffer
            clipboard_text = event.app.clipboard.get_data().text
            buf.insert_text(clipboard_text)
            self.context_window.text = "Pasted."

        @kb.add("c-x", eager=True)
        def cut_(event: KeyPressEvent):
            buf = event.app.current_buffer
            if buf.selection_state:
                event.app.clipboard.set_data(buf.cut_selection())
                self.context_window.text = "Cut."
            else:
                selected_line = buf.document.current_line + "\n"
                event.app.clipboard.set_text(selected_line)
                row = buf.document.cursor_position_row
                remaining = buf.document.lines[:row] + buf.document.lines[row + 1 :]
                new_text = "\n".join(remaining)

                new_doc = Document(
                    text=new_text,
                    cursor_position=min(buf.document.cursor_position, len(new_text)),
                )
                buf.set_document(new_doc, bypass_readonly=True)
                self.context_window.text = "Cut."
            # event.app.invalidate()

        @kb.add("c-d", eager=True)
        def delete_(event: KeyPressEvent):
            buf = event.app.current_buffer
            if buf.selection_state:
                buf.cut_selection()
                self.context_window.text = "Deleted."
            else:
                row = buf.document.cursor_position_row
                remaining = buf.document.lines[:row] + buf.document.lines[row + 1 :]
                new_text = "\n".join(remaining)

                new_doc = Document(
                    text=new_text,
                    cursor_position=min(buf.document.cursor_position, len(new_text)),
                )
                buf.set_document(new_doc, bypass_readonly=True)
                self.context_window.text = "Deleted."

        buf = Buffer(
            document=Document(text="\n".join(file.get_content(shell)), cursor_position=0),
            completer=completer,
            complete_while_typing=True,
        )
        body = HSplit(
            [
                Window(content=BufferControl(buffer=buf, focus_on_click=True), left_margins=[NumberedMargin()], right_margins=[ScrollbarMargin()]),
                Window(height=1, char="-"),
                Window(content=self.context_window, height=1),
            ]
        )

        root_container = FloatContainer(
            content=body,
            floats=[
                Float(
                    xcursor=True,
                    ycursor=True,
                    content=CompletionsMenu(max_height=10, scroll_offset=1)
                )
            ]
        )
        super().__init__(layout=Layout(root_container), key_bindings=kb, mouse_support=True, full_screen=True)

    def run(self, *args, **kwargs):
        os.system("cls||clear")
        try:
            super().run(*args, **kwargs)
        finally:
            os.system("cls||clear")