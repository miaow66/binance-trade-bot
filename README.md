# binance-trade-bot
> Automated cryptocurrency trading bot

![github](https://img.shields.io/github/workflow/status/edeng23/binance-trade-bot/binance-trade-bot)
![docker](https://img.shields.io/docker/pulls/edeng23/binance-trade-bot)
[![Deploy](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/edeng23/binance-trade-bot)

[![Deploy to DO](https://mp-assets1.sfo2.digitaloceanspaces.com/deploy-to-do/do-btn-blue.svg)](https://cloud.digitalocean.com/apps/new?repo=https://github.com/coinbookbrasil/binance-trade-bot/tree/master&refcode=a076ff7a9a6a)


## Follow me on Twitter :)

[![Twitter](https://img.shields.io/twitter/url/https/twitter.com/cloudposse.svg?style=social&label=Follow%20%400xedeng)](https://twitter.com/0xedeng)

## Why?

This project was inspired by the observation that all cryptocurrencies pretty much behave in the same way. When one spikes, they all spike, and when one takes a dive, they all do. _Pretty much_. Moreover, all coins follow Bitcoin's lead; the difference is their phase offset.

So, if coins are basically oscillating with respect to each other, it seems smart to trade the rising coin for the falling coin, and then trade back when the ratio is reversed.

## How?

The trading is done in the Binance market platform, which of course, does not have markets for every altcoin pair. The workaround for this is to use a bridge currency that will complement missing pairs. The default bridge currency is Tether (USDT), which is stable by design and compatible with nearly every coin on the platform.

<p align="center">
  Coin A → USDT → Coin B
</p>

The way the bot takes advantage of the observed behaviour is to always downgrade from the "strong" coin to the "weak" coin, under the assumption that at some point the tables will turn. It will then return to the original coin, ultimately holding more of it than it did originally. This is done while taking into consideration the trading fees.

<div align="center">
  <p><b>Coin A</b> → USDT → Coin B</p>
  <p>Coin B → USDT → Coin C</p>
  <p>...</p>
  <p>Coin C → USDT → <b>Coin A</b></p>
</div>

The bot jumps between a configured set of coins on the condition that it does not return to a coin unless it is profitable in respect to the amount held last. This means that we will never end up having less of a certain coin. The risk is that one of the coins may freefall relative to the others all of a sudden, attracting our reverse greedy algorithm.

## Binance Setup

-   Create a [Binance account](https://www.binance.com/en/register?ref=13222128) (Includes my referral link, I'll be super grateful if you use it).
-   Enable Two-factor Authentication.
-   Create a new API key.
-   Get a cryptocurrency. If its symbol is not in the default list, add it.

## Tool Setup

### Install Python dependencies

Run the following line in the terminal: `pip install -r requirements.txt`.

### Create user configuration

Create a .cfg file named `user.cfg` based off `.user.cfg.example`, then add your API keys and current coin.

**The configuration file consists of the following fields:**

-   **api_key** - Binance API key generated in the Binance account setup stage.
-   **api_secret_key** - Binance secret key generated in the Binance account setup stage.
-   **current_coin** - This is your starting coin of choice. This should be one of the coins from your supported coin list. If you want to start from your bridge currency, leave this field empty - the bot will select a random coin from your supported coin list and buy it.
-   **bridge** - Your bridge currency of choice. Notice that different bridges will allow different sets of supported coins. For example, there may be a Binance particular-coin/USDT pair but no particular-coin/BUSD pair.
-   **tld** - 'com' or 'us', depending on your region. Default is 'com'.
-   **hourToKeepScoutHistory** - Controls how many hours of scouting values are kept in the database. After the amount of time specified has passed, the information will be deleted.
-   **scout_sleep_time** - Controls how many seconds are waited between each scout.
-   **use_margin** - 'yes' to use scout_margin. 'no' to use scout_multiplier.
-   **scout_multiplier** - Controls the value by which the difference between the current state of coin ratios and previous state of ratios is multiplied. For bigger values, the bot will wait for bigger margins to arrive before making a trade.
-   **scout_margin** - Minimum percentage coin gain per trade. 0.8 translates to a scout multiplier of 5 at 0.1% fee.
-   **strategy** - The trading strategy to use. See [`binance_trade_bot/strategies`](binance_trade_bot/strategies/README.md) for more information
-   **buy_timeout/sell_timeout** - Controls how many minutes to wait before cancelling a limit order (buy/sell) and returning to "scout" mode. 0 means that the order will never be cancelled prematurely.
-   **scout_sleep_time** - Controls how many seconds bot should wait between analysis of current prices. Since the bot now operates on websockets this value should be set to something low (like 1), the reasons to set it above 1 are when you observe high CPU usage by bot or you got api errors about requests weight limit.

#### Environment Variables

All of the options provided in `user.cfg` can also be configured using environment variables.

```
CURRENT_COIN_SYMBOL:
SUPPORTED_COIN_LIST: "XLM TRX ICX EOS IOTA ONT QTUM ETC ADA XMR DASH NEO ATOM DOGE VET BAT OMG BTT"
BRIDGE_SYMBOL: USDT
API_KEY: vmPUZE6mv9SD5VNHk4HlWFsOr6aKE2zvsw0MuIgwCIPy6utIco14y7Ju91duEh8A
API_SECRET_KEY: NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j
SCOUT_MULTIPLIER: 5
SCOUT_SLEEP_TIME: 1
TLD: com
STRATEGY: default
BUY_TIMEOUT: 0
SELL_TIMEOUT: 0
```

### Paying Fees with BNB
You can [use BNB to pay for any fees on the Binance platform](https://www.binance.com/en/support/faq/115000583311-Using-BNB-to-Pay-for-Fees), which will reduce all fees by 25%. In order to support this benefit, the bot will always perform the following operations:
-   Automatically detect that you have BNB fee payment enabled.
-   Make sure that you have enough BNB in your account to pay the fee of the inspected trade.
-   Take into consideration the discount when calculating the trade threshold.

### Notifications with Apprise

Apprise allows the bot to send notifications to all of the most popular notification services available such as: Telegram, Discord, Slack, Amazon SNS, Gotify, etc.

To set this up you need to create a apprise.yml file in the config directory.

There is an example version of this file to get you started.

If you are interested in running a Telegram bot, more information can be found at [Telegram's official documentation](https://core.telegram.org/bots).

### Run

```shell
python -m binance_trade_bot
```

### Docker

The official image is available [here](https://hub.docker.com/r/edeng23/binance-trade-bot) and will update on every new change.

```shell
docker-compose up
```

If you only want to start the SQLite browser

```shell
docker-compose up -d sqlitebrowser
```

## Backtesting

You can test the bot on historic data to see how it performs.

```shell
python backtest.py
```

Feel free to modify that file to test and compare different settings and time periods

## Developing

To make sure your code is properly formatted before making a pull request,
remember to install [pre-commit](https://pre-commit.com/):

```shell
pip install pre-commit
pre-commit install
```

The scouting algorithm is unlikely to be changed. If you'd like to contribute an alternative
method, [add a new strategy](binance_trade_bot/strategies/README.md).

## Related Projects

Thanks to a group of talented developers, there is now a [Telegram bot for remotely managing this project](https://github.com/lorcalhost/BTB-manager-telegram).

## Support the Project

<a href="https://www.buymeacoffee.com/edeng" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/default-orange.png" alt="Buy Me A Coffee" height="41" width="174"></a>

## Join the Chat

-   **Discord**: [Invite Link](https://discord.gg/m4TNaxreCN)

## FAQ

A list of answers to what seem to be the most frequently asked questions can be found in our discord server, in the corresponding channel.

<p align="center">
  <img src = "https://usercontent2.hubstatic.com/6061829.jpg">
</p>

## Disclaimer

This project is for informational purposes only. You should not construe any
such information or other material as legal, tax, investment, financial, or
other advice. Nothing contained here constitutes a solicitation, recommendation,
endorsement, or offer by me or any third party service provider to buy or sell
any securities or other financial instruments in this or in any other
jurisdiction in which such solicitation or offer would be unlawful under the
securities laws of such jurisdiction.

If you plan to use real money, USE AT YOUR OWN RISK.

Under no circumstances will I be held responsible or liable in any way for any
claims, damages, losses, expenses, costs, or liabilities whatsoever, including,
without limitation, any direct or indirect damages for loss of profits.

---

# BTC Signal Engine (Standalone)

This repository now includes a standalone **BTC Signal Engine** that generates trade signals for FundedNext/prop environments. It runs on Windows as a Python script, uses Binance Spot **BTCUSDT** REST polling only, and emits a `signal.json` file plus optional Discord alerts. The engine **only evaluates closed candles** (5m/15m/1h). The latest closed candle is always `[-2]` from Binance REST klines (because `[-1]` may still be forming).

## Requirements

```shell
pip install -r requirements.txt
```

New dependencies used by the signal engine:
- `requests`
- `PyYAML`
- `pandas`
- `numpy`

## Files Produced

- `signal_engine.py` – main engine + backtest mode
- `config.yaml` – all parameters
- `signal.json` – latest output (atomic replace)
- `sample_signal.json` – example payload
- `discord_message_example.txt` – example Discord message
- `logs/` – daily rotated logs

## Run (Live Signal Mode)

```shell
python signal_engine.py --config config.yaml
```

The engine polls Binance REST every `poll_interval_sec`. It **only emits when the 5m closeTime changes** to prevent duplicate alerts.

## Backtest Mode

```shell
python signal_engine.py --config config.yaml --backtest
```

Backtest metrics (printed to logs):
- **precision**: ratio of profitable trades to total trades.
- **avg_R**: average R-multiple per trade (net of fee/slippage).
- **trade_count**: total trades.
- **DD hit count**: count of consecutive-loss or cumulative-loss threshold hits.

Backtest rules are configurable under `backtest` in `config.yaml`.

## Key Signal Logic Summary

- **Trade time filter (KST)**: 18:00–21:00 only. Outside this window -> HOLD with `hold_reason=outside_trade_time`.
- **ATR ratio filter (15m)**: `atr_ratio = ATR_now / ATR_20d_avg` (20d = 1920 15m candles).
  - ON: 0.8–1.3
  - OFF: <0.7 or >1.5 -> HOLD with `hold_reason=atr_ratio_off`
  - Insufficient history -> HOLD with `hold_reason=insufficient_history_15m`
- **ATR spike**: in last 30 minutes (2 candles), if `max(high-low) >= ATR_now * 1.8`, then HOLD with `hold_reason=atr_spike`.
- **Direction (1h)**:
  - LONG: close > EMA200 and EMA50 slope > 0
  - SHORT: close < EMA200 and EMA50 slope < 0
  - Otherwise FLAT
- **5m pullback entry**:
  - LONG candidate: prev close < EMA20 and current close > EMA20 (reclaim)
  - SHORT candidate: prev close > EMA20 and current close < EMA20
- **RSI filter** (block only):
  - LONG blocked if RSI >= 80
  - SHORT blocked if RSI <= 20
- **Risk**:
  - expected_rr fixed at 1.4
  - risk_pct = 0.4, reduced to 0.3 if `atr_ratio > 1.2` or `atr_spike` is true

## Timestamp Handling

- Binance timestamps are UTC ms.
- The engine converts them to **KST (Asia/Seoul)** using `zoneinfo`.
- `ts` and `expire_at` in `signal.json` are emitted in **KST ISO8601**.

## Failure Handling

- Any REST/network error produces a safe HOLD with `hold_reason=data_fetch_error` and logs the failure.
- Errors are also sent to Discord with a concise error summary.

## Example Output

See `sample_signal.json` and `discord_message_example.txt` in the repo root for examples.
