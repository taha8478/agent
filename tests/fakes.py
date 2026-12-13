"""A scripted stand-in for the OpenAI client (streaming and non-streaming)."""

from types import SimpleNamespace as NS


def tool_call(name: str, arguments: str, id: str = "call1") -> dict:
    return {"id": id, "name": name, "arguments": arguments}


def reply(content: str = "", calls: list[dict] | None = None, finish: str = "stop") -> dict:
    return {"content": content, "calls": calls or [], "finish": finish}


def _chunk(content=None, tool_calls=None, finish=None):
    return NS(choices=[NS(delta=NS(content=content, tool_calls=tool_calls), finish_reason=finish)])


def _stream(r: dict):
    yield NS(choices=[])  # keep-alive chunk without choices
    text = r["content"]
    for i in range(0, len(text), 5):
        yield _chunk(content=text[i : i + 5])
    for index, c in enumerate(r["calls"]):
        args = c["arguments"]
        half = len(args) // 2
        first = NS(index=index, id=c["id"], function=NS(name=c["name"], arguments=args[:half]))
        second = NS(index=index, id=None, function=NS(name=None, arguments=args[half:]))
        yield _chunk(tool_calls=[first])
        yield _chunk(tool_calls=[second])
    yield _chunk(finish=r["finish"])


class FakeClient:
    def __init__(self, replies: list[dict | BaseException]) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.requests.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        r = self.replies.pop(0)
        if isinstance(r, BaseException):
            raise r
        if kwargs.get("stream"):
            return _stream(r)
        calls = [NS(id=c["id"], function=NS(name=c["name"], arguments=c["arguments"])) for c in r["calls"]]
        message = NS(content=r["content"] or None, tool_calls=calls or None)
        return NS(choices=[NS(message=message, finish_reason=r["finish"])])
