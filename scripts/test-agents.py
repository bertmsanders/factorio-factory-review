"""Check that every AI tool gets the same instructions. AGENTS.md lists which file is for which tool.

Usage: scripts/test-agents.py        needs only Python
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAME = "factory-review"
SKILL = f".agents/skills/{NAME}/SKILL.md"
POINTER = f".claude/skills/{NAME}/SKILL.md"
DATA = f".agents/skills/{NAME}/references/report-data.md"
COPILOT = ".github/copilot-instructions.md"


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def header(path):
    """(fields, other lines) between the --- lines at the top of a skill. Each field has to fit on one line."""
    found = re.match(r"---\n(.*?)\n---\n", read(path), re.S)
    fields, other = {}, []
    for line in found.group(1).splitlines() if found else []:
        name, colon, value = line.partition(": ")
        if colon and re.fullmatch(r"[\w-]+", name):
            fields[name] = value
        else:
            other.append(line)
    return fields, other


def without_code(path):
    return re.sub(r"```.*?```", "", read(path), flags=re.S)


def headings(path):
    """What GitHub calls each heading in a link: lower case, no punctuation, dashes for spaces."""
    for heading in re.findall(r"^#+ +(.+?) *$", without_code(path), re.M):
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        yield re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def broken_links(path):
    """Links to files in this project, or to headings in them, that don't exist."""
    for target in re.findall(r"\]\(([^)\s]+)\)", without_code(path)):
        if "://" in target:
            continue
        file, _, heading = target.partition("#")
        file = (ROOT / path).parent / file if file else ROOT / path
        if not file.exists() or (heading and file.suffix == ".md" and heading not in headings(file)):
            yield target


def main():
    missing = [p for p in ("README.md", "AGENTS.md", "CLAUDE.md", SKILL, DATA, POINTER, COPILOT) if not (ROOT / p).is_file()]
    if missing:
        sys.exit(f"FAIL: missing {', '.join(missing)}")
    failed = []

    def check(ok, problem):
        if not ok:
            failed.append(problem)

    skill, other = header(SKILL)
    pointer, pointer_other = header(POINTER)
    for path, lines in ((SKILL, other), (POINTER, pointer_other)):
        check(not lines, f"{path}: keep each field at the top on one line, as name: value. Can't read {lines}")
    check(set(skill) == {"name", "description"}, f"{SKILL}: expected only a name and a description, got {sorted(skill)}")
    check(skill.get("name") == NAME, f"{SKILL}: the name must be the folder's, {NAME}")
    # Copilot ignores a longer description, and tools that read strict YAML trip over ": " inside one.
    description = skill.get("description", "")
    check(0 < len(description) <= 1024, f"{SKILL}: the description is {len(description)} characters, the limit is 1024")
    check(": " not in description and " #" not in description, f"{SKILL}: the description has ': ' or ' #', which YAML misreads")

    # A tool that finds both skills may pick either, so both must lead to the same place.
    check(pointer == skill, f"{POINTER}: its name and description must match {SKILL}")
    check(SKILL in read(POINTER), f"{POINTER}: must say to read {SKILL}")
    check("@AGENTS.md" in read("CLAUDE.md").splitlines(), "CLAUDE.md: must import AGENTS.md with a line that says @AGENTS.md")
    for path in ("AGENTS.md", COPILOT):
        check(SKILL in read(path), f"{path}: must name {SKILL}")
    check("](../AGENTS.md)" in read(COPILOT), f"{COPILOT}: must link to AGENTS.md")

    # Codex stops reading at 32 KiB.
    size = len(read("AGENTS.md").encode("utf-8"))
    check(size < 32 * 1024, f"AGENTS.md: {size} bytes, and Codex reads only the first 32 KiB")

    # The paths the skill names without a link.
    for target in re.findall(r"`(references/[^`]+)`", read(SKILL)):
        check((ROOT / SKILL).parent.joinpath(target).exists(), f"{SKILL}: {target} doesn't exist")
    for path in ("README.md", "AGENTS.md", COPILOT, SKILL, DATA):
        for target in broken_links(path):
            check(False, f"{path}: the link to {target} is broken")

    for problem in failed:
        print("FAIL:", problem)
    if failed:
        sys.exit(1)
    print("PASS: every AI tool is sent to the same rules and skill")


if __name__ == "__main__":
    main()
