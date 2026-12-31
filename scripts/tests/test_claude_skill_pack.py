"""MedTwin skill pack: specs are valid, rendering is well formed, install never clobbers and uninstall removes only its own files."""
from scripts import claude_skill_pack as pack
from scripts import claude_skill_specs as specs


def test_specs_have_no_problems():
    assert pack.problems(check_installed=False) == []


def test_every_rendered_file_has_valid_frontmatter():
    for text in pack.targets().values():
        assert pack.frontmatter_problems(text) == []
        assert pack.MARKER in text


def test_side_effecting_skills_are_manual_only():
    manual = {s.name for s in specs.SKILLS if s.manual}
    for name in ("medtwin-git-commit", "medtwin-release", "medtwin-gpu-experiments", "medtwin-private-acceptance"):
        assert name in manual
        assert "disable-model-invocation: true" in pack.render_skill(next(s for s in specs.SKILLS if s.name == name))


def test_read_only_agents_have_no_write_tools():
    for agent in specs.AGENTS:
        if not agent.writes:
            assert not set(agent.tools) & pack.WRITE_TOOLS, agent.name


def test_broken_description_quoting_is_detected():
    assert pack.frontmatter_problems('---\nname: x\ndescription: "a \\"\n---\nbody') == ["description quoting broken"]
    assert pack.frontmatter_problems("no frontmatter") == ["frontmatter not delimited by ---"]


def test_validator_catches_missing_reference_and_unmarked_side_effect(monkeypatch):
    bad = specs.Skill("medtwin-release-helper", "d", "w", ("p",), ("s",), ("c",), "o", ("x",), ("does/not/exist.md",))
    monkeypatch.setattr(specs, "SKILLS", specs.SKILLS + (bad,))
    errs = pack.problems(check_installed=False)
    assert "skill medtwin-release-helper: reference does/not/exist.md does not exist" in errs
    assert "skill medtwin-release-helper: side-effecting skill must be manual-only" in errs


def test_user_skills_are_valid_general_and_install_reversibly(tmp_path, monkeypatch):
    assert pack.user_problems(check_installed=False) == []
    monkeypatch.setattr(pack, "user_home", lambda: tmp_path / ".claude")
    other = tmp_path / ".claude" / "skills" / "synced" / "x.md"
    other.parent.mkdir(parents=True)
    other.write_text("keep", encoding="utf-8")
    assert pack.install(user=True) == 0
    assert pack.user_problems(check_installed=True) == []
    text = (tmp_path / ".claude" / "skills" / "john-git-commit" / "SKILL.md").read_text(encoding="utf-8")
    assert "disable-model-invocation: true" in text and "medtwin" not in text.lower()
    assert pack.uninstall(user=True) == 0
    assert other.read_text(encoding="utf-8") == "keep"
    assert not list((tmp_path / ".claude" / "skills").glob("john-*"))


def test_install_refuses_foreign_file_and_uninstall_keeps_it(tmp_path, monkeypatch):
    monkeypatch.setattr(pack, "ROOT", tmp_path)
    foreign = tmp_path / ".claude" / "skills" / "medtwin-orchestrate" / "SKILL.md"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("user's own skill", encoding="utf-8")
    assert pack.install() == 1
    foreign.unlink()
    assert pack.install() == 0
    assert pack.install() == 0  # idempotent
    mine = tmp_path / ".claude" / "skills" / "user-skill" / "SKILL.md"
    mine.parent.mkdir(parents=True)
    mine.write_text("keep me", encoding="utf-8")
    assert pack.uninstall() == 0
    assert mine.read_text(encoding="utf-8") == "keep me"
    assert not (tmp_path / ".claude" / "skills" / "medtwin-orchestrate").exists()
    assert not list((tmp_path / ".claude" / "agents").glob("medtwin-*.md"))
