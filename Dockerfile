FROM pytorch/pytorch:2.2.0-cuda12.1-cudnn8-runtime

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Make conda the single, unambiguous interpreter for every entrypoint.
# PATH-precedence alone is not enough: the VSCode remote server prepends
# /usr/bin when spawning shells, so `python3` would still hit the distro
# interpreter. Redirecting /usr/bin/python(3) at the binary level makes
# name resolution PATH-independent — there is genuinely one interpreter.
ENV PATH=/opt/conda/bin:$PATH

WORKDIR /workspaces/network-fragility

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
    git \
    texlive-latex-base \
    texlive-latex-extra \
    texlive-fonts-recommended \
    cm-super \
    dvipng \
    ghostscript \
    && rm -rf /var/lib/apt/lists/*

# Redirect the distro interpreter to conda so `python3`/`pip3` resolve to
# the conda env no matter which bin dir wins PATH. python3.10 stays intact
# for any OS tooling that calls the real binary explicitly.
RUN ln -sf /opt/conda/bin/python3 /usr/bin/python3 \
    && ln -sf /opt/conda/bin/python  /usr/bin/python \
    && ln -sf /opt/conda/bin/pip3    /usr/bin/pip3 \
    && ln -sf /opt/conda/bin/pip     /usr/bin/pip

COPY requirements.txt /tmp/requirements.txt
RUN python -m pip install --upgrade pip \
    && pip install -r /tmp/requirements.txt
