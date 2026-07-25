#!/usr/bin/env python3
"""Generate benchmark Q&A split by difficulty for the BCTC long-format corpus.

Outputs (relative to repo root):
    mock_data/benchmark/starter/questions.json  + answers.json  (~20 q)
    mock_data/benchmark/hard/questions.json     + answers.json  (~10 q)
    mock_data/benchmark/complex/questions.json  + answers.json  (~10 q)
    mock_data/benchmark/all/questions.json      + answers.json  (union)

Difficulty guide:
  starter  – single file, single metric, direct lookup
  hard     – ratio, YoY delta, growth rate, single-company multi-step
  complex  – cross-company ranking/aggregation, multi-year multi-file

Run:
    python mock_data/_scripts/gen_benchmark.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).parent.parent.parent
DATA_DIR = REPO_ROOT / "mock_data" / "data"
BENCHMARK = REPO_ROOT / "mock_data" / "benchmark"


# ── helpers ─────────────────────────────────────────────────────────────────

def load(ticker: str, year: int) -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / f"{ticker}_{year}_bctc.csv")


def stmt(ticker: str, year: int, s: str) -> pd.DataFrame:
    return load(ticker, year).query(f"statement == '{s}'")


def get(df: pd.DataFrame, item: str) -> float:
    rows = df[df["line_item"] == item]
    if rows.empty:
        raise ValueError(f"line_item not found: {item!r}")
    return float(rows["value"].iloc[0])


def doc_id(ticker: str, stmt_code: str, year: int) -> str:
    return f"{ticker}_{stmt_code}_{year}"


def cp(ticker: str, year: int) -> str:
    return f"data/{ticker}_{year}_bctc.csv"


def _read(ticker: str, year: int, s: str, item: str, prefix: str = "") -> str:
    """One-liner pandas query string for a single metric lookup."""
    p = prefix or cp(ticker, year)
    return (
        f"df=pd.read_csv('{p}'); "
        f"result=float(df[(df['statement']=='{s}')&(df['line_item']=='{item}')]['value'].values[0])"
    )


def make(qid, question, answer, docs, path, pandas_query, note="") -> tuple[dict, dict]:
    q = {"id": qid, "question": question}
    a = {
        "id": qid, "question": question,
        "answer": answer, "relevant_docs": docs, "relevant_tables": docs,
        "pandas_query": pandas_query, "csv_path": path,
    }
    if note:
        a["note"] = note
    return q, a


# ── STARTER (single file, single metric) ────────────────────────────────────

def build_starter() -> tuple[list[dict], list[dict]]:
    qs, ans = [], []

    def add(*args, **kw):
        q, a = make(*args, **kw)
        qs.append(q); ans.append(a)

    # Doanh thu thuần – 4 non-bank companies × 2 years
    for i, (ticker, year, name) in enumerate([
        ("VNM", 2024, "Vinamilk"), ("VNM", 2023, "Vinamilk"),
        ("FPT", 2024, "FPT"),     ("FPT", 2023, "FPT"),
        ("HPG", 2024, "Hoà Phát"),("HPG", 2023, "Hoà Phát"),
        ("MWG", 2024, "MWG"),     ("MWG", 2023, "MWG"),
    ], start=1):
        v = get(stmt(ticker, year, "KQKD"), "Doanh thu thuần")
        add(i, f"Doanh thu thuần của {name} ({ticker}) năm {year} là bao nhiêu VNĐ?",
            v, [doc_id(ticker, "kqkd", year)], cp(ticker, year),
            _read(ticker, year, "KQKD", "Doanh thu thuần"))

    # Lợi nhuận gộp – 4 companies 2024
    for i, (ticker, year, name) in enumerate([
        ("VNM", 2024, "Vinamilk"), ("FPT", 2024, "FPT"),
        ("HPG", 2024, "Hoà Phát"), ("MWG", 2024, "MWG"),
    ], start=9):
        v = get(stmt(ticker, year, "KQKD"), "Lợi nhuận gộp")
        add(i, f"Lợi nhuận gộp của {name} ({ticker}) năm {year} là bao nhiêu VNĐ?",
            v, [doc_id(ticker, "kqkd", year)], cp(ticker, year),
            _read(ticker, year, "KQKD", "Lợi nhuận gộp"))

    # Tổng tài sản – 4 companies 2024
    for i, (ticker, year, name) in enumerate([
        ("VNM", 2024, "Vinamilk"), ("FPT", 2024, "FPT"),
        ("HPG", 2024, "Hoà Phát"), ("MWG", 2024, "MWG"),
    ], start=13):
        v = get(stmt(ticker, year, "CDKT"), "TỔNG CỘNG TÀI SẢN")
        add(i, f"Tổng tài sản của {name} ({ticker}) năm {year} là bao nhiêu VNĐ?",
            v, [doc_id(ticker, "cdkt", year)], cp(ticker, year),
            _read(ticker, year, "CDKT", "TỔNG CỘNG TÀI SẢN"))

    # Tiền và tương đương tiền – 4 companies 2024
    for i, (ticker, year, name) in enumerate([
        ("VNM", 2024, "Vinamilk"), ("FPT", 2024, "FPT"),
        ("HPG", 2024, "Hoà Phát"), ("MWG", 2024, "MWG"),
    ], start=17):
        v = get(stmt(ticker, year, "CDKT"), "Tiền và tương đương tiền")
        add(i, f"Tiền và tương đương tiền của {name} ({ticker}) cuối năm {year} là bao nhiêu VNĐ?",
            v, [doc_id(ticker, "cdkt", year)], cp(ticker, year),
            _read(ticker, year, "CDKT", "Tiền và tương đương tiền"))

    # VCB bank-specific metrics (2 questions)
    vcb_ni = get(stmt("VCB", 2024, "KQKD"), "Thu nhập lãi thuần")
    add(21, "Thu nhập lãi thuần của Vietcombank (VCB) năm 2024 là bao nhiêu VNĐ?",
        vcb_ni, [doc_id("VCB", "kqkd", 2024)], cp("VCB", 2024),
        _read("VCB", 2024, "KQKD", "Thu nhập lãi thuần"))

    vcb_pat = get(stmt("VCB", 2024, "KQKD"), "Lợi nhuận sau thuế")
    add(22, "Lợi nhuận sau thuế của Vietcombank (VCB) năm 2024 là bao nhiêu VNĐ?",
        vcb_pat, [doc_id("VCB", "kqkd", 2024)], cp("VCB", 2024),
        _read("VCB", 2024, "KQKD", "Lợi nhuận sau thuế"))

    return qs, ans


# ── HARD (ratio, YoY delta, growth rate, single-company multi-step) ──────────

def build_hard() -> tuple[list[dict], list[dict]]:
    qs, ans = [], []

    def add(*args, **kw):
        q, a = make(*args, **kw)
        qs.append(q); ans.append(a)

    # YoY doanh thu thuần delta
    for i, (ticker, y1, y2, name) in enumerate([
        ("VNM", 2024, 2023, "Vinamilk"),
        ("FPT", 2024, 2023, "FPT"),
        ("HPG", 2024, 2023, "Hoà Phát"),
    ], start=101):
        v1 = get(stmt(ticker, y1, "KQKD"), "Doanh thu thuần")
        v2 = get(stmt(ticker, y2, "KQKD"), "Doanh thu thuần")
        delta = v1 - v2
        add(i,
            f"Doanh thu thuần của {name} ({ticker}) năm {y1} tăng hay giảm so với năm {y2}? Chênh lệch bao nhiêu VNĐ? (dương = tăng, âm = giảm)",
            delta,
            [doc_id(ticker, "kqkd", y1), doc_id(ticker, "kqkd", y2)],
            cp(ticker, y1),
            f"import pandas as pd; "
            f"v1=float(pd.read_csv('{cp(ticker,y1)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0]); "
            f"v2=float(pd.read_csv('{cp(ticker,y2)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0]); "
            f"result=v1-v2",
            "Dương = tăng, âm = giảm")

    # Gross margin ratio
    for i, (ticker, year, name) in enumerate([
        ("VNM", 2024, "Vinamilk"),
        ("FPT", 2024, "FPT"),
        ("MWG", 2024, "MWG"),
    ], start=104):
        rev = get(stmt(ticker, year, "KQKD"), "Doanh thu thuần")
        gp  = get(stmt(ticker, year, "KQKD"), "Lợi nhuận gộp")
        ratio = round(gp / rev, 4)
        add(i,
            f"Tỷ lệ lợi nhuận gộp (gross margin) của {name} ({ticker}) năm {year} là bao nhiêu? (kết quả dạng thập phân, làm tròn 4 chữ số)",
            ratio,
            [doc_id(ticker, "kqkd", year)], cp(ticker, year),
            f"import pandas as pd; df=pd.read_csv('{cp(ticker,year)}'); kq=df[df['statement']=='KQKD']; "
            f"rev=float(kq[kq['line_item']=='Doanh thu thuần']['value'].values[0]); "
            f"gp=float(kq[kq['line_item']=='Lợi nhuận gộp']['value'].values[0]); "
            f"result=round(gp/rev,4)",
            "0-1 scale, not percentage")

    # 4-year growth rate (2022→2025)
    for i, (ticker, name) in enumerate([("FPT", "FPT"), ("HPG", "Hoà Phát"), ("MWG", "MWG")], start=107):
        v_s = get(stmt(ticker, 2022, "KQKD"), "Doanh thu thuần")
        v_e = get(stmt(ticker, 2025, "KQKD"), "Doanh thu thuần")
        growth = round((v_e - v_s) / v_s, 4)
        add(i,
            f"Doanh thu thuần của {name} ({ticker}) tăng trưởng bao nhiêu từ năm 2022 đến 2025? (kết quả dạng thập phân, làm tròn 4 chữ số)",
            growth,
            [doc_id(ticker, "kqkd", 2022), doc_id(ticker, "kqkd", 2025)],
            cp(ticker, 2025),
            f"import pandas as pd; "
            f"s=float(pd.read_csv('{cp(ticker,2022)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0]); "
            f"e=float(pd.read_csv('{cp(ticker,2025)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0]); "
            f"result=round((e-s)/s,4)",
            "0-1 scale growth rate")

    return qs, ans


# ── COMPLEX (cross-company, multi-year aggregation, ranking) ─────────────────

def build_complex() -> tuple[list[dict], list[dict]]:
    qs, ans = [], []
    T4 = ["VNM", "FPT", "HPG", "MWG"]
    N4 = {"VNM": "Vinamilk", "FPT": "FPT", "HPG": "Hoà Phát", "MWG": "MWG"}

    def add(*args, **kw):
        q, a = make(*args, **kw)
        qs.append(q); ans.append(a)

    def rev(t, y): return get(stmt(t, y, "KQKD"), "Doanh thu thuần")
    def asset(t, y): return get(stmt(t, y, "CDKT"), "TỔNG CỘNG TÀI SẢN")

    # Max/min doanh thu across 4 companies
    revs_2024 = {t: rev(t, 2024) for t in T4}
    add(201,
        "Trong 4 công ty VNM, FPT, HPG, MWG — công ty nào có doanh thu thuần cao nhất năm 2024? Giá trị là bao nhiêu VNĐ?",
        max(revs_2024.values()),
        [doc_id(t, "kqkd", 2024) for t in T4], cp("HPG", 2024),
        "import pandas as pd; "
        + "; ".join(f"r{t}=float(pd.read_csv('{cp(t,2024)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0])" for t in T4)
        + "; result=max(rVNM,rFPT,rHPG,rMWG)",
        f"Cao nhất: {max(revs_2024,key=revs_2024.get)}")

    revs_2023 = {t: rev(t, 2023) for t in T4}
    add(202,
        "Trong 4 công ty VNM, FPT, HPG, MWG — công ty nào có doanh thu thuần thấp nhất năm 2023? Giá trị là bao nhiêu VNĐ?",
        min(revs_2023.values()),
        [doc_id(t, "kqkd", 2023) for t in T4], cp("VNM", 2023),
        "import pandas as pd; "
        + "; ".join(f"r{t}=float(pd.read_csv('{cp(t,2023)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0])" for t in T4)
        + "; result=min(rVNM,rFPT,rHPG,rMWG)",
        f"Thấp nhất: {min(revs_2023,key=revs_2023.get)}")

    # 4-year sum
    vnm_sum = sum(rev("VNM", y) for y in range(2022, 2026))
    add(203,
        "Tổng doanh thu thuần của Vinamilk (VNM) trong 4 năm 2022–2025 là bao nhiêu VNĐ?",
        vnm_sum,
        [doc_id("VNM", "kqkd", y) for y in range(2022, 2026)], cp("VNM", 2024),
        "import pandas as pd; "
        + "; ".join(f"r{y}=float(pd.read_csv('{cp('VNM',y)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0])" for y in range(2022,2026))
        + "; result=r2022+r2023+r2024+r2025")

    fpt_asset_sum = sum(asset("FPT", y) for y in range(2022, 2026))
    add(204,
        "Tổng tài sản của FPT qua 4 năm 2022–2025 cộng lại là bao nhiêu VNĐ?",
        fpt_asset_sum,
        [doc_id("FPT", "cdkt", y) for y in range(2022, 2026)], cp("FPT", 2024),
        "import pandas as pd; "
        + "; ".join(f"a{y}=float(pd.read_csv('{cp('FPT',y)}').query(\"statement=='CDKT'\").query(\"line_item=='TỔNG CỘNG TÀI SẢN'\")['value'].values[0])" for y in range(2022,2026))
        + "; result=a2022+a2023+a2024+a2025")

    # Average across years
    vnm_avg = round(sum(rev("VNM", y) for y in range(2022, 2026)) / 4, 2)
    add(205,
        "Doanh thu thuần trung bình mỗi năm của Vinamilk (VNM) trong giai đoạn 2022–2025 là bao nhiêu VNĐ?",
        vnm_avg,
        [doc_id("VNM", "kqkd", y) for y in range(2022, 2026)], cp("VNM", 2024),
        "import pandas as pd; "
        + "; ".join(f"r{y}=float(pd.read_csv('{cp('VNM',y)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0])" for y in range(2022,2026))
        + "; result=round((r2022+r2023+r2024+r2025)/4,2)")

    # Sum Lợi nhuận gộp all 4 companies 2024
    gp_sum_2024 = sum(get(stmt(t, 2024, "KQKD"), "Lợi nhuận gộp") for t in T4)
    add(206,
        "Tổng lợi nhuận gộp của 4 công ty VNM, FPT, HPG, MWG cộng lại năm 2024 là bao nhiêu VNĐ?",
        gp_sum_2024,
        [doc_id(t, "kqkd", 2024) for t in T4], cp("HPG", 2024),
        "import pandas as pd; "
        + "; ".join(f"g{t}=float(pd.read_csv('{cp(t,2024)}').query(\"statement=='KQKD'\").query(\"line_item=='Lợi nhuận gộp'\")['value'].values[0])" for t in T4)
        + "; result=gVNM+gFPT+gHPG+gMWG")

    # HPG best year for revenue
    hpg_revs = {y: rev("HPG", y) for y in range(2022, 2026)}
    best_y = max(hpg_revs, key=hpg_revs.get)
    add(207,
        "Trong các năm 2022–2025, Hoà Phát (HPG) đạt doanh thu thuần cao nhất vào năm nào? Giá trị đó là bao nhiêu VNĐ?",
        hpg_revs[best_y],
        [doc_id("HPG", "kqkd", y) for y in range(2022, 2026)], cp("HPG", best_y),
        "import pandas as pd; "
        + "; ".join(f"r{y}=float(pd.read_csv('{cp('HPG',y)}').query(\"statement=='KQKD'\").query(\"line_item=='Doanh thu thuần'\")['value'].values[0])" for y in range(2022,2026))
        + "; result=max(r2022,r2023,r2024,r2025)",
        f"Năm cao nhất: {best_y}")

    # Min total assets across 4 companies 2024
    assets_2024 = {t: asset(t, 2024) for t in T4}
    add(208,
        "Trong 4 công ty VNM, FPT, HPG, MWG — công ty nào có tổng tài sản nhỏ nhất năm 2024? Giá trị là bao nhiêu VNĐ?",
        min(assets_2024.values()),
        [doc_id(t, "cdkt", 2024) for t in T4], cp("VNM", 2024),
        "import pandas as pd; "
        + "; ".join(f"a{t}=float(pd.read_csv('{cp(t,2024)}').query(\"statement=='CDKT'\").query(\"line_item=='TỔNG CỘNG TÀI SẢN'\")['value'].values[0])" for t in T4)
        + "; result=min(aVNM,aFPT,aHPG,aMWG)",
        f"Nhỏ nhất: {min(assets_2024,key=assets_2024.get)}")

    # VNM total assets change 2022→2025
    a22 = asset("VNM", 2022); a25 = asset("VNM", 2025)
    add(209,
        "Tổng tài sản của Vinamilk (VNM) thay đổi bao nhiêu VNĐ từ năm 2022 đến năm 2025? (dương = tăng, âm = giảm)",
        a25 - a22,
        [doc_id("VNM", "cdkt", 2022), doc_id("VNM", "cdkt", 2025)], cp("VNM", 2025),
        f"import pandas as pd; "
        f"a22=float(pd.read_csv('{cp('VNM',2022)}').query(\"statement=='CDKT'\").query(\"line_item=='TỔNG CỘNG TÀI SẢN'\")['value'].values[0]); "
        f"a25=float(pd.read_csv('{cp('VNM',2025)}').query(\"statement=='CDKT'\").query(\"line_item=='TỔNG CỘNG TÀI SẢN'\")['value'].values[0]); "
        f"result=a25-a22")

    # Cross-sector: VCB lợi nhuận vs FPT 2024
    vcb_pat = get(stmt("VCB", 2024, "KQKD"), "Lợi nhuận sau thuế")
    fpt_gp  = get(stmt("FPT", 2024, "KQKD"), "Lợi nhuận gộp")
    add(210,
        "Lợi nhuận sau thuế của Vietcombank (VCB) năm 2024 lớn hơn hay nhỏ hơn lợi nhuận gộp của FPT cùng năm? Chênh lệch là bao nhiêu VNĐ? (dương = VCB lớn hơn)",
        vcb_pat - fpt_gp,
        [doc_id("VCB", "kqkd", 2024), doc_id("FPT", "kqkd", 2024)],
        cp("VCB", 2024),
        f"import pandas as pd; "
        f"vcb=float(pd.read_csv('{cp('VCB',2024)}').query(\"statement=='KQKD'\").query(\"line_item=='Lợi nhuận sau thuế'\")['value'].values[0]); "
        f"fpt=float(pd.read_csv('{cp('FPT',2024)}').query(\"statement=='KQKD'\").query(\"line_item=='Lợi nhuận gộp'\")['value'].values[0]); "
        f"result=vcb-fpt")

    return qs, ans


# ── writer ───────────────────────────────────────────────────────────────────

def write(out_dir: Path, qs: list[dict], ans: list[dict]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "questions.json").write_text(json.dumps(qs, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "answers.json").write_text(json.dumps(ans, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    starter_q, starter_a = build_starter()
    hard_q,    hard_a    = build_hard()
    complex_q, complex_a = build_complex()

    all_q = starter_q + hard_q + complex_q
    all_a = starter_a + hard_a + complex_a

    write(BENCHMARK / "starter", starter_q, starter_a)
    write(BENCHMARK / "hard",    hard_q,    hard_a)
    write(BENCHMARK / "complex", complex_q, complex_a)
    write(BENCHMARK / "all",     all_q,     all_a)

    print(f"starter : {len(starter_q)} questions")
    print(f"hard    : {len(hard_q)} questions")
    print(f"complex : {len(complex_q)} questions")
    print(f"all     : {len(all_q)} questions")
    for d in ("starter", "hard", "complex", "all"):
        print(f"  → mock_data/benchmark/{d}/")


if __name__ == "__main__":
    sys.path.insert(0, str(REPO_ROOT / "src"))
    main()
