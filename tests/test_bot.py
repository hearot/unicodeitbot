"""Feed updates to the bot and check which Bot API requests it makes."""

import asyncio
import json
import logging
import signal
import time

import pytest
from telegram import Update
from telegram.error import InvalidToken
from telegram.ext import Application
from telegram.request import BaseRequest

import bot

USER = {"id": 1, "is_bot": False, "first_name": "User"}
BOT = {
    "id": 2,
    "is_bot": True,
    "first_name": "unicodeitbot",
    "username": "unicodeitbot",
    "supports_inline_queries": False,
}


class FakeRequest(BaseRequest):
    """Record the requests instead of sending them to Telegram."""

    read_timeout = 1

    def __init__(self):
        self.calls = []

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, *args, **kwargs):
        endpoint = url.rsplit("/", 1)[-1]

        if endpoint == "getMe":
            result = BOT
        else:
            self.calls.append((endpoint, request_data.parameters))
            result = True

        if endpoint == "sendMessage":
            result = {"message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"}}

        return 200, json.dumps({"ok": True, "result": result}).encode()


async def run(callback):
    request = FakeRequest()
    application = (
        Application.builder()
        .token("2:TOKEN")
        .request(request)
        .get_updates_request(FakeRequest())
        .build()
    )
    bot.add_handlers(application)

    async with application:
        await callback(application)

    return request.calls


def process(**update):
    async def callback(application):
        await application.process_update(
            Update.de_json({"update_id": 1, **update}, application.bot)
        )

    return asyncio.run(run(callback))


def text_message(text, chat_type="private", **kwargs):
    message = {
        "message_id": 1,
        "date": 0,
        "chat": {"id": 1, "type": chat_type},
        "from": USER,
        "text": text,
        **kwargs,
    }

    if text.startswith("/"):
        entity = {"type": "bot_command", "offset": 0, "length": len(text.split()[0])}
        message["entities"] = [entity]

    return message


def query(text):
    return {"id": "1", "from": USER, "query": text, "offset": ""}


@pytest.mark.parametrize(
    ("latex", "expected"),
    [
        (r"\alpha", "α"),
        ("x^{2} + y_1", "x² + y₁"),
        (r"\frac{-b \pm \sqrt{b^2-4ac}}{2a}", "(−b ± √(b²−4ac))/(2a)"),
        (r"\ce{SO4^2- + Ba^2+ -> BaSO4 v}", "SO₄²⁻ + Ba²⁺ → BaSO₄ ↓"),
        ("x_{i,j}", "xᵢ,ⱼ"),
        ("e-mail", "e-mail"),
        (bot.EXAMPLE, "∀ z ∈ ℂ, ∃ −z s.t. z + (−z) = 0"),
        ("plain text", "plain text"),
    ],
)
def test_conversion(latex, expected):
    ((endpoint, parameters),) = process(message=text_message(latex))
    assert endpoint == "sendMessage"
    assert parameters["text"] == expected

    ((endpoint, parameters),) = process(inline_query=query(latex))
    assert endpoint == "answerInlineQuery"
    (result,) = parameters["results"]
    assert result["title"] == expected
    assert result["description"] == latex
    assert result["input_message_content"]["message_text"] == expected


@pytest.mark.parametrize("command", ["/start", "/start inline", "/help"])
def test_start(command):
    ((endpoint, parameters),) = process(message=text_message(command))
    assert endpoint == "sendMessage"
    assert bot.GITHUB_REPOSITORY in parameters["text"]
    assert parameters["link_preview_options"] == {"is_disabled": True}


def test_empty_query():
    ((endpoint, parameters),) = process(inline_query=query(""))
    assert endpoint == "answerInlineQuery"
    assert parameters["results"] == []
    assert parameters["button"]["start_parameter"] == "inline"


def test_long_result():
    # Each of the marks is put on each of the characters.
    latex = r"\d{" * 31 + "x" * 132 + "}" * 31

    ((endpoint, parameters),) = process(message=text_message(latex))
    assert endpoint == "sendMessage"
    assert parameters["text"] == bot.TOO_COMPLEX_TEXT

    ((endpoint, parameters),) = process(inline_query=query(latex))
    assert endpoint == "answerInlineQuery"
    assert parameters["results"] == []


