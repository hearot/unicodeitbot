# This file is a part of unicodeitbot
#
# Copyright (c) 2020 Hearot
# SPDX-License-Identifier: MIT

"""Convert LaTeX tags to Unicode through a Telegram bot, using unicodeit."""

import argparse
import asyncio
import logging
import os
import signal
import sys
from functools import partial
from pathlib import Path
from typing import NamedTuple

from telegram import (
    Bot,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InlineQueryResultsButton,
    InputProfilePhotoStatic,
    InputTextMessageContent,
    LinkPreviewOptions,
    Update,
)
from telegram.constants import BotNameLimit, MessageLimit
from telegram.error import InvalidToken, TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    InlineQueryHandler,
    MessageHandler,
    filters,
)
from unicodeit import replace

EXAMPLE = r"\forall z \in \mathbb{C}, \exists -z s.t. z + (-z) = 0"
GITHUB_REPOSITORY = "https://github.com/hearot/unicodeitbot"
SHORTCUTS_PAGE = "https://github.com/hearot/unicodeit/blob/main/docs/shortcuts.md"
CONVERSION_TIMEOUT = 0.25  # in seconds

START_TEXT = (
    "⌨️ Translate LaTeX to Unicode by texting this bot or using it in inline mode. "
    f'See the source code on <a href="{GITHUB_REPOSITORY}">GitHub</a>.'
)
SHORTCUT_EXAMPLE = r"\alpha \in \RR"  # It is converted differently by each mode.
TOO_COMPLEX_TEXT = "⚠️ This is too long or too complex to be converted."
START_KEYBOARD = InlineKeyboardMarkup.from_button(
    InlineKeyboardButton(
        "⌨️ Try it in inline mode!", switch_inline_query_current_chat=EXAMPLE
    )
)
EMPTY_QUERY_BUTTON = InlineQueryResultsButton(
    r"Type some LaTeX, e.g. \alpha", start_parameter="inline"
)
INLINE_PLACEHOLDER = "Type some LaTeX..."

JPEG_SIGNATURE = b"\xff\xd8\xff"
UPLOAD_TIMEOUT = 60  # in seconds

logger = logging.getLogger("unicodeitbot")


class Mode(NamedTuple):
    """A way to convert a text."""

    shortcuts: bool
    title: str
    description: str
    difference: str  # from the other modes, as what follows the command in a sentence


# The modes by their command, which is also their name in the settings.
MODES = {
    "full": Mode(
        True,
        "With shortcuts",
        r"Convert LaTeX, including shortcuts like \RR",
        r"also converts shortcuts like \RR, which are not standard LaTeX",
    ),
    "pure": Mode(
        False,
        "Without shortcuts",
        r"Convert LaTeX, except shortcuts like \RR",
        "only converts standard LaTeX and leaves shortcuts as they are",
    ),
}
ALL_MODES = "both"  # the setting that enables every mode


class Settings(NamedTuple):
    """The settings of the bot."""

    token: str
    modes: tuple[str, ...]  # the enabled ones, the default one first
    bot_name: str | None = None  # None means that it is left as it is.
    bot_photo: str | None = None  # The same.
    setup_bot: bool = False


class RedactingFormatter(logging.Formatter):
    """Hide the bot token, which may be in URLs and in the messages of exceptions."""

    def __init__(self, fmt: str, token: str) -> None:
        super().__init__(fmt)
        self.token = token

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self.token, "<token>")


def convert(text: str, mode: str) -> str | None:
    """Translate LaTeX to Unicode, or return None if it is too long or too complex.

    Nested commands may take forever, which would prevent the bot from answering
    anyone else, or make the text so long that it does not fit in a message.
    """

    def on_timeout(*_: object) -> None:
        raise TimeoutError

    has_timer = hasattr(signal, "setitimer")  # It is not available on Windows.

    try:
        try:
            if has_timer:
                signal.signal(signal.SIGALRM, on_timeout)
                signal.setitimer(signal.ITIMER_REAL, CONVERSION_TIMEOUT)
            result = replace(text, shortcuts=MODES[mode].shortcuts).strip()
        finally:
            if has_timer:
                signal.setitimer(signal.ITIMER_REAL, 0)
    except (RecursionError, TimeoutError):
        logger.warning("A text of %d characters was too complex.", len(text))
        return None

    return result if len(result) <= MessageLimit.MAX_TEXT_LENGTH else None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Explain how to use the bot."""
    modes = context.bot_data["modes"]
    commands = "\n".join(f"/{mode}: {MODES[mode].description}" for mode in modes)

    text = (
        f"{START_TEXT}\n\n{commands}\n\n"
        f"Messages without a command are like those with /{modes[0]}."
    )
    if any(MODES[mode].shortcuts for mode in modes):
        text += f' See <a href="{SHORTCUTS_PAGE}">all the shortcuts</a>.'

    await update.message.reply_html(
        text,
        reply_markup=START_KEYBOARD,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


async def reply(update: Update, text: str, mode: str) -> None:
    """Translate LaTeX to Unicode, then send it as a message."""
    result = convert(text, mode)

    if result is None:
        await update.message.reply_text(TOO_COMPLEX_TEXT)
    elif result:
        await update.message.reply_text(result)


async def message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Translate a message using the default mode."""
    await reply(update, update.message.text, context.bot_data["modes"][0])


