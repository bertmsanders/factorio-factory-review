"""Turn factory-report.lua into the one-line console command, factory-report-command.txt.

Usage:
    scripts/build.py           build only
    scripts/build.py --copy    build and copy it to the clipboard, ready to paste into the game
"""
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "factory-report.lua"
COMMAND = ROOT / "factory-report-command.txt"

# Match strings as well as comments, so a "--" inside a string is left alone.
PARTS = re.compile(r'''(?P<string>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|(?P<long>(?:--)?\[=*\[)|(?P<comment>--[^\n]*)''')


def one_line(source):
    """The script without comments, on one line, with /c in front."""
    for m in PARTS.finditer(source):
        if m.group("long"):
            line = source.count("\n", 0, m.start()) + 1
            sys.exit(f"Not built: line {line} uses [[ ]], which this script can't join. Use normal strings and -- comments.")
    code = PARTS.sub(lambda m: "" if m.group("comment") else m.group(), source)
    return "/c " + " ".join(line.strip() for line in code.splitlines() if line.strip())


def build():
    command = one_line(SOURCE.read_text(encoding="utf-8"))
    COMMAND.write_bytes(command.encode("utf-8"))
    print(f"Built {COMMAND.name}: {len(command)} characters")
    return command


def clipboard_tools():
    """(copy, paste) commands for this computer, and the text encoding they use."""
    if sys.platform == "win32":
        paste = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-Clipboard -Raw"
        return ["clip"], ["powershell", "-NoProfile", "-Command", paste], "utf-16-le"
    if sys.platform == "darwin":
        return ["pbcopy"], ["pbpaste"], "utf-8"
    if shutil.which("wl-copy"):
        return ["wl-copy"], ["wl-paste", "--no-newline"], "utf-8"
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard"], ["xclip", "-selection", "clipboard", "-o"], "utf-8"
    sys.exit(f"No clipboard tool found (wl-copy or xclip). Copy the text of {COMMAND} by hand.")


def copy(command):
    put, get, encoding = clipboard_tools()
    try:
        subprocess.run(put, input=command.encode(encoding), check=True)
        held = subprocess.run(get, capture_output=True, check=True).stdout.decode("utf-8").strip()
    except (OSError, subprocess.CalledProcessError) as error:
        # For example, Windows blocks the clipboard while the screen is locked.
        sys.exit(f"FAILED: can't use the clipboard ({error}). Try again, or copy the text of {COMMAND} by hand.")
    if held != command:
        sys.exit(f"FAILED: the clipboard doesn't hold the full command. Copy the text of {COMMAND} by hand.")
    print("Copied to the clipboard. Paste it into the console of the analysis save.")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args not in ([], ["--copy"]):
        sys.exit(__doc__)
    text = build()
    if args:
        copy(text)
