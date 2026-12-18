# UniFunds — Smart Student Finance Manager

UniFunds is a responsive, account-isolated finance manager for students. Candidates can record income and expenses, review dashboard calculations, set monthly budgets, and track savings goals. The application is built with Flask, SQLite, HTML, CSS, and vanilla JavaScript.

## Features

- Candidate registration and sign-in with hashed passwords; administrators can manage a privacy-limited candidate directory.
- Income and expense records with category, description, amount, and date.
- Dashboard with recent transaction history, income/expense filters, CSV export, edit/delete, and confirmed clear-all actions.
- Dashboard totals calculated from the signed-in candidate's database records, including current-month income and expenses and all-time balance.
- Monthly budgets with progress, remaining amount, and an approaching/over-budget warning.
- Savings goals with editable target, saved amount, optional deadline, progress, remaining amount, and contributions.
- Six-month expense trend and monthly category chart.
- Indian Rupee display using the browser's `Intl.NumberFormat` with `en-IN` and `INR`.
- Responsive desktop, tablet, and mobile layouts.

## Requirements

- Python 3.9 or newer
- Flask (installed from `requirements.txt`)

## Installation and execution (PowerShell)

From the project directory:

1. Create and activate a virtual environment (recommended):

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Optionally create an administrator account:

   ```powershell
   python -m flask --app app create-admin
   ```

   Follow the prompts. Candidates register through the sign-up page; users cannot select the administrator role.

4. Start the development server:

   ```powershell
   python app.py
   ```

5. Open <http://127.0.0.1:5000> and create or sign in to a Candidate account.

The SQLite database defaults to `finance.db` beside `app.py` and is initialized without deleting existing records. Existing unassigned legacy finance rows are assigned to the first Candidate account registered. Candidate records are isolated by user. The database is excluded from Git.

For stable sign-in sessions between restarts, set a private persistent session key before starting the server:

```powershell
$env:FLASK_SECRET_KEY = "replace-with-a-long-random-secret"
```

To select a different database path:

```powershell
$env:FINANCE_DATABASE = "C:\path\to\finance.db"
python app.py
```

Do not use the example secret in a deployed application. The built-in Flask development server is intended for local development and assessment, not production hosting.

## Testing

Install the requirements and run the complete test suite:

```powershell
python -m unittest discover -s tests -v
```

The tests use temporary SQLite databases and cover authentication, account isolation, transaction creation/editing/deletion/clear-all, dashboard totals, budget upserts, savings goal progress, validation, legacy records, exports, and database persistence.

## Important files and workflow

- `app.py` — Flask application, authentication, SQLite initialization, validation, parameterized CRUD queries, dashboard aggregation, and CSV export routes.
- `finance.db` — permanent local SQLite storage, created automatically when the app runs; preserve this file to keep local financial records.
- `templates/index.html` — candidate dashboard and dialogs for transactions, budgets, and savings goals.
- `templates/_transaction_dialog.html` — transaction create/edit form used on the dashboard.
- `templates/auth.html` and `templates/admin.html` — sign-in/registration and administrator view.
- `static/app.js` — dashboard rendering, INR formatting, charts, forms, and refreshes after finance changes.
- `static/styles.css` — shared visual theme and responsive layout.
- `tests/test_app.py` — Flask test-client and temporary-database tests.
- `requirements.txt` — Python dependencies.

The browser sends validated finance changes to authenticated Flask API endpoints. Flask validates input again and stores money as integer paise (`amount_cents`) in SQLite. Dashboard totals, budget progress, category totals, and recent activity are read from those persisted records on every refresh. Savings-goal progress is stored separately and clearing transactions does not remove budgets or goals.

Amounts are entered in rupees and persisted as integer paise to avoid common floating-point rounding errors. CSV exports contain numeric rupee amounts without currency symbols.