async def command(
    update: Update, context: ContextTypes.DEFAULT_TYPE, mode: str
) -> None:
    """Translate what follows the command of a mode."""
    # The handler makes sure that the first entity is the command.
    text = update.message.text[update.message.entities[0].length :].strip()

    if text:
        await reply(update, text, mode)
    else:
        await explain(update, mode, context.bot_data["modes"])


async def explain(update: Update, mode: str, modes: tuple[str, ...]) -> None:
    """Explain how to use the command of a mode and how it differs from the others."""
    text = (
        "Type some LaTeX after the command, e.g. "
        f"<code>/{mode} {SHORTCUT_EXAMPLE}</code>"
    )
    if len(modes) > 1:
        differences = "\n".join(
            f"• /{other} {MODES[other].difference}: "
            f"you get <code>{convert(SHORTCUT_EXAMPLE, other)}</code>"
            for other in modes
        )
        text += (
            f"\n\n{differences}\n\n"
            f'See <a href="{SHORTCUTS_PAGE}">all the shortcuts</a>.'
        )

    await update.message.reply_html(
        text, link_preview_options=LinkPreviewOptions(is_disabled=True)
    )


async def inline_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Translate LaTeX to Unicode, then send it using the inline mode."""
    query = update.inline_query.query
    modes = context.bot_data["modes"]
    results = {}

    for mode in modes:
        result = convert(query, mode)
        # The modes only differ if there are shortcuts.
        if result and result not in results.values():
            results[mode] = result

    if not results:
        await update.inline_query.answer([], button=EMPTY_QUERY_BUTTON)
        return

    await update.inline_query.answer(
        [
            InlineQueryResultArticle(
                id=mode,
                title=result,
                description=MODES[mode].title if len(results) > 1 else query,
                input_message_content=InputTextMessageContent(result),
            )
            for mode, result in results.items()
        ]
    )


def add_handlers(application: Application, modes: tuple[str, ...]) -> None:
    """Register the handlers of the bot, given its modes, the default one first."""
    application.bot_data["modes"] = modes

    application.add_handler(
        CommandHandler(
            ["start", "help"],
            start,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )
    for mode in modes:
        application.add_handler(
            CommandHandler(
                mode,
                partial(command, mode=mode),
                filters=filters.ChatType.PRIVATE
                & filters.UpdateType.MESSAGE
                & ~filters.VIA_BOT,
            )
        )
    application.add_handler(InlineQueryHandler(inline_query))
    application.add_handler(
        MessageHandler(
            filters.TEXT
            & filters.ChatType.PRIVATE
            & filters.UpdateType.MESSAGE
            & ~filters.COMMAND
            # Do not translate again what has been sent using the inline mode.
            & ~filters.VIA_BOT,
            message,
        )
    )


async def post_init(application: Application) -> None:
    """Set the commands of the bot and check whether it is set up properly."""
    await application.bot.set_my_commands(
        [
            *(
                (mode, MODES[mode].description)
                for mode in application.bot_data["modes"]
            ),
            ("start", "How to use this bot"),
        ]
    )

    if not application.bot.supports_inline_queries:
        logger.warning(
            "Inline mode is disabled: enable it by running this with --setup-bot."
        )

    logger.info("Running as @%s.", application.bot.username)


async def set_up(bot: Bot, settings: Settings) -> bool:
    """Set up the bot on Telegram, then return whether everything went well.

    A problem with a part of the setup does not prevent the other ones.
    """
    steps = {"inline mode": partial(set_inline_mode, bot)}
    if settings.bot_name:
        steps["name"] = partial(set_name, bot, settings.bot_name)
    if settings.bot_photo:
        steps["photo"] = partial(set_photo, bot, settings.bot_photo)
    is_successful = True

    for what, step in steps.items():
        try:
            await step()
        except (OSError, ValueError, TelegramError) as error:
            logger.error("The %s could not be updated: %s", what, error)
            is_successful = False
        else:
            logger.info("The %s: up to date.", what)

    return is_successful


async def set_inline_mode(bot: Bot) -> None:
    """Enable the inline mode, which makes it useless to add the bot to groups."""
    # python-telegram-bot has no method for it yet.
    await bot.do_api_request(
        "setMySettings",
        api_kwargs={
            "supports_inline_queries": True,
            "inline_query_placeholder": INLINE_PLACEHOLDER,
            "can_join_groups": False,
        },
    )


async def set_name(bot: Bot, name: str) -> None:
    """Change the name of the bot."""
    # Telegram only lets the name be changed a few times a day.
    if (await bot.get_my_name()).name != name:
        await bot.set_my_name(name)


async def set_photo(bot: Bot, path: str) -> None:
    """Change the photo of the bot."""
    photo = Path(path).read_bytes()

    if not photo.startswith(JPEG_SIGNATURE):
        raise ValueError("the image is not a JPEG")

    await bot.set_my_profile_photo(
        InputProfilePhotoStatic(photo),
        read_timeout=UPLOAD_TIMEOUT,
        write_timeout=UPLOAD_TIMEOUT,
    )


async def run_setup(settings: Settings) -> bool:
    """Connect to Telegram and set up the bot, like set_up."""
    try:
        async with Bot(settings.token) as bot:
            return await set_up(bot, settings)
    except InvalidToken:
        raise
    except TelegramError as error:
        logger.error("Telegram cannot be used: %s", error)
        return False


def parse_settings() -> Settings:
    """Get the settings from the command line or the environment."""
    parser = argparse.ArgumentParser(
        prog="unicodeitbot",
        description=__doc__,
        epilog="What is not given as an option is taken from the environment variables "
        "BOT_TOKEN, BOT_TOKEN_FILE, BOT_MODES, BOT_DEFAULT_MODE, BOT_NAME and "
        "BOT_PHOTO.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-t", "--token", help="the Telegram bot token")
    group.add_argument(
        "-f", "--token-file", help="a file containing the Telegram bot token"
    )
    all_modes = [ALL_MODES, *MODES]
    parser.add_argument(
        "--modes",
        choices=all_modes,
        help="whether texts can be converted with shortcuts (full), without them (pure) "
        f"or both ways (default: {all_modes[0]})",
    )
    default_modes = [*MODES]
    parser.add_argument(
        "--default-mode",
        choices=default_modes,
        help="how messages without a command are converted, if both modes are enabled "
        f"(default: {default_modes[0]})",
    )
    parser.add_argument(
        "--bot-name",
        help="with --setup-bot, the name of the bot (by default, it is not changed)",
    )
    parser.add_argument(
        "--bot-photo",
        metavar="FILE",
        help="with --setup-bot, a JPEG image for the bot (by default, its photo is "
        "not changed)",
    )
    parser.add_argument(
        "--setup-bot",
        action="store_true",
        help="enable the inline mode and update the name and the photo of the bot on "
        "Telegram, then exit",
    )
    args = parser.parse_args()

    token, token_file = args.token, args.token_file

    if not token and not token_file:
        token = os.environ.get("BOT_TOKEN")
        token_file = os.environ.get("BOT_TOKEN_FILE")

    if not token and token_file:
        try:
            token = Path(token_file).read_text(encoding="utf-8").strip()
        except OSError as error:
            parser.error(f"cannot read the token file: {error}")

    if not token:
        parser.error("no bot token given: use --token, --token-file or BOT_TOKEN")

    def choose(value: str | None, variable: str, choices: list[str]) -> str:
        value = value or os.environ.get(variable) or choices[0]
        if value not in choices:
            parser.error(f"{variable} must be one of: {', '.join(choices)}")
        return value

    def get_optional(value: str | None, variable: str) -> str | None:
        value = os.environ.get(variable, "") if value is None else value
        value = value.strip()
        return None if value.lower() in ("", "false") else value

    modes = choose(args.modes, "BOT_MODES", all_modes)
    default = choose(args.default_mode, "BOT_DEFAULT_MODE", default_modes)
    bot_name = get_optional(args.bot_name, "BOT_NAME")
    bot_photo = get_optional(args.bot_photo, "BOT_PHOTO")

    if bot_name and len(bot_name) > BotNameLimit.MAX_NAME_LENGTH:
        parser.error(
            "the name of the bot is longer than "
            f"{BotNameLimit.MAX_NAME_LENGTH} characters"
        )

    if modes != ALL_MODES:
        enabled = (modes,)
    else:
        enabled = (default, *(mode for mode in MODES if mode != default))

    return Settings(token, enabled, bot_name, bot_photo, args.setup_bot)


def main() -> None:
    """Start the bot, or set it up."""
    settings = parse_settings()

    handler = logging.StreamHandler()
    handler.setFormatter(
        RedactingFormatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s", settings.token
        )
    )
    logging.basicConfig(handlers=[handler], level=logging.INFO)
    # httpx logs each request.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    application = (
        Application.builder()
        .token(settings.token)
        .concurrent_updates(True)
        .post_init(post_init)
        .build()
    )
    add_handlers(application, settings.modes)

    try:
        if settings.setup_bot:
            sys.exit(0 if asyncio.run(run_setup(settings)) else 1)

        application.run_polling(
            allowed_updates=[Update.MESSAGE, Update.INLINE_QUERY],
            bootstrap_retries=-1,  # Wait for the network to be available.
        )
    except InvalidToken:
        # Its traceback, which contains the token, would be printed otherwise.
        sys.exit("The bot token was rejected by Telegram.")


if __name__ == "__main__":
    main()
