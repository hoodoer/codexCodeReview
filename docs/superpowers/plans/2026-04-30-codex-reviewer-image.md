# Codex Reviewer Image — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Docker image (`codex-reviewer:latest`) bundling Codex CLI, Semgrep, CodeQL, ToB Semgrep rulesets, and ToB skills indexed via `~/.codex/AGENTS.md`, mirroring the engagement workflow of `../claudeCodeReviewer/`.

**Architecture:** Single Dockerfile + Python build-time AGENTS.md generator. Codex pre-configured for full-auto / no approvals. Strict-mount alternative for read-only-source engagements.

**Tech Stack:** Docker, Ubuntu 24.04 (linux/amd64), npm (`@openai/codex`), pipx (`semgrep`), GitHub-distributed CodeQL CLI, Python 3 + pytest for the AGENTS.md generator.

---

## File structure

```
codexCodeReviewer/
├── .dockerignore                              ← Task 1
├── .gitignore                                 (already exists)
├── Dockerfile                                 ← Tasks 3–5
├── README.md                                  ← Task 7
├── docs/
│   └── superpowers/
│       ├── plans/
│       │   └── 2026-04-30-codex-reviewer-image.md   (this file)
│       └── specs/
│           └── 2026-04-30-codex-reviewer-image-design.md
└── scripts/
    ├── conftest.py                            ← Task 1
    ├── generate_agents_md.py                  ← Task 2
    └── test_generate_agents_md.py             ← Task 2
```

