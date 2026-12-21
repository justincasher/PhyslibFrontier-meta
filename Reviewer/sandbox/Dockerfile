# The sandbox that builds and tests untrusted changes. The reviewer runs it
# under gVisor, with no network (except to download dependencies), no
# secrets and a read-only root file system.
FROM ubuntu:24.04
# poppler-utils: the writer reads a paper's PDF with its pdftotext in a container of this image
# (Writer/writer/agents/base.py), never on the volunteer's computer itself.
RUN apt-get update && apt-get install -y --no-install-recommends curl git ca-certificates python3 poppler-utils \
 && rm -rf /var/lib/apt/lists/*
# elan lives in the image. The toolchains it installs go in the /elan volume,
# which only the dependency download can write to.
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | ELAN_HOME=/opt/elan sh -s -- -y --no-modify-path --default-toolchain none \
 && chmod -R a+rX /opt/elan
# The sandbox user must have uid and gid 1000 (RUNNER in Reviewer/app/sandbox.py).
# Ubuntu's image has its own "ubuntu" user there, so remove it first.
RUN (userdel -r ubuntu 2>/dev/null || true) \
 && useradd -m -u 1000 -U runner \
 && mkdir -p /work /prep /elan /deps \
 && chown runner:runner /work /prep /elan /deps
ENV PATH="/opt/elan/bin:${PATH}" ELAN_HOME=/elan
USER runner
