"""End-to-end test against a real Home Assistant Docker image.

Starts Home Assistant with this integration and a fake AI agent, sends Assist requests
through the public REST API and checks what was recorded. It exercises exactly the
chat log interface the integration depends on, so it is meant to run against the
stable, beta and dev images to notice changes in Home Assistant early.

Usage: python tests_e2e/run_e2e.py [--tag stable|beta|dev] [--port 8125] [--keep]
Needs Docker and aiohttp.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "ghcr.io/home-assistant/home-assistant"
CLIENT_ID = "http://localhost/"


class E2EError(Exception):
    """A check failed."""


def check(condition: bool, message: str) -> None:
    """Raise if a check fails."""
    if not condition:
        raise E2EError(message)
    print(f"  ok  {message}")


class HomeAssistant:
    """Minimal REST and websocket client."""

    def __init__(self, session: aiohttp.ClientSession, base: str) -> None:
        self.session = session
        self.base = base
        self.token = ""
        self.ws: aiohttp.ClientWebSocketResponse | None = None
        self._id = 0

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    async def wait_until_up(self, timeout: float = 300) -> None:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            try:
                async with self.session.get(f"{self.base}/api/onboarding") as resp:
                    if resp.status == 200:
                        return
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(2)
        raise E2EError("Home Assistant did not start")

    async def onboard(self) -> None:
        password = secrets.token_urlsafe(16)
        async with self.session.post(
            f"{self.base}/api/onboarding/users",
            json={
                "client_id": CLIENT_ID,
                "name": "E2E",
                "username": "e2e",
                "password": password,
                "language": "de",
            },
        ) as resp:
            code = (await resp.json())["auth_code"]
        async with self.session.post(
            f"{self.base}/auth/token",
            data={"grant_type": "authorization_code", "code": code, "client_id": CLIENT_ID},
        ) as resp:
            self.token = (await resp.json())["access_token"]
        for step in ("core_config", "analytics"):
            async with self.session.post(
                f"{self.base}/api/onboarding/{step}", headers=self.headers
            ):
                pass
        async with self.session.post(
            f"{self.base}/api/onboarding/integration",
            headers=self.headers,
            json={"client_id": CLIENT_ID, "redirect_uri": f"{CLIENT_ID}?auth_callback=1"},
        ):
            pass
        self.ws = await self.session.ws_connect(f"{self.base}/api/websocket")
        await self.ws.receive_json()
        await self.ws.send_json({"type": "auth", "access_token": self.token})
        if (await self.ws.receive_json())["type"] != "auth_ok":
            raise E2EError("Websocket authentication failed")

    async def call(self, message: dict[str, Any]) -> Any:
        assert self.ws is not None
        self._id += 1
        await self.ws.send_json({**message, "id": self._id})
        while True:
            response = await self.ws.receive_json()
            if response.get("id") == self._id:
                if not response.get("success"):
                    raise E2EError(f"{message['type']} failed: {response.get('error')}")
                return response.get("result")

    async def rest(self, method: str, path: str, body: Any = None) -> Any:
        async with self.session.request(
            method, f"{self.base}{path}", headers=self.headers, json=body
        ) as resp:
            if resp.status >= 400:
                raise E2EError(f"{method} {path} -> {resp.status}: {await resp.text()}")
            return await resp.json()

    async def add_integration(self, domain: str, answers: list[dict[str, Any]]) -> None:
        flow = await self.rest("POST", "/api/config/config_entries/flow", {"handler": domain})
        for answer in answers:
            flow = await self.rest(
                "POST", f"/api/config/config_entries/flow/{flow['flow_id']}", answer
            )
        if flow.get("type") != "create_entry":
            raise E2EError(f"Could not add {domain}: {flow}")

    async def converse(
        self, text: str, agent_id: str | None = None, conversation_id: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"text": text, "language": "de"}
        if agent_id:
            body["agent_id"] = agent_id
        if conversation_id:
            body["conversation_id"] = conversation_id
        result = await self.rest("POST", "/api/conversation/process", body)
        # Let the recorder see the end of the turn before the next request.
        await asyncio.sleep(1.5)
        return result


async def prepare_house(ha: HomeAssistant) -> None:
    await ha.call({"type": "config/core/update", "language": "de", "location_name": "Musterweg 5"})
    areas = {a["name"]: a for a in await ha.call({"type": "config/area_registry/list"})}
    for name in ("Lenas Zimmer", "Schlafzimmer"):
        if name not in areas:
            areas[name] = await ha.call({"type": "config/area_registry/create", "name": name})
    await ha.call({"type": "person/create", "name": "Lena Müller"})
    created = await ha.call({"type": "input_boolean/create", "name": "Lenas Lampe"})
    entity_id = f"input_boolean.{created['id']}"
    await ha.call(
        {
            "type": "config/entity_registry/update",
            "entity_id": entity_id,
            "area_id": areas["Lenas Zimmer"]["area_id"],
        }
    )
    await ha.call(
        {
            "type": "homeassistant/expose_entity",
            "assistants": ["conversation"],
            "entity_ids": [entity_id],
            "should_expose": True,
        }
    )


async def run(base: str) -> None:
    async with aiohttp.ClientSession() as session:
        ha = HomeAssistant(session, base)
        print("Waiting for Home Assistant ...")
        await ha.wait_until_up()
        await ha.onboard()
        config = await ha.rest("GET", "/api/config")
        print(f"Home Assistant {config['version']}")
        await prepare_house(ha)
        await ha.add_integration("fake_llm", [])
        await ha.add_integration("ai_assistant_log_exporter", [{"consent": True}])

        entries = await ha.rest("GET", "/api/config/config_entries/entry")
        entry_id = next(
            e["entry_id"] for e in entries if e["domain"] == "ai_assistant_log_exporter"
        )
        flow = await ha.rest(
            "POST", "/api/config/config_entries/options/flow", {"handler": entry_id}
        )
        await ha.rest(
            "POST",
            f"/api/config/config_entries/options/flow/{flow['flow_id']}",
            {"recording": True, "profile": "share_all", "show_advanced": False},
        )

        states = await ha.rest("GET", "/api/states")
        fake_agent = next(
            s["entity_id"]
            for s in states
            if s["entity_id"].startswith("conversation.") and "home_assistant" not in s["entity_id"]
        )

        print("Sending requests ...")
        await ha.converse("Schalte Lenas Lampe ein")
        await ha.converse("Schalte den Flux Kompensator an")
        first = await ha.converse("Mach Lenas Lampe an", agent_id=fake_agent)
        await ha.converse(
            "Und nochmal", agent_id=fake_agent, conversation_id=first["conversation_id"]
        )
        await ha.converse("Erzähl mir einen Witz", agent_id=fake_agent)
        await asyncio.sleep(2)

        result = await ha.call({"type": "ai_assistant_log_exporter/list"})
        records = result["records"]
        print(json.dumps(records, ensure_ascii=False, indent=1)[:4000])
        print("Checks:")
        check(len(records) == 5, f"5 records stored (got {len(records)})")
        exported = json.dumps(records, ensure_ascii=False).lower()
        check("lena" not in exported and "müller" not in exported, "no real names in records")
        local, unknown, llm_first, llm_second, chat = records

        check(local["handled_by"] == "local_intent", "built-in agent recognized")
        check(local["category"] == "device_control", "built-in request categorized")
        check(local["result"] == "action_done", "built-in result recorded")
        check(local["tool_calls"][0]["name"] == "HassTurnOn", "built-in intent recorded")
        check(unknown["category"] == "not_understood", "unknown request marked as not understood")

        check(llm_first["handled_by"] == "llm", "AI agent recognized")
        check(llm_first["agent_type"] == "fake_llm", "AI agent integration recorded")
        check(
            [c["name"].rpartition("__")[2] for c in llm_first["tool_calls"]] == ["HassTurnOn"]
            and llm_first["tool_calls"][0]["external"] is False,
            "AI tool call recorded",
        )
        check(llm_first["category"] == "device_control", "AI tool call categorized")
        check(llm_first["result"] == "action_done", "AI tool result recorded")
        check(llm_first["response_chars"] == len("Ist an."), "streamed final answer seen")
        check(
            llm_second["conversation"] == llm_first["conversation"] and llm_second["turn"] == 2,
            "follow-up turn in the same conversation",
        )
        check(
            chat["category"] == "free_chat" and chat["result"] == "answer",
            "AI answer without tools recorded as free conversation",
        )

        async with session.get(
            f"{base}/api/ai_assistant_log_exporter/export", headers=ha.headers
        ) as resp:
            lines = (await resp.text()).splitlines()
        check(resp.status == 200 and json.loads(lines[0])["type"] == "meta", "export works")
        print("All checks passed.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="stable", help="image tag: stable, beta, dev or a version")
    parser.add_argument("--port", type=int, default=8125)
    parser.add_argument("--keep", action="store_true", help="keep the container running")
    args = parser.parse_args()

    config_dir = Path(tempfile.mkdtemp(prefix="aile-e2e-"))
    components = config_dir / "custom_components"
    shutil.copytree(
        ROOT / "custom_components" / "ai_assistant_log_exporter",
        components / "ai_assistant_log_exporter",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copytree(ROOT / "tests_e2e" / "fake_llm", components / "fake_llm")
    (config_dir / "configuration.yaml").write_text("default_config:\n", encoding="utf-8")

    name = f"aile-e2e-{args.tag.replace('.', '-')}"
    subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
    subprocess.run(
        [
            "docker", "run", "-d", "--name", name,
            "-p", f"{args.port}:8123",
            "-v", f"{config_dir}:/config",
            "-e", "TZ=Europe/Berlin",
            f"{IMAGE}:{args.tag}",
        ],
        check=True,
    )  # fmt: skip
    try:
        asyncio.run(run(f"http://localhost:{args.port}"))
        return 0
    except E2EError as err:
        print(f"FAILED: {err}")
        logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True, check=False)
        relevant = [
            line
            for line in (logs.stdout + logs.stderr).splitlines()
            if "ERROR" in line or "ai_assistant_log_exporter" in line or "Traceback" in line
        ]
        print("\n".join(relevant[-40:]))
        return 1
    finally:
        if not args.keep:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
            shutil.rmtree(config_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
