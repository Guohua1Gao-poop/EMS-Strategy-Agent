# MPC Configuration Agent Cloud Deployment

This package is self-contained for the MPC Configuration Agent.

Included:

- `backend/Agent`
- `backend/mpc_controller` for `MPC_Control`
- `backend/legacy_mpc_controller` with legacy `tools/*`
- `backend/data-toolkit` and root `data-toolkit`
- `frontend`
- `config/site_configs`
- `config/tariffs`
- `.env.example`
- `docker-compose.yml`

Linux Docker deployment:

```bash
unzip cloud_deploy_mpc_agent_with_secrets.zip -d cloud_deploy_mpc_agent
cd cloud_deploy_mpc_agent
bash deploy.sh
```

Windows manual deployment:

```powershell
cd C:\project\cloud_deploy_mpc_agent_with_secrets
powershell -NoProfile -ExecutionPolicy Bypass -File .\deploy_windows.ps1
```

Windows stop command:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\stop_windows.ps1
```

The Windows deployment script starts:

- Backend: `http://0.0.0.0:18180`
- Frontend: `http://0.0.0.0:18181`

Open the frontend from another computer with `http://SERVER_IP:18181/?site_id=HFHYZHEMSV3`.
The frontend runtime config points API calls to `http://SAME_BROWSER_HOST:18180` by default.
