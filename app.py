"""Rule-based stock recommender for the Nairobi Securities Exchange (NSE)."""
import pandas as pd
import streamlit as st

st.set_page_config(page_title="NSE Stock Recommender", page_icon="📈", layout="wide")

DEFAULT_CSV = "data/nse_stocks.csv"
REQUIRED = [
    "ticker", "name", "sector", "price_kes", "pe_ratio", "dividend_yield",
    "profit_warning", "roe", "debt_to_equity", "pb_ratio", "eps_growth",
    "avg_daily_value_mn",
]
FINANCIAL_SECTORS = {"Banking", "Insurance", "Investment"}


@st.cache_data
def load_default() -> pd.DataFrame:
    return pd.read_csv(DEFAULT_CSV)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        st.error(f"Your file is missing columns: {', '.join(missing)}")
        st.stop()
    num = ["price_kes", "pe_ratio", "dividend_yield", "roe", "debt_to_equity",
           "pb_ratio", "eps_growth", "avg_daily_value_mn"]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["profit_warning"] = df["profit_warning"].astype(str).str.strip().str.lower().isin(
        ["yes", "y", "true", "1"]
    )
    return df


# ------------------------------------------------------------------ sidebar
st.sidebar.header("⚙️ Your rules")

st.sidebar.subheader("Value")
max_pe = st.sidebar.number_input("Max P/E ratio", 0.0, 100.0, 10.0, 0.5)
require_pos_pe = st.sidebar.checkbox("P/E must be positive (profitable)", True)
max_pb = st.sidebar.number_input("Max P/B ratio", 0.0, 20.0, 1.5, 0.1)

st.sidebar.subheader("Income")
min_div = st.sidebar.number_input("Min dividend yield (%)", 0.0, 50.0, 3.0, 0.5)

st.sidebar.subheader("Quality & safety")
no_warning = st.sidebar.checkbox("No profit warning", True)
min_roe = st.sidebar.number_input("Min ROE (%)", -50.0, 100.0, 10.0, 1.0)
max_de = st.sidebar.number_input("Max debt-to-equity", 0.0, 20.0, 1.5, 0.1)
skip_de_financials = st.sidebar.checkbox(
    "Ignore debt-to-equity for banks/insurers", True,
    help="Leverage is structural for financial firms, so this rule is skipped for them.",
)
use_growth = st.sidebar.checkbox(
    "Use EPS growth rule", False,
    help="Growth is implied by trailing vs forward P/E, so it is missing for stocks without analyst forecasts.",
)
min_growth = st.sidebar.number_input("Min EPS growth (%)", -100.0, 200.0, 0.0, 1.0)

st.sidebar.subheader("Tradability")
min_liq = st.sidebar.number_input("Min avg daily traded value (KES mn)", 0.0, 1000.0, 1.0, 0.5)

st.sidebar.subheader("Matching mode")
mode = st.sidebar.radio("Recommend stocks that pass…", ["All rules (strict)", "Most rules (flexible)"])
min_pass_pct = 100
if mode.startswith("Most"):
    min_pass_pct = st.sidebar.slider("Minimum % of rules passed", 50, 100, 80, 5)

# --------------------------------------------------------------------- data
st.title("📈 NSE Stock Recommender")
st.caption("Rule-based screener for Nairobi Securities Exchange stocks. Set your rules on the left.")

upload = st.file_uploader("Optional: upload your own data (CSV with the same columns)", type="csv")
df = clean(pd.read_csv(upload) if upload else load_default())

if "source" in df.columns and (df["source"].astype(str).str.upper() == "SAMPLE").any():
    st.warning(
        "⚠️ You are looking at **placeholder data** (all zeros). Replace `data/nse_stocks.csv` "
        "with real figures from NSE, company results or your broker, or upload a CSV above."
    )

sectors = sorted(df["sector"].dropna().unique())
chosen = st.sidebar.multiselect("Sectors", sectors, default=sectors)
df = df[df["sector"].isin(chosen)].reset_index(drop=True)

