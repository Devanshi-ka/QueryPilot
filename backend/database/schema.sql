CREATE TABLE IF NOT EXISTS customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    email TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(email)) > 0),
    city TEXT NOT NULL CHECK (length(trim(city)) > 0),
    registration_date TEXT NOT NULL
        CHECK (date(registration_date, '+0 days') IS registration_date)
);

CREATE TABLE IF NOT EXISTS products (
    product_id INTEGER PRIMARY KEY,
    product_name TEXT NOT NULL CHECK (length(trim(product_name)) > 0),
    category TEXT NOT NULL CHECK (length(trim(category)) > 0),
    price INTEGER NOT NULL CHECK (typeof(price) = 'integer' AND price > 0),
    stock_quantity INTEGER NOT NULL
        CHECK (typeof(stock_quantity) = 'integer' AND stock_quantity >= 0)
);

CREATE TABLE IF NOT EXISTS orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL CHECK (typeof(quantity) = 'integer' AND quantity > 0),
    order_date TEXT NOT NULL CHECK (date(order_date, '+0 days') IS order_date),
    total_amount INTEGER NOT NULL
        CHECK (typeof(total_amount) = 'integer' AND total_amount > 0)
);
