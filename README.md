# Vaccination Schedule Tracker

Project 13, a client-server course assignment. Django owns authentication checks, database writes and schedule calculations. Next.js exports the application shell. Django serves it and the frontend assets from one origin. For a quick Windows demo, Django serves the same interactive interface without a Node build.

Use fictional data for this assignment. Demo dose names and intervals are invented. Treat configured schedules as tracking data and leave clinical decisions to qualified health workers.

## Run on Windows

Install Python 3.12 or later and open PowerShell in the extracted project folder.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:TRACKER_DEMO = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Open **http://127.0.0.1:8000**. Use the buttons on the sign-in page or enter these fictional credentials.

| Account | Email | Password |
|---|---|---|
| Patient or guardian | guardian@demo.example | Classroom13! |
| Health worker and catalog manager | worker@demo.example | Classroom13! |

For a demo registration, use a new fictional address such as `student2@demo.example`. The confirmation screen displays the demo code. Resend issues another code. Demo mode stores data in local SQLite and sends no email. Re-running the seed avoids duplicating profiles and dose records.

## Test

```powershell
$env:TRACKER_DEMO = "1"
.\.venv\Scripts\python.exe manage.py test --verbosity 2
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

To test the Next.js shell locally, install Node.js 22, then run `npm install` and `npm run build` inside `frontend`. Restart Django and open the same URL. Django uses the exported files when present. Run the built application at its Django URL so frontend and API use the same origin.

## Publish to a new GitHub repository

Create a private or public **empty** repository named `vaccination-schedule-tracker` on your GitHub account. In the workspace copy the repository is already initialized. If starting from the extracted source ZIP, initialize it first.

```powershell
git init -b main
git add .
git commit -m "Build Project 13 Vaccination Schedule Tracker"
git remote add origin https://github.com/YOUR-GITHUB-USERNAME/vaccination-schedule-tracker.git
git push -u origin main
```

In the existing workspace repository, begin with `git remote add origin`. Use your own GitHub account and authenticate through the Git prompt. Keep environment files, database dumps and SMTP credentials out of Git.

## Configure MongoDB Atlas

1. In Atlas create or choose a cluster for this tracker. Under **Database Access**, create an application user with read/write access to the tracker database.
2. Under **Network Access**, allow the outbound addresses of your Render service. Under **Connect → Drivers**, copy the Python driver connection URI and replace the password placeholder with the URL-encoded database-user password.
3. Set the URI in Render as `MONGODB_URI`. Set `MONGODB_DATABASE` to `vaccination_tracker` unless you chose a different name. Django applies the MongoDB migrations at startup. Start with a new database for this version. Existing PostgreSQL records require a separate migration.
4. Verify the hosted app can register a test profile and reload it after a restart. Confirm that a second account cannot view that profile.

## Configure Supabase for sign-in

1. Create a new project for the tracker. Copy the project URL and publishable key from **Connect** or **Project Settings → API Keys**.
2. In **Authentication → Providers → Email**, enable email/password and **Confirm email**. In **URL Configuration**, set the Site URL to the Render URL once assigned. Use the final HTTPS origin without a trailing slash.
3. Under **Authentication → Emails**, configure **Custom SMTP** with your mail provider's verified sender address, hostname, port and SMTP credentials. Complete the sender domain validation required by that provider. Keep those credentials in the Supabase dashboard.
4. In **Authentication → Emails → Templates → Confirm sign up**, set the subject to `Confirm your Tracker account` and include `<p>Your confirmation code is <strong>{{ .Token }}</strong>.</p>`. Keep the template and sender name free of patient or vaccination information. The app confirms accounts using the one-time code.

## Deploy the separate Render service

1. Open **Render → New → Blueprint**. Connect the new GitHub repository, choose `main`, and use the root `render.yaml`. This creates a separate Docker web service that builds Next.js, runs Django migrations and starts Gunicorn.
2. In the setup form or service **Environment** page, set `MONGODB_URI`, `MONGODB_DATABASE`, `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`. Render generates `DJANGO_SECRET_KEY`. Leave `TRACKER_DEMO` unset. The service uses Render's generated hostname and HTTPS URL. If adding a custom domain, set `DJANGO_ALLOWED_HOSTS` and `TRACKER_ORIGIN` to include the custom hostname and exact HTTPS origin respectively, then update Supabase's Site URL.
3. Deploy and open the service URL. Check `/api/config` reports `{"demo":false}` and check the landing page, registration and sign-in. Avoid enabling request-body logging or sending request headers to logging providers.
4. In a secure PowerShell terminal, set the same production database and Django settings using environment variables. Ensure `TRACKER_DEMO` is unset. Use this terminal for the trusted operator commands below. Run `manage.py showmigrations tracker` to check that the MongoDB migration applied.

## Administer health worker access

1. Verify the worker identity and authorization outside the app. In the dedicated Supabase project's **Authentication → Users**, match the approved worker's confirmed email and copy their user UUID. Public registration always starts with patient or guardian access.
2. In the trusted operator terminal, run `python manage.py manage_worker grant WORKER_UUID --label "Approved display name"`. Append `--catalog` only for an authorized catalog manager.
3. Patients or guardians can share their account ID from their dashboard with an authorized worker for a new profile. To grant access to an existing profile, use `python manage.py manage_worker assign WORKER_UUID --profile PROFILE_ID` after verifying consent and the assignment. Use `unassign` with the same parameters to remove access. Profile IDs are present in the authorized `/api/profiles` JSON response. A worker who registers a new profile is assigned to it automatically.
4. Review scope changes with a second worker account. Sign in with the first worker, check their assigned profiles, and confirm the second worker receives 404 for those profile IDs until assigned.

## Verify live email and permissions

- Register with a fresh email address you control that is outside the Supabase project team. Confirm that early sign-in tells you to verify your email. Use **Resend code** after the configured cooldown and check the inbox and spam folder. Enter the newest code. Sign in and verify the patient or guardian dashboard opens.
- Repeat with a second account. Create a fictional profile on the first account and verify the second cannot fetch its details, including by calling the Django API with the second account's bearer token. Verify the same isolation between two health workers with different assignments.
- Test appointments separately from doses. After recording a dose, repeat the direct API request and verify the second call returns 400. Open the record's print preview on desktop and a phone-sized viewport.

See [PROJECT_13.md](PROJECT_13.md) for the requirement mapping, endpoint contract and classroom checks.
