"""Feed updates to the bot and check which Bot API requests it makes."""

import asyncio
import json
import logging
import signal
import time
from pathlib import Path

import pytest
from telegram import Bot, Update
from telegram.error import InvalidToken, NetworkError
from telegram.ext import Application
from telegram.request import BaseRequest

import bot

BOTH = ("full", "pure")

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

    def __init__(self, rejected=()):
        self.calls = []
        self.rejected = rejected  # the endpoints that give an error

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
        elif endpoint == "getMyName":
            result = {"name": "Old"}

        if endpoint in self.rejected:
            error = {"ok": False, "error_code": 400, "description": "Bad Request"}
            return 400, json.dumps(error).encode()

        return 200, json.dumps({"ok": True, "result": result}).encode()


async def run(callback, modes=BOTH):
    request = FakeRequest()
    application = (
        Application.builder()
        .token("2:TOKEN")
        .request(request)
        .get_updates_request(FakeRequest())
        .build()
    )
    bot.add_handlers(application, modes)

    async with application:
        await callback(application)

    return request.calls


def process(modes=BOTH, **update):
    async def callback(application):
        await application.process_update(
            Update.de_json({"update_id": 1, **update}, application.bot)
        )

    return asyncio.run(run(callback, modes))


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
    (result,) = parameters["results"]  # It is the same in both modes.
    assert result["id"] == "full"
    assert result["title"] == expected
    assert result["description"] == latex
    assert result["input_message_content"]["message_text"] == expected


LATEX = r"\alpha \in \RR"
RESULTS = {"full": "α ∈ ℝ", "pure": r"α ∈ \RR"}


@pytest.mark.parametrize(
    "modes", [BOTH, BOTH[::-1], ("full",), ("pure",)], ids="-".join
)
def test_modes(modes):
    ((endpoint, parameters),) = process(modes, message=text_message(LATEX))
    assert endpoint == "sendMessage"
    assert parameters["text"] == RESULTS[modes[0]]

    for mode, expected in RESULTS.items():
        for separator in (" ", "\n", "@unicodeitbot "):
            calls = process(modes, message=text_message(f"/{mode}{separator}{LATEX}"))
            assert [parameters["text"] for _, parameters in calls] == (
                [expected] if mode in modes else []
            )

    ((_, parameters),) = process(modes, inline_query=query(LATEX))
    results = parameters["results"]
    assert [result["id"] for result in results] == list(modes)
    assert [result["title"] for result in results] == [RESULTS[m] for m in modes]
    assert [result["description"] for result in results] == (
        ["With shortcuts", "Without shortcuts"][:: 1 if modes == BOTH else -1]
        if len(modes) == 2
        else [LATEX]
    )

    ((_, parameters),) = process(modes, message=text_message("/start"))
    assert [f"/{mode}:" in parameters["text"] for mode in BOTH] == [
        mode in modes for mode in BOTH
    ]
    assert f"like those with /{modes[0]}." in parameters["text"]
    assert (bot.SHORTCUTS_PAGE in parameters["text"]) == ("full" in modes)

    ((endpoint, parameters),) = asyncio.run(run(bot.post_init, modes))
    assert endpoint == "setMyCommands"
    commands = [command["command"] for command in parameters["commands"]]
    assert commands == [*modes, "start"]


def test_command_keeps_the_lines():
    text = "/pure \\alpha  x\n\n/full"
    ((_, parameters),) = process(message=text_message(text))
    assert parameters["text"] == "α  x\n\n/full"


@pytest.mark.parametrize("text", ["/full", "/pure", "/full  "])
def test_empty_command(text):
    ((endpoint, parameters),) = process(message=text_message(text))
    assert endpoint == "sendMessage"
    assert parameters["text"].startswith("Type some LaTeX after the command")
    assert f"<code>{text.strip()} {LATEX}</code>" in parameters["text"]
    assert parameters["parse_mode"] == "HTML"
    assert parameters["link_preview_options"] == {"is_disabled": True}

    for mode, result in RESULTS.items():
        assert f"• /{mode} " in parameters["text"]
        assert f"<code>{result}</code>" in parameters["text"]
    assert bot.SHORTCUTS_PAGE in parameters["text"]


