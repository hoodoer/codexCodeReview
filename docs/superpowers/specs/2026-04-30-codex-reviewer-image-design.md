# Codex Code Reviewer image — design

**Date:** 2026-04-30
**Status:** Draft for review

## Problem

We have an existing containerized code-review environment for Claude Code (`../claudeCodeReviewer/`) that bundles Claude Code, Semgrep, CodeQL, and the Trail of Bits Claude Code plugin marketplace. Analysts want the same workflow with OpenAI's Codex CLI instead of Claude Code, on the same engagement model: ephemeral container, re-authenticate per session, no persistent credentials.

## Goals

- Mirror the Claude image's tool surface (Semgrep, CodeQL, ToB rulesets, ToB skills) one-for-one
- Replace Claude Code with Codex CLI (`@openai/codex`)
- Preserve the per-engagement workflow: bind-mount source at `/workspace`, write everything under `/workspace/tobAnalysisOutput/`, ship a zip when done
- Keep build reproducibility via pinned versions (`--build-arg`)
- Keep the strict-mount alternative for read-only-source engagements

## Non-goals

- Multi-arch image (linux/arm64). CodeQL CLI has no arm64 binary; Apple Silicon hosts run via Rosetta — same constraint as the Claude image.
- Native subagent dispatch parity. Codex CLI does not have Claude Code's `Task`/subagent system; ToB `agents/*.md` files are skipped.
- Slash-command parity. Codex CLI does not have Claude Code's plugin slash-commands; ToB `commands/*.md` files are skipped.

## Architecture

### Image layout

| Path | Source | Purpose |
|---|---|---|
| `/opt/codeql/` | GitHub releases zip | CodeQL CLI binaries |
| `/opt/rulesets/tob-rules/` | `trailofbits/semgrep-rules` | Semgrep rules — Trail of Bits |
| `/opt/rulesets/dea-rules/` | `0xdea/semgrep-rules` | Semgrep rules — 0xdea (C/C++) |
| `/opt/rulesets/decurity-rules/` | `Decurity/semgrep-smart-contracts` | Semgrep rules — smart contracts |
| `/opt/trailofbits-skills/` | `trailofbits/skills` (pinned commit) | ToB skills repo (read-only source for AGENTS.md generator) |
| `/home/analyst/.codex/config.toml` | written at build time | Codex defaults: full-auto, no approvals |
| `/home/analyst/.codex/AGENTS.md` | written at build time by `generate_agents_md.py` | Index of ToB skills with absolute paths to each `SKILL.md` |
| `/workspace/` | bind mount from host | Engagement working dir |

### Base image and build args

- Base: `ubuntu:24.04-amd64` (locally tagged on hosts that don't have it; same prerequisite as the Claude image — see Claude README's pre-build step).
- `ENV DEBIAN_FRONTEND=noninteractive`
- `ENV SEMGREP_SEND_METRICS=off` — Semgrep telemetry off, required for client work.

Build args (all pinned, all required):

| Arg | Resolves to | Resolution command for fresh builds |
|---|---|---|
| `CODEX_VERSION` | `@openai/codex` npm version | `npm view @openai/codex version` |
| `SEMGREP_VERSION` | Semgrep PyPI version | `curl -s https://pypi.org/pypi/semgrep/json \| jq -r '.info.version'` |
| `CODEQL_VERSION` | CodeQL CLI release tag | `curl -s https://api.github.com/repos/github/codeql-cli-binaries/releases/latest \| jq -r '.tag_name'` |
| `TOB_SKILLS_REF` | `trailofbits/skills` commit SHA | `git ls-remote https://github.com/trailofbits/skills HEAD \| awk '{print $1}'` |

### System packages

Identical to Claude image:

```
curl wget git unzip jq ripgrep ca-certificates
python3 python3-pip python3-venv pipx
nodejs npm
build-essential
openjdk-21-jdk-headless
golang-go
```

### Tool installs

