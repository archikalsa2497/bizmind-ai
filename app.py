import bcrypt
import math
import sqlite3
from datetime import date, timedelta
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

st.set_page_config(
    page_title='BizMind AI | Multi-User Inventory & Forecasting',
    page_icon='📊',
    layout='wide',
    initial_sidebar_state='expanded'
)

USERS_DB = 'bizmind_users.db'

# --- Industry-Standard bcrypt Password Hashing ---
def hash_pwd(p: str) -> str:
    return bcrypt.hashpw(p.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_pwd(p: str, hashed: str) -> bool:
    return bcrypt.checkpw(p.encode('utf-8'), hashed.encode('utf-8'))

def connect_users():
    return sqlite3.connect(USERS_DB)

def init_users():
    with connect_users() as c:
        c.execute('''
            CREATE TABLE IF NOT EXISTS users(
                username TEXT PRIMARY KEY,
                password TEXT NOT NULL,
                business_name TEXT DEFAULT 'My Business',
                role TEXT DEFAULT 'owner',
                owner_username TEXT,
                recovery_pin TEXT
            )
        ''')

def get_user_db(owner_username: str) -> str:
    safe = ''.join(ch for ch in owner_username.lower() if ch.isalnum() or ch == '_')
    return f'bizmind_{safe}.db'

init_users()

# --- Session State ---
for k, v in [('user', None), ('business', 'My Business'), ('role', 'owner'), ('workspace', None)]:
    if k not in st.session_state:
        st.session_state[k] = v

# --- Auth Portal (Login / Sign Up / Reset Password) ---
if st.session_state.user is None:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown('## 🔐 BizMind AI — Secure Portal')
        st.caption('Role-Based Multi-User Access (Owner / Staff) with bcrypt Encryption')
        t_login, t_signup, t_reset = st.tabs(['🔑 Login', '✨ Create Account', '🔄 Reset Password'])

        with t_login:
            with st.form('login_form'):
                u = st.text_input('Username').strip().lower()
                p = st.text_input('Password', type='password')
                if st.form_submit_button('Login', use_container_width=True):
                    with connect_users() as c:
                        row = c.execute(
                            'SELECT password, business_name, role, owner_username FROM users WHERE username=?',
                            (u,)
                        ).fetchone()
                    if row and verify_pwd(p, row[0]):
                        st.session_state.user = u
                        st.session_state.business = row[1]
                        st.session_state.role = row[2]
                        st.session_state.workspace = row[3] or u
                        st.rerun()
                    else:
                        st.error('Invalid username or password.')

        with t_signup:
            with st.form('signup_form'):
                new_u = st.text_input('Username (letters/numbers only)').strip().lower()
                role = st.selectbox('Account Role', ['owner', 'staff'])
                b_name = st.text_input('Business Name (for Owner)', value='My Business')
                owner_ref = st.text_input('Owner Username (Required only if Role = staff)').strip().lower()
                new_p = st.text_input('Password (min 4 chars)', type='password')
                rec_pin = st.text_input('4-Digit Recovery PIN (for password reset)', max_chars=6)
                if st.form_submit_button('Create Account', use_container_width=True):
                    if len(new_u) < 3 or not new_u.replace('_', '').isalnum():
                        st.error('Username min 3 letters/numbers no rakho.')
                    elif len(new_p) < 4:
                        st.error('Password min 4 characters no rakho.')
                    elif not rec_pin.strip():
                        st.error('Password reset mate Recovery PIN jaruri che.')
                    elif role == 'staff' and not owner_ref:
                        st.error('Staff account mate Owner username nakhvo jaruri che.')
                    else:
                        with connect_users() as c:
                            if role == 'staff':
                                ow = c.execute(
                                    'SELECT business_name FROM users WHERE username=? AND role="owner"',
                                    (owner_ref,)
                                ).fetchone()
                                if not ow:
                                    st.error('Aa Owner username nathi malyu.')
                                    st.stop()
                                b_name = ow[0]
                                ws = owner_ref
                            else:
                                ws = new_u
                            try:
                                c.execute(
                                    'INSERT INTO users(username, password, business_name, role, owner_username, recovery_pin) VALUES(?,?,?,?,?,?)',
                                    (new_u, hash_pwd(new_p), b_name.strip(), role, ws, hash_pwd(rec_pin.strip()))
                                )
                                st.success(f'{role.title()} account ready! Have Login tab mathi login karo.')
                            except sqlite3.IntegrityError:
                                st.error('Aa username already lidhelu che.')

        with t_reset:
            with st.form('reset_form'):
                ru = st.text_input('Your Username').strip().lower()
                rpin = st.text_input('Your Recovery PIN', type='password')
                rpwd = st.text_input('New Password', type='password')
                if st.form_submit_button('Update Password', use_container_width=True):
                    with connect_users() as c:
                        row = c.execute('SELECT recovery_pin FROM users WHERE username=?', (ru,)).fetchone()
                        if row and verify_pwd(rpin.strip(), row[0]):
                            c.execute('UPDATE users SET password=? WHERE username=?', (hash_pwd(rpwd), ru))
                            st.success('Password updated! Have navo password vapri ne login karo.')
                        else:
                            st.error('Username athva Recovery PIN khoto che.')
    st.stop()

# --- Role-Isolated Workspace DB ---
DB = get_user_db(st.session_state.workspace)
def connect():
    c = sqlite3.connect(DB)
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init_db():
    with connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT DEFAULT 'General',
            cost REAL NOT NULL,
            price REAL NOT NULL,
            stock INTEGER NOT NULL CHECK(stock>=0),
            reorder_level INTEGER DEFAULT 10
        );
        CREATE TABLE IF NOT EXISTS sales(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
            day TEXT NOT NULL,
            qty INTEGER NOT NULL,
            revenue REAL NOT NULL,
            cost REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS restocks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
            qty INTEGER NOT NULL,
            day TEXT NOT NULL
        );
        ''')

def load_demo_data():
    sample_products = [
        ('Kundan Necklace Set', 'Necklace', 350.0, 699.0, 42, 15),
        ('Oxidised Jhumka Earrings', 'Earrings', 90.0, 249.0, 8, 12),
        ('Pearl Bridal Choker', 'Bridal', 520.0, 1199.0, 24, 10),
        ('Gold Plated Bangles (Set of 4)', 'Bangles', 180.0, 449.0, 6, 15),
        ('Rose Gold Pendant Chain', 'Pendant', 140.0, 349.0, 35, 10),
    ]
    with connect() as c:
        c.execute('DELETE FROM sales')
        c.execute('DELETE FROM restocks')
        c.execute('DELETE FROM products')
        pids = []
        for name, cat, cost, price, stock, r_lvl in sample_products:
            cur = c.execute(
                'INSERT INTO products(name,category,cost,price,stock,reorder_level) VALUES(?,?,?,?,?,?)',
                (name, cat, cost, price, stock, r_lvl)
            )
            pids.append((cur.lastrowid, cost, price))
        today = date.today()
        pattern = [1, 2, 1, 3, 2, 3, 4, 3, 2, 2, 1, 3, 4, 2]
        for i in range(30, 0, -1):
            d = str(today - timedelta(days=i))
            for idx, (pid, cost, price) in enumerate(pids):
                qty = pattern[(i + idx) % len(pattern)]
                c.execute(
                    'INSERT INTO sales(product_id,day,qty,revenue,cost) VALUES(?,?,?,?,?)',
                    (pid, d, qty, qty * price, qty * cost)
                )

def generate_ai_summary(products_df, sales_df):
    if products_df.empty or sales_df.empty:
        return "AI Insights mate pehla products ane sales data add karo (athva 'Load 30-Day Sample Data' dabavo)."
    low_stock = products_df[products_df['stock'] <= products_df['reorder_level']]
    top_prod = sales_df.groupby('name')['qty'].sum().idxmax()
    top_rev = sales_df.groupby('name')['revenue'].sum().max()
    total_rev = sales_df['revenue'].sum()
    total_profit = (sales_df['revenue'] - sales_df['cost']).sum()
    margin = (total_profit / total_rev * 100) if total_rev > 0 else 0

    insights = [
        f"**Top Performer:** *{top_prod}* tamaro best-selling product che (revenue ₹{top_rev:,.0f}).",
        f"**Profit Margin:** Haal no overall gross margin **{margin:.1f}%** che (Total Gross Profit: ₹{total_profit:,.0f})."
    ]
    if not low_stock.empty:
        names = ', '.join(low_stock['name'].tolist())
        insights.append(f"**Restock Alert:** *{names}* no stock reorder level karta ochho che — stockout bachavva turant order karo.")
    else:
        insights.append("**Inventory Health:** Badha products no stock safe level upar che.")
    return "\n\n".join(f"- {i}" for i in insights)

init_db()

# --- Role-Based Sidebar ---
st.sidebar.title(f'📊 {st.session_state.business}')
st.sidebar.caption(f'User: `{st.session_state.user}` | Role: **{st.session_state.role.upper()}**')

if st.session_state.role == 'owner':
    nav_options = ['Dashboard', 'Products', 'Record Sale', 'Restock', 'ML Forecast', 'CSV Import', 'Export & Backup']
else:
    nav_options = ['Record Sale', 'Restock']

page = st.sidebar.radio('Navigation', nav_options)

st.sidebar.divider()
if st.session_state.role == 'owner':
    if st.sidebar.button('🚀 Load 30-Day Sample Data', use_container_width=True):
        load_demo_data()
        st.sidebar.success('30-day realistic data loaded!')
        st.rerun()

if st.sidebar.button('🔒 Logout', use_container_width=True):
    st.session_state.user = None
    st.rerun()

with connect() as c:
    products = pd.read_sql_query('SELECT * FROM products ORDER BY id', c)
    sales = pd.read_sql_query(
        'SELECT s.*, p.name, p.category FROM sales s JOIN products p ON p.id=s.product_id ORDER BY day',
        c
    )

# --- 1. Dashboard ---
if page == 'Dashboard':
    st.title(f'📊 {st.session_state.business} — Dashboard')
    st.caption('Real-time inventory tracking, sales analytics & automated business insights')

    if products.empty:
        st.info('Haji koi data nathi. Left sidebar ma **"Load 30-Day Sample Data"** par click kari ne live dashboard & ML forecast juo!')
        st.stop()

    total_stock = int(products['stock'].sum())
    total_rev = float(sales['revenue'].sum()) if not sales.empty else 0.0
    total_profit = float((sales['revenue'] - sales['cost']).sum()) if not sales.empty else 0.0
    margin = (total_profit / total_rev * 100) if total_rev > 0 else 0.0
    low_stock_df = products[products['stock'] <= products['reorder_level']]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric('Units in Stock', f'{total_stock:,}')
    k2.metric('Total Revenue', f'₹{total_rev:,.0f}')
    k3.metric('Gross Profit', f'₹{total_profit:,.0f}', f'{margin:.1f}% margin')
    k4.metric('Low Stock Alerts', len(low_stock_df))

    if not low_stock_df.empty:
        st.error('⚠️ **Low Stock Alert:** ' + ', '.join(
            f"{r.name} ({r.stock} left)" for r in low_stock_df.itertuples()
        ))

    with st.expander('🤖 AI Business Insights (Automated Summary)', expanded=True):
        st.markdown(generate_ai_summary(products, sales))

    if not sales.empty:
        c1, c2 = st.columns(2)
        with c1:
            daily_df = sales.groupby('day', as_index=False)['revenue'].sum()
            fig1 = px.area(daily_df, x='day', y='revenue', title='Daily Revenue Trend (₹)', markers=True)
            fig1.update_layout(xaxis_title='Date', yaxis_title='Revenue (₹)', hovermode='x unified')
            st.plotly_chart(fig1, use_container_width=True)
        with c2:
            prod_df = sales.groupby('name', as_index=False)['qty'].sum().sort_values('qty', ascending=False)
            fig2 = px.bar(prod_df, x='name', y='qty', title='Units Sold by Product', color='qty', color_continuous_scale='Blues')
            fig2.update_layout(xaxis_title='Product', yaxis_title='Units Sold')
            st.plotly_chart(fig2, use_container_width=True)

    st.subheader('Current Inventory Snapshot')
    st.dataframe(products, use_container_width=True, hide_index=True)

# --- 2. Products ---
elif page == 'Products':
    st.title('📦 Product Catalog Management')
    t1, t2 = st.tabs(['➕ Add New Product', '✏️ Update / Delete Product'])

    with t1:
        with st.form('add_product'):
            c1, c2 = st.columns(2)
            name = c1.text_input('Product Name (e.g., Kundan Necklace Set)')
            cat = c2.selectbox('Category', ['Necklace', 'Earrings', 'Bridal', 'Bangles', 'Pendant', 'Electronics', 'Clothing', 'General'])
            c3, c4, c5, c6 = st.columns(4)
            cost = c3.number_input('Unit Cost (₹)', min_value=0.0, step=10.0)
            price = c4.number_input('Selling Price (₹)', min_value=0.0, step=10.0)
            stock = c5.number_input('Opening Stock', min_value=0, step=1)
            r_lvl = c6.number_input('Reorder Alert Level', min_value=1, value=10, step=1)
            if st.form_submit_button('Save Product'):
                if not name.strip():
                    st.error('Product name enter karo.')
                else:
                    with connect() as c:
                        c.execute(
                            'INSERT INTO products(name,category,cost,price,stock,reorder_level) VALUES(?,?,?,?,?,?)',
                            (name.strip(), cat, cost, price, stock, r_lvl)
                        )
                    st.success(f'"{name.strip()}" added successfully!')
                    st.rerun()

    with t2:
        if products.empty:
            st.info('Pehla koi product add karo.')
        else:
            p_map = {int(r.id): f'{r.id} - {r.name}' for r in products.itertuples()}
            sel_id = st.selectbox('Select Product', list(p_map), format_func=lambda x: p_map[x])
            sel = products[products.id == sel_id].iloc[0]
            with st.form('edit_product'):
                new_name = st.text_input('Product Name', value=sel['name'])
                c1, c2, c3, c4 = st.columns(4)
                new_cost = c1.number_input('Cost (₹)', min_value=0.0, value=float(sel['cost']))
                new_price = c2.number_input('Price (₹)', min_value=0.0, value=float(sel['price']))
                new_stock = c3.number_input('Stock', min_value=0, value=int(sel['stock']), step=1)
                new_rlvl = c4.number_input('Reorder Level', min_value=1, value=int(sel['reorder_level']), step=1)
                b1, b2 = st.columns(2)
                if b1.form_submit_button('Update Product'):
                    with connect() as c:
                        c.execute(
                            'UPDATE products SET name=?, cost=?, price=?, stock=?, reorder_level=? WHERE id=?',
                            (new_name.strip(), new_cost, new_price, new_stock, new_rlvl, sel_id)
                        )
                    st.success('Product updated!')
                    st.rerun()
                if b2.form_submit_button('Delete Product'):
                    with connect() as c:
                        c.execute('DELETE FROM products WHERE id=?', (sel_id,))
                    st.warning('Product deleted!')
                    st.rerun()

    st.dataframe(products, use_container_width=True, hide_index=True)

# --- 3. Record Sale / Restock ---
elif page in ['Record Sale', 'Restock']:
    st.title(f'{"🛒" if page == "Record Sale" else "📥"} {page}')
    if products.empty:
        st.info('Pehla Products page ma koi product add karo.')
        st.stop()

    names = {int(r.id): f'{r.id} - {r.name} (Stock: {r.stock})' for r in products.itertuples()}
    pid = st.selectbox('Select Product', list(names), format_func=lambda x: names[x])
    p = products[products.id == pid].iloc[0]

    with st.form('tx_form'):
        c1, c2, c3 = st.columns(3)
        qty = c1.number_input('Quantity', min_value=1, step=1)
        day = c2.date_input('Date', value=date.today(), max_value=date.today())
        if page == 'Record Sale':
            unit_price = c3.number_input('Actual Selling Price (₹)', min_value=0.0, value=float(p.price))
        else:
            unit_cost = c3.number_input('New Purchase Cost (₹)', min_value=0.0, value=float(p.cost))

        if st.form_submit_button(f'Save {page}'):
            if page == 'Record Sale' and qty > p.stock:
                st.error(f'Not enough stock! Available: {p.stock}')
            else:
                with connect() as c:
                    if page == 'Record Sale':
                        c.execute('UPDATE products SET stock=stock-? WHERE id=?', (qty, pid))
                        c.execute(
                            'INSERT INTO sales(product_id,day,qty,revenue,cost) VALUES(?,?,?,?,?)',
                            (pid, str(day), qty, qty * unit_price, qty * float(p.cost))
                        )
                    else:
                        c.execute('UPDATE products SET stock=stock+?, cost=? WHERE id=?', (qty, unit_cost, pid))
                        c.execute(
                            'INSERT INTO restocks(product_id,qty,day) VALUES(?,?,?)',
                            (pid, qty, str(day))
                        )
                st.success(f'{page} recorded successfully!')
                st.rerun()

# --- 4. ML Forecast ---
elif page == 'ML Forecast':
    st.title('🔮 7-Day ML Demand Forecasting')
    st.write('Per-product **Linear Regression** model compared against a **7-day rolling average baseline** using Mean Absolute Error (MAE).')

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
        baseline = mean_absolute_error(y[split:], [float(y[split - 7:split].mean())] * 7)
        m.fit(x, y)
        future = pd.DataFrame({'day': range(len(y), len(y) + 7)})
        forecast = math.ceil(m.predict(future).clip(min=0).sum())
        rows.append({
            'Product': p.name,
            'Current Stock': p.stock,
            'Forecast (Next 7d)': forecast,
            'Suggested Restock Order': max(0, forecast - p.stock),
            'ML MAE': round(mae, 2),
            'Baseline MAE': round(baseline, 2)
        })

    if rows:
        out = pd.DataFrame(rows)
        st.dataframe(out, use_container_width=True, hide_index=True)
        fig = go.Figure(data=[
            go.Bar(name='Current Stock', x=out['Product'], y=out['Current Stock']),
            go.Bar(name='7-Day Forecast', x=out['Product'], y=out['Forecast (Next 7d)'])
        ])
        fig.update_layout(barmode='group', title='Current Stock vs Next 7-Day Predicted Demand')
        st.plotly_chart(fig, use_container_width=True)
        st.download_button('Download Forecast CSV', out.to_csv(index=False), 'forecast.csv', 'text/csv')
    else:
        st.info('Forecast mate kam se kam 28 divas no sales data joie. Left sidebar ma **"Load 30-Day Sample Data"** dabavi ne turant run karo!')

# --- 5. CSV Import ---
elif page == 'CSV Import':
    st.title('📤 Bulk Sales CSV Import')
    st.write('Upload CSV file with columns: `product_id`, `day`, `qty`, `unit_price`.')

    template = pd.DataFrame([{'product_id': 1, 'day': str(date.today()), 'qty': 2, 'unit_price': 699}])
    st.download_button('Download Sample CSV', template.to_csv(index=False), 'sample_sales.csv', 'text/csv')

    uploaded = st.file_uploader('Choose Sales CSV', type=['csv'])
    if uploaded is not None:
        try:
            preview = pd.read_csv(uploaded)
            st.dataframe(preview, use_container_width=True, hide_index=True)
            required = {'product_id', 'day', 'qty', 'unit_price'}
            if not required.issubset(preview.columns):
                st.error(f'Missing required columns: {", ".join(required)}')
            elif st.button('Import CSV to Database'):
                imported, skipped = 0, 0
                with connect() as c:
                    for row in preview.itertuples(index=False):
                        pid, qty = int(row.product_id), int(row.qty)
                        unit_price, day = float(row.unit_price), str(row.day)
                        p_row = c.execute('SELECT cost, stock FROM products WHERE id=?', (pid,)).fetchone()
                        if p_row is None or p_row[1] < qty or qty <= 0:
                            skipped += 1
                            continue
                        c.execute('UPDATE products SET stock=stock-? WHERE id=?', (qty, pid))
                        c.execute(
                            'INSERT INTO sales(product_id,day,qty,revenue,cost) VALUES(?,?,?,?,?)',
                            (pid, day, qty, qty * unit_price, qty * float(p_row[0]))
                        )
                        imported += 1
                st.success(f'{imported} sales imported! (Skipped: {skipped})')
                st.rerun()
        except Exception as e:
            st.error(f'CSV read error: {e}')

# --- 6. Export & Backup ---
elif page == 'Export & Backup':
    st.title('💾 Export & Backup Data')
    c1, c2 = st.columns(2)
    c1.download_button('Download Products CSV', products.to_csv(index=False), 'products.csv', 'text/csv', use_container_width=True)
    c2.download_button('Download Sales CSV', sales.to_csv(index=False), 'sales.csv', 'text/csv', use_container_width=True)