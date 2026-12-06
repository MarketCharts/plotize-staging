"""Run Uvicorn as PID 1 on Railway's injected port, with IPv4/IPv6 support."""

import os
import socket

import uvicorn

port = int(os.environ.get("PORT", "8000"))
if not 1 <= port <= 65535:
    raise SystemExit("PORT must be a valid TCP port")

with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    listener.bind(("::", port))
    listener.listen(2048)
    uvicorn.Server(uvicorn.Config(
        "datareel.api.app:create_app", factory=True, access_log=False,
        proxy_headers=False, timeout_graceful_shutdown=20,
    )).run(sockets=[listener])
