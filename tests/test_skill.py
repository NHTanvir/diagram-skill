"""Every skill follows the Agent Skills format, and its links work."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SKILLS = sorted(ROOT.glob("skills/*/SKILL.md"))


def test_there_is_a_skill():
    assert SKILLS


@pytest.mark.parametrize("path", SKILLS, ids=lambda path: path.parent.name)
def test_frontmatter_and_size(path):
    text = path.read_text("utf-8")
    match = re.match(r"---\nname: (.+)\ndescription: (.+)\n(?:[a-z-]+: .+\n)*---\n", text)
    assert match, "SKILL.md must start with name and description"
    assert match[1] == path.parent.name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", match[1]) and len(match[1]) <= 64
    assert 40 <= len(match[2]) <= 1024
    assert text.count("\n") <= 250


@pytest.mark.parametrize("path", sorted(ROOT.glob("skills/**/*.md")) + [ROOT / "README.md"], ids=str)
def test_relative_links(path):
    prose = re.sub(r"```.*?```|`[^`\n]*`", "", path.read_text("utf-8"), flags=re.S)
    for target in re.findall(r"\]\((?!https?:|mailto:|#)([^)#\s]+)", prose):
        assert (path.parent / target).exists(), f"{target} does not exist"
