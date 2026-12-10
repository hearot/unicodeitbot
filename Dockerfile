FROM python:3.14-slim-trixie AS build

RUN python -m venv /venv
COPY requirements.txt .
RUN /venv/bin/pip install --no-cache-dir --require-hashes -r requirements.txt

FROM python:3.14-slim-trixie

ENV PATH="/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --from=build /venv /venv
COPY bot.py /app/
COPY assets/logo.jpg /app/assets/

WORKDIR /app
USER nobody
ENTRYPOINT ["python", "bot.py"]