- **Codex CLI:** `npm install -g @openai/codex@${CODEX_VERSION}`
- **CodeQL CLI:** download `codeql-linux64.zip` from `github/codeql-cli-binaries` releases → unzip to `/opt/codeql`
- **Semgrep:** `pipx install semgrep==${SEMGREP_VERSION}` as the `analyst` user. Apply the same `pysemgrep` wrapper workaround the Claude image uses (Semgrep 1.161.0 mis-routes `--config`/`--version` to `semgrep-core`):

  ```dockerfile
  RUN rm /home/analyst/.local/bin/semgrep \
      && printf '#!/bin/bash\nexec /home/analyst/.local/bin/pysemgrep "$@"\n' \
          > /home/analyst/.local/bin/semgrep \
      && chmod +x /home/analyst/.local/bin/semgrep
  ```

- **CodeQL query packs:** pre-cache `codeql/{python,javascript,java,cpp,csharp,go,ruby}-queries` so first scan is fast.
- **Semgrep rulesets:** shallow clone of three repos to `/opt/rulesets/`.
- **ToB skills repo:** `git clone https://github.com/trailofbits/skills /opt/trailofbits-skills && git checkout ${TOB_SKILLS_REF}`. Submodule update best-effort.

### Non-root user

Ubuntu 24.04 ships a default `ubuntu` user at UID 1000. Remove it, then create `analyst` at UID 1000:

```dockerfile
RUN userdel -r ubuntu 2>/dev/null || true \
    && useradd -m -u 1000 -s /bin/bash analyst
USER analyst
ENV PATH="/opt/codeql:/home/analyst/.local/bin:${PATH}"
```

`WORKDIR /workspace`, `ENTRYPOINT ["/bin/bash"]` — analyst lands in a shell.

## Codex configuration

### `~/.codex/config.toml` (written at build time)

```toml
approval_policy = "never"
sandbox_mode    = "danger-full-access"
```

Justification: ephemeral container (`--rm`), no host secrets mounted, `/workspace` is the only writable host path. This is the equivalent of the Claude image's baked-in `bypassPermissions`. The strict-mount alternative documented in the README provides the escape hatch for engagements where Codex must not be able to modify the source tree.

`model_reasoning_effort` is **not** baked in. Mechanical scan steps (running Semgrep/CodeQL) don't benefit from high reasoning effort and would burn budget. Analysts raise it interactively for synthesis-heavy phases (audit-context-building, fp-check, variant-analysis) via `/model` mid-session.

### `~/.codex/AGENTS.md`

Codex auto-loads this file on every session, independent of cwd. Generated at build time by `scripts/generate_agents_md.py` from the cloned ToB skills repo at `/opt/trailofbits-skills/`.

Curated set of plugins, identical to the Claude image's enabled set:

```
audit-context-building
static-analysis
insecure-defaults
sharp-edges
variant-analysis
fp-check
supply-chain-risk-auditor
differential-review
entry-point-analyzer
testing-handbook-skills
semgrep-rule-creator
```

For each plugin, the generator walks `plugins/<name>/skills/*/SKILL.md`, reads YAML frontmatter (`name`, `description`), and emits a section. `commands/*.md` and `agents/*.md` are skipped — `commands` are Claude-Code slash-command shells with little body content, and `agents` reference Claude's subagent dispatch system that Codex cannot use.

The output AGENTS.md is structured as:

1. Header — explains the audit output convention (`/workspace/tobAnalysisOutput/...`), the strict-mount layout, and how to invoke skills (paste the SKILL.md path; Codex will `Read` and follow the procedure).
2. Per-plugin sections — each lists the plugin's skills with: skill name, one-line description, absolute path to its `SKILL.md`.

## `scripts/generate_agents_md.py`

Replaces the Claude image's `stage_plugins.py`. Build-time script; not run at container runtime.

### Inputs

