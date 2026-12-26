import math
import sqlite3
from datetime import date, timedelta
import pandas as pd
import streamlit as st
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

st.set_page_config(page_title='BizMind AI', layout='wide')
DB = 'bizmind.db'

def connect():
    c = sqlite3.connect(DB)
    c.execute('PRAGMA foreign_keys=ON')
    return c

with connect() as c:
    c.executescript('''
    CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        cost REAL NOT NULL,
        price REAL NOT NULL,
        stock INTEGER NOT NULL CHECK(stock>=0)
    );
    CREATE TABLE IF NOT EXISTS sales(
        id INTEGER PRIMARY KEY,
        product_id INTEGER REFERENCES products(id),
        day TEXT NOT NULL,
        qty INTEGER NOT NULL,
        revenue REAL NOT NULL,
        cost REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS restocks(
        id INTEGER PRIMARY KEY,
        product_id INTEGER REFERENCES products(id),
        qty INTEGER NOT NULL,
        day TEXT NOT NULL
    );
    ''')

st.title('BizMind AI')
st.caption('Inventory, sales and demand planning')
page = st.sidebar.radio('Menu', ['Dashboard', 'Products', 'Record sale', 'Restock', 'Forecast', 'CSV Import', 'Export'])

with connect() as c:
    products = pd.read_sql_query('SELECT * FROM products ORDER BY id', c)
    sales = pd.read_sql_query('SELECT s.*, p.name FROM sales s JOIN products p ON p.id=s.product_id ORDER BY day', c)

if page == 'Products':
    with st.form('add'):
        name = st.text_input('Product name (include size / design)')
        cost = st.number_input('Unit purchase cost (₹)', min_value=0.0)
        price = st.number_input('Unit selling price (₹)', min_value=0.0)
        stock = st.number_input('Opening stock', min_value=0, step=1)
        if st.form_submit_button('Save product'):
            if not name.strip():
                st.error('Enter a name')
            else:
                with connect() as c:
                    c.execute('INSERT INTO products(name,cost,price,stock) VALUES(?,?,?,?)', (name.strip(), cost, price, stock))
                st.success('Product saved')
                st.rerun()
    st.dataframe(products)

elif page in ['Record sale', 'Restock']:
    if products.empty:
        st.info('Add a product first.')
        st.stop()
    names = {int(r.id): f'{r.id} - {r.name} (stock {r.stock})' for r in products.itertuples()}
    pid = st.selectbox('Product', list(names), format_func=lambda x: names[x])
    p = products[products.id == pid].iloc[0]
    with st.form('transaction'):
        qty = st.number_input('Quantity', min_value=1, step=1)
        day = st.date_input('Date', value=date.today(), max_value=date.today())
        if page == 'Record sale':
            price = st.number_input('Actual unit selling price (₹)', min_value=0.0, value=float(p.price))
        else:
            cost = st.number_input('New unit purchase cost (₹)', min_value=0.0, value=float(p.cost))
        if st.form_submit_button('Save'):
            if page == 'Record sale' and qty > p.stock:
                st.error('Not enough stock')
            else:
                with connect() as c:
                    if page == 'Record sale':
                        cur = c.execute('UPDATE products SET stock=stock-? WHERE id=? AND stock>=?', (qty, pid, qty))
                        if cur.rowcount != 1:
                            raise ValueError('Insufficient stock')
                        c.execute('INSERT INTO sales(product_id,day,qty,revenue,cost) VALUES(?,?,?,?,?)',
                                  (pid, str(day), qty, qty * price, qty * float(p.cost)))
                    else:
                        # Current cost becomes latest purchase cost; historical sales keep their recorded cost.
                        c.execute('UPDATE products SET stock=stock+?,cost=? WHERE id=?', (qty, cost, pid))
                        c.execute('INSERT INTO restocks(product_id,qty,day) VALUES(?,?,?)', (pid, qty, str(day)))
                st.success('Saved')
                st.rerun()

