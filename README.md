# Expense Tracker

## Configure MongoDB

The app stores sections and their expenses in the `expense_tracker` MongoDB
database by default. Set `MONGO_URI` in the environment before starting Flask.
You can optionally set `MONGO_DB_NAME` to use a different database.
On first visit, enter a username to keep that username's sections and expenses
separate from other usernames on the same site. The browser remembers the last
username; use **Switch user** to enter another one. Usernames are identifiers,
not passwords, so this does not provide authentication or privacy from someone
who knows another username.

Existing records without a username (including imported SQLite records) are
assigned to the `default` username during the first connection after upgrading.

In PowerShell, set the connection string for the current terminal session:

```powershell
$env:MONGO_URI = "mongodb+srv://<username>:<password>@<cluster-host>/"
python app.py
```

Keep the real connection string in an environment variable or secret manager;
do not commit it to source control. The first successful connection imports
existing sections and expenses from `expenses.db` into MongoDB.

Install dependencies with `python -m pip install -r requirements.txt`.
