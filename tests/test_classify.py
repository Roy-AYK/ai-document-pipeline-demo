"""Unit tests for clean-export row classification."""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from main import classify_row  # noqa: E402


def test_ok_row() -> None:
    assert classify_row({"date": "2024-01-01", "total_amount": "10.5"}) == "ok"


def test_null_date() -> None:
    assert classify_row({"date": "", "total_amount": "10"}) == "null_date"


def test_whitespace_date_is_null() -> None:
    assert classify_row({"date": "  ", "total_amount": "10"}) == "null_date"


def test_null_amount() -> None:
    assert classify_row({"date": "2024-01-01", "total_amount": ""}) == "null_amount"


def test_whitespace_amount_is_null() -> None:
    assert classify_row({"date": "2024-01-01", "total_amount": "  "}) == "null_amount"


def test_status_error() -> None:
    assert classify_row({"status": "error", "date": "2024-01-01", "total_amount": "1"}) == "error"


def test_not_a_date() -> None:
    assert classify_row({"date": "not-a-date", "total_amount": "1"}) == "error"


def test_future_2099_date() -> None:
    assert classify_row({"date": "2099-01-01", "total_amount": "1"}) == "error"


def test_non_numeric_amount() -> None:
    assert classify_row({"date": "2024-01-01", "total_amount": "abc"}) == "error"


def test_integer_amount_ok() -> None:
    assert classify_row({"date": "2024-06-01", "total_amount": "100"}) == "ok"


def test_negative_amount_ok() -> None:
    assert classify_row({"date": "2024-06-01", "total_amount": "-3.2"}) == "ok"


def test_missing_keys_null_date() -> None:
    assert classify_row({}) == "null_date"
