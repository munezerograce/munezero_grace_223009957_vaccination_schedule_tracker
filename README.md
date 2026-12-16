# Vaccination Schedule Tracker

Developed by MUNEZERO GRACE | Reg. No. 223009957

An original Project 13 app with a calendar and list view, account confirmation, password recovery, provider approval, appointment management, and printable vaccination records. The classroom demo uses fictional profiles and practice entries.

## Windows demo

Install Python 3.12 or later. Extract the ZIP and double-click `Start_Demo.cmd`, or run these commands from the project root in PowerShell.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "Django>=5.2,<5.3"
$env:TRACKER_DEMO = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Keep the terminal open and visit http://127.0.0.1:8000/. The demo uses SQLite and displays confirmation codes and reset links on screen. The seeded demo credentials all use `Classroom13!`.

| Role | Demo email |
|---|---|
| Patient or guardian | guardian@demo.example |
| Provider | worker@demo.example |
| Administrator | admin@demo.example |

Patients and guardians start on the calendar and can manage their own profiles and dependents. Providers can register new assigned profiles and work with existing assigned profiles. Patients request provider access from Account settings. Administrators grant or revoke the provider role and manage assignments from Provider access. A provider can send an optional email reminder for an upcoming appointment when the patient or guardian has opted in.

## Database and schedules

The hosted backend uses the official Django MongoDB backend, which connects through PyMongo, and a database named `vaccination_schedule_tracker`. Django migrations in `tracker/mongo_migrations` create the collection indexes for unique accounts, schedules and doses, and for patient dates and appointment status. MongoDB document IDs appear as strings in the API. Application checks restrict access to records by role and assignment.

For production, start with a dedicated Atlas database. Create an application database user and allow the Render service's outbound IP ranges in Atlas Network Access. Copy the Python driver connection URI, substitute the URL-encoded database password, and set it as `MONGODB_URI` in Render. Keep it server-side.

Authorized staff enter dose schedules in the Vaccine catalog. When using a published schedule, record its official source and version. Scheduled dates and dose administration dates are stored separately. The demo intervals belong to fictional practice schedules.

## Deploy

1. Use the `grace-main` branch of [Grace’s GitHub repository](https://github.com/munezerograce/munezero_grace_223009957_vaccination_schedule_tracker). The project root contains `render.yaml`.
2. In Render, create a Blueprint from that repository. The Docker image starts by running Django migrations. Enter `MONGODB_URI`, `TRACKER_ORIGIN` (the exact HTTPS Vercel origin without a final slash), `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM`. Render generates `DJANGO_SECRET_KEY`. Set `SMTP_PORT` and `SMTP_USE_TLS` if your SMTP provider uses settings different from the example. Leave `TRACKER_DEMO` unset.
3. In Vercel, import the same repository as an **Other** project with Root Directory `web`. The files in that directory are plain HTML, CSS and JavaScript. Set `RENDER_BACKEND_URL` to the HTTPS Render service origin. The function under `web/api` forwards browser requests to Render, including the authorization header. If the final Vercel URL differs from the original choice, update `TRACKER_ORIGIN` on Render to match it.
4. Verify `/api/config` on the Render and Vercel URLs returns `{"demo":false}`. Then sign up using an email address you control, confirm it, sign in, and test a password reset. Run `python manage.py grant_admin YOUR_CONFIRMED_EMAIL` from a trusted environment with access to the same Atlas database. Approve a test provider, assign a fictional profile, schedule and reschedule a visit, and record a dose. Reload the app and confirm the record persists. Verify a second patient cannot access the first patient's records.

From an initialized local Git workspace, run:

```powershell
git remote add origin https://github.com/munezerograce/munezero_grace_223009957_vaccination_schedule_tracker.git
git push -u origin grace-main
```

If starting from the ZIP, run `git init -b grace-main`, `git add .`, and `git commit -m "Build Vaccination Schedule Tracker"` first.

## Local tests

```powershell
$env:TRACKER_DEMO = "1"
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

Local tests exercise account confirmation, single-use password reset and session revocation, provider approval and record isolation, appointment updates, dose recording, and retrieval of stored records. Hosted Atlas, SMTP, and the Vercel-to-Render connection require live configuration and separate verification.