@pytest.mark.parametrize("mode", BOTH)
def test_empty_command_of_the_only_mode(mode):
    ((_, parameters),) = process((mode,), message=text_message(f"/{mode}"))
    assert parameters["text"] == (
        f"Type some LaTeX after the command, e.g. <code>/{mode} {LATEX}</code>"
    )


def test_inline_result_that_is_empty_in_one_mode():
    ((_, parameters),) = process(inline_query=query(r"\qty"))
    (result,) = parameters["results"]
    assert result["id"] == "pure"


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


def recurse(text, **options):
    return recurse(text, **options)


def hang(_, **__):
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
    assert bot.convert(r"\alpha", "full") == "α"
    time.sleep(0.1)  # It raises an exception if the timer is still running.


@pytest.mark.parametrize(
    "update",
    [
        {"edited_message": text_message(r"\alpha")},
        {"edited_message": text_message("/start")},
        {"message": text_message(r"\alpha", chat_type="group")},
        {"message": text_message("α", via_bot=BOT)},
        {"message": text_message("/unknown")},
        {"edited_message": text_message(r"/full \alpha")},
        {"message": text_message(r"/full \alpha", chat_type="group")},
        {"message": text_message("/full α", via_bot=BOT)},
    ],
)
def test_ignored(update):
    assert process(**update) == []


def test_post_init(caplog):
    ((endpoint, _),) = asyncio.run(run(bot.post_init))
    assert endpoint == "setMyCommands"
    assert "Inline mode is disabled" in caplog.text


def run_setup(rejected=(), **settings):
    async def start():
        request = FakeRequest(rejected)
        async with Bot(
            "2:TOKEN", request=request, get_updates_request=FakeRequest()
        ) as telegram_bot:
            is_successful = await bot.set_up(
                telegram_bot, bot.Settings("2:TOKEN", BOTH, **settings)
            )
        return is_successful, dict(request.calls)

    return asyncio.run(start())


def test_setup_by_default():
    is_successful, calls = run_setup()
    assert is_successful
    assert calls == {
        "setMySettings": {
            "supports_inline_queries": True,
            "inline_query_placeholder": bot.INLINE_PLACEHOLDER,
            "can_join_groups": False,
        }
    }


@pytest.mark.parametrize("name", ["Old", "New"])
def test_setup(name, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"\xff\xd8\xff")

    is_successful, calls = run_setup(bot_name=name, bot_photo=str(photo))
    assert is_successful
    assert calls["setMyProfilePhoto"]["photo"]["type"] == "static"
    assert calls.get("setMyName") == ({"name": "New"} if name == "New" else None)
    for what in ("inline mode", "name", "photo"):
        assert f"The {what}: up to date." in caplog.text


@pytest.mark.parametrize("content", [None, b"\x89PNG"])
def test_setup_with_a_wrong_photo(content, tmp_path, caplog):
    photo = tmp_path / "photo.jpg"
    if content:
        photo.write_bytes(content)

    is_successful, calls = run_setup(bot_photo=str(photo))
    assert not is_successful
    assert "The photo could not be updated" in caplog.text
    assert "setMySettings" in calls
    assert "setMyProfilePhoto" not in calls


def test_setup_goes_on_after_an_error(caplog):
    is_successful, calls = run_setup(rejected=["setMySettings"], bot_name="New")
    assert not is_successful
    assert "The inline mode could not be updated: Bad Request" in caplog.text
    assert "setMyName" in calls


def test_logo_can_be_the_photo():
    logo = Path(bot.__file__).parent / "assets" / "logo.jpg"
    if not logo.exists():
        pytest.skip("it is not available in the Nix package")
    assert run_setup(bot_photo=str(logo))[0]


