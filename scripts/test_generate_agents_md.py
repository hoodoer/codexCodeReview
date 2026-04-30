"""Tests for generate_agents_md.py.

Build a synthetic ToB skills tree on disk, run the generator, and verify
the resulting AGENTS.md content.
"""
import pytest

import generate_agents_md


def make_skill(plugin_dir, skill_name, *, name=None, description=None):
    """Create plugins/<x>/skills/<skill_name>/SKILL.md with frontmatter."""
    skill_dir = plugin_dir / "skills" / skill_name
    skill_dir.mkdir(parents=True)
    fm_name = name or skill_name
    fm_desc = description or f"description for {skill_name}"
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {fm_name}\ndescription: {fm_desc}\n---\nbody\n"
    )


def make_plugin(skills_root, plugin_name, skills, *, with_commands=False, with_agents=False):
    """Create plugins/<plugin_name>/ with given skills (list of names)."""
    plugin_dir = skills_root / "plugins" / plugin_name
    plugin_dir.mkdir(parents=True)
    for s in skills:
        make_skill(plugin_dir, s)
    if with_commands:
        (plugin_dir / "commands").mkdir()
        (plugin_dir / "commands" / "noisy.md").write_text("# slash command junk")
    if with_agents:
        (plugin_dir / "agents").mkdir()
        (plugin_dir / "agents" / "noisy.md").write_text("# subagent junk")
    return plugin_dir


def test_module_importable():
    assert generate_agents_md is not None


def test_parse_frontmatter_happy_path():
    content = "---\nname: foo\ndescription: a thing.\n---\nbody"
    assert generate_agents_md.parse_frontmatter(content) == {
        "name": "foo",
        "description": "a thing.",
    }


def test_parse_frontmatter_missing_raises():
    with pytest.raises(ValueError):
        generate_agents_md.parse_frontmatter("no frontmatter here")


def test_parse_frontmatter_unterminated_raises():
    with pytest.raises(ValueError):
        generate_agents_md.parse_frontmatter("---\nname: foo\nno closing")


def test_generate_single_plugin_single_skill(tmp_path):
    make_plugin(tmp_path, "audit-context-building", ["audit-context"])
    out = generate_agents_md.generate(
        skills_clone=tmp_path,
        plugin_names=["audit-context-building"],
    )
    assert "audit-context-building" in out
    assert "audit-context" in out
    assert "description for audit-context" in out
    assert str(tmp_path / "plugins" / "audit-context-building" / "skills"
               / "audit-context" / "SKILL.md") in out


def test_generate_multiple_plugins_preserves_input_order(tmp_path):
    make_plugin(tmp_path, "plug-a", ["skill-1"])
    make_plugin(tmp_path, "plug-b", ["skill-2"])
    out = generate_agents_md.generate(
        skills_clone=tmp_path,
        plugin_names=["plug-b", "plug-a"],  # b first
    )
    pos_a = out.index("plug-a")
    pos_b = out.index("plug-b")
    assert pos_b < pos_a, "plugins should appear in input order"


def test_generate_skills_within_plugin_are_sorted(tmp_path):
    make_plugin(tmp_path, "plug", ["zebra", "alpha", "mango"])
    out = generate_agents_md.generate(
        skills_clone=tmp_path,
        plugin_names=["plug"],
    )
    assert out.index("alpha") < out.index("mango") < out.index("zebra")


def test_generate_ignores_commands_and_agents(tmp_path):
    make_plugin(tmp_path, "plug", ["s1"], with_commands=True, with_agents=True)
    out = generate_agents_md.generate(
        skills_clone=tmp_path,
        plugin_names=["plug"],
    )
    assert "noisy" not in out
    assert "slash command junk" not in out
    assert "subagent junk" not in out


def test_generate_missing_plugin_raises(tmp_path):
    make_plugin(tmp_path, "exists", ["s1"])
    with pytest.raises(FileNotFoundError, match="missing"):
        generate_agents_md.generate(
            skills_clone=tmp_path,
            plugin_names=["missing"],
        )


def test_generate_plugin_with_no_skills_dir_is_skipped(tmp_path):
    """A plugin without a skills/ subdir contributes nothing but doesn't error."""
    plugin_dir = tmp_path / "plugins" / "bare"
    plugin_dir.mkdir(parents=True)
    out = generate_agents_md.generate(
        skills_clone=tmp_path,
        plugin_names=["bare"],
    )
    assert "bare" not in out  # no entries → no section emitted


def test_generate_skill_with_malformed_frontmatter_raises(tmp_path):
    plugin_dir = tmp_path / "plugins" / "plug"
    skill_dir = plugin_dir / "skills" / "broken"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("no frontmatter at all")
    with pytest.raises(ValueError):
        generate_agents_md.generate(
            skills_clone=tmp_path,
            plugin_names=["plug"],
        )


def test_main_writes_to_output_path(tmp_path):
    """End-to-end: main() reads args, writes AGENTS.md to disk."""
    make_plugin(tmp_path, "plug", ["s1"])
    out_path = tmp_path / "AGENTS.md"
    generate_agents_md.main([
        "--skills-clone", str(tmp_path),
        "--output", str(out_path),
        "--plugins", "plug",
    ])
    assert out_path.exists()
    content = out_path.read_text()
    assert "plug" in content
    assert "s1" in content


def test_main_overwrites_existing(tmp_path):
    make_plugin(tmp_path, "plug", ["s1"])
    out_path = tmp_path / "AGENTS.md"
    out_path.write_text("STALE")
    generate_agents_md.main([
        "--skills-clone", str(tmp_path),
        "--output", str(out_path),
        "--plugins", "plug",
    ])
    assert "STALE" not in out_path.read_text()
