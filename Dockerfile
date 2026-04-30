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
