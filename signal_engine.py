import argparse
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests
import yaml
from zoneinfo import ZoneInfo

BINANCE_BASE_URL = "https://api.binance.com"
KST = ZoneInfo("Asia/Seoul")


@dataclass
class EngineConfig:
    symbol_data: str
    symbol_signal: str
    intervals: Dict[str, str]
    poll_interval_sec: int
    request_timeout_sec: int
    max_retries: int
    backoff_base_sec: float
    backoff_max_sec: float
    history_limits: Dict[str, int]
    atr_period: int
    ema_periods: Dict[str, int]
    rsi_period: int
    atr_ratio_window_15m: int
    atr_ratio_on_range: Tuple[float, float]
    atr_ratio_off_thresholds: Tuple[float, float]
    atr_spike_mult: float
    atr_spike_lookback_bars: int
    trade_time_start: str
    trade_time_end: str
    expected_rr: float
    risk_pct_base: float
    risk_pct_reduced: float
    risk_reduce_atr_ratio: float
    ttl_sec: int
    signal_output_path: str
    hold_reason_required: bool
    discord_webhook_url: str
    backtest: Dict[str, Any]


def load_config(path: str) -> EngineConfig:
    with open(path, "r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    return EngineConfig(
        symbol_data=data["symbol_data"],
        symbol_signal=data["symbol_signal"],
        intervals=data["intervals"],
        poll_interval_sec=data["poll_interval_sec"],
        request_timeout_sec=data["request_timeout_sec"],
        max_retries=data["max_retries"],
        backoff_base_sec=data["backoff_base_sec"],
        backoff_max_sec=data["backoff_max_sec"],
        history_limits=data["history_limits"],
        atr_period=data["atr_period"],
        ema_periods=data["ema_periods"],
        rsi_period=data["rsi_period"],
        atr_ratio_window_15m=data["atr_ratio_window_15m"],
        atr_ratio_on_range=tuple(data["atr_ratio_on_range"]),
        atr_ratio_off_thresholds=tuple(data["atr_ratio_off_thresholds"]),
        atr_spike_mult=data["atr_spike_mult"],
        atr_spike_lookback_bars=data["atr_spike_lookback_bars"],
        trade_time_start=data["trade_time_start"],
        trade_time_end=data["trade_time_end"],
        expected_rr=data["expected_rr"],
        risk_pct_base=data["risk_pct_base"],
        risk_pct_reduced=data["risk_pct_reduced"],
        risk_reduce_atr_ratio=data["risk_reduce_atr_ratio"],
        ttl_sec=data["ttl_sec"],
        signal_output_path=data["signal_output_path"],
        hold_reason_required=data["hold_reason_required"],
        discord_webhook_url=data["discord_webhook_url"],
        backtest=data["backtest"],
    )


def setup_logger() -> logging.Logger:
    os.makedirs("logs", exist_ok=True)
    logger = logging.getLogger("signal_engine")
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")

    handler = TimedRotatingFileHandler(
        filename=os.path.join("logs", "signal_engine.log"),
        when="midnight",
        backupCount=14,
        encoding="utf-8",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)

    return logger


