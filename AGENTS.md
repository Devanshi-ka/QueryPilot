# QueryPilot contributor instructions

## Work in small phases

- Follow `PROJECT_PLAN.md`. Complete the phase the user requested and wait for confirmation before starting the next one.
- Explain new files, setup commands, and important decisions in plain English so the student can follow the work.
- Keep React, Vite, Tailwind CSS, and Recharts in `frontend/`. Keep Python, FastAPI, SQLGlot, and SQLite code in `backend/`.
- Prefer readable names and small functions. Keep question matching, SQL validation, and database access separate. Add a dependency only when the current phase needs it.
- Use fixed SQL templates for the first working demo. Introduce Ollama only in the local AI phase. Do not use a paid OpenAI API.

## Keep natural-language queries read-only

- Treat questions and generated SQL as untrusted, including SQL from fixed templates or Ollama. Validate the SQL on the backend before executing it.
- Parse SQL with SQLGlot in SQLite mode. Accept exactly one read-only `SELECT` from the approved sample tables and check the whole parsed statement. Reject parse errors, unrecognized or disallowed operations, and multiple statements.
- Reject writes, schema changes, and administrative commands, including `INSERT`, `UPDATE`, `DELETE`, `DROP`, `CREATE`, `ALTER`, `PRAGMA`, and `ATTACH`.
- Open a read-only SQLite connection for natural-language queries. Keep writes for setup and seeding in a separate local script. Do not pass user questions directly to SQLite or concatenate them into SQL.
- When the query feature is introduced, test allowed queries and verify that malformed, modifying, and multi-statement SQL never reaches execution.

## Protect local configuration

- Use fictional sample data. Keep passwords, API keys, and other secrets out of source code and Git.
- Put local settings in ignored environment files if they become necessary. Commit only placeholders if an `.env.example` is needed.
- Keep the README's setup commands and usage instructions current as each feature is introduced.