elif page == 'Dashboard':
    a, b, d = st.columns(3)
    a.metric('Units in stock', int(products.stock.sum()) if not products.empty else 0)
    b.metric('Total sales', f'₹{sales.revenue.sum():,.0f}' if not sales.empty else '₹0')
    d.metric('Gross profit estimate', f'₹{(sales.revenue - sales.cost).sum():,.0f}' if not sales.empty else '₹0')
    st.subheader('Current stock')
    st.dataframe(products)
    if not sales.empty:
        st.subheader('Daily revenue')
        st.line_chart(sales.groupby('day').revenue.sum())
        st.subheader('Units sold by product')
        st.bar_chart(sales.groupby('name').qty.sum())
    st.caption('Gross profit excludes shipping, fees, tax and other expenses.')

elif page == 'Forecast':
    st.write('Next 7 days: simple per-product linear trend, compared with a last-7-days baseline. Missing dates are treated as zero sales; record all sales for the period.')
    rows = []
    for p in products.itertuples():
        s = sales[sales.product_id == p.id]
        if s.empty:
            continue
        s = s.copy()
        s['day'] = pd.to_datetime(s.day)
        end = pd.Timestamp(date.today())
        start = s.day.min()
        idx = pd.date_range(start, end)
        if len(idx) < 28:
            continue
        y = s.groupby('day').qty.sum().reindex(idx, fill_value=0).to_numpy()
        x = pd.DataFrame({'day': range(len(y))})
        split = len(y) - 7
        m = LinearRegression().fit(x.iloc[:split], y[:split])
        pred = m.predict(x.iloc[split:]).clip(min=0)
        mae = mean_absolute_error(y[split:], pred)
        baseline = mean_absolute_error(y[split:], [float(y[split-7:split].mean())] * 7)
        m.fit(x, y)
        future = pd.DataFrame({'day': range(len(y), len(y) + 7)})
        forecast = math.ceil(m.predict(future).clip(min=0).sum())
        rows.append({
            'Product': p.name,
            'Stock': p.stock,
            'Forecast 7d': forecast,
            'Suggested order': max(0, forecast - p.stock),
            'ML MAE': round(mae, 2),
            'Baseline MAE': round(baseline, 2)
        })
    if rows:
        out = pd.DataFrame(rows)
        st.dataframe(out)
        st.download_button('Download forecast', out.to_csv(index=False), 'forecast.csv', 'text/csv')
    else:
        st.info('Need at least 28 days since first recorded sale for a product. No forecast yet.')
    st.caption('Planning estimate only. Check stockouts, seasonality, delivery time and missing records before ordering.')

elif page == 'CSV Import':
    st.subheader('Import sales from CSV')
    st.write('Upload a CSV file with product_id, day, qty and unit_price.')

    template = pd.DataFrame([{
        'product_id': 1,
        'day': str(date.today()),
        'qty': 1,
        'unit_price': 699
    }])

    st.download_button(
        'Download sample CSV',
        template.to_csv(index=False),
        'sample_sales.csv',
        'text/csv'
    )

    uploaded = st.file_uploader('Choose sales CSV', type=['csv'])
    if uploaded is not None:
        try:
            preview = pd.read_csv(uploaded)
            st.dataframe(preview)
            required = {'product_id', 'day', 'qty', 'unit_price'}
            if not required.issubset(preview.columns):
                st.error(f'CSV ma aa columns hovi joie: {", ".join(required)}')
            elif st.button('Import CSV to Database'):
                imported = 0
                skipped = 0
                with connect() as c:
                    for row in preview.itertuples(index=False):
                        pid = int(row.product_id)
                        qty = int(row.qty)
                        unit_price = float(row.unit_price)
                        day = str(row.day)
                        p_row = c.execute('SELECT cost, stock FROM products WHERE id=?', (pid,)).fetchone()
                        if p_row is None or p_row[1] < qty or qty <= 0:
                            skipped += 1
                            continue
                        cost_val = float(p_row[0])
                        c.execute('UPDATE products SET stock=stock-? WHERE id=?', (qty, pid))
                        c.execute('INSERT INTO sales(product_id,day,qty,revenue,cost) VALUES(?,?,?,?,?)',
                                  (pid, day, qty, qty * unit_price, qty * cost_val))
                        imported += 1
                st.success(f'{imported} sales import thai gaya! (Skipped: {skipped})')
                st.rerun()
        except Exception as e:
            st.error(f'CSV could not be read: {e}')

elif page == 'Export':
    for name, df in [('products', products), ('sales', sales)]:
        st.download_button('Export ' + name, df.to_csv(index=False), name + '.csv', 'text/csv')