class BinanceRestClient:
    def __init__(self, config: EngineConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger

    def fetch_klines(self, symbol: str, interval: str, limit: int) -> pd.DataFrame:
        params = {"symbol": symbol, "interval": interval, "limit": min(limit, 1000)}
        klines: List[List[Any]] = []
        remaining = limit
        end_time = None

        while remaining > 0:
            params["limit"] = min(remaining, 1000)
            if end_time is not None:
                params["endTime"] = end_time
            data = self._request("/api/v3/klines", params)
            if not data:
                break
            klines = data + klines
            earliest_open_time = data[0][0]
            end_time = earliest_open_time - 1
            remaining -= len(data)
            if len(data) < params["limit"]:
                break

        df = pd.DataFrame(
            klines,
            columns=[
                "open_time",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "close_time",
                "quote_asset_volume",
                "trade_count",
                "taker_buy_base",
                "taker_buy_quote",
                "ignore",
            ],
        )
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = df[col].astype(float)
        df["open_time"] = df["open_time"].astype(int)
        df["close_time"] = df["close_time"].astype(int)
        return df

    def _request(self, path: str, params: Dict[str, Any]) -> List[Any]:
        url = f"{BINANCE_BASE_URL}{path}"
        for attempt in range(1, self.config.max_retries + 1):
            try:
                response = requests.get(url, params=params, timeout=self.config.request_timeout_sec)
                response.raise_for_status()
                return response.json()
            except Exception as exc:  # noqa: BLE001
                wait = min(self.config.backoff_base_sec * (2 ** (attempt - 1)), self.config.backoff_max_sec)
                self.logger.warning("Binance request failed (%s/%s): %s", attempt, self.config.max_retries, exc)
                if attempt == self.config.max_retries:
                    raise
                time.sleep(wait)
        return []


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def atr(df: pd.DataFrame, period: int) -> pd.Series:
    high = df["high"]
    low = df["low"]
    close = df["close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low).abs(), (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.rolling(window=period).mean()


def rsi(series: pd.Series, period: int) -> pd.Series:
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def to_kst_iso(timestamp_ms: int) -> str:
    dt = datetime.fromtimestamp(timestamp_ms / 1000, tz=ZoneInfo("UTC")).astimezone(KST)
    return dt.isoformat()


def parse_time_hhmm(value: str) -> Tuple[int, int]:
    hour, minute = value.split(":")
    return int(hour), int(minute)


def is_trade_time(close_time_ms: int, start: str, end: str) -> bool:
    dt = datetime.fromtimestamp(close_time_ms / 1000, tz=ZoneInfo("UTC")).astimezone(KST)
    start_h, start_m = parse_time_hhmm(start)
    end_h, end_m = parse_time_hhmm(end)
    start_dt = dt.replace(hour=start_h, minute=start_m, second=0, microsecond=0)
    end_dt = dt.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    return start_dt <= dt < end_dt


def atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    tmp_path = f"{path}.tmp"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def build_hold_reason(reasons: List[str]) -> str:
    return "|".join(sorted(set(reasons)))


def compute_atr_ratio(
    df_15m: pd.DataFrame,
    atr_period: int,
    window: int,
    off_thresholds: Tuple[float, float],
    on_range: Tuple[float, float],
) -> Tuple[Optional[float], Optional[bool], Optional[bool]]:
    df = df_15m.copy()
    df["atr"] = atr(df, atr_period)
    if len(df) < window + atr_period + 2:
        return None, None, None
    atr_now = df["atr"].iloc[-2]
    if pd.isna(atr_now):
        return None, None, None
    atr_avg = df["atr"].iloc[-(window + 1) : -1].mean()
    if pd.isna(atr_avg) or atr_avg == 0:
        return None, None, None
    ratio = float(atr_now / atr_avg)
    off_low, off_high = off_thresholds
    on_low, on_high = on_range
    is_on = on_low <= ratio <= on_high
    is_off = ratio < off_low or ratio > off_high
    return ratio, is_on, is_off


def compute_atr_spike(df_15m: pd.DataFrame, atr_period: int, mult: float, lookback: int) -> Optional[bool]:
    df = df_15m.copy()
    df["atr"] = atr(df, atr_period)
    if len(df) < atr_period + lookback + 1:
        return None
    atr_now = df["atr"].iloc[-2]
    if pd.isna(atr_now):
        return None
    ranges = (df["high"] - df["low"]).iloc[-(lookback + 1) : -1]
    return bool(ranges.max() >= atr_now * mult)


def compute_structure_1h(df_1h: pd.DataFrame) -> Optional[str]:
    if len(df_1h) < 4:
        return None
    close = df_1h["close"]
    c2, c3, c4 = close.iloc[-2], close.iloc[-3], close.iloc[-4]
    if c2 > c3 > c4:
        return "HH-HL"
    if c2 < c3 < c4:
        return "LH-LL"
    return "FLAT"


def evaluate_signal(
    config: EngineConfig,
    df_5m: pd.DataFrame,
    df_15m: pd.DataFrame,
    df_1h: pd.DataFrame,
) -> Tuple[Dict[str, Any], List[str]]:
    hold_reasons: List[str] = []

    if len(df_5m) < max(config.ema_periods.values()) + 3:
        hold_reasons.append("insufficient_history_5m")
    if len(df_1h) < max(config.ema_periods.values()) + 4:
        hold_reasons.append("insufficient_history_1h")

    atr_ratio, atr_on, atr_off = compute_atr_ratio(
        df_15m,
        config.atr_period,
        config.atr_ratio_window_15m,
        config.atr_ratio_off_thresholds,
        config.atr_ratio_on_range,
    )
    if atr_ratio is None:
        hold_reasons.append("insufficient_history_15m")
    atr_spike = compute_atr_spike(
        df_15m, config.atr_period, config.atr_spike_mult, config.atr_spike_lookback_bars
    )
    if atr_spike is None:
        hold_reasons.append("insufficient_history_15m")

    if atr_off:
        hold_reasons.append("atr_ratio_off")

    structure = compute_structure_1h(df_1h)
    if structure is None:
        hold_reasons.append("insufficient_history_1h")

    last_close_time = int(df_5m["close_time"].iloc[-2])
    trade_time = is_trade_time(last_close_time, config.trade_time_start, config.trade_time_end)
    if not trade_time:
        hold_reasons.append("outside_trade_time")

    df_5m = df_5m.copy()
    df_1h = df_1h.copy()
    df_5m["ema20"] = ema(df_5m["close"], config.ema_periods["ema20"])
    df_5m["rsi"] = rsi(df_5m["close"], config.rsi_period)
    df_1h["ema50"] = ema(df_1h["close"], config.ema_periods["ema50"])
    df_1h["ema200"] = ema(df_1h["close"], config.ema_periods["ema200"])

    side = "FLAT"
    action = "HOLD"
    entry_candidate = False

    if len(df_1h) >= 3:
        close_1h = df_1h["close"].iloc[-2]
        ema200_1h = df_1h["ema200"].iloc[-2]
        ema50_slope = df_1h["ema50"].iloc[-2] - df_1h["ema50"].iloc[-3]
        if close_1h > ema200_1h and ema50_slope > 0:
            side = "LONG"
        elif close_1h < ema200_1h and ema50_slope < 0:
            side = "SHORT"

    if len(df_5m) >= 3:
        prev_close = df_5m["close"].iloc[-3]
        curr_close = df_5m["close"].iloc[-2]
        prev_ema = df_5m["ema20"].iloc[-3]
        curr_ema = df_5m["ema20"].iloc[-2]
        curr_rsi = df_5m["rsi"].iloc[-2]
        if side == "LONG" and prev_close < prev_ema and curr_close > curr_ema:
            entry_candidate = True
            if curr_rsi >= 80:
                hold_reasons.append("rsi_block_long")
        if side == "SHORT" and prev_close > prev_ema and curr_close < curr_ema:
            entry_candidate = True
            if curr_rsi <= 20:
                hold_reasons.append("rsi_block_short")

    if atr_spike:
        hold_reasons.append("atr_spike")

    if trade_time and atr_on and not atr_spike and entry_candidate and side in {"LONG", "SHORT"}:
        if "rsi_block_long" not in hold_reasons and "rsi_block_short" not in hold_reasons:
            action = "BUY" if side == "LONG" else "SELL"

    risk_pct = config.risk_pct_base
    if (atr_ratio is not None and atr_ratio > config.risk_reduce_atr_ratio) or atr_spike:
        risk_pct = config.risk_pct_reduced

    payload = {
        "signal_id": str(uuid.uuid4()),
        "symbol": config.symbol_signal,
        "action": action,
        "side": side,
        "entry_candidate": entry_candidate,
        "atr_ratio_15m": None if atr_ratio is None else round(atr_ratio, 4),
        "atr_spike": bool(atr_spike) if atr_spike is not None else False,
        "structure_1h": structure or "UNKNOWN",
        "is_trade_time": trade_time,
        "expected_rr": config.expected_rr,
        "risk_pct": risk_pct,
    }

    return payload, hold_reasons


def build_signal_output(config: EngineConfig, payload: Dict[str, Any], hold_reasons: List[str]) -> Dict[str, Any]:
    now = datetime.now(tz=KST)
    expire_at = now + timedelta(seconds=config.ttl_sec)
    output = payload.copy()
    output["ts"] = now.isoformat()
    output["expire_at"] = expire_at.isoformat()
    output["ttl_remaining"] = config.ttl_sec
    hold_reason = build_hold_reason(hold_reasons)
    if output["action"] == "HOLD" or config.hold_reason_required:
        output["hold_reason"] = hold_reason
    return output


def send_discord_message(webhook_url: str, message: str, logger: logging.Logger) -> None:
    if not webhook_url:
        logger.info("Discord webhook not configured. Skipping message.")
        return
    try:
        response = requests.post(webhook_url, json={"content": message}, timeout=10)
        response.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        logger.error("Discord webhook failed: %s", exc)


def format_discord_message(payload: Dict[str, Any]) -> str:
    lines = [
        f"Action: {payload['action']}",
        f"Entry Candidate: {payload['entry_candidate']}",
        f"Side: {payload['side']} ({payload['structure_1h']})",
        f"ATR Ratio 15m: {payload['atr_ratio_15m']}",
        f"ATR Spike: {payload['atr_spike']}",
        f"Trade Time: {payload['is_trade_time']}",
        f"TTL Remaining: {payload['ttl_remaining']}s",
    ]
    hold_reason = payload.get("hold_reason")
    if hold_reason:
        lines.append(f"Hold Reason: {hold_reason}")
    return "\n".join(lines)


def format_error_message(error: Exception) -> str:
    return f"Signal Engine Error: {type(error).__name__} - {error}"


def run_engine(config: EngineConfig, logger: logging.Logger) -> None:
    client = BinanceRestClient(config, logger)
    last_emitted_close_time: Optional[int] = None

    while True:
        try:
            df_5m = client.fetch_klines(
                config.symbol_data, config.intervals["5m"], config.history_limits["5m"]
            )
            df_15m = client.fetch_klines(
                config.symbol_data, config.intervals["15m"], config.history_limits["15m"]
            )
            df_1h = client.fetch_klines(
                config.symbol_data, config.intervals["1h"], config.history_limits["1h"]
            )
            if len(df_5m) < 3:
                raise RuntimeError("Insufficient 5m data")

            close_time = int(df_5m["close_time"].iloc[-2])
            if last_emitted_close_time == close_time:
                time.sleep(config.poll_interval_sec)
                continue

            payload, hold_reasons = evaluate_signal(config, df_5m, df_15m, df_1h)
            output = build_signal_output(config, payload, hold_reasons)
            atomic_write_json(config.signal_output_path, output)

            discord_message = format_discord_message(output)
            send_discord_message(config.discord_webhook_url, discord_message, logger)

            logger.info("Signal emitted at %s", to_kst_iso(close_time))
            last_emitted_close_time = close_time
        except Exception as exc:  # noqa: BLE001
            hold_payload = {
                "signal_id": str(uuid.uuid4()),
                "symbol": config.symbol_signal,
                "action": "HOLD",
                "side": "FLAT",
                "entry_candidate": False,
                "atr_ratio_15m": None,
                "atr_spike": False,
                "structure_1h": "UNKNOWN",
                "is_trade_time": False,
                "expected_rr": config.expected_rr,
                "risk_pct": config.risk_pct_base,
            }
            output = build_signal_output(config, hold_payload, ["data_fetch_error"])
            atomic_write_json(config.signal_output_path, output)
            send_discord_message(config.discord_webhook_url, format_error_message(exc), logger)
            logger.exception("Signal engine error")
        time.sleep(config.poll_interval_sec)


def align_asof(base: pd.DataFrame, other: pd.DataFrame) -> pd.DataFrame:
    base_sorted = base.sort_values("close_time").copy()
    other_sorted = other.sort_values("close_time").copy()
    merged = pd.merge_asof(
        base_sorted,
        other_sorted,
        on="close_time",
        direction="backward",
        suffixes=("", "_other"),
    )
    return merged


def backtest(config: EngineConfig, logger: logging.Logger) -> None:
    client = BinanceRestClient(config, logger)
    df_5m = client.fetch_klines(config.symbol_data, config.intervals["5m"], config.backtest["history_limit_5m"])
    df_15m = client.fetch_klines(
        config.symbol_data, config.intervals["15m"], config.backtest["history_limit_15m"]
    )
    df_1h = client.fetch_klines(config.symbol_data, config.intervals["1h"], config.backtest["history_limit_1h"])

    df_5m["ema20"] = ema(df_5m["close"], config.ema_periods["ema20"])
    df_5m["rsi"] = rsi(df_5m["close"], config.rsi_period)
    df_5m["atr"] = atr(df_5m, config.atr_period)
    df_15m["atr"] = atr(df_15m, config.atr_period)
    df_1h["ema50"] = ema(df_1h["close"], config.ema_periods["ema50"])
    df_1h["ema200"] = ema(df_1h["close"], config.ema_periods["ema200"])

    df_5m_sorted = df_5m.sort_values("close_time")
    df_15m_sorted = df_15m.sort_values("close_time")
    df_1h_sorted = df_1h.sort_values("close_time")

    df_5m_sorted = align_asof(df_5m_sorted, df_15m_sorted[["close_time", "atr"]])
    df_5m_sorted = align_asof(df_5m_sorted, df_1h_sorted[["close_time", "ema50", "ema200", "close"]])
    df_5m_sorted.rename(columns={"close_other": "close_1h"}, inplace=True)

    trades: List[Dict[str, Any]] = []
    consec_losses = 0
    dd_hits = 0
    cumulative_r = 0.0

    for idx in range(3, len(df_5m_sorted) - config.backtest["max_hold_bars_5m"]):
        current = df_5m_sorted.iloc[: idx + 1]
        df_15m_sub = df_15m_sorted[df_15m_sorted["close_time"] <= current["close_time"].iloc[-1]]
        df_1h_sub = df_1h_sorted[df_1h_sorted["close_time"] <= current["close_time"].iloc[-1]]
        payload, hold_reasons = evaluate_signal(config, current, df_15m_sub, df_1h_sub)
        if payload["action"] == "HOLD":
            continue

        entry_idx = idx
        if config.backtest["entry_on"] == "next_open":
            entry_idx = idx + 1

        entry_row = df_5m_sorted.iloc[entry_idx]
        entry_price = entry_row["close"] if config.backtest["entry_on"] == "close" else entry_row["open"]
        atr_value = entry_row["atr"]
        if pd.isna(atr_value):
            continue
        sl_distance = atr_value * config.backtest["sl_atr_mult"]
        if sl_distance == 0:
            continue
        tp_distance = sl_distance * config.expected_rr
        side = payload["side"]
        if side == "LONG":
            sl = entry_price - sl_distance
            tp = entry_price + tp_distance
        else:
            sl = entry_price + sl_distance
            tp = entry_price - tp_distance

        exit_price = None
        exit_reason = "time_exit"
        for forward in range(entry_idx + 1, entry_idx + 1 + config.backtest["max_hold_bars_5m"]):
            candle = df_5m_sorted.iloc[forward]
            if side == "LONG":
                hit_sl = candle["low"] <= sl
                hit_tp = candle["high"] >= tp
            else:
                hit_sl = candle["high"] >= sl
                hit_tp = candle["low"] <= tp

            if hit_sl and hit_tp:
                hit_tp = False
            if hit_sl:
                exit_price = sl
                exit_reason = "stop"
                break
            if hit_tp:
                exit_price = tp
                exit_reason = "target"
                break

        if exit_price is None:
            exit_price = df_5m_sorted.iloc[entry_idx + config.backtest["max_hold_bars_5m"]]["close"]

        gross_r = (exit_price - entry_price) / sl_distance
        if side == "SHORT":
            gross_r = (entry_price - exit_price) / sl_distance

        fee = config.backtest["fee_pct"]
        slip = config.backtest["slippage_pct"]
        net_r = gross_r - fee - slip

        trades.append(
            {
                "entry_time": entry_row["close_time"],
                "side": side,
                "r": net_r,
                "exit_reason": exit_reason,
            }
        )

        if net_r > 0:
            consec_losses = 0
        else:
            consec_losses += 1
            cumulative_r += net_r

        if consec_losses >= config.backtest["dd_consecutive_loss_limit"]:
            dd_hits += 1
            consec_losses = 0
        if cumulative_r <= -abs(config.backtest["dd_cumulative_loss_limit_r"]):
            dd_hits += 1
            cumulative_r = 0.0

    if trades:
        precision = sum(1 for t in trades if t["r"] > 0) / len(trades)
        avg_r = float(np.mean([t["r"] for t in trades]))
    else:
        precision = 0.0
        avg_r = 0.0

    logger.info("Backtest results:")
    logger.info("Precision: %.4f", precision)
    logger.info("Avg R: %.4f", avg_r)
    logger.info("Trade count: %d", len(trades))
    logger.info("DD hit count: %d", dd_hits)


def main() -> None:
    parser = argparse.ArgumentParser(description="BTC Signal Engine")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--backtest", action="store_true")
    args = parser.parse_args()

    logger = setup_logger()
    config = load_config(args.config)

    if args.backtest:
        backtest(config, logger)
    else:
        run_engine(config, logger)


if __name__ == "__main__":
    main()
