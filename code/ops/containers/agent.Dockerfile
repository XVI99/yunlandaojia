FROM python:3.12-slim-bookworm
WORKDIR /app
COPY agent/requirements.txt agent/constraints-container.txt /app/agent/
RUN pip install --no-cache-dir -r agent/requirements.txt -c agent/constraints-container.txt \
    && pip check \
    && groupadd --gid 10001 yunlan && useradd --uid 10001 --gid yunlan --create-home yunlan \
    && mkdir /app/.runtime && chown yunlan:yunlan /app/.runtime
COPY agent /app/agent
USER 10001:10001
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 YUNLAN_CONFIG_FILE="" YUNLAN_RUNTIME_DIR=/app/.runtime
EXPOSE 11521
# Single worker: the local checkpoint/audit stores and graph mutation lock are process-local.
CMD ["opentelemetry-instrument", "python", "-m", "uvicorn", "agent.app:app", "--host", "0.0.0.0", "--port", "11521", "--workers", "1"]
