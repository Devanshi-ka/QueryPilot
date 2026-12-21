# QueryPilot project roadmap

Build one phase at a time. Each phase ends with a small check you can run and explain before moving on.

## Phase 1 — Plan and scaffold

- Document the project, build order, and coding rules.
- Create separate frontend and backend folders.
- **Check** that you can explain where the interface, SQL validation, and sample data will live.

## Phase 2 — Database design and setup

- Use Python's built-in `sqlite3` module to create a local database with fictional data.
- Use three tables. `customers` stores buyers, `products` stores items, and each row in `orders` records a customer buying a quantity of one product.
- Calculate each sample order's total from its quantity and product price. Sum the stored order totals to calculate revenue.
- **Check** that initialization creates and seeds the database, foreign keys reject invalid orders, joins work, sales totals are correct, and a second initialization leaves the data intact.

## Phase 3 — Build the FastAPI backend

- Add endpoints for server health, customers, products, orders, dashboard totals, and basic database information.
- Reuse the seeded database with read-only SQLite connections. Add pagination to the list endpoints and allow requests from the local Vite development origin.
- **Check** the six endpoints in FastAPI's interactive docs. Test pagination, incorrect requests, and database errors with a separate test database.

## Phase 4 — Natural language to SQL engine (complete)

- `POST /api/query` matches eight example questions to fixed SQL templates and suggests supported questions when there is no match.
- SQLGlot validates a single read-only SQLite `SELECT`, including ordinary SELECT-based CTEs. The executor opens SQLite in read-only and `query_only` modes and caps the response at 100 rows.
- **Verified** the eight questions, SQL rejection, result limits, empty results, and API errors. The Phase 2 and Phase 3 tests also pass.

## Phase 5 — React frontend development (complete)

- Build a responsive React dashboard with Vite, Tailwind CSS, and Axios.
- Show live totals and paginated lists of customers, products, and orders.
- Let users select an example or type a question, then show the generated SQL and a results table. Include loading, empty-result, and error states.
- **Verified** the production build and Chrome checks for live totals, record pagination, SQL results, loading, empty results, errors, retry, and mobile layout.

## Phase 6 — Dashboard analytics and data visualizations (complete)

- Display a monthly revenue line chart, a revenue-by-category donut chart, and a top-five-products bar chart with Recharts. Keep the live KPI cards.
- Reuse the existing read-only query API for all three reports and document the calculations and setup commands in the README.
- **Verified** the aggregate values against the sample order records, empty API reports in a separate SQLite database, the production build, and desktop and mobile Chrome checks.

## Phase 7 — Ollama local AI integration (implemented)

- Enable Ollama through environment settings. Supply the sample schema and ask the model for a structured SQL response.
- Use the existing SQL validator and read-only executor for both engines. Keep fixed templates for dashboard charts and use them as a fallback when Ollama is unavailable.
- **Verified** the backend suite, production build, and browser workflow with a temporary Ollama-compatible HTTP service. Follow the README to check generation with a downloaded local model.

## Phase 8 — End-to-end testing and quality assurance (complete)

- Keep the existing unittest suite and add integration checks for the query flow over HTTP, malformed requests, SQL rejection, and model fallback.
- Run Playwright against isolated Vite and FastAPI servers with temporary SQLite data and a deterministic Ollama test server.
- **Verified** 53 backend tests, 10 Playwright tests across desktop, tablet, and mobile layouts, and the frontend production build. The README documents the Windows commands.

## Phase 9 — Local release and portfolio demo (complete)

- Serve the built dashboard and existing API from one localhost address. Preserve the two-server Vite development workflow.
- Add release tests for static assets, API and Swagger routing, missing builds, and the browser query flow.
- Document Windows setup and a portfolio walkthrough with a screenshot of the running app.
- **Verified** 60 backend tests, 12 Playwright tests, the production build, both launch modes, and Vite preview. Live local Ollama also returned the expected results for two sample questions.

## Phase 10 — Public deployment preparation

- Prepare one Render Free Web Service in mock mode and seed the fictional SQLite database on startup.
- Add public query request limits, deployment checks, and portfolio documentation.
- Give the three fixed chart reports a separate public quota. Limit interactive request bodies to 8 KiB and five seconds per upload.
- Local validation passed with 70 backend tests, 14 browser tests, and a production frontend build. A separate clean Linux run remains pending.
- The first Render deployment was performed from `phase-10-deployment-prep` at `72e9374`. Public HTTPS verification remains pending. The last recorded check returned Render routing 404s.

## Phase 11 — CSV upload and preview (verified locally)

- Validate a single UTF-8 CSV and return metadata, column information, and its first ten data rows.
- Add a file picker, drag-and-drop upload, validation feedback, and a responsive preview to the dashboard.
- Keep uploaded rows in temporary memory for validation and preview. Preserve the sample database and query workflow.
- **Verified** 101 backend tests, 22 Playwright tests, and the production frontend build.

## Phase 12 — Active Dataset

- **12.1** Audit the architecture for private temporary datasets and request-level selection.
- **12.2** Import CSVs into separate temporary SQLite databases and expose session-owned metadata and deletion.
- **12.3** Select an uploaded dataset for the dashboard and display its summary and completeness.
- **12.4** Run Query Workspace questions against the selected dataset using CSV templates or local Ollama, with dataset-specific SQL validation and read-only execution.
- **12.5** Chart uploaded CSV query results with automatic or manual axes, using bar charts for categories and line charts for dates and times.
- **12.6** Verify the CSV-to-chart workflow, review dataset isolation and resource limits, and prepare the Phase 12 Blueprint. Applying the Blueprint and verifying Phase 12 on Render require separate approval.
- **Verified locally** 137 backend tests, 39 Playwright tests, the production build, and the Blueprint entry point in mock mode.

## Phase 13 — Dataset management

- **13.1** List session-owned uploads and let visitors confirm deletion. Return to the Sample Database after deleting the active dataset.
- **13.2.1** Profile CSV columns during import and return stored types, missing-value counts, and bounded statistics in the dataset summary.
- **13.2.2** Preserve the existing dataset summary fields and explain when detailed statistics are unavailable.
- **13.2.3** Show the column profile automatically on the uploaded dataset dashboard and offer a direct link after import.
- **13.2.4** Explain missing information and column details in everyday language, suggest supported questions, and show SQL on request.
- **13.2.5** Run the full release regression for profiling, visitor isolation, expiry and deletion, read-only queries, and charts. Verify that large imports keep profiling within its counting limits and that summary reads reuse the profile.
- **Verified locally** 152 backend tests, 50 Playwright tests, and the production build. Release remains pending approval.
