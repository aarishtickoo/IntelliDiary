# IntelliDiary

IntelliDiary is a personal diary with semantic search and a question-and-answer interface. Write one-time or recurring entries, search for past notes by meaning, or open **Ask Your Diary** to get an answer based on relevant entries from your account.

The app uses FastAPI, PostgreSQL with pgvector, all-MiniLM-L6-v2 for local embeddings, and Groq for answer generation. When you ask a question, the app sends the question and relevant diary text to Groq.

## Run locally

You’ll need Python 3.11 or newer, Docker with Docker Compose, and a Groq API key. If you already have PostgreSQL with pgvector, you can use it instead of Docker by setting `DATABASE_URL` for your database.

1. Clone the repository, open a terminal in the project directory, and install the Python dependencies.

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r backend/requirements.txt
   ```

   On Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1`.

2. Copy the example environment file.

   ```sh
   cp .env.example .env
   ```

   On Windows PowerShell, use `Copy-Item .env.example .env`. In `.env`, set `GROQ_API_KEY` and choose a private value for `INTELLIDIARY_AUTH_SECRET`. The example `DATABASE_URL` is for the bundled local PostgreSQL instance. `GROQ_MODEL` is optional and defaults to `openai/gpt-oss-20b`.

3. Start PostgreSQL, then run the app.

   ```sh
   docker compose up -d postgres
   python -m uvicorn backend.app:app --reload
   ```

   The app initializes its schema on startup. The first embedding operation may download all-MiniLM-L6-v2.

4. Open [IntelliDiary](http://127.0.0.1:8000/), create an account, and add a diary entry. Use **Entries** to search or **Ask Your Diary** to ask a question. The [Swagger API docs](http://127.0.0.1:8000/docs) are also available.
