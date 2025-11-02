#!/usr/bin/env python3
"""
Credit Card Statement PDF Parser (Windowed Extraction Version)
==============================================================

✅ Handles real-world Indian credit card statements (HDFC, ICICI, SBI, Axis, Kotak, IDFC FIRST)
✅ Extracts:
    - Issuer name
    - Card last 4 digits
    - Card variant (MoneyBack, Amazon Pay, etc.)
    - Statement Period (start → end)
    - Payment Due Date
    - Total & Minimum Amount Due
    - Transactions (date, description, amount)
"""

from __future__ import annotations
import re
import json
import pdfplumber
from dateutil import parser as dateparser
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Optional

# =====================================================
# Helper Regex Patterns
# =====================================================
MONEY = r"(?:₹|INR|Rs\.?|Rs)?\s*\(?\s*[+-]?\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?\s*\)?\s*(?:CR|Dr)?"
DATE_DMY = r"\b(?:\d{1,2}[/-](?:\d{1,2}|[A-Za-z]{3})[/-]\d{2,4})\b"

# =====================================================
# Data Classes
# =====================================================
@dataclass
class Transaction:
    date: Optional[str]
    description: str
    amount: Optional[float]
    currency: str = "INR"


@dataclass
class Statement:
    issuer_name: str
    card_last4: Optional[str]
    card_variant: Optional[str]
    statement_period_start: Optional[str]
    statement_period_end: Optional[str]
    payment_due_date: Optional[str]
    total_amount_due: Optional[float]
    minimum_amount_due: Optional[float]
    statement_date: Optional[str]
    account_holder: Optional[str]
    transactions: List[Transaction]
    source_file: str


# =====================================================
# Utility Functions
# =====================================================
def _parse_date(s: str | None) -> Optional[str]:
    if not s:
        return None
    try:
        return dateparser.parse(s, dayfirst=True).date().isoformat()
    except Exception:
        return None


def _clean_money(val: str | None) -> Optional[float]:
    if not val:
        return None
    s = (
        val.replace("₹", "")
        .replace("INR", "")
        .replace("Rs.", "")
        .replace("Rs", "")
        .replace(",", "")
        .strip()
    )
    negative = "(" in s or s.endswith("CR")
    s = re.sub(r"[^\d.]", "", s)
    try:
        num = float(s)
        if negative:
            num = -abs(num)
        return num
    except Exception:
        return None


def _first_match(text: str, patterns) -> Optional[re.Match]:
    for p in patterns:
        m = p.search(text)
        if m:
            return m
    return None


# =====================================================
# Extractor
# =====================================================
ISSUER_KEYWORDS = {
    "HDFC Bank": ["HDFC", "MoneyBack"],
    "ICICI Bank": ["ICICI", "Amazon Pay"],
    "SBI Card": ["SBI", "State Bank"],
    "Axis Bank": ["Axis"],
    "Kotak Mahindra Bank": ["Kotak"],
    "IDFC FIRST Bank": ["IDFC"],
}


def detect_issuer(text: str) -> str:
    for name, kws in ISSUER_KEYWORDS.items():
        for k in kws:
            if re.search(k, text, re.I):
                return name
    return "Unknown"


