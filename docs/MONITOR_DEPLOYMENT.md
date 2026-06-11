# Monitor Dashboard Deployment

The monitor runs as a separate process from the trading bot. It is read-only — no trade controls.

## Local access (recommended)

```bash
pip install -e ".[monitor]"
python3 -m monitor.server --port 8080
```

On your laptop, tunnel to the VPS:

```bash
ssh -L 8080:localhost:8080 user@your-vps
```

Open http://localhost:8080

## API key authentication

Set in `.env`:

```
MONITOR_API_KEY=your-secret-key-here
```

When set, all `/api/*` routes and `/ws` require authentication via:
- Header: `X-API-Key: your-secret-key-here`
- Query param: `?key=your-secret-key-here` (for browser access)

Example:

```
http://localhost:8080/?key=your-secret-key-here
http://localhost:8080/api/status?key=your-secret-key-here
```

Static assets under `/static/` are not key-protected (the dashboard page itself requires the key query param on first load if you link API calls through `app.js` — pass key in URL).

## Remote access with nginx + TLS

Bind monitor to localhost only (default). Put nginx in front:

```nginx
server {
    listen 443 ssl;
    server_name monitor.example.com;

    ssl_certificate     /etc/letsencrypt/live/monitor.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/monitor.example.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

Always use `MONITOR_API_KEY` when exposing beyond localhost.

## Docker Compose

```bash
docker compose up -d monitor
```

Monitor binds to `127.0.0.1:8080` on the host. Use SSH tunnel or nginx as above.

## Security notes

- Never expose the monitor without an API key
- No trade placement or kill-switch controls in the UI
- Bot credentials are not exposed through the monitor API
