# CricketIQ

A Python-first cricket analytics app in development for the Big Bash League. CricketIQ starts with historical player stats, with plans for match predictions and SuperCoach squad planning.

## Run locally (Windows)

Open Command Prompt in the CricketIQ project folder, where `app.py` is located. Install Python and have a running MySQL server available. This setup was tested with Python 3.14.

### 1. Install Python dependencies

```cmd
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Set up MySQL

Run the entire [database/schema.sql](database/schema.sql) script in MySQL Workbench using an account that can create databases and tables. It creates the `cricketiq` database and its `matches`, `innings`, and `deliveries` tables.

Create a local `.env` file beside `app.py`. Replace the username and password with credentials for your MySQL account. It needs `SELECT` and `INSERT` access to `cricketiq`.

```dotenv
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=cricketiq
DB_USER=your_mysql_username
DB_PASSWORD="your_mysql_password"
```

### 3. Import the sample match

Download the **Big Bash League JSON ZIP** from [Cricsheet](https://cricsheet.org/downloads/). Create `data\sample\` beside `app.py` and extract `524920.json` there. Match data is provided by Cricsheet under the [Open Data Commons Attribution License](https://cricsheet.org/licensing/).

```cmd
.venv\Scripts\python.exe -m cricketiq.import_matches data\sample\524920.json
```

The first import loads 244 deliveries. Repeating the command reports that match `524920` is already imported.

### 4. Start the app

```cmd
.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Open the local URL printed in Command Prompt. Search for `nevill` and choose **PM Nevill**. The profile should display **3 batting runs**. Press Ctrl+C to stop the app.

## Run the tests

After installing the Python dependencies, run:

```cmd
.venv\Scripts\python.exe -m pytest -q
```

Expect **5 passed, 1 skipped**. The parser and Streamlit page tests use fictional data and do not need a running MySQL server, a Cricsheet download, or a separately running Streamlit app.

### Run the MySQL integration test

Run the entire [database/cricketiq_test.sql](database/cricketiq_test.sql) script in MySQL Workbench. It creates a separate `cricketiq_test` database with the same tables. The MySQL account in `.env` also needs `SELECT` and `INSERT` access to this test database. Keep `DB_NAME=cricketiq`; the test selects `cricketiq_test` explicitly and rolls back its fictional match.

```cmd
set "CRICKETIQ_TEST_MYSQL=1"
.venv\Scripts\python.exe -m pytest -q
set "CRICKETIQ_TEST_MYSQL="
```

With MySQL enabled, expect **6 passed**.