def parse_pdf(path: str) -> Statement:
    file_path = Path(path)
    with pdfplumber.open(file_path) as pdf:
        pages_text = [p.extract_text() or "" for p in pdf.pages]
    fulltext = "\n".join(pages_text)
    issuer = detect_issuer(fulltext)

    # =====================================================
    # Header extraction (windowed, resilient)
    # =====================================================
    def _find_after(text: str, label_pat: re.Pattern, value_pat: re.Pattern, window: int = 120):
        m = label_pat.search(text)
        if not m:
            return None
        start = m.end()
        chunk = text[start:start + window]
        vm = value_pat.search(chunk)
        return vm.group(1) if vm else None

    # label patterns (many variants)
    period_labels = [
        re.compile(r"(?:Statement|Billing)\s*Period\s*:?[\s-]*", re.I),
        re.compile(r"For\s+the\s+period\s*:?[\s-]*", re.I),
        re.compile(r"\bPeriod\s*:?[\s-]*", re.I),
    ]
    due_labels = [
        re.compile(r"Payment\s*Due\s*Date\s*:?[\s-]*", re.I),
        re.compile(r"\bDue\s*Date\s*:?[\s-]*", re.I),
        re.compile(r"Payment\s*Due\s*:?[\s-]*", re.I),
    ]
    total_labels = [
        re.compile(r"Total\s*(?:Amount\s*)?Due\s*:?[\s-]*", re.I),
        re.compile(r"Total\s*Dues?\s*:?[\s-]*", re.I),
        re.compile(r"Total\s*Outstanding\s*:?[\s-]*", re.I),
    ]
    min_labels = [
        re.compile(r"Minimum\s*(?:Amount\s*)?Due\s*:?[\s-]*", re.I),
        re.compile(r"Min(?:imum)?\s*Due\s*:?[\s-]*", re.I),
    ]
    stmtdate_labels = [
        re.compile(r"Statement\s*Date\s*:?[\s-]*", re.I),
        re.compile(r"Date\s*of\s*Statement\s*:?[\s-]*", re.I),
    ]

    date_val_re = re.compile(r"(%s)" % DATE_DMY, re.I)
    money_val_re = re.compile(r"(%s)" % MONEY, re.I)

    # period needs two dates: scan twice from the label line
    s_start = s_end = None
    for lab in period_labels:
        m = lab.search(fulltext)
        if m:
            tail = fulltext[m.end(): m.end() + 200]
            m1 = date_val_re.search(tail)
            if m1:
                s_start = _parse_date(m1.group(1))
                tail2 = tail[m1.end(): m1.end() + 120]
                m2 = date_val_re.search(tail2)
                if m2:
                    s_end = _parse_date(m2.group(1))
            break

    due_date = None
    for lab in due_labels:
        v = _find_after(fulltext, lab, date_val_re, window=120)
        if v:
            due_date = _parse_date(v)
            break

    total_due = None
    for lab in total_labels:
        v = _find_after(fulltext, lab, money_val_re, window=120)
        if v:
            total_due = _clean_money(v)
            break

    minimum_amount_due = None
    for lab in min_labels:
        v = _find_after(fulltext, lab, money_val_re, window=120)
        if v:
            minimum_amount_due = _clean_money(v)
            break

    statement_date = None
    for lab in stmtdate_labels:
        v = _find_after(fulltext, lab, date_val_re, window=120)
        if v:
            statement_date = _parse_date(v)
            break

    # last4 & variant (keep logic)
    last4_patterns = [
        re.compile(r"(?:\*{4}|X{2,}|x{2,}|XXXX)[\s-]*(\d{4})"),
        re.compile(r"\bCard\s*No\.?.*?(\d{4})\b", re.I),
    ]
    card_last4 = None
    for p in last4_patterns:
        mm = p.search(fulltext)
        if mm:
            card_last4 = mm.group(1)
            break

    variant_patterns = [
        re.compile(r"Amazon\s*Pay", re.I),
        re.compile(r"MoneyBack", re.I),
        re.compile(r"Platinum|Signature|Select|Millennia|Flipkart", re.I),
    ]
    card_variant = None
    for p in variant_patterns:
        vm = p.search(fulltext)
        if vm:
            card_variant = vm.group(0)
            break

    # =====================================================
    # Transactions extraction
    # =====================================================
    txns = []
    line_pat = re.compile(
        rf"^(?P<date>{DATE_DMY})\s+(?P<desc>.+?)\s+(?P<amt>{MONEY})\s*$",
        re.M,
    )
    for m in line_pat.finditer(fulltext):
        txns.append(
            Transaction(
                date=_parse_date(m.group("date")),
                description=m.group("desc").strip(),
                amount=_clean_money(m.group("amt")),
            )
        )

    # =====================================================
    # Return structured data
    # =====================================================
    return Statement(
        issuer_name=issuer,
        card_last4=card_last4,
        card_variant=card_variant,
        statement_period_start=s_start,
        statement_period_end=s_end,
        payment_due_date=due_date,
        total_amount_due=total_due,
        minimum_amount_due=minimum_amount_due,
        statement_date=statement_date,
        account_holder=None,
        transactions=txns,
        source_file=str(file_path),
    )


# =====================================================
# CLI Runner (for terminal testing)
# =====================================================
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Parse credit card statements into JSON/CSV")
    parser.add_argument("pdf_path", help="Path to PDF or folder of PDFs")
    parser.add_argument("--out-json", help="Path to JSONL output")
    args = parser.parse_args()

    p = Path(args.pdf_path)
    results = []
    if p.is_dir():
        for pdf in p.glob("*.pdf"):
            results.append(parse_pdf(str(pdf)))
    else:
        results.append(parse_pdf(str(p)))

    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8") as f:
            for r in results:
                f.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")

    print(f"Parsed {len(results)} file(s)")