**File responsibilities:**
- `Dockerfile` — image build recipe (one file; mirrors Claude version's structure).
- `scripts/generate_agents_md.py` — pure Python, no I/O outside the args; emits an AGENTS.md to a target path. Run once at image build time.
- `scripts/test_generate_agents_md.py` — pytest test suite. Constructs synthetic skills trees on disk via `tmp_path` fixture; asserts generator output structure.
- `scripts/conftest.py` — `sys.path` shim so `import generate_agents_md` works from the `scripts/` directory.
- `README.md` — user-facing build/run/troubleshoot docs.
- `.dockerignore` — excludes `docs/`, `.git/`, `__pycache__/`, etc.

---

## Task 1: Project skeleton

**Files:**
- Create: `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/.dockerignore`
- Create: `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/scripts/conftest.py`

- [ ] **Step 1: Create `.dockerignore`**

Write the file with this content:

```
docs/
.git/
.DS_Store
*.swp
__pycache__/
.pytest_cache/
README.md
```

- [ ] **Step 2: Create `scripts/conftest.py`**

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
```

- [ ] **Step 3: Commit**

```bash
cd /Users/drewkirkpatrick/Downloads/codexCodeReviewer
git add .dockerignore scripts/conftest.py
git commit -m "chore: add project skeleton (.dockerignore, conftest.py)"
```

---

## Task 2: AGENTS.md generator (TDD)

**Files:**
- Create: `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/scripts/test_generate_agents_md.py`
- Create: `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/scripts/generate_agents_md.py`

The generator parses YAML-style frontmatter from each `SKILL.md` and emits a Markdown index. Frontmatter format (per ToB skills convention):

```
---
name: skill-name
description: One-line description.
---
body...
```

- [ ] **Step 1: Write the failing test suite**

Create `scripts/test_generate_agents_md.py`:

```python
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
```

- [ ] **Step 2: Run the tests — confirm they fail with import error**

```bash
cd /Users/drewkirkpatrick/Downloads/codexCodeReviewer
pytest scripts/test_generate_agents_md.py -v
```

Expected: ImportError or ModuleNotFoundError on `import generate_agents_md`. (If pytest is not installed: `pipx install pytest` or `python3 -m pip install --user pytest`.)

- [ ] **Step 3: Implement `generate_agents_md.py` to satisfy the tests**

Create `scripts/generate_agents_md.py`:

```python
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
```

- [ ] **Step 4: Run the tests — confirm they pass**

```bash
cd /Users/drewkirkpatrick/Downloads/codexCodeReviewer
pytest scripts/test_generate_agents_md.py -v
```

Expected: all 13 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/generate_agents_md.py scripts/test_generate_agents_md.py
git commit -m "feat: AGENTS.md generator for ToB skills index"
```

---

## Task 3: Dockerfile — base image, system packages, Codex CLI, CodeQL CLI, Semgrep

**Files:**
- Create: `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/Dockerfile`

This task assembles the bottom half of the Dockerfile (everything before the analyst-user switch). After this task the image won't fully boot yet — Task 4 finishes it. We split because the Dockerfile is one file but writing it incrementally helps the engineer follow the structure.

- [ ] **Step 1: Write the Dockerfile (root-stage layers only)**

Create `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/Dockerfile`:

```dockerfile
# Codex Code Reviewer image — see docs/superpowers/specs/2026-04-30-codex-reviewer-image-design.md
# linux/amd64 is forced because GitHub does not publish a Linux arm64 CodeQL CLI binary.
# On Apple Silicon hosts this runs via Rosetta 2 (slightly slower for CPU-bound work).
#
# The legacy Docker builder (in Colima/Docker Desktop) ignores --platform reliably.
# So we depend on a locally-tagged amd64 image: `ubuntu:24.04-amd64`. To create it on
# a host where it doesn't yet exist, run before building:
#
#   AMD64_DIGEST=$(docker manifest inspect ubuntu:24.04 \
#     | jq -r '.manifests[] | select(.platform.architecture=="amd64" and .platform.os=="linux") | .digest')
#   docker pull "ubuntu:24.04@$AMD64_DIGEST"
#   docker tag "ubuntu:24.04@$AMD64_DIGEST" ubuntu:24.04-amd64
FROM ubuntu:24.04-amd64

ARG CODEX_VERSION
ARG SEMGREP_VERSION
ARG CODEQL_VERSION
ARG TOB_SKILLS_REF

ENV DEBIAN_FRONTEND=noninteractive
# Semgrep telemetry off — required for client work
ENV SEMGREP_SEND_METRICS=off

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl wget git unzip jq ripgrep ca-certificates \
        python3 python3-pip python3-venv pipx \
        nodejs npm \
        build-essential \
        openjdk-21-jdk-headless \
        golang-go \
    && rm -rf /var/lib/apt/lists/*

# Codex CLI (pinned)
RUN npm install -g @openai/codex@${CODEX_VERSION}

# CodeQL CLI (pinned). PATH is set after the analyst USER switch below.
RUN wget -q https://github.com/github/codeql-cli-binaries/releases/download/${CODEQL_VERSION}/codeql-linux64.zip -O /tmp/codeql.zip \
    && unzip -q /tmp/codeql.zip -d /opt \
    && rm /tmp/codeql.zip

# Third-party Semgrep rulesets
RUN mkdir -p /opt/rulesets \
    && git clone --depth 1 https://github.com/trailofbits/semgrep-rules /opt/rulesets/tob-rules \
    && git clone --depth 1 https://github.com/0xdea/semgrep-rules /opt/rulesets/dea-rules \
    && git clone --depth 1 -b master https://github.com/Decurity/semgrep-smart-contracts /opt/rulesets/decurity-rules

# Trail of Bits skills repo (pinned to specific commit)
RUN git clone https://github.com/trailofbits/skills /opt/trailofbits-skills \
    && cd /opt/trailofbits-skills \
    && git checkout ${TOB_SKILLS_REF} \
    && git submodule update --init --recursive 2>/dev/null || true
```

- [ ] **Step 2: Commit (image cannot build to completion yet — that's expected)**

```bash
git add Dockerfile
git commit -m "feat(dockerfile): base image, system packages, Codex/CodeQL/rulesets"
```

---

## Task 4: Dockerfile — analyst user, Semgrep, Codex config, AGENTS.md generation

**Files:**
- Modify: `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/Dockerfile` (append)

- [ ] **Step 1: Append the analyst-stage layers to the Dockerfile**

Append this to the existing `Dockerfile`:

```dockerfile

# Non-root user (Ubuntu 24.04 ships a default 'ubuntu' user at UID 1000; remove it first)
RUN userdel -r ubuntu 2>/dev/null || true \
    && useradd -m -u 1000 -s /bin/bash analyst
USER analyst
ENV PATH="/opt/codeql:/home/analyst/.local/bin:${PATH}"

# Semgrep (pinned, installed in analyst's pipx env)
RUN pipx install semgrep==${SEMGREP_VERSION}

# Workaround: in semgrep 1.161.0 the `semgrep` wrapper mis-routes args directly
# to semgrep-core (single-dash flags), so `--config`, `--version`, etc. fail.
# `pysemgrep` (the Python CLI installed alongside) works correctly. Replace the
# broken `semgrep` symlink with a small shell wrapper that calls pysemgrep.
RUN rm /home/analyst/.local/bin/semgrep \
    && printf '#!/bin/bash\nexec /home/analyst/.local/bin/pysemgrep "$@"\n' \
        > /home/analyst/.local/bin/semgrep \
    && chmod +x /home/analyst/.local/bin/semgrep

# Pre-cache CodeQL query packs (large download — slow first build, fast scans afterward)
RUN codeql pack download \
        codeql/python-queries \
        codeql/javascript-queries \
        codeql/java-queries \
        codeql/cpp-queries \
        codeql/csharp-queries \
        codeql/go-queries \
        codeql/ruby-queries

# Codex config: full-auto, no approvals. Justified by ephemeral container,
# no host secrets mounted, /workspace is the only writable host path. Use the
# strict-mount alternative (read-only source) for engagements that need stronger
# isolation.
RUN mkdir -p /home/analyst/.codex \
    && printf 'approval_policy = "never"\nsandbox_mode    = "danger-full-access"\n' \
        > /home/analyst/.codex/config.toml

# Generate ~/.codex/AGENTS.md from the ToB skills clone, indexing the curated
# 11-plugin set. Same scope as the Claude reviewer image.
COPY --chown=analyst:analyst scripts/generate_agents_md.py /usr/local/bin/generate_agents_md.py
RUN python3 /usr/local/bin/generate_agents_md.py \
        --skills-clone /opt/trailofbits-skills \
        --output /home/analyst/.codex/AGENTS.md \
        --plugins \
            audit-context-building \
            static-analysis \
            insecure-defaults \
            sharp-edges \
            variant-analysis \
            fp-check \
            supply-chain-risk-auditor \
            differential-review \
            entry-point-analyzer \
            testing-handbook-skills \
            semgrep-rule-creator

WORKDIR /workspace
ENTRYPOINT ["/bin/bash"]
```

- [ ] **Step 2: Commit**

```bash
git add Dockerfile
git commit -m "feat(dockerfile): analyst user, Semgrep, Codex config, AGENTS.md"
```

---

## Task 5: Build the image (smoke build)

This task verifies the Dockerfile actually builds end-to-end. First build is 10–15 minutes (CodeQL pack download dominates). Subsequent builds with the same args use cache.

- [ ] **Step 1: Resolve pinned versions for the build args**

```bash
cd /Users/drewkirkpatrick/Downloads/codexCodeReviewer
export CODEX_VERSION=$(npm view @openai/codex version)
export SEMGREP_VERSION=$(curl -s https://pypi.org/pypi/semgrep/json | jq -r '.info.version')
export CODEQL_VERSION=$(curl -s https://api.github.com/repos/github/codeql-cli-binaries/releases/latest | jq -r '.tag_name')
export TOB_SKILLS_REF=$(git ls-remote https://github.com/trailofbits/skills HEAD | awk '{print $1}')
echo "CODEX=$CODEX_VERSION  SEMGREP=$SEMGREP_VERSION  CODEQL=$CODEQL_VERSION  TOB=$TOB_SKILLS_REF"
```

Expected: four non-empty values printed.

- [ ] **Step 2: Ensure the `ubuntu:24.04-amd64` local tag exists**

```bash
if ! docker image inspect ubuntu:24.04-amd64 >/dev/null 2>&1; then
  AMD64_DIGEST=$(docker manifest inspect ubuntu:24.04 \
    | jq -r '.manifests[] | select(.platform.architecture=="amd64" and .platform.os=="linux") | .digest')
  docker pull "ubuntu:24.04@$AMD64_DIGEST"
  docker tag "ubuntu:24.04@$AMD64_DIGEST" ubuntu:24.04-amd64
fi
docker image inspect ubuntu:24.04-amd64 >/dev/null && echo "ok"
```

Expected: `ok`.

- [ ] **Step 3: Build the image**

```bash
docker build --platform linux/amd64 \
  --build-arg CODEX_VERSION="$CODEX_VERSION" \
  --build-arg SEMGREP_VERSION="$SEMGREP_VERSION" \
  --build-arg CODEQL_VERSION="$CODEQL_VERSION" \
  --build-arg TOB_SKILLS_REF="$TOB_SKILLS_REF" \
  -t codex-reviewer:latest .
```

Expected: build succeeds; no errors. First build ~10–15 min.

If the build fails on `npm install -g @openai/codex@${CODEX_VERSION}`: confirm the package name is correct on npm with `npm view @openai/codex`. (As of writing this plan, the package is `@openai/codex`. If OpenAI has renamed the npm package, update the Dockerfile to match and re-run the build.)

If the build fails on the `generate_agents_md.py` step: confirm the curated plugin names still exist in the upstream `trailofbits/skills` repo at the pinned `${TOB_SKILLS_REF}`. ToB occasionally renames or removes plugins. Adjust the `--plugins` list in the Dockerfile to match.

- [ ] **Step 4: Smoke-check tools inside the image**

```bash
docker run --rm codex-reviewer:latest -c 'codex --version && semgrep --version && codeql --version && rg --version | head -1'
```

Expected: four version strings, no errors.

- [ ] **Step 5: Smoke-check the rulesets, ToB clone, and config**

```bash
docker run --rm codex-reviewer:latest -c '
  ls /opt/rulesets/tob-rules/ | head -3 ;
  ls /opt/rulesets/dea-rules/rules/ | head -3 ;
  ls /opt/rulesets/decurity-rules/ | head -3 ;
  ls /opt/trailofbits-skills/plugins/ | head -5 ;
  cat /home/analyst/.codex/config.toml ;
  head -40 /home/analyst/.codex/AGENTS.md
'
```

Expected: directory listings populated, `config.toml` shows `approval_policy = "never"` and `sandbox_mode = "danger-full-access"`, and the AGENTS.md head shows the header + at least one plugin section.

- [ ] **Step 6: Smoke-check AGENTS.md indexes all 11 plugins**

```bash
docker run --rm codex-reviewer:latest -c '
  for p in audit-context-building static-analysis insecure-defaults sharp-edges variant-analysis fp-check supply-chain-risk-auditor differential-review entry-point-analyzer testing-handbook-skills semgrep-rule-creator; do
    grep -q "$p" /home/analyst/.codex/AGENTS.md && echo "ok: $p" || echo "MISSING: $p"
  done
'
```

Expected: all 11 lines start with `ok:`.

If any are MISSING: the plugin was probably renamed or removed upstream. Look at `/opt/trailofbits-skills/plugins/` inside the image and update the `--plugins` list in Task 4 to match.

- [ ] **Step 7: Commit any Dockerfile fixes uncovered during smoke testing**

If you adjusted the Dockerfile in step 3 or 6 to handle upstream renames, commit them now:

```bash
git add Dockerfile
git commit -m "fix(dockerfile): adjust to upstream rename/relocation"
```

(Skip if no changes were needed.)

---

## Task 6: Functional check — codex sees AGENTS.md, run a Semgrep scan

This task verifies the image actually works for the engagement workflow, not just that it boots. Uses a tiny synthetic source tree as the "client code".

- [ ] **Step 1: Create a synthetic engagement directory under `~/`**

```bash
mkdir -p ~/codex-reviewer-smoke/code
cat > ~/codex-reviewer-smoke/code/vuln.py <<'EOF'
import os
def run(cmd):
    # Intentional command-injection sink for smoke testing
    os.system("echo " + cmd)
EOF
```

- [ ] **Step 2: Run a Semgrep scan against it via the image**

```bash
cd ~/codex-reviewer-smoke
docker run --rm -v "$(pwd)/code":/workspace codex-reviewer:latest -c '
  mkdir -p /workspace/tobAnalysisOutput/scans/semgrep
  semgrep --config /opt/rulesets/tob-rules \
          --sarif --output=/workspace/tobAnalysisOutput/scans/semgrep/findings.sarif \
          /workspace || true
  echo "=== SARIF size ==="
  wc -c /workspace/tobAnalysisOutput/scans/semgrep/findings.sarif
'
```

Expected: Semgrep runs without crashing; `findings.sarif` is non-zero size. (`|| true` because Semgrep exits non-zero when findings are present, which is fine for a smoke test.)

- [ ] **Step 3: Confirm the SARIF persisted to the host**

```bash
ls -la ~/codex-reviewer-smoke/code/tobAnalysisOutput/scans/semgrep/
```

Expected: `findings.sarif` exists on the host.

- [ ] **Step 4: Confirm `codex --help` runs (auth not exercised here)**

```bash
docker run --rm codex-reviewer:latest -c 'codex --help | head -20'
```

Expected: Codex CLI help text. (Actual interactive auth flow can't be tested headlessly.)

- [ ] **Step 5: Clean up smoke-test data**

```bash
rm -rf ~/codex-reviewer-smoke
```

- [ ] **Step 6: No commit — this task is verification only**

If the smoke checks revealed bugs, fix them in the appropriate prior task's files and commit those fixes there.

---

## Task 7: README

**Files:**
- Create: `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/README.md`

The README mirrors the Claude reviewer's structure (`../claudeCodeReviewer/README.md`) with Codex-specific wording. Tool sections (Semgrep, CodeQL invocations) are carried over verbatim — they're agent-agnostic. Auth section documents both `codex login` and `OPENAI_API_KEY` paths.

- [ ] **Step 1: Write the README**

Create `/Users/drewkirkpatrick/Downloads/codexCodeReviewer/README.md`:

````markdown
# codexCodeReviewer

Containerized code-review environment bundling OpenAI Codex CLI, Semgrep, CodeQL, and the Trail of Bits skills (indexed via Codex's `AGENTS.md`). Designed for one-shot client engagements: re-authenticate per session, no credentials persist.

## Requirements

- Apple Silicon Mac (image is `linux/amd64` — runs via Rosetta 2 emulation; native Linux arm64 isn't viable because GitHub does not publish a Linux arm64 CodeQL CLI binary)
- Docker daemon: Docker Desktop **or** Colima (verified working on both; Colima with macOS Virtualization.Framework + Rosetta enabled is the tested path)
- One of:
  - **ChatGPT account** (Plus / Pro / Team — uses OAuth device flow), **or**
  - **OpenAI API key** with access to the model Codex CLI is using

### Colima users — host path note

Colima only mounts `$HOME` from your Mac into the VM by default. Engagement directories you bind-mount into the container must live **under your home directory** (e.g. `~/engagements/<client>/`). Mounting from `/tmp` or other paths outside `$HOME` will produce empty mount points inside the container.

If you need other paths, add them to your Colima profile (`colima start --mount '/path:w'`) before launching the daemon.

## Build

```bash
# Look up current pinned versions:
CODEX_VERSION=$(npm view @openai/codex version)
SEMGREP_VERSION=$(curl -s https://pypi.org/pypi/semgrep/json | jq -r '.info.version')
CODEQL_VERSION=$(curl -s https://api.github.com/repos/github/codeql-cli-binaries/releases/latest | jq -r '.tag_name')
TOB_SKILLS_REF=$(git ls-remote https://github.com/trailofbits/skills HEAD | awk '{print $1}')

docker build --platform linux/amd64 \
  --build-arg CODEX_VERSION="$CODEX_VERSION" \
  --build-arg SEMGREP_VERSION="$SEMGREP_VERSION" \
  --build-arg CODEQL_VERSION="$CODEQL_VERSION" \
  --build-arg TOB_SKILLS_REF="$TOB_SKILLS_REF" \
  -t codex-reviewer:latest .
```

First build is ~10–15 min (CodeQL pack download dominates). Re-builds after small changes use cached layers and are seconds.

If your host doesn't have a local `ubuntu:24.04-amd64` tag yet, create it first:

```bash
AMD64_DIGEST=$(docker manifest inspect ubuntu:24.04 \
  | jq -r '.manifests[] | select(.platform.architecture=="amd64" and .platform.os=="linux") | .digest')
docker pull "ubuntu:24.04@$AMD64_DIGEST"
docker tag "ubuntu:24.04@$AMD64_DIGEST" ubuntu:24.04-amd64
```

## Run

`cd` into the directory holding the client source code (must live somewhere under `~/`) and launch the container:

```bash
cd ~/path/to/client-source
docker run --rm -it -v "$(pwd)":/workspace codex-reviewer:latest
```

You'll land in a bash shell at `/workspace` as the `analyst` user. The host directory is bind-mounted, so anything Codex/Semgrep/CodeQL writes under `/workspace` persists on the host after `--rm`.

> Don't add `--platform linux/amd64` to the `run` command. The image is already built for amd64 and Rosetta runs it transparently; specifying `--platform` at run time can confuse Docker into thinking the local image needs to be re-pulled from a registry.

By convention, write all output to `/workspace/tobAnalysisOutput/` so it stays separated from the client source tree:

| Path inside container | What it's for |
|---|---|
| `/workspace/tobAnalysisOutput/reports/` | Narrative findings (Markdown) |
| `/workspace/tobAnalysisOutput/scans/semgrep/` | Semgrep JSON/SARIF |
| `/workspace/tobAnalysisOutput/scans/codeql/` | CodeQL SARIF |
| `/workspace/tobAnalysisOutput/codeql-dbs/` | CodeQL databases (1–5 GB each — delete after engagement) |

When the engagement is done, zip up `tobAnalysisOutput/` and ship.

> **Heads up — Codex is in full-auto mode.** The image bakes `approval_policy = "never"` and `sandbox_mode = "danger-full-access"` into `~/.codex/config.toml`, so Codex won't prompt for approval before running shell commands or editing files. That's deliberate for productivity in an ephemeral container, but if you want stronger isolation (Codex can't touch the source at all), use the **strict-mount alternative** below instead.

## Per-session workflow

Every container is fresh, so each launch needs the same setup steps before you give Codex an audit task.

### Default path — ChatGPT login

1. **Authenticate:** at the bash prompt, run
   ```
   codex login
   ```
   Codex prints a URL and a short verification code. Open the URL in your host browser, sign in, then paste the code back into the container terminal. Credentials live in `~/.codex/auth.json` for the life of the container only; `--rm` discards them on exit.
2. **Start Codex:**
   ```
   codex
   ```
3. **(Optional) Raise reasoning effort for synthesis-heavy phases:** at the Codex prompt,
   ```
   /model
   ```
   and pick the highest-tier setting. This dramatically improves quality on the audit-context-building, fp-check, and variant-analysis phases. Mechanical scan steps don't really benefit, so leave it default for those.
4. **Confirm AGENTS.md is loaded** *(optional but reassuring)*: ask Codex *"What Trail of Bits skills do you have available?"* — it should respond with the list from `~/.codex/AGENTS.md`.
5. **Hand Codex the audit prompt** (see [Example audit prompt](#example-audit-prompt) below).

### Alternative path — API key

```bash
# host shell — keep the key out of shell history
echo "OPENAI_API_KEY=sk-..." > /tmp/codex.env
chmod 600 /tmp/codex.env
docker run --rm -it --env-file /tmp/codex.env -v "$(pwd)":/workspace codex-reviewer:latest
# inside container:
codex
```

Prefer `--env-file` over inline `-e OPENAI_API_KEY=...` to avoid leaking the key into shell history and `docker inspect` output.

### Example audit prompt

A prompt that triggers the full Trail of Bits review workflow on the source mounted at `/workspace`. Tweak the language/framework specifics for your engagement. This version is written for a Java/Spring Boot project (e.g. WebGoat):

````
This is a security audit of the source mounted at /workspace.
Run the full Trail of Bits code review workflow and write all output
under /workspace/tobAnalysisOutput/. Use the skills indexed in
~/.codex/AGENTS.md — Read each SKILL.md before applying it.

Phase 1 — Architecture & attack surface (no automated tools yet):
- Follow the audit-context-building skill to map the codebase: framework
  usage, authentication, session handling, persistence, HTTP entry
  points, trust boundaries, untrusted input sources. Save a written
  context summary to tobAnalysisOutput/01-architecture.md.
- Follow the entry-point-analyzer skill to enumerate HTTP endpoints,
  MVC controllers, and any deserialization/reflection paths. Save to
  tobAnalysisOutput/02-attack-surface.md.

Phase 2 — Automated static analysis (use the static-analysis skill to
orchestrate both):
- For Java projects, build first so CodeQL can extract:
  `cd /workspace && mvn -DskipTests compile`. Fall back to
  `--build-mode=none` if the build won't run.
- CodeQL: build a database into tobAnalysisOutput/codeql-dbs/<name>-db,
  then analyze with the appropriate language pack
  (codeql/java-queries, codeql/javascript-queries, codeql/python-queries,
  etc.) plus security-and-quality + security-experimental suites if
  available. SARIF output to tobAnalysisOutput/scans/codeql/.
- Semgrep: run the bundled trailofbits and 0xdea rulesets plus the
  registry's p/<lang> and p/owasp-top-ten. SARIF output to
  tobAnalysisOutput/scans/semgrep/.

Phase 3 — Triage and verification:
- For every distinct finding (or finding cluster), follow the fp-check
  skill to verify it's a true positive: trace data flow source → sink,
  prove attacker control, build a pseudocode PoC, and run the gate
  review. Document each verdict with evidence.
- Follow variant-analysis on confirmed true positives to find similar
  bug patterns elsewhere in the codebase.
- Apply insecure-defaults and sharp-edges for config-level and API-misuse
  issues that the dataflow tools wouldn't catch.

Phase 4 — Final report:
- Consolidate everything into tobAnalysisOutput/findings.md, organized
  by severity (Critical / High / Medium / Low / Informational). Each
  finding needs: title, severity rationale, location (file:line), root
  cause, exploitation scenario, recommended fix, and a reference to
  the underlying tool finding (CodeQL rule ID or Semgrep rule path).
- Add a "what we looked at and didn't find" section so the client
  knows the negative space.
- Add a tooling appendix with the exact commands run.

Be thorough. This is a real audit; take as many turns as you need.
fp-check is critical for filtering noise from automated tools.
````

Variations:
- **Lighter pass** (just run scans, no audit-context or fp-check): drop Phase 1 and Phase 3.
- **Diff-only review** (review a commit/PR rather than full source): replace Phase 1's wording with the differential-review skill and have Codex target the relevant `git` range.

## Strict-mount alternative (read-only source)

If you want Codex/tools to be unable to modify the client source at all (e.g. pristine engagement requirements), set up a per-engagement parent dir with two subdirs and use a split mount:

```bash
mkdir -p ~/engagements/<client>/code ~/engagements/<client>/output
# Copy or sync the client source into ~/engagements/<client>/code/
cd ~/engagements/<client>
docker run --rm -it \
  -v "$(pwd)/code":/workspace/code:ro \
  -v "$(pwd)/output":/workspace/output \
  codex-reviewer:latest
```

In this mode, source is at `/workspace/code/` (read-only) and you write all output to `/workspace/output/`.

## Common scan invocations

### Semgrep with bundled rulesets

```bash
# Trail of Bits rules (also available via registry as p/trailofbits)
semgrep --config /opt/rulesets/tob-rules /workspace

# 0xdea rules (C/C++ focused)
semgrep --config /opt/rulesets/dea-rules/rules /workspace

# Decurity smart-contract rules (Solidity/Solana/Cairo; some need --pro)
semgrep --config /opt/rulesets/decurity-rules/solidity/security /workspace

# Output SARIF for tooling
semgrep --sarif --output=/workspace/tobAnalysisOutput/scans/semgrep/findings.sarif \
        --config /opt/rulesets/tob-rules /workspace
```

### CodeQL — build a database, then run query packs

```bash
# Python example
codeql database create /workspace/tobAnalysisOutput/codeql-dbs/python-db \
  --language=python --source-root=/workspace

codeql database analyze /workspace/tobAnalysisOutput/codeql-dbs/python-db \
  --format=sarif-latest \
  --output=/workspace/tobAnalysisOutput/scans/codeql/python.sarif \
  codeql/python-queries

# Other supported languages: javascript, java, cpp, csharp, go, ruby
```

### Codex with Trail of Bits skills

The 11 curated Trail of Bits plugins are indexed in `~/.codex/AGENTS.md` and loaded automatically every time you start `codex`. Notable ones:

- `static-analysis` — orchestrates CodeQL + Semgrep + SARIF parsing in one workflow
- `audit-context-building` — deep architectural pass before bug-hunting
- `differential-review` — git-diff-aware review (point Codex at a commit/PR diff)
- `variant-analysis` — once you find a bug, find similar ones across the codebase
- `fp-check` — false-positive verification with documented gates
- `supply-chain-risk-auditor` — dependency risk scoring
- `entry-point-analyzer` — attack-surface mapping
- `insecure-defaults`, `sharp-edges` — config and API footgun checks
- `testing-handbook-skills` — ToB AppSec testing handbook
- `semgrep-rule-creator` — author custom rules during the engagement

Reference any skill by name in your prompt — Codex reads `AGENTS.md` at session start, so it knows the SKILL.md paths to `Read` for each procedure.

## Troubleshooting

- **`codex login` fails**: confirm you're pasting the right code — the verification code is short and case-sensitive. The URL must be opened on the host (your Mac) where you can complete the OAuth flow.
- **`AGENTS.md` doesn't seem to be loaded**: confirm `/home/analyst/.codex/AGENTS.md` exists inside the container (`docker run --rm codex-reviewer:latest -c 'head -20 /home/analyst/.codex/AGENTS.md'`). If empty or missing, rebuild the image — the generator runs at build time, so re-running the build re-emits the file.
- **A skill in AGENTS.md references a path that no longer exists**: ToB renamed or removed a plugin upstream after this image was built. Either rebuild with a more recent `TOB_SKILLS_REF`, or look at `/opt/trailofbits-skills/plugins/` inside the container to find the current name.
- **Decurity rules emit `--pro` warnings**: expected. Those rules require Semgrep Pro; without it they silently skip. Ignore.
- **CodeQL DB build fails on Java/Go**: ensure the source you mounted has the build files (`pom.xml`, `go.mod`, etc.). CodeQL extracts from a working build.
- **Mount appears empty inside container**: Colima only mounts `$HOME` by default. Move your engagement dir under `~/` and re-run, or extend Colima's mount config.
- **`semgrep` command behaves oddly**: the image patches a known issue in Semgrep 1.161.0 where the `semgrep` wrapper mis-routes args to `semgrep-core` directly. The fix replaces `~/.local/bin/semgrep` with a shell wrapper that calls `pysemgrep`. If you reinstall Semgrep inside the container, re-apply the wrapper or use `pysemgrep` directly.
- **OpenAI API key leaking in `docker inspect`**: use `--env-file` not inline `-e OPENAI_API_KEY=...`.

## Updating

To pull newer versions of any tool, rebuild with the new build args. Pinning is reproducibility, not a moat — bump versions when you want.
````

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: add README with build/run/audit-prompt walkthrough"
```

---

## Task 8: Final integration check + sign-off

- [ ] **Step 1: Re-run the full pytest suite to confirm nothing regressed**

```bash
cd /Users/drewkirkpatrick/Downloads/codexCodeReviewer
pytest scripts/ -v
```

Expected: all generator tests still pass.

- [ ] **Step 2: Confirm the image still builds (cache should make this fast)**

```bash
docker build --platform linux/amd64 \
  --build-arg CODEX_VERSION="$CODEX_VERSION" \
  --build-arg SEMGREP_VERSION="$SEMGREP_VERSION" \
  --build-arg CODEQL_VERSION="$CODEQL_VERSION" \
  --build-arg TOB_SKILLS_REF="$TOB_SKILLS_REF" \
  -t codex-reviewer:latest .
```

Expected: build succeeds, mostly cached.

- [ ] **Step 3: Verify git log shows the expected commit sequence**

```bash
git log --oneline
```

Expected sequence (most recent first):
```
docs: add README with build/run/audit-prompt walkthrough
feat(dockerfile): analyst user, Semgrep, Codex config, AGENTS.md
feat(dockerfile): base image, system packages, Codex/CodeQL/rulesets
feat: AGENTS.md generator for ToB skills index
chore: add project skeleton (.dockerignore, conftest.py)
docs: add codex reviewer image design spec
```

(Plus any incremental fix commits from Task 5.)

- [ ] **Step 4: Done.**

The image is ready for engagement use. Hand off the README to the next analyst.
