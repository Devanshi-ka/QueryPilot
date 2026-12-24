# QueryPilot

QueryPilot is a learning and portfolio project for exploring sample sales data with plain-English questions. The React dashboard shows sales totals and charts, lets you browse the sample data, and displays generated SQL and query results in tables.

![QueryPilot dashboard with live KPI cards and revenue charts](docs/querypilot-dashboard.png)

## Quick Start on Windows

Install Python 3.12 or newer, Node.js 22.12 or newer with npm, and either download and extract the project ZIP or clone the project using its repository URL. Open a new PowerShell window in the extracted or cloned QueryPilot folder. [Python for Windows](https://www.python.org/downloads/windows/) · [Node.js downloads](https://nodejs.org/en/download)

If you're cloning, replace the example text with the repository URL, then open the cloned folder.

```powershell
$repositoryUrl = 'PASTE_THE_QUERYPILOT_REPOSITORY_URL_HERE'
git clone $repositoryUrl QueryPilot
Set-Location .\QueryPilot
```

From the QueryPilot folder, create a virtual environment, install the dependencies, and seed the sample database. Build the frontend, then start FastAPI in mock mode.

```powershell
python --version
node --version
npm.cmd --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.database.seed
Set-Location .\frontend
npm.cmd ci
npm.cmd run build
Set-Location ..
$env:QUERY_PILOT_AI = 'mock'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open [QueryPilot](http://127.0.0.1:8000/) for the dashboard or [Swagger UI](http://127.0.0.1:8000/docs) to try the API. For later runs, start FastAPI with the last two commands from the project folder. Press **Ctrl+C** to stop it. Rebuild after changing frontend code.

## Features and architecture

- **Dashboard** shows customer, product, order, and revenue totals, plus three charts for sample sales.
- **Upload Dataset** validates a CSV and shows its columns and first ten data rows.
- **Query workspace** accepts plain-English questions and shows generated SQL and results. Customers, Products, and Orders also have paginated views.
- **SQL safety** checks generated SQL with SQLGlot and runs allowed queries against a read-only SQLite connection.

React uses Axios to call FastAPI, which selects the mock templates or local Ollama for interactive questions. FastAPI validates the generated SQL, reads SQLite, and returns JSON for the table or chart. In the local release, FastAPI also serves the HTML, JavaScript, CSS, and other built assets from `frontend/dist`. The browser loads the dashboard and API from the same address.

```mermaid
flowchart LR
    Browser --> FastAPI
    FastAPI --> Templates["Mock templates"]
    FastAPI --> Ollama["Local Ollama"]
    Templates --> SQLGlot
    Ollama --> SQLGlot
    SQLGlot --> SQLite["Read-only SQLite"]
```

## Example questions

| Question | Expected result |
| --- | --- |
| Show all customers. | A table of customer records |
| Show all products. | A table of product records |
| Show all orders. | A table of order records |
| Calculate total sales. | Total sales in whole rupees |
| Show the top 5 products by revenue. | Up to five products ranked by revenue |
| Show monthly sales. | Revenue grouped by month |
| Find customers with the most orders. | Up to five customers ranked by order count |
| Show revenue by product category. | Total revenue for each product category |

## Natural language to SQL

Natural language to SQL means turning a question such as “Show monthly sales” into a database query. The default mock engine maps supported phrases to fixed SQL templates. In Ollama mode, FastAPI sends the question and selected dataset's schema to a downloaded local model, which proposes a SQLite query. When Ollama or the selected model is unavailable, supported example questions fall back to their mock templates.

SQLGlot parses the generated statement using the SQLite dialect. The validator checks the full query, including subqueries and ordinary SELECT-based common table expressions (CTEs). It accepts a single `SELECT` over the sample data and rejects writes, administrative commands, extra statements, unapproved tables, and unsupported SQL features such as recursive CTEs.

After validation, the executor opens SQLite in read-only mode and enables SQLite's `query_only` setting. SQLite also checks which tables and functions the query may use. The executor returns at most 100 rows and flags truncated results. The React dashboard uses the returned column names and rows to build its results table.

The stack is React with Vite, Tailwind CSS, Axios, Recharts, FastAPI, SQLite, and SQLGlot. Ollama runs the optional local AI mode. QueryPilot needs no paid AI service or API key.

## Project layout

| Path | Purpose |
| --- | --- |
| `frontend/package.json` and `package-lock.json` | Frontend scripts, dependency list, and exact installed versions |
| `frontend/vite.config.js` | Configures React, Tailwind CSS, and the local development server |
| `frontend/playwright.config.js` and `frontend/tests/e2e/` | Start isolated test servers and run the browser checks |
| `frontend/.env.example` | Optional frontend API base URL setting |
| `frontend/src/App.jsx` | Dashboard layout and sidebar navigation |
| `frontend/src/components/` | Overview cards, query form, record pages, state messages, and shared table |
| `frontend/src/components/Analytics.jsx` and `RevenueCharts.jsx` | Fetch the three analytics reports and render the Recharts visualizations |
| `frontend/src/api.js` | Shared Axios configuration, API calls, and friendly error messages |
| `frontend/src/useApiData.js` | Loading, retry, and request cleanup for the dashboard and record pages |
| `frontend/src/format.js` and `styles.css` | Display formatting, Tailwind theme, and shared styles |
| `backend/` | Python API and SQLite code |
| `backend/app/main.py` | Registers the API routes and serves the local dashboard build |
| `backend/app/config.py` | API title, allowed frontend origins, and Ollama environment settings |
| `backend/app/routes.py` | The six GET endpoints and their predefined SQL queries |
| `backend/app/query_routes.py` | The `POST /api/query` request, response, and error handling |
| `backend/app/upload_routes.py` and `backend/app/csv_preview.py` | Bound multipart CSV uploads, validate rows, and return a temporary preview |
| `backend/app/question_to_sql.py` | Supported question patterns and their SQL templates |
| `backend/app/ollama_service.py` | Sends the schema and question to Ollama and reads its structured SQL response |
| `backend/data/querypilot.db` | Generated SQLite database, ignored by Git |
| `backend/database/connection.py` | Opens SQLite connections, enables foreign keys, and supports read-only access |
| `backend/database/queries.py` | Runs predefined queries over a read-only connection and turns SQLite rows into dictionaries |
| `backend/database/sql_validation.py` | Parses and checks generated SQL before execution |
| `backend/database/sql_execution.py` | Executes validated SQL in read-only mode and caps the returned rows |
| `backend/database/schema.sql` | Defines the tables, relationships, and constraints |
| `backend/database/seed.py` | Creates the database and loads repeatable fictional data |
| `backend/tests/test_database.py` | Verifies database creation, constraints, joins, totals, and repeat initialization using temporary databases |
| `backend/tests/test_api.py` | Uses FastAPI's TestClient to check endpoints without starting a server |
| `backend/tests/test_query.py` | Tests question matching, SQL validation, read-only execution, and the query API |
| `backend/tests/test_ollama.py` | Tests model responses, validation, connection failures, and mock fallback without requiring Ollama |
| `backend/tests/test_integration.py` | Exercises the FastAPI route, SQLite, and Ollama's HTTP contract together |
| `backend/tests/test_release.py` and `frontend/tests/e2e/release.spec.js` | Verify FastAPI serves the built dashboard, API, and mock query flow |
| `backend/tests/ollama_fixture.py` and `backend/tests/e2e_server.py` | Provide a small local Ollama test server and a test-only FastAPI entry point |
| `backend/requirements.txt` | Lists FastAPI, Uvicorn, SQLGlot, and HTTPX2 |
| `README.md` | Project overview and current setup instructions |
| `PROJECT_PLAN.md` | Build order and checks for each phase |
| `.gitignore` | Keeps local environments, dependencies, and generated files out of Git |
| `AGENTS.md` | Scope, SQL safety rules, and coding instructions for contributors and coding assistants |

## Sample database

The SQLite database contains 24 fictional customers from 22 Indian cities, 18 products, and 90 orders from January through June 2025. Product categories are Electronics, Fashion, Books, and Home Appliances.

| Table | What it stores |
| --- | --- |
| `customers` | A customer ID, name, unique email, city, and registration date |
| `products` | A product ID, name, category, unit price in whole rupees, and stock quantity |
| `orders` | An order ID, customer ID, product ID, quantity, order date, and sales total in whole rupees |

Each order is a purchase of one product and can include several units. One customer can place many orders, and one product can appear in many orders. Foreign keys require every order to reference an existing customer and product. When seeding, the script multiplies the product price by the quantity and stores the result in `orders.total_amount`, so later price changes do not change historical revenue.

## Run in development on Windows PowerShell

After installing dependencies and seeding SQLite in Quick Start, start FastAPI from the project folder in the first terminal.

```powershell
$env:QUERY_PILOT_AI = 'mock'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second PowerShell window, start Vite from the project folder.

```powershell
Set-Location .\frontend
npm.cmd run dev
```

Open [the development dashboard](http://127.0.0.1:5173/). Vite updates the interface as you edit it. In development the frontend calls `http://127.0.0.1:8000/api` by default. For a different backend port, set `VITE_API_BASE_URL` in `frontend/.env.local` (including `/api`) and restart Vite. The local release uses relative `/api` URLs.

## Enable local AI with Ollama on Windows

Install Ollama from its [official Windows download page](https://ollama.com/download/windows) or run the installer from PowerShell.

```powershell
$installer = Join-Path $env:TEMP 'OllamaSetup.exe'
Invoke-WebRequest -Uri 'https://ollama.com/download/OllamaSetup.exe' -OutFile $installer
Start-Process -FilePath $installer -Wait
```

Open a new PowerShell window after installation. The Windows app usually starts Ollama in the background. Quit it from the system tray before running the following commands if you want to start a server with cloud features disabled. Keep this window open. See [Ollama's local-only settings](https://docs.ollama.com/faq#how-can-i-disable-ollamas-cloud-features).

```powershell
$env:OLLAMA_NO_CLOUD = '1'
ollama serve
```

In another PowerShell window, download [Qwen2.5-Coder 1.5B](https://ollama.com/library/qwen2.5-coder:1.5b), a roughly 1 GB starter model. Then start FastAPI from the QueryPilot folder. If a backend is already running, restart it so it picks up these settings.

```powershell
ollama pull qwen2.5-coder:1.5b
ollama list
$env:QUERY_PILOT_AI = 'ollama'
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
$env:OLLAMA_MODEL = 'qwen2.5-coder:1.5b'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open the built dashboard at [the local release address](http://127.0.0.1:8000/), or use the Vite terminal for development. In **Query workspace**, try “How many orders were placed in January 2025?” The sample database has 15. A successful model response is marked **Generated by Ollama**. To return to the template-only demo, set `$env:QUERY_PILOT_AI = 'mock'` and restart FastAPI.

The first model request can take longer while the model loads. Use `ollama list` to check that the model name matches `OLLAMA_MODEL`. If Ollama is unreachable, a matching template can still answer an example question. If the model returns invalid or unsafe SQL, QueryPilot rejects it and asks you to rephrase.

## Dashboard analytics

| Visualization | Calculation |
| --- | --- |
| Monthly revenue line chart | Group orders by the year and month in `order_date`. Sum `orders.total_amount` for each month that has orders. |
| Revenue by category donut chart | Join orders to products and sum order totals by category. Each percentage is the category's revenue divided by the sum of category revenue. |
| Top 5 products bar chart | Join orders to products, sum order totals per product, and take the five highest totals. Product ID breaks ties. |
| KPI cards | Count customers, products, and orders. Sum the stored order totals for overall revenue. |

The charts use `GET /api/dashboard/charts/{chart}` with three fixed analytics templates. The allowed report names are `monthly-revenue`, `revenue-by-category`, and `top-products`. The KPI cards use `GET /api/dashboard/stats`. Revenue labels and tooltips display whole Indian rupees.

Compare the charts with the results from **Show monthly sales**, **Show revenue by product category**, and **Show the top 5 products by revenue** in the query workspace. The sample dashboard shows six monthly points, four categories, and five products. The monthly and category totals each add up to ₹2,40,147.

## Portfolio demo walkthrough

1. Open the dashboard and explain how the KPI cards summarize 24 customers, 18 products, 90 orders, and ₹2,40,147 in revenue.
2. Hover over the monthly chart to show a rupee amount. Use the category and product charts to explain which groups contributed the most.
3. Open **Query workspace**, type **Calculate total sales.**, and select **Get answer**. Open **Technical details** to see `SUM(total_amount)` in the generated SQL.
4. Explain that SQLGlot checks for one permitted read-only `SELECT` before SQLite executes it. SQLite also opens the database in read-only mode.
5. Explain that Ollama can generate a new query from the question and database schema. If Ollama is available, ask **How many orders were placed in January 2025?** and look for **Generated by Ollama**. The sample data contains 15 January orders.
6. To show fallback, leave FastAPI in Ollama mode, stop Ollama, and ask **Calculate total sales.** again. The matching mock template returns the same result and the interface labels the fallback.

## Preview a CSV dataset

From the project root, install the current backend requirements with `.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt`, then follow Quick Start or run the local Vite and FastAPI development servers. Open **Upload Dataset** in the sidebar, then drag a file into the upload area or choose **Browse Files**.

- Upload one comma-separated `.csv` file encoded as UTF-8, with or without a byte-order mark.
- The maximum file size is 5 MB (5,242,880 bytes), with up to 100 columns and 50,000 data rows. The entire multipart upload has 30 seconds to arrive. Individual fields are subject to Python's standard CSV parser size limit.
- The first row supplies the column names. Names must be non-empty and unique after trimming spaces and ignoring case. Each data row must match the header width. Empty cells are allowed, and completely blank data lines are rejected. A header-only file is valid and has zero data rows.
- The result shows the filename, byte size, row and column counts, non-empty cells per column, and up to ten rows. Use **Remove preview** to choose another file.

The preview uses bounded memory. Choose **Import dataset**, then **View summary** to open the file on the Dashboard. You can also select an imported file from **Active dataset**. The dashboard automatically shows how many records the file contains, the types of information in each column, and how many cells are empty. Expand **More details** for counts of different values, number summaries, date ranges, and common text values where available. A cell containing only whitespace counts as empty. Header-only datasets show **No records**.

The Dashboard places **Missing information** above the column list so you can quickly see where values are missing. Below it, **Ask a question** offers examples such as **How many records are there?** and **Show the first 10 records.** When your file has a suitable column, it can suggest a question such as **Count records by Department.** Open **Technical details** below an answer to see the generated SQL.

Columns are labelled **Numbers**, **Dates**, **Text**, **Mixed values**, or **No values**. A mix of numbers, dates, or text in filled cells is shown as **Mixed values**. A column with every cell empty is shown as **No values**. Dates use the unambiguous `YYYY-MM-DD` format. Entries such as `04/05/2024` and zero-padded identifiers such as `00123` stay as text.

The selection follows you between pages until you reload the app. Both the dashboard and Query Workspace use the active dataset. An expired dataset stays selected with an error, so you can explicitly choose another dataset or **Sample Database**. Customers, Products, and Orders pages continue to show sample records.

Open **Dataset Management** to see the files imported in your session, their row and column counts, and when they expire. Choose **Delete** next to a file and confirm. Deleting the active dataset returns you to **Sample Database** and clears its query results, SQL, and charts. Deleting another file leaves your active dataset and its results in place.

### Ask questions about an imported CSV

Select an imported CSV under **Active dataset**, then open **Query workspace**. Mock mode supports these questions:

- **Show all rows.**
- **Show the first 10 rows.**
- **Count the total rows.**
- **Count records grouped by "column name".** Replace `column name` with a header from your CSV. For example, use **Count records grouped by "Department".**
- **Show records where Status is Open.**
- **Count records where Department is Sales.**
- **List customers where City is Ahmedabad.**

Exact-match filters use one CSV column and one value. The column name can vary in capitalization, while values match the original text exactly, including capitalization and leading zeros. Put a value in quotes to preserve spaces or punctuation, as in `Show records where City is "Washington, D.C."`. These filters run locally in either AI mode. Explicit filter requests that use comparisons, multiple conditions, or recognized follow-up instructions receive a rephrasing message.

Results show the original column name, the searched value, and how many records matched. A filter with zero matches stays a successful answer and offers ways to adjust the search. If more than one column fits the question, choose the intended column to continue.

The public demo uses these fixed templates for CSVs. Local Ollama can attempt other questions using the safe SQLite identifiers and original column labels. The prompt includes the question and schema without automatically including cell values. If the local model is unavailable or the encoded column labels exceed the 8,000-byte schema budget, supported questions use the same CSV templates. CSV columns are stored as text, and the results table preserves the original labels and values.

`POST /api/query` accepts `{"question":"Count the total rows.","dataset_id":"<id>"}` with the visitor's dataset session cookie. Omit `dataset_id` to query the Sample Database. Missing, expired, deleted, and foreign dataset IDs return the same `404`. An ambiguous filter returns `409` with `clarification.reason` set to `ambiguous_column` and the original names in `clarification.columns`. QueryPilot holds the resolved dataset for the whole request and restricts both SQL validation and SQLite access to its uploaded table. Queries return at most 100 rows. CSV results can be truncated sooner when row values and per-cell overhead reach a 1 MiB budget. A separate 1 MiB budget caps returned column label text. SQL and the returned rows are shown in Query Workspace. The SQL for an exact filter shows a `?` placeholder because the backend passes the literal separately to SQLite.

To clarify an ambiguous filter through the API, resend the same question and dataset ID with `clarification_index` set to the zero-based position in `clarification.columns`. A successful exact-match response includes `applied_filter` with `column`, `value`, `intent`, and `match_count`. The match count stays accurate when the listing only shows the first matching rows.

### Download query results as CSV

Choose **Download CSV** after a successful question about the Sample Database or an uploaded dataset. The file contains the complete result of the query, including rows beyond the 100-row preview. A question that asks for a fixed number of rows still exports that number. A listing with no matches exports the column headers. A count with no matches exports a row containing `0`.

Downloads use the original result headers and raw values. The file stores leading zeros as text, but a spreadsheet can remove them on open. Import those columns as text to keep the zeros. Empty strings and missing values both export as blank fields. Formula-like text in a column name or cell is prefixed with `Text: ` to protect spreadsheets.

Editing the question or switching datasets disables the previous download. Downloads expire after five minutes and may expire sooner after a restart, session loss, or older entries being evicted. If an export exceeds 10,000 rows, 5 MiB, or the two-second deadline, ask for a smaller result. QueryPilot returns an error without writing a partial download.

For API clients, retain the visitor cookie when calling `POST /api/query`. Send the returned `export_id` to `POST /api/query/export` with the same `dataset_id` for an upload. Omit `dataset_id` for the Sample Database. The server runs the saved, validated query again using its original parameters and returns `querypilot-results.csv`. The public demo shares one query quota across questions and downloads.

### Chart an uploaded dataset's query results

Below the results table, **Chart preview** uses the returned rows from the current CSV query. For a result with one clear label and one numeric measure, it selects the axes automatically. A line chart needs at least two plotted points whose X values are all distinct ISO dates or timestamps. Bars work for other categories. For ambiguous results, pick an **X-axis**, **Y-axis**, and chart type. Duplicate result headers show their column positions in the axis controls.

Bars keep repeated category labels as separate result rows. Lines sort dated points with a time scale. ISO months, dates, and timestamps are supported, and timestamps without a time zone use UTC. Numeric measures accept plain decimals within JavaScript's safe numeric range. Columns with common identifier headers or zero-padded numbers can serve as labels. They are excluded from the numeric measure choices.

The chart reports how many rows it omitted because values were missing or invalid. Long labels are shortened in the chart and remain available in the table. Truncated query results are identified in both views. Results without suitable axes remain readable in the table.

The API accepts one multipart field named `file`. Set the file from Swagger UI or run the following PowerShell command with FastAPI running:

```powershell
curl.exe -F 'file=@employees.csv' http://127.0.0.1:8000/api/uploads/csv/validate
```

Public-demo mode gives CSV uploads their own shared quota of ten requests per rolling minute. Uploads do not use the query or chart quota.

### Import a temporary dataset through the API

The dataset API imports the full CSV into a temporary SQLite file owned by the current browser session. Send the CSV in the multipart `file` field. The import uses the same validation limits as preview. It saves the original column labels in metadata and uses names such as `col_1` in SQLite. All cells are stored as text, including empty cells and values such as `00123`.

| Endpoint | Success response |
| --- | --- |
| `POST /api/datasets` | `201` with the imported dataset metadata |
| `GET /api/datasets` | `200` with an array of datasets owned by the current session |
| `GET /api/datasets/{dataset_id}` | `200` with one owned dataset's metadata |
| `GET /api/datasets/{dataset_id}/summary` | `200` with the filename, row and column counts, overall completeness, and profiles of the original columns |
| `DELETE /api/datasets/{dataset_id}` | `204` |

QueryPilot builds the column profiles during import. Each profile includes the original label, the detected type, the total records, and the empty and filled cell counts. Cells containing only whitespace count as empty. Type detection recognises valid dates in `YYYY-MM-DD` format and plain numbers with up to 18 digits before the decimal point and 12 after it. Zero-padded identifiers, ambiguous dates such as `04/05/2024`, and other uncertain formats are treated as text. The imported values keep their original spelling.

Numeric profiles return minimum, maximum, and average as decimal strings to preserve precision. Date profiles return the earliest and latest dates. Different-value counts and up to five frequent text values use exact, case-sensitive comparisons of the original filled cells. Each column tracks at most 256 different values within a 16 KiB counting budget. If counting would exceed either limit, or a filled value exceeds 128 characters, the API returns `null` for unavailable counts and rankings. The basic filled and empty cell counts remain available.

Each summary column keeps `label` and `non_empty_count` and adds `record_count`, `empty_count`, and the stored profile. The `unavailable` object explains any applicable statistic that could not be calculated. A `null` outside that object can also mean the statistic does not apply, such as a date range for a text column. If a profile is missing, `unavailable.profile` explains how to recover it. The original counts and completeness percentage remain available, and selecting a dataset never runs the analysis again.

Metadata contains `id`, `filename`, `created_at`, `expires_at`, `row_count`, `column_count`, and `columns`. Each column has a `label` and `sql_name`. The API uses the same `404` for missing, expired, and foreign dataset IDs. A trusted `Origin` is required for imports and deletes. For a local PowerShell example, start FastAPI on port 8000 and run:

```powershell
$queryPilotCookieJar = Join-Path ([System.IO.Path]::GetTempPath()) ('querypilot-' + [guid]::NewGuid() + '.cookies')
curl.exe -c $queryPilotCookieJar -H 'Origin: http://127.0.0.1:8000' -F 'file=@employees.csv' http://127.0.0.1:8000/api/datasets
curl.exe -b $queryPilotCookieJar http://127.0.0.1:8000/api/datasets
```

The cookie file contains a browser-session credential. Keep it outside the repository and delete it after testing. Browsers handle the cookie automatically for same-origin requests. A separate local Vite origin needs credentialed requests and must use the same loopback hostname as the API.

Each session can own up to three datasets. Each dataset expires 30 minutes after import. QueryPilot allows two simultaneous imports per worker and caps temporary storage accounting at 96 MiB per session and 128 MiB per worker. This accounting includes stored data, column metadata, and in-progress imports. Each SQLite file is capped at 16 MiB. On the public demo, imports and previews share the existing upload quota.

Temporary files and profiles belong to the single running worker. Each profile is built while its CSV is imported and stays available for the lifetime of that dataset. Selecting a dataset reads the stored profile. On Render Free, a restart, idle spin-down, or redeploy can remove both the dataset and its profile before the 30-minute expiration. A restart invalidates the previous visitor cookie and dataset IDs. Keep a copy of your CSV so you can import it again. Graceful shutdown removes temporary files. A forced local shutdown can leave temporary files behind. [Render Free limits](https://render.com/docs/free)

## Render deployment preparation

`render.yaml` describes one Free Python web service. The build installs Python and frontend dependencies and compiles the dashboard. Startup checks for the frontend assets, runs the seed script, and starts one Uvicorn worker on Render's `PORT`. The health check reads `/api/dashboard/stats`, so it also checks SQLite.

The public demo uses `QUERY_PILOT_AI=mock` and `QUERY_PILOT_PUBLIC_DEMO=1`. The Sample Database has eight supported question patterns, and imported CSVs use the templates above. SQLite is seeded on each startup and may be recreated after Render discards its temporary filesystem. Idle Free services may take about a minute to wake. [Render Free limits](https://render.com/docs/free)

Public mode shares a budget of 60 interactive query requests per rolling minute across all visitors. Malformed requests count toward that budget. The three fixed chart reports share a separate budget of 120 requests per rolling minute. The KPI and health endpoints use neither budget. These counters live in the single server process and reset on restart.

Each admitted interactive query has five seconds to send its entire request body and may send up to 8 KiB. An incomplete upload that reaches the deadline receives HTTP 408, and an oversized body receives HTTP 413. When either budget runs out, the API returns HTTP 429 with a `Retry-After` header. These limits apply only in public mode.

The Phase 12 Blueprint targets `phase-12-active-dataset` and sets service `autoDeployTrigger` to `off`. The Blueprint's source branch and Auto Sync setting are managed separately in Render. After release approval, confirm which branch Render reads for the Blueprint, review the sync plan, and confirm the service branch and Auto-Deploy settings. Applying Blueprint changes can itself redeploy an affected service. [Render Blueprints](https://render.com/docs/infrastructure-as-code)

Public CSV imports and deletions expect the trusted HTTPS origin `https://querypilot-ow0y.onrender.com`. If the hostname changes, review the application origin configuration before releasing. After an authorized deployment, check the HTTPS dashboard, readiness endpoint, and a CSV preview, import, query, and chart using fictional data.

## API endpoints

| Endpoint | Response |
| --- | --- |
| `GET /api/health` | Reports whether the API is running, even if SQLite is unavailable |
| `GET /api/customers` | A page of customer records |
| `GET /api/products` | A page of product records |
| `GET /api/orders` | A page of orders, with customer and product IDs |
| `GET /api/dashboard/stats` | Total customers, products, orders, and revenue in whole rupees |
| `GET /api/dashboard/charts/{chart}` | Columns and rows for one of the three fixed dashboard reports |
| `GET /api/database/info` | The database engine and the QueryPilot table names found in SQLite |
| `POST /api/query` | Turns a supported question into SQL and returns its results |
| `POST /api/query/export` | Downloads the complete result of a saved query within the CSV export limits |
| `POST /api/uploads/csv/validate` | Validates one CSV and returns metadata, column counts, and up to ten rows |

List responses include `items`, `limit`, and `offset`. The default page has up to 20 records. Set `limit` from 1 to 100 and use `offset` to skip rows. For example, view the [second page of five customers](http://127.0.0.1:8000/api/customers?limit=5&offset=5). Invalid pagination returns HTTP 422. If SQLite cannot open or read the database, the affected endpoint returns HTTP 503 with a short error message.

The API allows browser requests from the local Vite frontend at `http://localhost:5173` or `http://127.0.0.1:5173`.

## Try the query API on Windows PowerShell

Keep Uvicorn running and open another PowerShell window. Send a question as JSON.

```powershell
$body = @{ question = 'Calculate total sales.' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/query -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 8
```

You can also open [Swagger UI](http://127.0.0.1:8000/docs), select **POST /api/query**, choose **Try it out**, and enter `{"question":"Show monthly sales."}`.

A successful response contains the original `question`, the validated `sql`, `columns`, `rows`, `row_count`, `status`, `truncated`, and `error`. Each row is an array in the same order as `columns`. An empty result still includes its column names. Unsupported questions return HTTP 400 with example questions, and invalid request bodies return HTTP 422. Rejected mock SQL returns HTTP 500.

Inspect the `X-QueryPilot-Engine` response header to see whether a successful result came from `ollama`, `mock`, or `mock-fallback`. An unusable model response or rejected model query returns HTTP 502. HTTP 503 covers SQLite failures and cases where the local model is unavailable and no mock template matches.

## Run the tests

From the project folder, after installing the backend dependencies, run the entire Python suite with unittest. It covers the API, visitor dataset isolation, SQL validation, read-only SQLite, and the local Ollama HTTP contract.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

The Python tests create temporary databases. The Ollama tests use simulated responses or a deterministic local HTTP server. You can run the suite without starting Uvicorn or downloading a model.

### Browser tests and production build on Windows

From the project folder, install the locked frontend dependencies and Playwright's Chromium browser, then run the build and browser suite.

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd exec -- playwright install chromium
npm.cmd run build
npm.cmd run test:e2e
```

If Chrome is already installed, you can set `$env:PLAYWRIGHT_CHANNEL = 'chrome'` and skip the Chromium download. The build command creates the assets needed for the release tests. Playwright starts isolated development servers on ports 55173 and 58108 and a single release server on port 58109. The tests use temporary SQLite data, simulated Ollama responses for the development flow, and mock mode for the release flow.

View the test results in PowerShell or open the HTML report from the frontend folder.

```powershell
npm.cmd exec -- playwright show-report
```

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| PowerShell cannot find `python` or `node` | Install the missing tool and reopen PowerShell. If you have the Windows Python launcher, use `py -m venv .venv`. |
| The dashboard reports a missing build | Run `npm.cmd ci` and `npm.cmd run build` inside `frontend`, then restart FastAPI from the project folder. |
| The dashboard reports a database error | From the project folder run `.\.venv\Scripts\python.exe -m backend.database.seed` and reload. The seed command can be rerun without replacing existing records. |
| Port 8000 or 5173 is already in use | Stop the earlier QueryPilot server with **Ctrl+C** in its terminal. For the one-server release, you can also pass a different `--port` to Uvicorn and open that address. |
| pip 24.0 reports `CERTIFICATE_VERIFY_FAILED` | From the project folder run `.\.venv\Scripts\python.exe -m pip --use-feature=truststore install -r backend/requirements.txt`. |
| A new question fails in Ollama mode | Run `ollama list`, check `OLLAMA_MODEL`, and make sure Ollama is running locally. Try a supported example to check mock fallback. |

## Explore the sample data

The sample orders add up to **203 units sold** and **₹240,147 in revenue**. For example, this SQL groups the stored revenue by month.

```sql
SELECT substr(order_date, 1, 7) AS month, SUM(total_amount) AS revenue_rupees
FROM orders
GROUP BY month
ORDER BY month;
```

See [PROJECT_PLAN.md](PROJECT_PLAN.md) for the remaining phases.