def test_empty_result():
    assert process(message=text_message(r"\!")) == []


def recurse(text):
    return recurse(text)


def hang(_):
    while True:
        pass


@pytest.mark.parametrize(
    "replace",
    [
        recurse,
        pytest.param(
            hang,
            marks=pytest.mark.skipif(
                not hasattr(signal, "setitimer"),
                reason="there are no timers on Windows",
            ),
        ),
    ],
)
def test_too_complex(replace, monkeypatch):
    monkeypatch.setattr(bot, "replace", replace)
    monkeypatch.setattr(bot, "CONVERSION_TIMEOUT", 0.1)

    ((endpoint, parameters),) = process(message=text_message(r"\alpha"))
    assert endpoint == "sendMessage"
    assert parameters["text"] == bot.TOO_COMPLEX_TEXT

    ((endpoint, parameters),) = process(inline_query=query(r"\alpha"))
    assert endpoint == "answerInlineQuery"
    assert parameters["results"] == []


@pytest.mark.skipif(
    not hasattr(signal, "setitimer"), reason="there are no timers on Windows"
)
def test_timer_is_stopped(monkeypatch):
    monkeypatch.setattr(bot, "CONVERSION_TIMEOUT", 0.05)
    assert bot.convert(r"\alpha") == "α"
    time.sleep(0.1)  # It raises an exception if the timer is still running.


@pytest.mark.parametrize(
    "update",
    [
        {"edited_message": text_message(r"\alpha")},
        {"edited_message": text_message("/start")},
        {"message": text_message(r"\alpha", chat_type="group")},
        {"message": text_message("α", via_bot=BOT)},
        {"message": text_message("/unknown")},
    ],
)
def test_ignored(update):
    assert process(**update) == []


def test_post_init(caplog):
    ((endpoint, _),) = asyncio.run(run(bot.post_init))
    assert endpoint == "setMyCommands"
    assert "Inline mode is disabled" in caplog.text


@pytest.mark.parametrize(
    ("argv", "env", "expected"),
    [
        (["-t", "cli"], {"BOT_TOKEN": "env"}, "cli"),
        (["-f", "{file}"], {"BOT_TOKEN": "env"}, "file"),
        ([], {"BOT_TOKEN": "env", "BOT_TOKEN_FILE": "{file}"}, "env"),
        ([], {"BOT_TOKEN_FILE": "{file}"}, "file"),
        ([], {}, None),
        (["-f", "missing"], {}, None),
    ],
)
def test_token(argv, env, expected, monkeypatch, tmp_path):
    file = tmp_path / "token"
    file.write_text("file\n")

    monkeypatch.setattr("sys.argv", ["bot", *(a.format(file=file) for a in argv)])
    for name in ("BOT_TOKEN", "BOT_TOKEN_FILE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(file=file))

    if expected is None:
        with pytest.raises(SystemExit):
            bot.parse_token()
    else:
        assert bot.parse_token() == expected


def test_token_is_redacted_in_logs():
    try:
        raise InvalidToken("The token `1:SECRET` was rejected by the server.")
    except InvalidToken as error:
        info = (type(error), error, error.__traceback__)

    record = logging.LogRecord(
        "name", logging.ERROR, "path", 1, "url: %s", ("/bot1:SECRET/getMe",), info
    )
    output = bot.RedactingFormatter("%(message)s", "1:SECRET").format(record)
    assert "url: /bot<token>/getMe" in output
    assert "The token `<token>` was rejected" in output
    assert "SECRET" not in output


def test_rejected_token(monkeypatch):
    def run_polling(*_, **__):
        raise InvalidToken("The token `1:SECRET` was rejected by the server.")

    monkeypatch.setattr("sys.argv", ["bot", "-t", "1:SECRET"])
    monkeypatch.setattr(bot.Application, "run_polling", run_polling)

    with pytest.raises(SystemExit, match="^The bot token was rejected by Telegram.$"):
        bot.main()
