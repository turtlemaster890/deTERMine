from collections.abc import Callable
from typing import Any

# from Access import access
from commands.applications.Editor import FileEditor
from commands.Commands import (
    log_access,
    unified_cmd,
)
from commands.Parser import (
    OptionsArg,
    PathArg,
    StringArg,
    has_flag,
    parse_args,
    parse_commands,
)
from Internals import File, Folder
from Shell import Shell, StopExecution, home_shell, vanguard_shell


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
    input_func: Callable[[str], str] = input,
):
    if piped:
        folder_name = piped[0]
    else:
        if len(args) < 1:
            # out("Missing folder name.")
            raise StopExecution("Missing folder name.")
        folder_name = args[0]
    next_folder = shell.get(folder_name, Folder)
    if next_folder is not None:
        shell.cwd = next_folder
        log_access(shell, f"accessed {next_folder.path}")
    else:
        # out(f"Folder {folder_name} not found.")
        raise StopExecution(f"Folder {folder_name} not found.")


@unified_cmd("ls", "List the contents of the current directory")
def list_contents(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if shell.current_user not in shell.users:
        # out("Access denied.")
        raise StopExecution("Access denied.")
    for content in shell.cwd.contents:
        if content.can_view(shell):
            out(content.name)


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
    input_func: Callable[[str], str] = input,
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
        file.for_line(out, shell)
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
@home_shell.cmd(
    "rn",
    "",
)
def rename(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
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
# @access(lambda: False)
def _delete(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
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
    input_func: Callable[[str], str] = input,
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
    content = file.get_content(shell)
    # file.for_line(lambda line: shell.run_commands(parse_commands(line)))
    for line in content:
        try:
            shell.run_commands(parse_commands(line))
        except StopExecution as e:
            raise StopExecution(f"{line}: {e}")


@unified_cmd(
    "find",
    "Find files or folders by name",
    "find <name> [--exact | -e] [--type | -t <file|folder>] [--from | -f <path>]",
    positional_args=lambda shell: [StringArg(shell, "name", "Name to search for")],
    named_args=lambda shell: {
        ("type", "t"): OptionsArg(
            shell,
            "type",
            "Filter results by type (file or folder)",
            ["file", "folder"],
        ),
        ("from", "f"): PathArg(shell, "from", "Search from this path"),
    },
    flags={"exact", "e"},
)
def find(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    flags, flag_values, positional_args = parse_args(
        args, {"exact", "e"}, {"type", "t", "from", "f"}
    )

    search = positional_args[0] if positional_args else ""

    fromFolder = shell.cwd
    fromPath = flag_values.get("from") or flag_values.get("f")
    if fromPath:
        fromFolder = shell.get(fromPath, Folder)
        if fromFolder is None:
            raise StopExecution(f"Folder {fromPath} not found.")

    results = fromFolder.find(search, has_flag(flags, {"exact", "e"}))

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
        if result.can_view(shell):
            out(result.path)
    log_access(shell, f"User '{shell.current_user}' searched for {search}")


@vanguard_shell.cmd("pwd", "Print the current working directory")
def print_working_directory(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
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
    input_func: Callable[[str], str] = input,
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


@unified_cmd(
    "mk",
    "Create a new file",
    "mk <file_name>",
    positional_args=lambda shell: [PathArg(shell, "file", "Target file")],
)
def create_file(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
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
    input_func: Callable[[str], str] = input,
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
    input_func: Callable[[str], str] = input,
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

    content.access.view(lambda s: s.is_superuser())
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
    input_func: Callable[[str], str] = input,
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
        raise StopExecution(f"File or folder {name} is not locked.")

    if content.data.get("password") != password:
        # out(f"Incorrect password for {name}.")
        raise StopExecution(f"Incorrect password for {name}.")

    content.data["password"] = None
    content.access = content.access.view(lambda s: True)


@unified_cmd("rr", "")
def rr(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    f = shell.get(args[0], File)
    if f is None:
        raise StopExecution
    del f.data["responses"]


@unified_cmd(
    "edit",
    "Edit a file",
    "edit <file_name>",
    positional_args=lambda shell: [PathArg(shell, "file", "Target file")],
)
def edit_file(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    if len(args) < 1:
        raise StopExecution("Missing file name.")

    file_name = args[0]

    file = shell.get(file_name, File)
    if file is not None:
        if file.can_read(shell) and file.can_write(shell):
            editor = FileEditor(file, shell=shell)
            editor.run()
        else:
            raise StopExecution(f"Access denied to {file.path}.")
    else:
        raise StopExecution(f"File {file_name} not found.")


@unified_cmd(
    "tree", "Display the directory as a tree structure", "tree [--depth | -d <n>]"
)
def display_tree(
    shell: Shell,
    args: list[str],
    out: Callable[[str], Any],
    piped: list[str] | None = None,
    input_func: Callable[[str], str] = input,
):
    _, flag_values, _ = parse_args(args, set(), {"depth", "d"})
    depth = flag_values.get("depth") or flag_values.get("d")

    def get_contents(
        folder: Folder, current_depth: int, max_depth: int | None
    ) -> list[str]:
        if max_depth is not None and current_depth > max_depth:
            return []
        output = []
        viewable_content = [c for c in folder.contents if c.can_view(shell)]

        for i, content in enumerate(viewable_content):
            is_last = i == len(viewable_content) - 1
            prefix = "╰╴" if is_last else "├╴"
            output.append(prefix + content.name)
            if isinstance(content, Folder):
                next_lines = get_contents(content, current_depth + 1, max_depth)
                for line in next_lines:
                    if is_last:
                        output.append("  " + line)
                    else:
                        output.append("│ " + line)
        return output

    try:
        max_depth = int(depth) if depth is not None else None
    except ValueError:
        raise StopExecution(f"Invalid depth value {depth}. Must be an integer.")

    tree_lines = get_contents(shell.cwd, 1, max_depth)
    for line in tree_lines:
        out(line)


def register():
    pass
