"""A stand-in for Claude's API that replies from a script and keeps every request it was sent."""

import json

from aiohttp import web


def text(words):
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": words}]}


def tools(*calls, stop_reason="tool_use"):
    return {"stop_reason": stop_reason, "content": [
        {"type": "thinking", "thinking": "", "signature": "sig"},
        *({"type": "tool_use", "id": f"toolu_{i}_{name}", "name": name, "input": args}
          for i, (name, args) in enumerate(calls))]}


def error(status, kind, message):
    return status, {"type": "error", "error": {"type": kind, "message": message}}


class FakeClaude:
    def __init__(self):
        self.script, self.requests, self.on_request = [], [], None

    async def _messages(self, request):
        self.requests.append({"body": await request.json(), "headers": dict(request.headers)})
        if self.on_request:
            await self.on_request()
        reply = self.script.pop(0)
        if isinstance(reply, tuple):
            return web.json_response(reply[1], status=reply[0], headers={"x-should-retry": "false"})
        return web.json_response({"id": f"msg_{len(self.requests)}", "type": "message", "role": "assistant",
                                  "model": "claude-opus-5-6", "stop_sequence": None,
                                  "usage": {"input_tokens": 100, "output_tokens": 10}} | reply)

    async def __aenter__(self):
        app = web.Application()
        app.router.add_post("/v1/messages", self._messages)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.url = "http://127.0.0.1:%d" % site._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        await self._runner.cleanup()

    def results(self, n=-1):
        """The tool results sent in request n."""
        return [json.loads(b["content"]) if not b.get("is_error") else b["content"]
                for b in self.requests[n]["body"]["messages"][-1]["content"] if b["type"] == "tool_result"]

    def assert_append_only(self):
        for a, b in zip(self.requests, self.requests[1:]):
            a, b = a["body"], b["body"]
            assert (a["system"], a["tools"]) == (b["system"], b["tools"])
            assert b["messages"][:len(a["messages"])] == a["messages"]