@pytest.mark.parametrize(
    ("result", "code"),
    [
        (True, 0),
        (False, 1),
        (NetworkError("Down: 1:SECRET"), 1),
        (
            InvalidToken("The token `1:SECRET` was rejected."),
            "The bot token was rejected by Telegram.",
        ),
    ],
)
def test_setup_exit_code(result, code, monkeypatch):
    async def initialize(_):
        if isinstance(result, Exception):
            raise result

    async def set_up(*_):
        return result

    def run_polling(*_, **__):
        pytest.fail("The bot has been started.")

    set_settings(monkeypatch, ["-t", "1:SECRET", "--setup-bot"], {})
    monkeypatch.setattr(Bot, "initialize", initialize)
    monkeypatch.setattr(bot, "set_up", set_up)
    monkeypatch.setattr(bot.Application, "run_polling", run_polling)

    with pytest.raises(SystemExit) as error:
        bot.main()
    assert error.value.code == code


@pytest.mark.parametrize(
    ("argv", "env", "expected"),
    [
        ([], {}, (None, None, False)),
        ([], {"BOT_NAME": "", "BOT_PHOTO": " "}, (None, None, False)),
        ([], {"BOT_NAME": "false", "BOT_PHOTO": "False"}, (None, None, False)),
        ([], {"BOT_NAME": " Me ", "BOT_PHOTO": "x.jpg"}, ("Me", "x.jpg", False)),
        (
            ["--setup-bot", "--bot-name", "You", "--bot-photo", ""],
            {"BOT_NAME": "Me", "BOT_PHOTO": "x.jpg"},
            ("You", None, True),
        ),
    ],
)
def test_setup_settings(argv, env, expected, monkeypatch):
    set_settings(monkeypatch, ["-t", "token", *argv], env)
    assert bot.parse_settings() == ("token", BOTH, *expected)


def test_long_name(monkeypatch, capsys):
    set_settings(monkeypatch, ["-t", "token"], {"BOT_NAME": "x" * 65})
    with pytest.raises(SystemExit):
        bot.parse_settings()
    assert "longer than 64 characters" in capsys.readouterr().err


def set_settings(monkeypatch, argv, env):
    monkeypatch.setattr("sys.argv", ["bot", *argv])
    for name in (
        "BOT_TOKEN",
        "BOT_TOKEN_FILE",
        "BOT_MODES",
        "BOT_DEFAULT_MODE",
        "BOT_NAME",
        "BOT_PHOTO",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)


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

    set_settings(monkeypatch, [a.format(file=file) for a in argv], {})
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(file=file))

    if expected is None:
        with pytest.raises(SystemExit):
            bot.parse_settings()
    else:
        assert bot.parse_settings() == bot.Settings(expected, BOTH)


@pytest.mark.parametrize(
    ("argv", "env", "expected"),
    [
        ([], {}, BOTH),
        ([], {"BOT_MODES": "", "BOT_DEFAULT_MODE": ""}, BOTH),
        ([], {"BOT_MODES": "both", "BOT_DEFAULT_MODE": "full"}, BOTH),
        ([], {"BOT_DEFAULT_MODE": "pure"}, BOTH[::-1]),
        ([], {"BOT_MODES": "full"}, ("full",)),
        ([], {"BOT_MODES": "pure"}, ("pure",)),
        (
            [],
            {"BOT_MODES": "full", "BOT_DEFAULT_MODE": "pure"},
            ("full",),
        ),
        (["--modes", "pure"], {"BOT_MODES": "full"}, ("pure",)),
        (
            ["--default-mode", "full"],
            {"BOT_DEFAULT_MODE": "pure"},
            BOTH,
        ),
        ([], {"BOT_MODES": "none"}, None),
        ([], {"BOT_DEFAULT_MODE": "both"}, None),
        (["--modes", "none"], {}, None),
    ],
)
def test_mode_settings(argv, env, expected, monkeypatch, capsys):
    set_settings(monkeypatch, ["-t", "token", *argv], env)

    if expected is None:
        with pytest.raises(SystemExit):
            bot.parse_settings()
        assert "full" in capsys.readouterr().err
    else:
        assert bot.parse_settings() == bot.Settings("token", expected)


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

    set_settings(monkeypatch, ["-t", "1:SECRET"], {})
    monkeypatch.setattr(bot.Application, "run_polling", run_polling)

    with pytest.raises(SystemExit, match="^The bot token was rejected by Telegram.$"):
        bot.main()
