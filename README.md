<div align="center">

<a href="https://t.me/unicodeitbot"><img src="./assets/logo.svg" alt="" width="128" height="128"></a>

<h1>unicodeitbot</h1>

**A Telegram bot that converts LaTeX tags to Unicode.**

[![CI](https://img.shields.io/github/actions/workflow/status/hearot/unicodeitbot/ci.yml?branch=master&style=flat-square&label=CI)](https://github.com/hearot/unicodeitbot/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-0062e0?style=flat-square)](./LICENSE)

[**Try it on Telegram**](https://t.me/unicodeitbot) · [Usage](#-usage) · [Self-hosting](#-self-hosting) · [Development](#%EF%B8%8F-development)

</div>

> [!IMPORTANT]
> This bot uses [**hearot/unicodeit**](https://github.com/hearot/unicodeit), an updated fork of [svenkreiss/unicodeit](https://github.com/svenkreiss/unicodeit). It does **not** use the [`unicodeit` package on PyPI](https://pypi.org/project/unicodeit/), which is the original project and is out of date. The installation methods below already pick the right one: do not run `pip install unicodeit`.

| You type | You get |
| --- | --- |
| `\forall z \in \mathbb{C}` | ∀ z ∈ ℂ |
| `x^{2} + y_1` | x² + y₁ |
| `\frac{-b \pm \sqrt{b^2-4ac}}{2a}` | (−b ± √(b²−4ac))/(2a) |
| `\mathbb{Hello}` | ℍ𝕖𝕝𝕝𝕠 |
| `\ce{2H2 + O2 -> 2H2O}` | 2H₂ + O₂ → 2H₂O |

Anything without a Unicode equivalent stays as it is. See [unicodeit](https://github.com/hearot/unicodeit#-examples) for more examples.

## ✨ Usage

- **Inline mode**: type `@unicodeitbot \alpha` in any chat, then tap the result to send it. If the text contains shortcuts, there are two results: the first is converted with them, the second without.
- **Private chat**: send some LaTeX to [@unicodeitbot](https://t.me/unicodeitbot), and it replies with the conversion.

Shortcuts are commands that are not standard LaTeX, such as `\RR` and `\abs{x}`: see [all of them](https://github.com/hearot/unicodeit/blob/main/docs/shortcuts.md). In the private chat, they are converted unless you ask otherwise:

| Command | You type | You get |
| --- | --- | --- |
| `/full` | `/full \alpha \in \RR` | α ∈ ℝ |
| `/pure` | `/pure \alpha \in \RR` | α ∈ \RR |

## 🚀 Self-hosting

First, create your bot by sending `/newbot` to [@BotFather](https://t.me/BotFather) and following the instructions to get a **token**.

Then run it in one of the following ways, and [set it up](#setting-up-the-bot-on-telegram) to enable the inline mode. The bot uses long polling, so it needs no domain and no open ports.

Run **one instance per token**: Telegram rejects concurrent polling.

### Docker Compose

```sh
git clone https://github.com/hearot/unicodeitbot
cd unicodeitbot
cp .env.example .env  # Then, set BOT_TOKEN in .env
docker compose up -d
```

Read the logs using `docker compose logs -f`. To update the bot:

```sh
git pull
docker compose build --pull
docker compose up -d
```

### Nix

Run it directly, with [flakes](https://wiki.nixos.org/wiki/Flakes) enabled:

```sh
BOT_TOKEN="your token" nix run github:hearot/unicodeitbot
```

On NixOS, use the module to run it as a sandboxed systemd service:

```nix
{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    unicodeitbot.url = "github:hearot/unicodeitbot";
  };

  outputs = { nixpkgs, unicodeitbot, ... }: {
    nixosConfigurations.my-host = nixpkgs.lib.nixosSystem {
      modules = [
        ./configuration.nix
        unicodeitbot.nixosModules.default
        {
          services.unicodeitbot = {
            enable = true;
            tokenFile = "/var/lib/secrets/unicodeitbot-token";
          };
        }
      ];
    };
  };
}
```

The token file contains nothing but the token and may be readable by root only. Keep `tokenFile` a string: a file in the Nix store would be readable by everyone. Secrets managed by [sops-nix](https://github.com/Mic92/sops-nix) or [agenix](https://github.com/ryantm/agenix) work, too.

### Python

Python 3.11 or later is required.

```sh
git clone https://github.com/hearot/unicodeitbot
cd unicodeitbot
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
python bot.py --token "your token"
```

## ⚙️ Configuration

The token is the only required setting. If it is set in more than one way, the first one counts.

| Option | Environment variable | NixOS option | Value |
| --- | --- | --- | --- |
| `-t`, `--token` | `BOT_TOKEN` | | The token itself |
| `-f`, `--token-file` | `BOT_TOKEN_FILE` | `tokenFile` | A file containing the token |
| `--modes` | `BOT_MODES` | `modes` | Whether the bot converts with shortcuts (`full`), without them (`pure`) or lets users choose (`both`, the default) |
| `--default-mode` | `BOT_DEFAULT_MODE` | `defaultMode` | If users can choose, how messages without a command are converted, which is also the first inline result: `full` (the default) or `pure` |
| `--bot-name` | `BOT_NAME` | | The name of the bot. If it is empty or `false`, as by default, the name is not changed |
| `--bot-photo` | `BOT_PHOTO` | | The path of a JPEG image for the bot, such as `assets/logo.jpg`. If it is empty or `false`, as by default, the photo is not changed |
| `--setup-bot` | | | Set up the bot on Telegram, then exit: see [below](#setting-up-the-bot-on-telegram) |

A mode that is not enabled has no command and no inline result. With Docker Compose, set the environment variables in `.env`.

Command-line options take precedence over environment variables. Other users of the same machine can see command-line options, so prefer the variables or a file on a shared server.

### Setting up the bot on Telegram

Once the token is set, there is no need to use @BotFather to customize the bot:

```sh
docker compose run --rm bot --setup-bot            # With Docker Compose
nix run github:hearot/unicodeitbot -- --setup-bot  # With Nix
python bot.py --setup-bot                          # With Python
```

This enables the inline mode, prevents the bot from being added to groups, where it would be of no use, and updates its name and its photo, if they are set. Then it exits. Telegram remembers these settings, so run it again only after changing them. It can be run while the bot is running.

With Docker, a photo other than the logo of unicodeitbot has to be made available in the container:

```sh
docker compose run --rm -v "$PWD/photo.jpg:/photo.jpg:ro" -e BOT_PHOTO=/photo.jpg bot --setup-bot
```

## 🛠️ Development

With Nix, `nix develop` opens a shell with all the tools and `nix flake check` builds the bot and runs its tests. Otherwise, after the Python setup above:

```sh
pip install --group dev  # Requires pip 25.1 or later
pytest
ruff check .
ruff format .
```

Dependencies are declared in `pyproject.toml` and pinned, along with their hashes, in `requirements.txt`. To update them, use [uv](https://docs.astral.sh/uv/):

```sh
uv pip compile --universal --generate-hashes --python-version 3.11 --upgrade pyproject.toml -o requirements.txt
```

unicodeit is pinned to a commit of [the fork](https://github.com/hearot/unicodeit). To update it:

1. Replace the commit in the `unicodeit` dependency in `pyproject.toml`.
2. Run the command above.
3. Set the version and the hash of unicodeit in `nix/package.nix`. If the hash is empty (`hash = "";`), `nix build` fails and prints the right one.

The Nix package takes the other dependencies from nixpkgs: update them using `nix flake update`.

## 📄 License

Released under the [MIT License](./LICENSE). The conversion is done by [unicodeit](https://github.com/hearot/unicodeit), created by Sven Kreiss and Kyle Cranmer.
