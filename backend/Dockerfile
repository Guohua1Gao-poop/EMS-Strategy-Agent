FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY Agent/requirements.txt /app/Agent/requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r /app/Agent/requirements.txt

COPY Agent /app/Agent
COPY mpc_controller /app/mpc_controller
COPY legacy_mpc_controller /app/legacy_mpc_controller
COPY data-toolkit /app/data-toolkit

ENV MPC_CONTROLLER_ROOT=/app/legacy_mpc_controller
ENV MPC_LEGACY_CONTROLLER_ROOT=/app/legacy_mpc_controller
ENV MPC_CONTROL_ROOT=/app/mpc_controller
ENV AGENT_DATA_TOOLKIT_HOME=/app/data-toolkit
ENV AGENT_DATA_TOOLKIT_CONFIG=/app/data-toolkit/toolkit_config.json
ENV PYTHONPATH=/app/Agent:/app/mpc_controller/src:/app/legacy_mpc_controller:/app/data-toolkit

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "Agent.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-keep-alive", "120"]
