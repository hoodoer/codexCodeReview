"""Generate AGENTS.md from a Trail of Bits skills repo clone.

Walks `<skills-clone>/plugins/<plugin>/skills/*/SKILL.md`, parses YAML
frontmatter, and emits a Markdown index. Designed to run once at Docker
image build time.

See docs/superpowers/specs/2026-04-30-codex-reviewer-image-design.md.
"""
import argparse
import sys
from pathlib import Path


HEADER = """# Trail of Bits Code Review Skills

This Codex environment ships with the Trail of Bits code-review skills,
indexed below. Each skill is a procedural markdown file at the path
shown — `Read` it, then follow the procedure.

## Workflow conventions

- Engagement source is bind-mounted at `/workspace/`.
- All review output goes under `/workspace/tobAnalysisOutput/`:
  - `reports/` — narrative findings (Markdown)
  - `scans/semgrep/` — Semgrep JSON/SARIF
  - `scans/codeql/` — CodeQL SARIF
  - `codeql-dbs/` — CodeQL databases (1–5 GB; delete after engagement)
- Strict-mount alternative: when the source is mounted read-only at
  `/workspace/code/` and output at `/workspace/output/`, use those paths
  instead.

## Tool inventory

- Codex CLI — this agent
- Semgrep — `semgrep`, with rulesets at `/opt/rulesets/{tob-rules,dea-rules,decurity-rules}`
- CodeQL CLI — `codeql`, query packs pre-cached
- ripgrep — `rg`

## Skills index
"""


def parse_frontmatter(content: str) -> dict[str, str]:
    """Parse YAML-style frontmatter from a markdown file.

    Expects content to start with `---\\n`, end the block with `\\n---\\n`,
    and contain `key: value` lines in between. Multi-line values are
    not supported; the SKILL.md format used by Trail of Bits is single-line.
    """
    if not content.startswith("---\n"):
        raise ValueError("missing frontmatter (file does not start with ---)")
    try:
        end = content.index("\n---\n", 4)
    except ValueError as exc:
        raise ValueError("unterminated frontmatter (no closing ---)") from exc
    block = content[4:end]
    out: dict[str, str] = {}
    for line in block.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def generate(*, skills_clone: Path, plugin_names: list[str]) -> str:
    """Build the AGENTS.md body from a skills-clone path + plugin list.

    Raises FileNotFoundError if a named plugin does not exist.
    Raises ValueError if any SKILL.md has malformed frontmatter.
    """
    skills_clone = Path(skills_clone)
    sections: list[tuple[str, list[tuple[str, str, Path]]]] = []
    for plugin in plugin_names:
        plugin_dir = skills_clone / "plugins" / plugin
        if not plugin_dir.is_dir():
            raise FileNotFoundError(f"plugin not found: {plugin_dir}")

        skills_dir = plugin_dir / "skills"
        entries: list[tuple[str, str, Path]] = []
        if skills_dir.is_dir():
            for skill_path in sorted(skills_dir.iterdir()):
                skill_md = skill_path / "SKILL.md"
                if not skill_md.is_file():
                    continue
                fm = parse_frontmatter(skill_md.read_text())
                name = fm.get("name") or skill_path.name
                desc = fm.get("description", "(no description)")
                entries.append((name, desc, skill_md))
        if entries:
            sections.append((plugin, entries))

    parts: list[str] = [HEADER]
    for plugin, entries in sections:
        parts.append(f"\n### `{plugin}` plugin\n")
        for name, desc, path in entries:
            parts.append(f"- **{name}** — {desc}")
            parts.append(f"  Path: `{path}`")
    parts.append("")  # trailing newline
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-clone", required=True, type=Path,
                        help="Path to a cloned trailofbits/skills repo")
    parser.add_argument("--output", required=True, type=Path,
                        help="Destination AGENTS.md path")
    parser.add_argument("--plugins", required=True, nargs="+",
                        help="Plugin names to include (in display order)")
    args = parser.parse_args(argv)

    body = generate(
        skills_clone=args.skills_clone,
        plugin_names=args.plugins,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(body)
    print(f"Wrote {args.output} ({len(args.plugins)} plugins indexed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
