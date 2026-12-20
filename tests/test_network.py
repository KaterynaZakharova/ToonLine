"""A real localhost HTTP and WebSocket round trip, with no provider traffic."""

import asyncio
import json
import socket
from xml.etree.ElementTree import fromstring

import httpx
import pytest
import uvicorn
from websockets.asyncio.client import connect

from app.main import create_app
from app.voice import Voice

from .test_relay import Pilot, prompt
from .test_slice import NUMBER, FakeTransport, config, setup, sign


@pytest.mark.asyncio
async def test_socket_interruption_on_localhost():
    cfg = config()
    voice_http = FakeTransport()
    model = Pilot(True)
    app = create_app(cfg, Voice(cfg, voice_http), model)
    server = uvicorn.Server(
        uvicorn.Config(
            app, log_level="warning", access_log=False, ws="websockets-sansio"
        )
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with (
                asyncio.timeout(6),
                httpx.AsyncClient(
                    base_url=f"http://127.0.0.1:{port}", trust_env=False
                ) as client,
            ):
                while not server.started:
                    await asyncio.sleep(0.01)
                call = await client.post(
                    "/calls/outbound",
                    json={"number": NUMBER, "consent": True, "code": cfg.demo_code},
                )
                key = (
                    fromstring(voice_http.sent["Twiml"])
                    .find(".//Parameter")
                    .get("value")
                )
                async with connect(
                    f"ws://127.0.0.1:{port}/voice/relay",
                    additional_headers=sign(cfg, cfg.socket),
                    proxy=None,
                ) as ws:
                    await ws.send(json.dumps(setup(cfg, key)))
                    await ws.send(
                        json.dumps(
                            prompt("The ride was great but the queue was terrible.")
                        )
                    )
                    assert json.loads(await ws.recv())["token"] == "Professor Nova"
                    await ws.send(
                        json.dumps(
                            {
                                "type": "interrupt",
                                "utteranceUntilInterrupt": "Professor",
                            }
                        )
                    )
                    assert json.loads(await ws.recv())["last"]
                    model.slow = False
                    await ws.send(json.dumps(prompt("Who is that?")))
                    while not json.loads(await ws.recv())["last"]:
                        pass
                    assert model.calls[-1][1][-2]["content"] == "Professor"
                while True:
                    report = (
                        await client.get(
                            "/calls/report", headers={"X-Call-Key": call.json()["id"]}
                        )
                    ).json()
                    if report["status"] == "completed":
                        break
                    await asyncio.sleep(0.01)
                assert report["report"]["interruptions"] == 1
                assert len(report["report"]["feedback"]) == 2
        finally:
            server.should_exit = True
            await task
