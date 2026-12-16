# Original Project 13 requirement checklist

The latest assignment brief supersedes the original technology choices below. The delivered app uses HTML, CSS, and JavaScript on Vercel, Django on Render, MongoDB Atlas through PyMongo, and tracker-managed email/password accounts. See README.md for the current setup.

Source: **110 Client-Server Project Topics Implementation Tasks.xlsx**, Topics sheet, row 14. The companion assignment lists the project under MUNEZERO Grace, registration 223009957.

| Assignment requirement | Implemented feature | Verification |
|---|---|---|
| Supabase children and doses with keys and required fields | MongoDB migrations create `children`, `doses`, schedule and related tables. The vaccine name is normalized through the schedule. `given_date` stays nullable until recorded. | Check Django migrations and confirm the collections and unique indexes in Atlas. |
| Ten sample rows | The SQLite seed adds ten fictional children, three practice schedules and demo accounts. | Run `seed_demo` and check the profiles list. Seed production only with separately approved fictional records. |
| Guardian row isolation | Django scopes API lookups to the signed-in guardian or assigned worker. The browser accesses the data through Django. | Django authorization tests and the two-account hosted checks in the README. |
| GET, POST and PATCH | Profiles support list, create, detail and update. Vaccination completion and correction use PATCH. | Run the profile, dose and catalog API tests. Records are preserved for audit. |
| Server generates due dates | Each active schedule's offset is applied to the profile birth date. Schedule changes affect pending doses. | Create a profile, inspect the three generated dates and update a schedule. |
| Prevent duplicate doses, return 400 and 404 | The database enforces one scheduled dose per child and the first administration uses a conditional update. | Repeat the PATCH. The second response is 400 with a clear message. A missing dose yields 404. |
| Overdue doses per sector | The worker dashboard totals overdue doses among assigned profiles. | Run the analytics test and inspect the dashboard. |
| Next.js list, create and detail with interactive timeline | A Next.js static export serves the frontend shell, and the interactive client loads records, forms and status timelines from Django. | Build Next.js, start Django and exercise the four routes. Local standalone mode uses the same client assets. |
| Loading, empty and error states | The client shows request progress, empty lists and actionable errors. | Search with an unknown name and try an invalid or duplicate operation. |
| Supabase signup and login with roles | Signup defaults to guardian. Trusted database operators grant worker access. Django checks each bearer token and applies role and scope. | Local auth tests, mocked provider tests and live email and permission checks after deployment. |
| Pagination, role checks and five tests | Server pagination and role checks. The automated suite exceeds five tests. | Run Django tests. Create an 11th profile and use the next page. |
| Classroom partner contract and mock-first activity | The API contract appears below. The classroom seed and tests support the exercise. | Agree on the contract with a partner, then record what changed between fictional UI data and API responses. Completion of the partner activity remains for the class. |
| Deploy the Next.js frontend | Render configuration builds Next.js and serves the export through the same Django service. | Verify the Render build log and browse the live URLs after provisioning. |

## Assignment ambiguities resolved

- The course says **nurse** and **guardian**. The interface uses **health worker** and **patient or guardian**. Access matches the two roles specified in the brief.
- The sheet does not specify a national schedule, appointment rules, a clinical protocol or how to assign workers. The demo uses fictional schedules. Appointment times are entered in Kigali time. A trusted operator assigns existing profiles. Workers who create a new profile are assigned to that profile.
- The sheet requests sample rows in Supabase and Next.js deployment. The delivered seed targets local SQLite and the deployment configuration targets a separate production project. Hosted testing requires MongoDB Atlas, Supabase Auth and Render access.
- A complete printable record includes doses, dates and the worker associated with each administered dose. Internal correction reasons stay in the authorized worker's on-screen history.

## Dose contract and break-it challenge

Use `PATCH /api/profiles/{profile_id}/doses/{dose_id}` with a health worker bearer token and JSON `{"given_date":"YYYY-MM-DD"}`. Use a fictional profile assigned to the worker.

| Situation | Response |
|---|---|
| Valid first request | 200 with the dose record, including `status: "completed"` and `given_date`. |
| Same dose recorded again | 400 with `{"error":"This dose has already been recorded."}`. |
| Missing dose or profile outside the worker's assignments | 404. |
| Guardian attempts to record a dose | 403. |
| Correction | Use the same PATCH with `action: "correct"`, new `given_date` and `reason`. The original administration worker is retained and the correction gets its own audit entry. |

Send the second PATCH directly after the first. The server rejects it without relying on the browser to hide the button. Hosted access isolation and email checks are separate from the local test suite.
