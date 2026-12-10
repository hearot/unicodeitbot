# This file is a part of unicodeitbot
#
# Copyright (c) 2020 Hearot
# SPDX-License-Identifier: MIT

"""Convert LaTeX tags to Unicode through a Telegram bot, using unicodeit."""

import argparse
import logging
import os
import signal
import sys
from pathlib import Path

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InlineQueryResultsButton,
    InputTextMessageContent,
    LinkPreviewOptions,
    Update,
)
from telegram.constants import MessageLimit
from telegram.error import InvalidToken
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
CONVERSION_TIMEOUT = 0.25  # in seconds

START_TEXT = (
    "⌨️ Translate LaTeX to Unicode by texting this bot or using it in inline mode. "
    f'See the source code on <a href="{GITHUB_REPOSITORY}">GitHub</a>.'
)
TOO_COMPLEX_TEXT = "⚠️ This is too long or too complex to be converted."
START_KEYBOARD = InlineKeyboardMarkup.from_button(
    InlineKeyboardButton(
        "⌨️ Try it in inline mode!", switch_inline_query_current_chat=EXAMPLE
    )
)
EMPTY_QUERY_BUTTON = InlineQueryResultsButton(
    r"Type some LaTeX, e.g. \alpha", start_parameter="inline"
)

logger = logging.getLogger("unicodeitbot")


class RedactingFormatter(logging.Formatter):
    """Hide the bot token, which may be in URLs and in the messages of exceptions."""

    def __init__(self, fmt: str, token: str) -> None:
        super().__init__(fmt)
        self.token = token

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self.token, "<token>")


def convert(text: str) -> str | None:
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
            result = replace(text).strip()
        finally:
            if has_timer:
                signal.setitimer(signal.ITIMER_REAL, 0)
    except (RecursionError, TimeoutError):
        logger.warning("A text of %d characters was too complex.", len(text))
        return None

    return result if len(result) <= MessageLimit.MAX_TEXT_LENGTH else None


async def start(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    """Explain how to use the bot."""
    await update.message.reply_html(
        START_TEXT,
        reply_markup=START_KEYBOARD,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


async def message(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    """Translate LaTeX to Unicode, then send it as a message."""
    result = convert(update.message.text)

    if result is None:
        await update.message.reply_text(TOO_COMPLEX_TEXT)
    elif result:
        await update.message.reply_text(result)


async def inline_query(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
    """Translate LaTeX to Unicode, then send it using the inline mode."""
    query = update.inline_query.query
    result = convert(query)

    if not result:
        await update.inline_query.answer([], button=EMPTY_QUERY_BUTTON)
        return

    await update.inline_query.answer(
        [
            InlineQueryResultArticle(
                id="result",
                title=result,
                description=query,
                input_message_content=InputTextMessageContent(result),
            )
        ]
    )


def add_handlers(application: Application) -> None:
    """Register the handlers of the bot."""
    application.add_handler(
        CommandHandler(
            ["start", "help"],
            start,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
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
    await application.bot.set_my_commands([("start", "How to use this bot")])

    if not application.bot.supports_inline_queries:
        logger.warning(
            "Inline mode is disabled: enable it by sending /setinline to @BotFather."
        )

    logger.info("Running as @%s.", application.bot.username)


def parse_token() -> str:
    """Get the bot token from the command line or the environment."""
    parser = argparse.ArgumentParser(
        prog="unicodeitbot",
        description=__doc__,
        epilog="If no option is given, the token is taken from the BOT_TOKEN "
        "environment variable or read from the file BOT_TOKEN_FILE points to.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-t", "--token", help="the Telegram bot token")
    group.add_argument(
        "-f", "--token-file", help="a file containing the Telegram bot token"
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

    return token


def main() -> None:
    """Start the bot."""
    token = parse_token()

    handler = logging.StreamHandler()
    handler.setFormatter(
        RedactingFormatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s", token
        )
    )
    logging.basicConfig(handlers=[handler], level=logging.INFO)
    # httpx logs each request.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    application = (
        Application.builder()
        .token(token)
        .concurrent_updates(True)
        .post_init(post_init)
        .build()
    )
    add_handlers(application)

    try:
        application.run_polling(
            allowed_updates=[Update.MESSAGE, Update.INLINE_QUERY],
            bootstrap_retries=-1,  # Wait for the network to be available.
        )
    except InvalidToken:
        # Its traceback, which contains the token, would be printed otherwise.
        sys.exit("The bot token was rejected by Telegram.")


if __name__ == "__main__":
    main()
