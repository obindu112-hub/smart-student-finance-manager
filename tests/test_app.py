import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

import app as finance_app


class FinanceAppTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        finance_app.DATABASE = Path(self.temp_dir.name) / "test.db"
        finance_app.app.config.update(TESTING=True)
        with finance_app.app.app_context():
            finance_app.init_db()
        self.client = finance_app.app.test_client()
        response = self.client.post(
            "/register",
            data={
                "name": "Student One",
                "email": "student@example.edu",
                "password": "student-password-123",
                "confirm_password": "student-password-123",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_candidate_can_sign_in_and_dashboard_renders(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"UniFunds", response.data)
        self.assertIn(b"Monthly budget", response.data)
        self.assertIn(b"Student One", response.data)
        self.assertIn(b"student@example.edu", response.data)
        self.assertNotIn(b"Open account menu", response.data)
        self.assertIn(b'href="#transactions"', response.data)
        self.assertIn("₹0.00".encode(), response.data)
        self.assertIn(b'id="clear-transactions"', response.data)

        self.client.post("/logout")
        login = self.client.post(
            "/login",
            data={"email": "STUDENT@example.edu", "password": "student-password-123"},
            follow_redirects=True,
        )
        self.assertEqual(login.status_code, 200)
        self.assertIn(b"Monthly budget", login.data)

    def test_dashboard_sums_current_month_transactions_and_budget(self):
        today = date.today().isoformat()
        self.client.post("/api/transactions", json={
            "type": "income", "description": "Campus job", "category": "Other",
            "amount": "850.00", "date": today,
        })
        self.client.post("/api/transactions", json={
            "type": "expense", "description": "Textbooks", "category": "Education",
            "amount": "120.50", "date": today,
        })
        month = today[:7]
        self.client.post("/api/budget", json={"month": month, "amount": "300"})

        response = self.client.get(f"/api/dashboard?month={month}")

        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["income"], 850)
        self.assertEqual(data["expenses"], 120.5)
        self.assertEqual(data["balance"], 729.5)
        self.assertEqual(data["budget_remaining"], 179.5)
        self.assertEqual(data["category_spending"], [{"category": "Education", "amount": 120.5}])
        self.assertEqual(len(data["monthly_spending"]), 6)

    def test_income_and_expense_filters_only_change_recent_transactions(self):
        today = date.today().isoformat()
        self.client.post("/api/transactions", json={
            "type": "income", "description": "Campus job", "category": "Other",
            "amount": "850", "date": today,
        })
        self.client.post("/api/transactions", json={
            "type": "expense", "description": "Textbooks", "category": "Education",
            "amount": "120", "date": today,
        })
        month = today[:7]

        expenses = self.client.get(f"/api/dashboard?month={month}&type=expense").get_json()
        income = self.client.get(f"/api/dashboard?month={month}&type=income").get_json()

        self.assertEqual([item["type"] for item in expenses["recent_transactions"]], ["expense"])
        self.assertEqual([item["type"] for item in income["recent_transactions"]], ["income"])
        self.assertEqual(expenses["income"], 850)
        self.assertEqual(income["expenses"], 120)

    def test_account_balance_includes_all_recorded_months(self):
        today = date.today().isoformat()
        self.client.post("/api/transactions", json={
            "type": "income", "description": "Past job", "category": "Other",
            "amount": "1000", "date": "2020-01-15",
        })
        self.client.post("/api/transactions", json={
            "type": "expense", "description": "Current books", "category": "Education",
            "amount": "120", "date": today,
        })

        data = self.client.get(f"/api/dashboard?month={today[:7]}").get_json()

        self.assertEqual(data["income"], 0)
        self.assertEqual(data["expenses"], 120)
        self.assertEqual(data["balance"], 880)

    def test_goal_contributions_update_saved_amount(self):
        create = self.client.post("/api/goals", json={"title": "Laptop", "target": "900"})
        self.assertEqual(create.status_code, 201)
        self.client.post("/api/goals/1/contributions", json={"amount": "75.25"})

        data = self.client.get(f"/api/dashboard?month={date.today():%Y-%m}").get_json()

        self.assertEqual(data["goals"][0]["saved"], 75.25)
        self.assertEqual(data["goals"][0]["target"], 900)

    def test_transactions_can_be_edited_deleted_and_cleared_without_removing_other_data(self):
        today = date.today().isoformat()
        edited_date = date(date.today().year - 1, 1, 15).isoformat()
        self.client.post("/api/transactions", json={
            "type": "income", "description": "Campus job", "category": "Other",
            "amount": "1000", "date": today,
        })
        self.client.post("/api/transactions", json={
            "type": "expense", "description": "Books", "category": "Education",
            "amount": "50", "date": today,
        })
        self.client.post("/api/budget", json={"month": today[:7], "amount": "300"})
        self.client.post("/api/goals", json={"title": "Laptop", "target": "900"})
        records = self.client.get(f"/api/dashboard?month={today[:7]}").get_json()["recent_transactions"]
        income_id = next(item["id"] for item in records if item["type"] == "income")
        expense_id = next(item["id"] for item in records if item["type"] == "expense")

        updated = self.client.put(f"/api/transactions/{income_id}", json={
            "type": "expense", "description": "Course materials", "category": "Education",
            "amount": "120.50", "date": edited_date,
        })
        self.assertEqual(updated.status_code, 200)
        data = self.client.get(f"/api/dashboard?month={today[:7]}").get_json()
        self.assertEqual(data["income"], 0)
        self.assertEqual(data["expenses"], 50)
        self.assertEqual(data["balance"], -170.5)
        self.assertEqual(data["budget_remaining"], 250)
        edited = next(item for item in data["recent_transactions"] if item["id"] == income_id)
        self.assertEqual(edited["type"], "expense")
        self.assertEqual(edited["description"], "Course materials")
        self.assertEqual(edited["category"], "Education")
        self.assertEqual(edited["amount"], 120.5)
        self.assertEqual(edited["date"], edited_date)

        deleted = self.client.delete(f"/api/transactions/{expense_id}")
        self.assertEqual(deleted.status_code, 200)
        cleared = self.client.delete("/api/transactions")
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.get_json()["deleted"], 1)
        empty_dashboard = self.client.get(f"/api/dashboard?month={today[:7]}").get_json()
        self.assertEqual(empty_dashboard["income"], 0)
        self.assertEqual(empty_dashboard["expenses"], 0)
        self.assertEqual(empty_dashboard["balance"], 0)
        self.assertEqual(empty_dashboard["budget"], 300)
        self.assertEqual(len(empty_dashboard["goals"]), 1)

    def test_transaction_mutations_are_scoped_to_the_signed_in_candidate(self):
        today = date.today().isoformat()
        created = self.client.post("/api/transactions", json={
            "type": "expense", "description": "Books", "category": "Education",
            "amount": "25", "date": today,
        })
        transaction_id = self.client.get(
            f"/api/dashboard?month={today[:7]}"
        ).get_json()["recent_transactions"][0]["id"]
        other = finance_app.app.test_client()
        other.post("/register", data={
            "name": "Student Two",
            "email": "second@example.edu",
            "password": "another-password-123",
            "confirm_password": "another-password-123",
        })

        self.assertEqual(created.status_code, 201)
        self.assertEqual(other.delete(f"/api/transactions/{transaction_id}").status_code, 404)
        self.assertEqual(other.put(f"/api/transactions/{transaction_id}", json={
            "type": "income", "description": "Not mine", "category": "Other",
            "amount": "25", "date": today,
        }).status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/dashboard?month={today[:7]}").get_json()["expenses"],
            25,
        )

    def test_savings_goals_can_be_created_with_progress_and_updated(self):
        created = self.client.post("/api/goals", json={
            "title": "Laptop", "target": "1000", "saved": "125.50",
        })
        self.assertEqual(created.status_code, 201)
        updated = self.client.put("/api/goals/1", json={
            "title": "New laptop", "target": "1200", "saved": "450",
            "deadline": "2027-06-01",
        })
        self.assertEqual(updated.status_code, 200)
        goal = self.client.get(
            f"/api/dashboard?month={date.today():%Y-%m}"
        ).get_json()["goals"][0]
        self.assertEqual(goal["title"], "New laptop")
        self.assertEqual(goal["target"], 1200)
        self.assertEqual(goal["saved"], 450)
        self.assertEqual(goal["remaining"], 750)
        self.assertEqual(goal["deadline"], "2027-06-01")

        exceeds_target = self.client.put("/api/goals/1", json={
            "title": "New laptop", "target": "100", "saved": "101",
        })
        self.assertEqual(exceeds_target.status_code, 400)
        over_contribution = self.client.post(
            "/api/goals/1/contributions", json={"amount": "751"}
        )
        self.assertEqual(over_contribution.status_code, 400)

    def test_budget_upsert_and_database_persistence(self):
        month = date.today().strftime("%Y-%m")
        self.assertEqual(
            self.client.post("/api/budget", json={"month": month, "amount": "300"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/budget", json={"month": month, "amount": "425"}).status_code,
            200,
        )
        with finance_app.app.app_context():
            finance_app.init_db()
        data = self.client.get(f"/api/dashboard?month={month}").get_json()
        self.assertEqual(data["budget"], 425)

    def test_candidate_data_is_isolated_from_other_candidates(self):
        today = date.today().isoformat()
        transaction = self.client.post("/api/transactions", json={
            "type": "expense", "description": "Books", "category": "Education",
            "amount": "120", "date": today,
        })
        goal = self.client.post("/api/goals", json={"title": "Laptop", "target": "900"})
        self.client.post(
            "/api/budget",
            json={"month": today[:7], "amount": "300"},
        )
        self.assertEqual(transaction.status_code, 201)
        self.assertEqual(goal.status_code, 201)

        second_candidate = finance_app.app.test_client()
        second_candidate.post(
            "/register",
            data={
                "name": "Student Two",
                "email": "second@example.edu",
                "password": "another-password-123",
                "confirm_password": "another-password-123",
            },
        )

        data = second_candidate.get(f"/api/dashboard?month={today[:7]}").get_json()
        self.assertEqual(data["expenses"], 0)
        self.assertIsNone(data["budget"])
        self.assertEqual(data["goals"], [])
        self.assertEqual(
            second_candidate.post(
                "/api/goals/1/contributions", json={"amount": "5"}
            ).status_code,
            404,
        )

    def test_authentication_and_admin_role_are_enforced(self):
        anonymous = finance_app.app.test_client()
        self.assertEqual(anonymous.get("/").status_code, 302)
        self.assertEqual(anonymous.get("/api/dashboard").status_code, 401)

        runner = finance_app.app.test_cli_runner()
        result = runner.invoke(
            args=["create-admin"],
            input=(
                "Finance Admin\nadmin@example.edu\n"
                "admin-password-123\nadmin-password-123\n"
            ),
        )
        self.assertEqual(result.exit_code, 0, result.output)

        admin = finance_app.app.test_client()
        login = admin.post(
            "/login",
            data={"email": "admin@example.edu", "password": "admin-password-123"},
            follow_redirects=True,
        )
        self.assertEqual(login.status_code, 200)
        self.assertIn(b"Candidate accounts", login.data)
        self.assertIn(b"Student One", login.data)
        self.assertEqual(admin.get("/api/dashboard").status_code, 403)

    def test_registration_rejects_duplicate_accounts_and_short_passwords(self):
        duplicate = finance_app.app.test_client().post(
            "/register",
            data={
                "name": "Duplicate",
                "email": "STUDENT@example.edu",
                "password": "student-password-123",
                "confirm_password": "student-password-123",
            },
        )
        self.assertIn(b"already exists", duplicate.data)

        short_password = finance_app.app.test_client().post(
            "/register",
            data={
                "name": "New Student",
                "email": "new@example.edu",
                "password": "short",
                "confirm_password": "short",
            },
        )
        self.assertIn(b"between 10 and 128 characters", short_password.data)

    def test_existing_finance_records_are_given_to_first_candidate(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.db"
        legacy = sqlite3.connect(legacy_path)
        legacy.executescript(
            """
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                transaction_date TEXT NOT NULL
            );
            CREATE TABLE budgets (
                month TEXT PRIMARY KEY,
                amount_cents INTEGER NOT NULL
            );
            CREATE TABLE savings_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                target_cents INTEGER NOT NULL,
                saved_cents INTEGER NOT NULL DEFAULT 0,
                deadline TEXT
            );
            """
        )
        today = date.today().isoformat()
        legacy.execute(
            """
            INSERT INTO transactions (type, description, category, amount_cents, transaction_date)
            VALUES ('expense', 'Legacy books', 'Education', 2500, ?)
            """,
            (today,),
        )
        legacy.execute(
            "INSERT INTO budgets (month, amount_cents) VALUES (?, 10000)",
            (today[:7],),
        )
        legacy.execute(
            """
            INSERT INTO savings_goals (title, target_cents, saved_cents)
            VALUES ('Legacy laptop', 50000, 5000)
            """
        )
        legacy.commit()
        legacy.close()
        finance_app.DATABASE = legacy_path

        with finance_app.app.app_context():
            finance_app.init_db()
        first_candidate = finance_app.app.test_client()
        first_candidate.post(
            "/register",
            data={
                "name": "First Candidate",
                "email": "first@example.edu",
                "password": "candidate-password-123",
                "confirm_password": "candidate-password-123",
            },
        )
        data = first_candidate.get(f"/api/dashboard?month={today[:7]}").get_json()

        self.assertEqual(data["expenses"], 25)
        self.assertEqual(data["budget"], 100)
        self.assertEqual(data["goals"][0]["saved"], 50)

    def test_rejects_invalid_transaction_amount_and_category(self):
        response = self.client.post("/api/transactions", json={
            "type": "expense", "description": "Invalid", "category": "Food",
            "amount": "-5", "date": date.today().isoformat(),
        })
        self.assertEqual(response.status_code, 400)
        invalid_category = self.client.post("/api/transactions", json={
            "type": "expense", "description": "Invalid category", "category": "Rent",
            "amount": "5", "date": date.today().isoformat(),
        })
        self.assertEqual(invalid_category.status_code, 400)
        sub_cent = self.client.post("/api/transactions", json={
            "type": "expense", "description": "Too small", "category": "Food",
            "amount": "0.001", "date": date.today().isoformat(),
        })
        self.assertEqual(sub_cent.status_code, 400)

    def test_rejects_invalid_month_and_non_object_body(self):
        response = self.client.get("/api/dashboard?month=not-a-month")
        self.assertEqual(response.status_code, 400)
        non_object = self.client.post("/api/transactions", json=["not", "an", "object"])
        self.assertEqual(non_object.status_code, 400)
        invalid_filter = self.client.get("/api/dashboard?type=budget")
        self.assertEqual(invalid_filter.status_code, 400)


if __name__ == "__main__":
    unittest.main()