# -------------------------------------------------------------------- rules
checks = pd.DataFrame(index=df.index)
pe_ok = df["pe_ratio"] < max_pe
if require_pos_pe:
    pe_ok &= df["pe_ratio"] > 0
checks[f"P/E < {max_pe:g}"] = pe_ok
checks[f"P/B ≤ {max_pb:g}"] = df["pb_ratio"] <= max_pb
checks[f"Dividend > {min_div:g}%"] = df["dividend_yield"] > min_div
if no_warning:
    checks["No profit warning"] = ~df["profit_warning"]
checks[f"ROE ≥ {min_roe:g}%"] = df["roe"] >= min_roe
de_ok = df["debt_to_equity"] <= max_de
if skip_de_financials:
    de_ok |= df["sector"].isin(FINANCIAL_SECTORS)
checks[f"D/E ≤ {max_de:g}"] = de_ok
if use_growth:
    checks[f"EPS growth ≥ {min_growth:g}%"] = df["eps_growth"] >= min_growth
checks[f"Liquidity ≥ {min_liq:g}mn"] = df["avg_daily_value_mn"] >= min_liq
checks = checks.fillna(False)  # missing data counts as a fail

df["rules_passed"] = checks.sum(axis=1)
df["score_pct"] = (df["rules_passed"] / checks.shape[1] * 100).round(0)
df["failed_rules"] = checks.apply(lambda r: ", ".join(c for c in checks.columns if not r[c]), axis=1)
df["recommended"] = df["score_pct"] >= min_pass_pct

# ------------------------------------------------------------------ results
rec = df[df["recommended"]].sort_values(["score_pct", "dividend_yield"], ascending=False)
near = df[~df["recommended"]].sort_values("score_pct", ascending=False)

c1, c2, c3 = st.columns(3)
c1.metric("Stocks screened", len(df))
c2.metric("Recommended", len(rec))
c3.metric("Rules applied", checks.shape[1])

cols = ["ticker", "name", "sector", "price_kes", "pe_ratio", "pb_ratio", "dividend_yield",
        "roe", "debt_to_equity", "eps_growth", "score_pct"]
cfg = {
    "price_kes": st.column_config.NumberColumn("Price (KES)", format="%.2f"),
    "pe_ratio": st.column_config.NumberColumn("P/E", format="%.1f"),
    "pb_ratio": st.column_config.NumberColumn("P/B", format="%.2f"),
    "dividend_yield": st.column_config.NumberColumn("Div yield %", format="%.1f"),
    "roe": st.column_config.NumberColumn("ROE %", format="%.1f"),
    "debt_to_equity": st.column_config.NumberColumn("D/E", format="%.2f"),
    "eps_growth": st.column_config.NumberColumn("EPS growth %", format="%.1f"),
    "score_pct": st.column_config.ProgressColumn("Rule score", min_value=0, max_value=100, format="%d%%"),
}

st.subheader("✅ Recommended stocks")
if rec.empty:
    st.info("No stock meets all your rules. Try the flexible mode or loosen a threshold.")
else:
    st.dataframe(rec[cols], column_config=cfg, hide_index=True, use_container_width=True)
    st.download_button("Download recommendations (CSV)", rec[cols].to_csv(index=False),
                       "nse_recommendations.csv", "text/csv")
    st.bar_chart(rec.set_index("ticker")["dividend_yield"], y_label="Dividend yield %")

st.subheader("🔍 Near misses & why they failed")
st.dataframe(
    near[["ticker", "name", "score_pct", "failed_rules"]].head(15),
    column_config={
        "score_pct": cfg["score_pct"],
        "failed_rules": st.column_config.TextColumn("Failed rules", width="large"),
    },
    hide_index=True, use_container_width=True,
)

with st.expander("How the rules work"):
    st.markdown(
        "- Each stock is tested against every rule; missing data counts as a **fail**.\n"
        "- **Strict** mode recommends only stocks passing all rules. **Flexible** mode lets you set a minimum % of rules passed.\n"
        "- Debt-to-equity can be skipped for banks and insurers, where high leverage is normal.\n"
        "- Rank order: rule score, then dividend yield."
    )
st.caption("Educational tool, not financial advice. Verify figures before investing.")
