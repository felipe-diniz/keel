"""Size caps of what enters the context, and the index of each skill's references."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from conftest import PLUGIN, SCRIPTS

SKILLS = PLUGIN / "skills"

# bytes. rules.md is reread on every call of every session, and the SessionStart hook output that carries it (with the
# migrate notice) is capped at 10,000 characters. A skill core is loaded whole on every invocation, and after compaction
# only its first 20,000 characters come back. The footer goes into every front's prompt.
CAPS = {
    "rules.md": 9_600,
    "skills/coordinate-sessions/SKILL.md": 12_000,
    "skills/coordinate-sessions/templates/footer.md": 6_000,
    "skills/web-craft/SKILL.md": 7_000,
    "skills/web-platform/SKILL.md": 6_000,
    "skills/product-ui/SKILL.md": 6_000,
    "skills/seo/SKILL.md": 6_000,
    "skills/lgpd/SKILL.md": 6_500,
    "skills/security/SKILL.md": 6_000,
    "skills/clean-code/SKILL.md": 6_500,
    "skills/showcase/SKILL.md": 6_000,
    "skills/human-text/SKILL.md": 6_000,
}
DESCRIPTION_CAP = 520
# Every description loads in every session (the skill and agent lists), so each has a cap and the set has a total.
AGENT_DESCRIPTION_CAP = 540
SKILL_DESCRIPTIONS_TOTAL = 4_900  # ten skills since 3.12.0 (human-text); 4_400 held nine
AGENT_DESCRIPTIONS_TOTAL = 1_900
# characters keel's SessionStart hooks print on a fresh project (rules.md, the notices); measured at 3.9.0 plus margin.
SESSION_START_CAP = 9_800
REFERENCE_CAP = 16_384


def frontmatter(path):
    match = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    return dict(line.split(": ", 1) for line in match.group(1).splitlines() if ": " in line)


@pytest.mark.parametrize("rel,cap", sorted(CAPS.items()))
def test_file_under_its_cap(rel, cap):
    """Measured with LF line ends: a CRLF checkout (Windows without the .gitattributes) adds a byte per line."""
    size = len((PLUGIN / rel).read_bytes().replace(b"\r\n", b"\n"))
    assert size <= cap, f"{rel}: {size} B > {cap} B"


@pytest.mark.parametrize("skill", sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md")))
def test_skill_description_is_short(skill):
    description = frontmatter(SKILLS / skill / "SKILL.md")["description"]
    assert len(description) <= DESCRIPTION_CAP, f"{skill}: {len(description)} chars"


@pytest.mark.parametrize("ref", sorted(str(p.relative_to(SKILLS)) for p in SKILLS.glob("*/references/*.md")))
def test_reference_says_when_to_read_it_and_is_capped(ref):
    text = (SKILLS / ref).read_text(encoding="utf-8")
    assert len(text.encode()) <= REFERENCE_CAP, f"{ref}: {len(text.encode())} B"
    first = next(line for line in text.splitlines()[1:] if line.strip())
    assert first.startswith("Read when"), f"{ref}: first line is not 'Read when …'"


@pytest.mark.parametrize("skill", sorted(p.parent.name for p in SKILLS.glob("*/references")))
def test_every_reference_is_indexed_and_every_link_exists(skill):
    core = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
    links = set(re.findall(r"\]\((references/[\w.-]+\.md)\)", core))
    for link in links:
        assert (SKILLS / skill / link).is_file(), f"{skill}: broken link {link}"
    refs = {f"references/{p.name}" for p in (SKILLS / skill / "references").glob("*.md")}
    linked_anywhere = set(links)
    for ref in refs:
        linked_anywhere |= {f"references/{m}" for m in re.findall(r"\(([\w.-]+\.md)\)",
                                                                  (SKILLS / skill / ref).read_text(encoding="utf-8"))}
    assert refs <= linked_anywhere, f"{skill}: not indexed {sorted(refs - linked_anywhere)}"


@pytest.mark.parametrize("doc", sorted(str(p.relative_to(SKILLS)) for p in SKILLS.glob("*/**/*.md")))
def test_every_relative_link_resolves(doc):
    """Links between references and across skills (`../../seo/references/x.md`) point to a file that exists."""
    path = SKILLS / doc
    targets = re.findall(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)", path.read_text(encoding="utf-8"))
    broken = [t for t in targets if "://" not in t and not (path.parent / t).resolve().is_file()]
    assert not broken, f"{doc}: broken links {broken}"


@pytest.mark.parametrize("agent", sorted(p.stem for p in (PLUGIN / "agents").glob("*.md")))
def test_agent_description_is_short(agent):
    description = frontmatter(PLUGIN / "agents" / (agent + ".md"))["description"]
    assert len(description) <= AGENT_DESCRIPTION_CAP, f"{agent}: {len(description)} chars"


def test_descriptions_together_stay_under_their_totals():
    skills = sum(len(frontmatter(p)["description"]) for p in SKILLS.glob("*/SKILL.md"))
    agents = sum(len(frontmatter(p)["description"]) for p in (PLUGIN / "agents").glob("*.md"))
    assert skills <= SKILL_DESCRIPTIONS_TOTAL, f"skills: {skills}"
    assert agents <= AGENT_DESCRIPTIONS_TOTAL, f"agents: {agents}"


def test_session_start_text_is_capped(tmp_path):
    """Every SessionStart hook, run as Claude Code runs it, on a fresh repo with a temporary home and no `claude`."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    path_dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep)
                 if d and not any(os.path.isfile(os.path.join(d, name)) for name in ("claude", "claude.exe"))]
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), PATH=os.pathsep.join(path_dirs),
               CLAUDE_PLUGIN_ROOT=str(PLUGIN), KEEL_PYTHON=sys.executable)
    env.pop("CLAUDE_CONFIG_DIR", None)
    payload = json.dumps({"cwd": str(repo), "source": "startup", "session_id": "s", "hook_event_name": "SessionStart"})
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    sh = shutil.which("sh") or shutil.which("bash")
    total = 0
    for group in hooks:
        for hook in group["hooks"]:
            script, *args = hook["command"].split(" ", 2)[2].split()
            command = [sh, str(SCRIPTS / "run-python.sh").replace(os.sep, "/"), script, *args] if sh else \
                [sys.executable, str(SCRIPTS / script), *args]
            result = subprocess.run(command, input=payload, capture_output=True, text=True, cwd=str(repo), env=env,
                                    timeout=60, encoding="utf-8")
            assert result.returncode == 0, (script, result.stderr)
            total += len(result.stdout)
    assert total <= SESSION_START_CAP, f"SessionStart prints {total} characters"