```
--skills-clone PATH      # /opt/trailofbits-skills (cloned ToB repo)
--output PATH            # /home/analyst/.codex/AGENTS.md
--plugins NAME [NAME...] # 11 plugin names to include
```

### Behaviour

1. For each plugin in the input list:
   - Verify `<skills-clone>/plugins/<name>/` exists (raise `FileNotFoundError` if not).
   - Walk `<skills-clone>/plugins/<name>/skills/*/SKILL.md`.
   - For each SKILL.md, parse YAML frontmatter — required keys: `name`, `description`. Tolerate other keys.
2. Emit AGENTS.md with header + per-plugin sections.
3. Exit non-zero on missing plugins or malformed frontmatter (build-time failure is preferable to silent gaps).

### Tests

`scripts/test_generate_agents_md.py` mirrors the Claude image's `scripts/test_stage_plugins.py` pattern:

- `make_skills_tree(tmp_path, plugins)` helper builds a synthetic ToB-skills layout on disk
- Tests cover: happy path, missing plugin, malformed frontmatter, idempotent re-run (overwrite), correct frontmatter parsing, ordering, exclusion of `commands/` and `agents/` content
- `pytest scripts/` from the repo root runs them; same `conftest.py` shim as the Claude version (`sys.path.insert(0, str(Path(__file__).parent))`)

## Authentication

Both auth paths supported. README defaults to ChatGPT login in the per-session walkthrough.

### ChatGPT login (default per-session path)

```bash
docker run --rm -it -v "$(pwd)":/workspace codex-reviewer:latest
# inside container:
codex login    # device-code OAuth, open URL on host browser
codex          # start interactive session
```

Credentials at `/home/analyst/.codex/auth.json`; `--rm` discards on exit.

### API key (alternative)

```bash
docker run --rm -it \
  --env-file ./codex.env \
  -v "$(pwd)":/workspace codex-reviewer:latest
codex
```

`codex.env` contains `OPENAI_API_KEY=sk-...`. README explicitly recommends `--env-file` over inline `-e` to keep the key out of shell history and `docker inspect`.

## Per-session workflow (in README)

1. `cd ~/path/to/client-source` (must live under `~/` for Colima)
2. `docker run --rm -it -v "$(pwd)":/workspace codex-reviewer:latest`
3. Inside container:
   1. `codex login` (or set `OPENAI_API_KEY` via `--env-file`)
   2. `codex`
   3. (Optional) `/model` → raise reasoning effort to high for synthesis-heavy phases
   4. Confirm `~/.codex/AGENTS.md` is loaded (mention skills by name in your prompt; Codex should know about them)
   5. Paste the audit prompt (see README)

## Example audit prompt

Adapted from the Claude README, retargeted at AGENTS.md skill paths. The Java/Spring Boot version stays the canonical example.

Phase headers and instructions are unchanged structurally. Replacements:

- "Use the audit-context-building plugin to map…" → "Follow the procedure in `/opt/trailofbits-skills/plugins/audit-context-building/skills/audit-context/SKILL.md` to map…"
- "Use the static-analysis plugin to orchestrate…" → "Follow `/opt/trailofbits-skills/plugins/static-analysis/skills/static-analysis/SKILL.md`…"
- Same for `fp-check`, `variant-analysis`, `insecure-defaults`, `sharp-edges`, `entry-point-analyzer`, `differential-review`.

(Exact SKILL.md filenames inside each plugin are determined by the live ToB repo at the pinned `${TOB_SKILLS_REF}`. The README will list the canonical paths the AGENTS.md generator emitted at image build time.)

## Output convention (identical to Claude version)

| Path inside container | What it's for |
|---|---|
| `/workspace/tobAnalysisOutput/reports/` | Narrative findings (Markdown) |
| `/workspace/tobAnalysisOutput/scans/semgrep/` | Semgrep JSON/SARIF |
| `/workspace/tobAnalysisOutput/scans/codeql/` | CodeQL SARIF |
| `/workspace/tobAnalysisOutput/codeql-dbs/` | CodeQL databases (1–5 GB; delete after engagement) |

