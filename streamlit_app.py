import streamlit as st
import pandas as pd
import json
import io
from pathlib import Path
from cc_statement_parser import parse_pdf

st.set_page_config(page_title="Credit Card Statement Parser", layout="wide")
st.title("📄 Credit Card Statement Parser")
st.caption("Select a PDF or upload one to extract data fields and transactions.")

DATA_DIR = Path("data/samples")
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Sidebar for file input
st.sidebar.header("Choose or Upload a Statement")
pdf_files = sorted([p for p in DATA_DIR.glob("*.pdf")])
file_names = ["— (none) —"] + [p.name for p in pdf_files]
choice = st.sidebar.selectbox("Pick from folder:", file_names)
uploaded = st.sidebar.file_uploader("Or upload a PDF", type=["pdf"])

run = st.sidebar.button("🔍 Parse PDF")

pdf_path = None
if uploaded:
    temp = Path("uploaded.pdf")
    temp.write_bytes(uploaded.read())
    pdf_path = temp
elif choice != "— (none) —":
    pdf_path = DATA_DIR / choice

if run:
    if not pdf_path:
        st.warning("Select or upload a PDF first.")
    else:
        with st.spinner("Parsing..."):
            statement = parse_pdf(str(pdf_path))
        st.success("Parsing complete ✅")

        # Header info
        st.subheader("Summary Fields")
        st.json({
            "Issuer": statement.issuer_name,
            "Card Last 4": statement.card_last4,
            "Statement Period": f"{statement.statement_period_start} → {statement.statement_period_end}",
            "Payment Due Date": statement.payment_due_date,
            "Total Due": statement.total_amount_due,
            "Minimum Due": statement.minimum_amount_due,
        })

        # Transactions
        st.subheader("Transactions")
        if statement.transactions:
            df = pd.DataFrame([t.__dict__ for t in statement.transactions])
            st.dataframe(df, use_container_width=True)
            csv_buf = io.StringIO()
            df.to_csv(csv_buf, index=False)
            st.download_button("⬇️ Download CSV", data=csv_buf.getvalue(), file_name="transactions.csv")
        else:
            st.info("No transactions found in this PDF.")
