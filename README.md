# BizMind AI
Local inventory and sales assistant. Python 3.11 or 3.12 recommended.

Windows PowerShell, from this folder:
```
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```
Open the local URL shown. Add products with opening stock, record sales, restock and view dashboard. Data is stored in bizmind.db in the working directory; back up regularly. Use one local operator. Do not publish without authentication and security review. No returns, editing, import, or multi-user support yet. Restocking updates current unit cost to latest cost, not weighted average; profit excludes expenses. Forecast needs 28 days of complete daily sales history per product; zero-sale days assumed zero. MAE is daily units on last 7 days; lower is better. Suggested order covers 7-day forecast less current stock, without lead time or safety stock. Test with demo data in a separate copy before entering real records. Month 1: week 1 products and DB, week 2 sales/dashboard, week 3 forecast, week 4 testing and report. Test: add 10 units, sell 3, verify 7, restock 2, verify 9, reject sale of 10. Back up database with app closed. Future: CSV import, returns, weighted costs, supplier lead times, secure deployment.
