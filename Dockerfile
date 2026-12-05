# Image for archive.py; move.py is not included. Built and pushed to ghcr.io by
# .github/workflows/build_container_image.yaml.
FROM python:3.14

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

# run as an unprivileged user
RUN useradd -m python

WORKDIR /home/python
USER python

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/home/python/.venv/bin:$PATH"

# dependencies first, so this layer stays cached while only the code changes
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache

COPY archive.py imap_util.py ./

# the CronJobs override the command to pass the credentials file
CMD ["python", "./archive.py"]
