"""Signs in to a brand-new test Home Assistant and prints an access token. For tests only."""

import asyncio
import sys

import aiohttp


async def main(url: str) -> None:
    async with aiohttp.ClientSession() as session:
        for _ in range(240):
            try:
                async with session.get(f"{url}/api/onboarding") as reply:
                    if reply.status == 200:
                        break
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(0.5)
        else:
            sys.exit("Home Assistant didn't start")
        person = {"client_id": f"{url}/", "name": "Test", "username": "test", "password": "test-only", "language": "en"}
        async with session.post(f"{url}/api/onboarding/users", json=person) as reply:
            code = (await reply.json())["auth_code"]
        form = {"grant_type": "authorization_code", "code": code, "client_id": f"{url}/"}
        async with session.post(f"{url}/auth/token", data=form) as reply:
            token = (await reply.json())["access_token"]
        async with session.ws_connect(f"{url}/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            await ws.receive_json()
            await ws.send_json({"id": 1, "type": "auth/long_lived_access_token", "client_name": "Boma", "lifespan": 30})
            print((await ws.receive_json())["result"])
        for step in ("core_config", "analytics"):
            await session.post(f"{url}/api/onboarding/{step}", headers={"Authorization": f"Bearer {token}"})


asyncio.run(main(sys.argv[1]))