When done, zip up `tobAnalysisOutput/` and ship.

## Strict-mount alternative

```bash
mkdir -p ~/engagements/<client>/code ~/engagements/<client>/output
# copy/sync the client source into ~/engagements/<client>/code/
cd ~/engagements/<client>
docker run --rm -it \
  -v "$(pwd)/code":/workspace/code:ro \
  -v "$(pwd)/output":/workspace/output \
  codex-reviewer:latest
```

Source at `/workspace/code/` (read-only); writes to `/workspace/output/`.

## Common scan invocations (carried verbatim from Claude README)

Tool commands are agent-agnostic — no edits.

- `semgrep --config /opt/rulesets/tob-rules /workspace`
- `semgrep --config /opt/rulesets/dea-rules/rules /workspace`
- `semgrep --config /opt/rulesets/decurity-rules/solidity/security /workspace`
- `semgrep --sarif --output=/workspace/tobAnalysisOutput/scans/semgrep/findings.sarif --config /opt/rulesets/tob-rules /workspace`
- `codeql database create … && codeql database analyze …`

## Troubleshooting (in README)

Port over the Claude entries with Codex equivalents:

- **`codex login` fails:** confirm device code (case-sensitive); URL must be opened on host where Teams/SSO can complete.
- **AGENTS.md not loaded:** verify `/home/analyst/.codex/AGENTS.md` exists; regenerate by re-running `generate_agents_md.py`. Rebuild image to pick up format changes.
- **Decurity rules emit `--pro` warnings:** expected; rules require Semgrep Pro and silently skip otherwise.
- **CodeQL DB build fails on Java/Go:** ensure source has build files (`pom.xml`, `go.mod`, etc.); CodeQL extracts from a working build.
- **Mount appears empty:** Colima only mounts `$HOME` by default; move engagement dir under `~/` or extend Colima's mount config.
- **`semgrep` command behaves oddly:** the image patches the Semgrep 1.161.0 wrapper bug (`semgrep` mis-routes args to `semgrep-core`); the fix replaces `~/.local/bin/semgrep` with a `pysemgrep` shell wrapper. Re-apply if you reinstall Semgrep.

## File layout (repo root)

```
codexCodeReviewer/
├── .dockerignore                # docs/, .git/, __pycache__/, README.md, ...
├── Dockerfile
├── README.md
├── docs/
│   └── superpowers/
│       └── specs/
│           └── 2026-04-30-codex-reviewer-image-design.md   (this file)
└── scripts/
    ├── conftest.py
    ├── generate_agents_md.py
    └── test_generate_agents_md.py
```

## Open questions / risks

- **Codex `AGENTS.md` precedence semantics:** Codex CLI reads instruction files at multiple scopes (`~/.codex/AGENTS.md`, project root, cwd). If the analyst's `/workspace` happens to contain its own `AGENTS.md`, behaviour depends on Codex's merge/override rules. README will note this and suggest renaming any in-tree `AGENTS.md` if confused output is observed.
- **Codex CLI version churn:** Codex CLI is under active development; config file format and CLI flags change between releases. The pinned `CODEX_VERSION` insulates a single build, but rebuilds may need config edits when the format shifts. Same risk profile as Claude Code on the Claude image.
- **ToB skills repo schema drift:** The generator parses YAML frontmatter from each `SKILL.md`. If ToB changes the frontmatter schema, the generator will fail at build time (intentional). The pinned `TOB_SKILLS_REF` insulates against drift between rebuilds.

## Out of scope

- Native Codex equivalents of Claude `commands/` slash commands. Could be revisited later if Codex's `~/.codex/prompts/` ergonomics improve.
- Native Codex equivalents of Claude `agents/` subagents (e.g. via `codex exec` recursion). Could be revisited if engagements show concrete benefit.
- Pre-baked `model_reasoning_effort = "high"`. Discussed and rejected — burns budget on mechanical work.
