from flask import Flask, render_template, request, jsonify, redirect, url_for
import sqlite3
import os
from datetime import datetime

app = Flask(__name__)
DATABASE = 'kasirm.db'

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    
    # Products table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Transactions table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            total REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Transaction items table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transaction_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            FOREIGN KEY (transaction_id) REFERENCES transactions(id),
            FOREIGN KEY (product_id) REFERENCES products(id)
        )
    ''')
    
    conn.commit()
    conn.close()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/products')
def products():
    return render_template('products.html')

@app.route('/history')
def history():
    return render_template('history.html')

# API: Get all products
@app.route('/api/products', methods=['GET'])
def get_products():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM products ORDER BY name')
    products = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(products)

# API: Add product
@app.route('/api/products', methods=['POST'])
def add_product():
    data = request.json
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        'INSERT INTO products (name, price, stock) VALUES (?, ?, ?)',
        (data['name'], data['price'], data.get('stock', 0))
    )
    conn.commit()
    product_id = cursor.lastrowid
    conn.close()
    return jsonify({'id': product_id, 'message': 'Product added'}), 201

# API: Update product
@app.route('/api/products/<int:product_id>', methods=['PUT'])
def update_product(product_id):
    data = request.json
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        'UPDATE products SET name=?, price=?, stock=? WHERE id=?',
        (data['name'], data['price'], data.get('stock', 0), product_id)
    )
    conn.commit()
    conn.close()
    return jsonify({'message': 'Product updated'})

# API: Delete product
@app.route('/api/products/<int:product_id>', methods=['DELETE'])
def delete_product(product_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM products WHERE id=?', (product_id,))
    conn.commit()
    conn.close()
    return jsonify({'message': 'Product deleted'})

# API: Get all transactions
@app.route('/api/transactions', methods=['GET'])
def get_transactions():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM transactions ORDER BY created_at DESC')
    transactions = [dict(row) for row in cursor.fetchall()]
    
    # Get items for each transaction
    for trans in transactions:
        cursor.execute('''
            SELECT ti.*, p.name as product_name 
            FROM transaction_items ti 
            JOIN products p ON ti.product_id = p.id 
            WHERE ti.transaction_id = ?
        ''', (trans['id'],))
        trans['items'] = [dict(row) for row in cursor.fetchall()]
    
    conn.close()
    return jsonify(transactions)

# API: Create transaction (checkout)
@app.route('/api/transactions', methods=['POST'])
def create_transaction():
    data = request.json
    items = data['items']
    total = sum(item['price'] * item['quantity'] for item in items)
    
    conn = get_db()
    cursor = conn.cursor()
    
    # Create transaction
    cursor.execute('INSERT INTO transactions (total) VALUES (?)', (total,))
    transaction_id = cursor.lastrowid
    
    # Create transaction items and update stock
    for item in items:
        cursor.execute(
            'INSERT INTO transaction_items (transaction_id, product_id, quantity, price) VALUES (?, ?, ?, ?)',
            (transaction_id, item['product_id'], item['quantity'], item['price'])
        )
        # Update stock
        cursor.execute(
            'UPDATE products SET stock = stock - ? WHERE id = ?',
            (item['quantity'], item['product_id'])
        )
    
    conn.commit()
    conn.close()
    return jsonify({'id': transaction_id, 'total': total, 'message': 'Transaction created'}), 201

# API: Get dashboard stats
@app.route('/api/stats', methods=['GET'])
def get_stats():
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('SELECT COUNT(*) as count FROM products')
    total_products = cursor.fetchone()['count']
    
    cursor.execute('SELECT COUNT(*) as count FROM transactions')
    total_transactions = cursor.fetchone()['count']
    
    cursor.execute('SELECT COALESCE(SUM(total), 0) as total FROM transactions')
    total_revenue = cursor.fetchone()['total']
    
    cursor.execute('SELECT COALESCE(SUM(total), 0) as total FROM transactions WHERE date(created_at) = date("now")')
    today_revenue = cursor.fetchone()['total']
    
    conn.close()
    
    return jsonify({
        'total_products': total_products,
        'total_transactions': total_transactions,
        'total_revenue': total_revenue,
        'today_revenue': today_revenue
    })

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
