"""The web client shows HTML messages the way Telegram does, without innerHTML.

markup.js runs in node against a tiny DOM that only knows how to build nodes: if
the script reached for innerHTML, the text would simply be missing here.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from telemulator import create_app

SCRIPT = Path(__file__).resolve().parents[1] / "telemulator" / "web" / "markup.js"

DOM = """
const node = (tag) => ({ tag, kids: [], appendChild(kid) { this.kids.push(kid); return kid; } });
const document = {
  createElement: node,
  createDocumentFragment: () => node("#root"),
  createTextNode: (text) => ({ text }),
};
const dump = (n) => n.tag === undefined ? n.text
  : [n.tag + (n.href === undefined ? "" : " " + n.href), ...n.kids.map(dump)];
"""


@pytest.fixture
async def client():
  async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://tg") as http:
    yield http


def render(body: str, parse_mode: str | None = "HTML") -> object:
  node = shutil.which("node")
  if node is None:
    pytest.skip("node is not installed")
  call = f"console.log(JSON.stringify(dump(renderBody({json.dumps(body)}, {json.dumps(parse_mode)}))))"
  done = subprocess.run(
    [node, "-"],
    input=DOM + SCRIPT.read_text(encoding="utf-8") + call,
    capture_output=True,
    text=True,
    check=True,
  )
  return json.loads(done.stdout)


@pytest.mark.parametrize(
  ("body", "expected"),
  [
    ("Hello <b>world</b>!", ["#root", "Hello ", ["b", "world"], "!"]),
    ("<b>a <i>b</i></b>\nc", ["#root", ["b", "a ", ["i", "b"]], "\nc"]),
    ("<strong>a</strong><del>b</del>", ["#root", ["b", "a"], ["s", "b"]]),
    ("&lt;b&gt; &amp;amp; &#1071;", ["#root", "<b> &amp; Я"]),
    (
      '<a href="https://e.com/?a=1&amp;b=2">x</a>',
      ["#root", ["a https://e.com/?a=1&b=2", "x"]],
    ),
    ("plain", ["#root", "plain"]),
  ],
)
def test_html_becomes_nodes(body: str, expected: object) -> None:
  assert render(body) == expected


@pytest.mark.parametrize(
  "href", ["javascript:alert(1)", " javascript:alert(1)", "java&#115;cript:alert(1)", "data:text/html,x"]
)
def test_unsafe_link_is_only_text(href: str) -> None:
  assert render(f'<a href="{href}">x</a>') == ["#root", ["span", "x"]]


@pytest.mark.parametrize(
  "body",
  [
    "<script>alert(1)</script>",
    '<b onclick="x()">a</b>',
    "<b>unclosed",
    "<b><i>crossed</b></i>",
    "closed</b>",
    "2 < 3",
    "<constructor>a</constructor>",
  ],
)
def test_broken_markup_is_shown_as_sent(body: str) -> None:
  assert render(body) == body


@pytest.mark.parametrize("parse_mode", [None, "MarkdownV2"])
def test_other_modes_are_left_alone(parse_mode: str | None) -> None:
  assert render("<b>a</b>", parse_mode) == "<b>a</b>"


async def test_feed_tells_the_client_the_parse_mode(client) -> None:
  """A person's own text has no parse_mode: their <b> stays literal."""
  token = "111111111:AAFakeBotTokenForE2ETests0000000"
  await client.post("/admin/users", json={"id": 9, "first_name": "Test"})
  await client.post("/admin/bots", json={"token": token})
  await client.post("/admin/dialogs", json={"user_id": 9, "bot_token": token})
  await client.post(
    f"/bot{token}/sendMessage", data={"chat_id": "9", "text": "<b>a</b>", "parse_mode": "HTML"}
  )
  await client.post("/user/sessions", json={"user_id": 9})
  await client.post("/user/chats/111111111/messages", json={"text": "<b>mine</b>"})
  messages = (await client.get("/user/chats/111111111/messages")).json()["messages"]
  modes = {m["text"]: m.get("parse_mode") for m in messages}
  assert modes["<b>a</b>"] == "HTML"
  assert modes["<b>mine</b>"] is None


async def test_page_loads_the_renderer_before_the_app(client) -> None:
  html = (await client.get("/")).text
  assert html.index("/markup.js") < html.index("/app.js")
  assert "innerHTML" not in SCRIPT.read_text(encoding="utf-8")
