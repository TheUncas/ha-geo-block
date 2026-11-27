"""Client run by live_core.py inside the isolated test network."""

import asyncio
from http.server import BaseHTTPRequestHandler
import json
import os
import re
import secrets
from socketserver import UnixStreamServer
import ssl
import sys
import time

import aiohttp


class Supervisor(BaseHTTPRequestHandler):
    """The two discovery fields supplied by Supervisor on an installed system."""

    def do_GET(self):
        if self.path != "/core/info" or "Authorization" in self.headers:
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"result": "ok", "data": {"port": 8224, "ssl": True}}).encode())

    def address_string(self):
        return "supervisor.sock"


async def login_and_use_core(client, own_ip, origin, onboard):
    client_id = f"{origin}/"
    redirect = f"{origin}/?auth_callback=1"

    async def post(path, **kwargs):
        async with client.post(path, **kwargs) as response:
            response.raise_for_status()
            return await response.json()

    async def exchange(code):
        tokens = await post("/auth/token", data={
            "grant_type": "authorization_code", "client_id": client_id, "code": code,
        })
        return {"Authorization": f"Bearer {tokens['access_token']}"}

    credentials = {"username": "geo_test", "password": os.environ["GEO_TEST_PASSWORD"]}
    if onboard:
        user = await post("/api/onboarding/users", json={
            **credentials, "name": "Test Owner", "client_id": client_id, "language": "en",
        })
        onboarding = await exchange(user["auth_code"])
        for step in ("core_config", "analytics", "integration"):
            await post(f"/api/onboarding/{step}", headers=onboarding,
                       json={"client_id": client_id, "redirect_uri": redirect} if step == "integration" else {})

    async with client.get("/auth/authorize", params={"client_id": client_id, "redirect_uri": redirect}) as response:
        assert response.status == 200 and "html" in response.content_type
    result = await post("/auth/login_flow", json={
        "client_id": client_id, "redirect_uri": redirect, "handler": ["homeassistant", None],
    })
    assert result["type"] == "form"
    result = await post(f"/auth/login_flow/{result['flow_id']}", json={"client_id": client_id, **credentials})
    assert result["type"] == "create_entry"
    auth = await exchange(result["result"])
    async with client.get("/lovelace/", headers=auth) as response:
        assert response.status == 200
        dashboard = await response.text()
        asset = re.search(r"/frontend_latest/[a-zA-Z0-9_.-]+\.js", dashboard)
        assert asset, "Dashboard did not reference a frontend JavaScript asset"
    async with client.get(asset[0]) as response:
        assert response.status == 200 and "javascript" in response.content_type and await response.read()
    async with client.get("/api/") as response:
        assert response.status == 401
    async with client.get("/api/config", headers=auth) as response:
        response.raise_for_status()
        config = await response.json()
        assert config["location_name"] == "Geo Block Fixture"

    # An unregistered HA webhook accepts any method. The fixture is registered for POST only.
    for _ in range(90):
        async with client.get("/api/webhook/geo_block_fixture") as response:
            if response.status == 405:
                break
        await asyncio.sleep(1)
    else:
        raise RuntimeError("Core did not activate the fixture webhook automation")

    async with client.ws_connect("/api/websocket") as ws:
        assert (await ws.receive_json(timeout=10))["type"] == "auth_required"
        await ws.send_json({"type": "auth", "access_token": auth["Authorization"].removeprefix("Bearer ")})
        assert (await ws.receive_json(timeout=10))["type"] == "auth_ok"
        await ws.send_json({"id": 1, "type": "auth/refresh_tokens"})
        result = await ws.receive_json(timeout=10)
        current = next(token for token in result["result"] if token["is_current"])
        assert current["last_used_ip"] == own_ip, current["last_used_ip"]
        event_name = "geo_block_test_event"
        await ws.send_json({"id": 2, "type": "subscribe_events", "event_type": event_name})
        assert (await ws.receive_json(timeout=10))["success"]
        marker = secrets.token_hex(8)
        await post(f"/api/events/{event_name}", headers=auth, json={"marker": marker})
        event = await ws.receive_json(timeout=10)
        assert event["type"] == "event" and event["id"] == 2 and event["event"]["data"]["marker"] == marker
        await ws.send_json({"id": 3, "type": "subscribe_events", "event_type": "geo_block_webhook_received"})
        assert (await ws.receive_json(timeout=10))["success"]
        async with client.post("/api/webhook/geo_block_fixture", json={"marker": "allowed"}) as response:
            assert response.status == 200
        event = await ws.receive_json(timeout=10)
        assert event["type"] == "event" and event["id"] == 3 and event["event"]["data"]["marker"] == "allowed"
    print(f"Core {config['version']} via {origin}: logged in, loaded {asset[0]}, "
          f"verified REST, WebSocket events, webhook and IP {own_ip}")


async def exercise(mode, own_ip, other_ip, origin):
    context = ssl.create_default_context(cafile="/tmp/test-ca.pem")
    async with aiohttp.ClientSession(
        origin, connector=aiohttp.TCPConnector(ssl=context), headers={"X-Forwarded-For": other_ip},
        timeout=aiohttp.ClientTimeout(total=30),
    ) as client:
        if mode == "blocked":
            for path in ("/auth/authorize", "/lovelace/", "/api/config", "/api/websocket"):
                async with client.get(path) as response:
                    assert response.status == 403, (path, response.status)
            try:
                async with client.ws_connect("/api/websocket"):
                    raise AssertionError("Blocked WebSocket connected")
            except aiohttp.WSServerHandshakeError as error:
                assert error.status == 403
            async with client.post("/api/webhook/geo_block_fixture", json={"marker": "blocked"}) as response:
                assert response.status == 403
            print(f"Login, dashboard, API, WebSocket and webhook refused for {own_ip} via {origin}")
            return

        if mode == "onboard":
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                try:
                    async with client.get("/api/onboarding") as response:
                        if response.status == 200:
                            break
                        assert response.status in (502, 503, 504), response.status
                except aiohttp.ClientConnectorCertificateError:
                    raise
                except aiohttp.ClientConnectionError:
                    pass
                await asyncio.sleep(1)
            else:
                raise RuntimeError("Timed out waiting for Core onboarding through Geo Block")
        await login_and_use_core(client, own_ip, origin, onboard=mode == "onboard")


if __name__ == "__main__":
    if sys.argv[1] == "supervisor":
        with UnixStreamServer("/run/fixture/supervisor.sock", Supervisor) as server:
            server.serve_forever()
    else:
        asyncio.run(exercise(*sys.argv[1:]))
