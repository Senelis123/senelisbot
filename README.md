# SenelisBot

A Lichess bot that plays chess with people. It runs the official
[lichess-bot](https://github.com/lichess-bot-devs/lichess-bot) client with
[Stockfish](https://stockfishchess.org/), on GitHub Actions, so it costs nothing to run.

This repository holds only the bot harness: configuration, the workflow that runs it, and
the notes below. No application source lives here.

## How it runs

- `.github/workflows/bot.yml` starts the bot on a schedule. Each run plays for up to about
  five and a half hours; the next scheduled run starts a fresh one.
- `config.yml` is the lichess-bot configuration. The API token is **not** in this file: the
  workflow injects it from the repository secret `LICHESS_BOT_TOKEN`.
- The engine is Stockfish from Ubuntu's packages, limited to roughly 1900 Elo so games stay
  interesting for the people challenging the bot.

## Setup

1. Create the repository secret `LICHESS_BOT_TOKEN` with a Lichess API token that has the
   `bot:play` permission. Settings → Secrets and variables → Actions → New repository secret.
2. The account must be a Lichess **bot** account (title `BOT`). A normal account cannot use
   the Bot API, and the upgrade is irreversible, so do it before the account plays a game.
3. Enable Actions if GitHub asks, then run the workflow once by hand to check it starts.

## Notes

- Bots can only play games they are challenged to; Lichess does not put bots in pools or
  tournaments.
- The bot accepts challenges from people and from other bots, one game at a time, with base
  times from 3 to 20 minutes.
- Scheduled workflows on public repositories are free, but GitHub can delay a scheduled run
  when its runners are busy, so a run may occasionally start late.
- Engine play is allowed on Lichess only for accounts marked as bots, which is why the
  account is upgraded before it plays.
