(() => {
  "use strict";
  const app = document.querySelector("#app");
  if (!app || app.dataset.ready) return;
  app.dataset.ready = "true";
  const statuses = ["upcoming", "due", "overdue", "completed"];
  const statusLabels = { upcoming: "Scheduled", due: "Due Soon", overdue: "Overdue",
    completed: "Completed", rescheduled: "Rescheduled", scheduled: "Scheduled",
    attended: "Attended", cancelled: "Cancelled" };
  const state = { token: sessionStorage.getItem("tracker-session") || "", user: null, demo: false,
    page: 1, q: "", filter: "", busy: false };
  let main;
  let feedback;
  const fmt = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Kigali" });

  function node(tag, attrs = {}, ...children) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === false) continue;
      if (key === "className") el.className = value;
      else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
      else el.setAttribute(key, value === true ? "" : String(value));
    }
    for (const child of children.flat(Infinity)) {
      if (child !== null && child !== undefined) el.append(child);
    }
    return el;
  }
  const heading = (label, level = 2) => node("h" + level, {}, label);
  const paragraph = (label) => node("p", {}, label);
  const link = (label, route, className = "") => node("a", { href: route, className }, label);
  const button = (label, action, outline = false) =>
    node("button", { type: "button", className: outline ? "outline" : "", onclick: action }, label);
  const group = (...children) => node("div", { className: "actions" }, ...children);
  const panel = (...children) => node("section", { className: "panel" }, ...children);
  const badge = (value) => node("span", { className: "badge " + value }, statusLabels[value] || value);
  const field = (label, name, type = "text", value = "", extra = {}) =>
    node("label", {}, label, node("input", { name, type, value, required: true, ...extra }));
  function select(label, name, options, selected) {
    return node("label", {}, label, node("select", { name }, options.map(([value, title]) =>
      node("option", { value, selected: selected === value }, title))));
  }
  function form(fields, action, label, after) {
    return node("form", { onsubmit: (event) => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.currentTarget));
      run(async () => { await action(values); if (after) await after(); });
    } }, fields, node("button", { type: "submit" }, label));
  }
  function note(message, error = false) {
    feedback.setAttribute("role", error ? "alert" : "status");
    feedback.className = message ? (error ? "feedback error" : "feedback") : "";
    feedback.textContent = message;
  }
  function display(content) { main.replaceChildren(content); }
  function run(action) {
    if (state.busy) return;
    state.busy = true;
    const affected = [...app.querySelectorAll("button:not(:disabled)")];
    affected.forEach((item) => { item.disabled = true; });
    note("Working…");
    Promise.resolve().then(action).then(() => {
      if (feedback.textContent === "Working…") note("");
    }).catch((error) => {
      if (error.status === 401 && state.token) {
        sessionStorage.removeItem("tracker-session");
        state.token = "";
        location.assign("/login");
        return;
      }
      note(error.message === "Failed to fetch" ? "Could not reach the tracker. Try again." : error.message, true);
    }).finally(() => {
      state.busy = false;
      affected.forEach((item) => { item.disabled = false; });
    });
  }
  async function api(path, method = "GET", data) {
    const headers = state.token ? { Authorization: "Bearer " + state.token } : {};
    if (data !== undefined) headers["Content-Type"] = "application/json";
    const response = await fetch("/api/" + path, { method, headers,
      body: data === undefined ? undefined : JSON.stringify(data), cache: "no-store" });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(result.error || "The request failed. Try again.");
      error.status = response.status;
      throw error;
    }
    return result;
  }
  function layout() {
    const brand = link("Vaccination Schedule Tracker", "/", "brand");
    const nav = state.user ? group(badge(state.user.role), button("Sign out", () => {
      sessionStorage.removeItem("tracker-session");
      location.assign("/login");
    }, true)) : group(link("Sign in", "/login"), link("Register", "/register", "cta"));
    feedback = node("div", { role: "status" });
    main = node("main", { id: "content" });
    const banner = state.demo ? node("aside", { className: "demo" }, "Classroom demo · Use fictional data only") : null;
    app.replaceChildren(link("Skip to content", "#content", "skip"),
      node("header", {}, node("div", { className: "bar" }, brand, node("nav", { "aria-label": "Account" }, nav))),
      banner, node("div", { className: "workspace" }, feedback, main),
      node("footer", {}, "Developed by MUNEZERO GRACE | Reg. No. 223009957"));
  }
  function landing() {
    display(node("div", {},
      node("section", { className: "hero" }, node("div", {},
        heading("Vaccination schedules and records", 1),
        paragraph("Keep track of dose dates, appointments and vaccination history in one place."),
        group(link("Sign in", "/login", "cta"), link("Create an account", "/register", "light"))),
        node("div", { className: "hero-art", "aria-hidden": "true" }, node("span", {}, "+"))),
      node("div", { className: "cards" },
        panel(heading("Patients and guardians"), paragraph("Manage your profile or dependents, see what is due and print vaccination records.")),
        panel(heading("Health workers"), paragraph("Manage assigned profiles, schedule appointments and record administered doses.")))));
  }
  function signedIn(token) {
    sessionStorage.setItem("tracker-session", token);
    location.assign("/dashboard");
  }
  function confirmation(email, initial) {
    const message = initial.demo_code ? "Demo confirmation code: " + initial.demo_code : initial.message;
    const emailInput = field("Email address", "email", "email", email, { autocomplete: "email" });
    const codeInput = field("Confirmation code", "code", "text", "", { inputmode: "numeric", autocomplete: "one-time-code" });
    const section = panel(heading("Confirm your email", 1), paragraph("Enter the code from your confirmation email."),
      form([emailInput, codeInput], async (data) => {
        const result = await api("auth/confirm", "POST", data);
        account(false, data.email);
        note(result.message);
      }, "Confirm email"),
      group(button("Resend code", () => run(async () => {
        const address = emailInput.querySelector("input").value;
        const result = await api("auth/resend", "POST", { email: address });
        note(result.demo_code ? "Demo confirmation code: " + result.demo_code : result.message);
      }), true), link("Back to sign in", "/login")));
    section.classList.add("account");
    display(section);
    note(message || "");
  }
  function account(register, email = "") {
    const section = panel(heading(register ? "Create an account" : "Sign in", 1),
      paragraph(register ? "Create a patient or guardian account." : "Access your dashboard."),
      form([register ? select("Account type", "account_type", [["patient", "Patient"], ["guardian", "Guardian"]], "patient") : null,
        field("Email address", "email", "email", email, { autocomplete: "email" }),
        field("Password", "password", "password", "", { minlength: 8, maxlength: 72, autocomplete: register ? "new-password" : "current-password" })],
      async (data) => {
        const result = await api("auth/" + (register ? "signup" : "login"), "POST", data);
        if (register) confirmation(data.email, result);
        else signedIn(result.access_token);
      }, register ? "Register" : "Sign in"),
      group(link(register ? "Already registered? Sign in" : "Create an account", register ? "/login" : "/register"),
        register ? null : link("Forgot password?", "/forgot-password"),
        button("Confirm or resend email code", () => confirmation(email, {}), true)));
    if (!register && state.demo) section.append(node("aside", { className: "demo-box" }, heading("Demo accounts", 2),
      paragraph("Password for both: Classroom13!"),
      group(...[["Guardian", "guardian@demo.example"], ["Health worker", "worker@demo.example"],
        ["Administrator", "admin@demo.example"]].map(([label, address]) =>
        button(label, () => run(async () => signedIn((await api("auth/login", "POST",
          { email: address, password: "Classroom13!" })).access_token)), true)))));
    section.classList.add("account");
    display(section);
  }
  function passwordPage(reset) {
    const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";
    const fields = reset
      ? [field("New password", "password", "password", "", { minlength: 8, maxlength: 72, autocomplete: "new-password" })]
      : [field("Account email", "email", "email", "", { autocomplete: "email" })];
    const section = panel(heading(reset ? "Set a new password" : "Reset your password", 1),
      form(fields, async (data) => {
        if (reset) data.token = token;
        const result = await api("auth/" + (reset ? "reset" : "forgot"), "POST", data);
        note(result.message);
        if (result.demo_reset_path) section.append(link("Open demo reset link", result.demo_reset_path));
        if (reset) history.replaceState(null, "", "/reset-password");
      }, reset ? "Change password" : "Send reset link"), link("Back to sign in", "/login"));
    section.classList.add("account");
    display(section);
  }
  function navigation() {
    return node("nav", { className: "actions dashboard-nav", "aria-label": "Dashboard" },
      button("Calendar", () => run(calendar), true),
      button("Profiles", () => run(list), true),
      button("Vaccination queue", () => run(queue), true),
      button("Add profile", () => profileForm()),
      button("Account settings", () => accountSettings(), true),
      state.user.account_type === "guardian" ? button("Guardian invitations", () => run(guardianInvitations), true) : null,
      state.user.administrator ? button("Provider access", () => run(providers), true) : null,
      ...(state.user.worker ? [button("Overdue by sector", () => run(analytics), true),
        button("Vaccine catalog", () => run(catalog), true)] : []));
  }
  function dashboard(content) {
    display(node("div", {}, node("div", { className: "dashboard-title" },
      heading(state.user.administrator ? "Administrator dashboard" : state.user.worker ? "Provider dashboard" :
        { patient: "Patient dashboard", guardian: "Guardian dashboard" }[state.user.account_type] || "Patient and guardian dashboard", 1),
      state.user.worker ? null : node("details", {}, node("summary", {}, "My account ID"),
        paragraph(state.user.account_type === "guardian"
          ? "Give this ID to a patient so they can invite you to review their record."
          : "Share this ID with your health worker when they register a profile."), node("code", {}, state.user.id))),
    navigation(), content));
  }
  function accountSettings() {
    dashboard(panel(heading("Account settings"),
      form([select("Email reminders", "enabled", [["yes", "Enabled"], ["no", "Disabled"]],
        state.user.email_reminders ? "yes" : "no")], async ({ enabled }) => {
        state.user = await api("me", "PATCH", { email_reminders: enabled === "yes" });
        accountSettings(); note("Email preference saved.");
      }, "Save preference"),
      state.user.worker || state.user.administrator ? null : state.user.provider_requested
        ? paragraph("Provider access has been requested.") : button("Request provider access", () => run(async () => {
          state.user = await api("me", "PATCH", { request_provider: true }); accountSettings();
        }), true)));
  }
  async function providers() {
    const { items } = await api("providers");
    dashboard(panel(heading("Provider access"), items.length ? items.map((item) => {
      async function change(action, values = {}) {
        await api("providers", "PATCH", { user_id: item.id, action, ...values });
        await providers();
        note("Provider access updated.");
      }
      return panel(heading(item.email, 3), paragraph(item.approved ? "Approved provider" : "Awaiting approval"),
        item.approved ? group(button("Revoke access", () => run(() => change("revoke")), true)) :
          form([field("Provider name", "label"), select("Catalog access", "catalog",
            [["no", "Provider only"], ["yes", "Can manage schedules"]], "no")],
          ({ label, catalog }) => change("approve", { label, catalog: catalog === "yes" }), "Approve"),
        item.approved ? form([field("Patient profile ID", "profile_id"),
          select("Assignment", "action", [["assign", "Assign"], ["unassign", "Remove assignment"]], "assign")],
          ({ action, profile_id }) => change(action, { profile_id }), "Save assignment") : null);
    }) : paragraph("No provider requests.")));
  }
  const dateKey = (date) => date.toISOString().slice(0, 10);
  async function calendar(month = new Date(), filters = {}, listMode = false, page = 1) {
    const year = month.getUTCFullYear();
    const index = month.getUTCMonth();
    const first = new Date(Date.UTC(year, index, 1));
    const last = new Date(Date.UTC(year, index + 1, 0));
    const query = new URLSearchParams({ from: dateKey(first), to: dateKey(last), page, ...filters });
    const [data, upcoming] = await Promise.all([
      api("queue?" + query), api("queue?upcoming=1&status=overdue"),
    ]);
    if (!listMode) {
      let next = data.next;
      while (next) {
        query.set("page", next);
        const more = await api("queue?" + query);
        data.items.push(...more.items);
        next = more.next;
      }
    }
    const doseItems = data.items.map((dose) => ({
      date: dose.due_date, label: dose.profile_name + " · " + dose.vaccine + " #" + dose.number,
      status: dose.status, id: dose.profile_id,
    }));
    const visits = data.appointments.filter((visit) => !filters.q ||
      (visit.vaccine || "").toLowerCase().includes(filters.q.toLowerCase())).map((visit) => ({
        date: dateKey(new Date(new Date(visit.starts_at).getTime() + 7200000)),
        label: visit.profile_name + " · " + (visit.vaccine ? visit.vaccine + " #" + visit.number : "Appointment") +
          (visit.clinic ? " · " + visit.clinic : ""), status: visit.status, id: visit.profile_id,
      }));
    const entries = [...doseItems, ...(!filters.status || filters.status === "rescheduled" ? visits : [])]
      .sort((a, b) => a.date.localeCompare(b.date));
    const open = (item) => run(() => details(item.id));
    const controls = form([field("Profile ID", "profile", "text", filters.profile || "", { required: false }),
      field("Vaccine or patient name", "q", "search", filters.q || "", { required: false }),
      select("Status", "status", [["", "All"], ...[...statuses, "rescheduled"].map((key) => [key, statusLabels[key]])], filters.status || ""),
      field("From", "from", "date", filters.from || dateKey(first)),
      field("To", "to", "date", filters.to || dateKey(last))],
    (values) => calendar(month, values, listMode || values.from < dateKey(first) || values.to > dateKey(last)), "Apply filters");
    controls.className = "filters";
    const weekday = (first.getUTCDay() + 6) % 7;
    const days = Array.from({ length: last.getUTCDate() }, (_, i) => {
      const key = dateKey(new Date(Date.UTC(year, index, i + 1)));
      return node("div", { className: "calendar-day" }, node("time", { datetime: key }, String(i + 1)),
        entries.filter((entry) => entry.date === key).map((entry) =>
          button(entry.label + " · " + (statusLabels[entry.status] || entry.status), () => open(entry), true)));
    });
    const content = listMode ? (entries.length ? node("ul", { className: "timeline" }, entries.map((entry) =>
      node("li", {}, button(entry.label, () => open(entry), true), paragraph(entry.date), badge(entry.status)))) :
      paragraph("No entries match these filters.")) :
      node("div", { className: "calendar-grid" }, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((day) =>
        node("strong", { className: "weekday" }, day)),
      Array.from({ length: weekday }, () => node("div", { className: "calendar-filler", "aria-hidden": "true" })), days);
    dashboard(panel(heading(first.toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" })),
      node("div", { className: "cards" },
        panel(heading("Upcoming appointments"),
          upcoming.appointments.length ? upcoming.appointments.slice(0, 3).map((visit) =>
            node("p", {}, button(visit.profile_name + " · " + fmt.format(new Date(visit.starts_at)),
              () => run(() => details(visit.profile_id)), true))) : paragraph("No upcoming appointments.")),
        panel(heading("Overdue entries"), paragraph(String(upcoming.counts.overdue)),
          button("View overdue doses", () => run(() => queue("overdue")), true)),
        panel(heading("Vaccination history"), button("View completed doses", () => run(() => queue("completed")), true))),
      group(button("Previous month", () => run(() => calendar(new Date(Date.UTC(year, index - 1, 1)), {}, listMode)), true),
        button("Next month", () => run(() => calendar(new Date(Date.UTC(year, index + 1, 1)), {}, listMode)), true),
        button(listMode ? "Calendar view" : "List view", () => run(() => calendar(month, filters, !listMode)), true)),
      controls, content,
      listMode ? group(page > 1 ? button("Previous page", () => run(() => calendar(month, filters, true, page - 1)), true) : null,
        data.next ? button("Next page", () => run(() => calendar(month, filters, true, data.next)), true) : null) : null));
  }
  async function list() {
    const query = new URLSearchParams({ page: state.page, q: state.q, status: state.filter });
    const data = await api("profiles?" + query);
    const filters = form([field("Search by name or sector", "q", "search", state.q, { required: false }),
      select("Dose status", "status", [["", "All statuses"], ...statuses.map((x) => [x, x])], state.filter)],
    async (values) => { Object.assign(state, { q: values.q, filter: values.status, page: 1 }); await list(); }, "Apply filters");
    filters.className = "filters";
    const reminder = node("div", { className: "cards" }, ...[["Overdue doses", "overdue"],
      ["Due today", "due"], ["Due in the next 7 days", "soon"]].map(([label, key]) =>
      panel(node("strong", { className: "total" }, String(data.reminders[key])), paragraph(label))));
    const items = data.items.length ? node("ul", { className: "records" }, data.items.map((item) =>
      node("li", {}, button(item.name, () => run(() => details(item.id)), true), paragraph(item.sector)))) : paragraph("No profiles match this view.");
    dashboard(node("div", {}, reminder, panel(heading("Profiles"), filters, items,
      group(state.page > 1 ? button("Previous page", () => run(async () => { state.page--; await list(); }), true) : null,
        data.next ? button("Next page", () => run(async () => { state.page = data.next; await list(); }), true) : null))));
  }
  async function queue(status = "", search = "", page = 1) {
    const data = await api("queue?" + new URLSearchParams({ status, q: search, page }));
    const cards = node("div", { className: "cards queue-stages" }, statuses.map((stage) =>
      node("button", { type: "button", className: "outline queue-stage",
        "aria-pressed": String(stage === status), onclick: () => run(() => queue(stage, search)) },
      badge(stage), node("strong", {}, String(data.counts[stage])))));
    const filters = form([field("Search by profile or vaccine", "q", "search", search, { required: false })],
      ({ q }) => queue(status, q), "Search");
    filters.className = "filters";
    const items = data.items.length ? node("ul", { className: "timeline" }, data.items.map((dose) =>
      node("li", {}, node("div", {}, node("strong", {}, dose.profile_name), badge(dose.status),
        paragraph(dose.vaccine + " · Dose " + dose.number),
        paragraph(dose.given_date ? "Administered " + dose.given_date : "Due " + dose.due_date)),
      group(button("View profile", () => run(() => details(dose.profile_id)), true),
        state.user.worker && dose.status !== "completed"
          ? button("Record dose", () => doseForm({ id: dose.profile_id }, dose)) : null))))
      : paragraph("No doses match this view.");
    dashboard(panel(heading("Vaccination queue"), cards, filters,
      group(button("All statuses", () => run(() => queue("", search)), true),
        button("Refresh queue", () => run(() => queue(status, search, page)), true)), items,
      group(page > 1 ? button("Previous page", () => run(() => queue(status, search, page - 1)), true) : null,
        data.next ? button("Next page", () => run(() => queue(status, search, data.next)), true) : null)));
  }
  function profileForm(item) {
    const fields = [field("Name", "name", "text", item?.name, { maxlength: 100 }),
      field("Birth date", "birth_date", "date", item?.birth_date),
      field("Sector", "sector", "text", item?.sector, { maxlength: 80 })];
    if (!item && state.user.worker) fields.push(field("Patient or guardian account ID", "guardian_id", "text",
      state.demo ? "00000000-0000-4000-8000-000000000013" : "", { maxlength: 36 }));
    dashboard(panel(heading(item ? "Edit profile" : "Add profile"), form(fields, async (data) => {
      const result = await api(item ? "profiles/" + item.id : "profiles", item ? "PATCH" : "POST", data);
      await details(item ? item.id : result.id);
      note("Profile saved.");
    }, "Save profile")));
  }
  function doseForm(profile, dose) {
    const correcting = dose.status === "completed";
    const fields = [field("Administration date", "given_date", "date", dose.given_date || "")];
    if (correcting) fields.push(field("Correction reason", "reason", "text", "", { maxlength: 250 }));
    dashboard(panel(heading(dose.vaccine + " · Dose " + dose.number), form(fields, async (data) => {
      if (correcting) data.action = "correct";
      await api("profiles/" + profile.id + "/doses/" + dose.id, "PATCH", data);
      await details(profile.id);
      note(correcting ? "Correction saved to the audit history." : "Dose recorded.");
    }, correcting ? "Save correction" : "Record dose")));
  }
  function appointmentForm(profile, appointment, doses = []) {
    const start = appointment ? new Date(new Date(appointment.starts_at).getTime() + 7200000).toISOString().slice(0, 16) : "";
    dashboard(panel(heading(appointment ? "Reschedule appointment" : "Schedule appointment"),
      form([field("Date and time (Kigali)", "starts_at", "datetime-local", start),
        appointment ? null : field("Clinic", "clinic", "text", "", { required: false, maxlength: 120 }),
        appointment ? null : select("Vaccine dose", "dose_id", [["", "General appointment"],
          ...doses.filter((dose) => dose.status !== "completed").map((dose) =>
            [String(dose.id), dose.vaccine + " · Dose " + dose.number])], "")], async (data) => {
        const suffix = appointment ? "/" + appointment.id : "";
        if (appointment) data.action = "reschedule";
        await api("profiles/" + profile.id + "/appointments" + suffix, appointment ? "PATCH" : "POST", data);
        await details(profile.id);
        note("Appointment saved.");
      }, "Save appointment")));
  }
  async function changeGuardianShare(shareId, action, refresh) {
    await api("guardian-shares", "PATCH", { share_id: shareId, action });
    await refresh();
    note("Guardian access updated.");
  }
  async function guardianInvitations() {
    const { items } = await api("guardian-shares");
    dashboard(panel(heading("Guardian invitations"),
      paragraph("Give your account ID to the patient. Accepted invitations let you review their records."),
      items.length ? items.map((item) => panel(heading(item.name, 3),
        item.accepted ? button("View patient record", () => run(() => details(item.profile_id)), true)
          : group(button("Accept invitation", () => run(() => changeGuardianShare(item.id, "accept", guardianInvitations))),
            button("Decline", () => run(() => changeGuardianShare(item.id, "decline", guardianInvitations)), true))))
        : paragraph("No guardian invitations yet.")));
  }
  async function manageGuardianAccess(profile) {
    const path = "profiles/" + profile.id + "/guardian-shares";
    const { items } = await api(path);
    dashboard(panel(heading("Guardian access for " + profile.name),
      paragraph("Ask the guardian for the account ID shown on their dashboard. They can review this record after accepting."),
      form([field("Guardian account ID", "guardian_id", "text", "", { maxlength: 36 })],
        async (data) => {
          const result = await api(path, "POST", data);
          await manageGuardianAccess(profile);
          note(result.message);
        }, "Invite guardian"),
      items.map((item) => panel(node("code", {}, item.guardian_id),
        paragraph(item.accepted ? "Read-only access" : "Awaiting acceptance"),
        button(item.accepted ? "Revoke access" : "Cancel invitation",
          () => run(() => changeGuardianShare(item.id, "revoke", () => manageGuardianAccess(profile))), true))),
      button("Back to profile", () => run(() => details(profile.id)), true)));
  }
  async function details(id) {
    const { profile, doses, appointments } = await api("profiles/" + id);
    async function change(appointment, action) {
      await api("profiles/" + id + "/appointments/" + appointment.id, "PATCH", { action });
      await details(id);
      note("Appointment updated.");
    }
    const header = panel(heading(profile.name), paragraph("Profile ID " + profile.id),
      paragraph("Birth date " + profile.birth_date + " · " + profile.sector),
      group(state.user.worker || profile.guardian_id === state.user.id ? button("Edit profile", () => profileForm(profile), true) : null,
        !state.user.worker && !state.user.administrator && profile.guardian_id === state.user.id
          ? button("Manage guardian access", () => run(() => manageGuardianAccess(profile)), true) : null,
        button("Print vaccination record", () => window.print(), true)));
    const rows = doses.length ? node("ol", { className: "timeline" }, doses.map((dose) =>
      node("li", {}, node("div", {}, node("strong", {}, dose.vaccine + " · Dose " + dose.number), badge(dose.status),
        paragraph("Due " + dose.due_date), dose.given_date ? paragraph("Administered " + dose.given_date + " · " + dose.worker) : null,
        dose.corrections?.length ? node("details", { className: "no-print" }, node("summary", {}, "Correction history"),
          dose.corrections.map((item) => paragraph(item.previous + " → " + item.revised + " · " + item.reason + " · " + item.worker))) : null),
      state.user.worker ? button(dose.status === "completed" ? "Correct date" : "Record dose", () => doseForm(profile, dose), true) : null)))
      : paragraph("No scheduled doses.");
    const visits = panel(heading("Appointments"),
      state.user.worker ? button("Schedule appointment", () => appointmentForm(profile, null, doses)) : null,
      appointments.length ? node("ul", { className: "timeline" }, appointments.map((item) =>
        node("li", {}, node("div", {}, node("strong", {}, fmt.format(new Date(item.starts_at))), badge(item.status),
          paragraph([item.vaccine && item.vaccine + " · Dose " + item.number, item.clinic, item.worker].filter(Boolean).join(" · "))),
          state.user.worker && ["scheduled", "rescheduled"].includes(item.status) ?
          group(button("Reschedule", () => appointmentForm(profile, item), true),
            button("Send reminder", () => run(async () => {
              const result = await api("profiles/" + id + "/appointments/" + item.id + "/remind", "POST", {});
              note(result.message);
            }), true),
            button("Mark attended", () => run(() => change(item, "attended")), true),
            button("Cancel", () => run(() => change(item, "cancelled")), true)) : null))) : paragraph("No appointments yet."));
    visits.classList.add("no-print");
    dashboard(node("div", { className: "record-print" }, header, panel(heading("Vaccination record"), rows), visits));
  }
  async function analytics() {
    const data = await api("analytics/overdue");
    dashboard(panel(heading("Overdue doses by sector"), data.items.length ?
      node("table", {}, node("thead", {}, node("tr", {}, node("th", { scope: "col" }, "Sector"), node("th", { scope: "col" }, "Overdue doses"))),
        node("tbody", {}, data.items.map((row) => node("tr", {}, node("th", { scope: "row" }, row.sector), node("td", {}, String(row.count)))))) :
      paragraph("No overdue doses among your assigned profiles.")));
  }
  function scheduleForm(schedule) {
    const fields = schedule ? [field("Days after birth", "offset_days", "number", schedule.offset_days, { min: 0, max: 36500 }),
      select("Status", "active", [["yes", "Active"], ["no", "Archived"]], schedule.active ? "yes" : "no")] :
      [field("Vaccine name", "name", "text", "", { maxlength: 100 }),
        field("Dose number", "number", "number", "", { min: 1, max: 30 }),
        field("Days after birth", "offset_days", "number", "", { min: 0, max: 36500 })];
    fields.push(field("Official source (optional)", "source", "text", schedule?.source || "", { required: false, maxlength: 250 }),
      field("Source version (optional)", "version", "text", schedule?.version || "", { required: false, maxlength: 80 }));
    dashboard(panel(heading(schedule ? "Edit schedule" : "Add vaccine and dose schedule"), form(fields, async (data) => {
      if (schedule) data.active = data.active === "yes";
      await api("catalog" + (schedule ? "/" + schedule.id : ""), schedule ? "PATCH" : "POST", data);
      await catalog();
      note("Schedule saved.");
    }, "Save schedule")));
  }
  async function catalog() {
    const data = await api("catalog");
    dashboard(panel(heading("Vaccine catalog"), paragraph("Use only a schedule reviewed by qualified staff outside classroom mode."),
      state.user.catalog_admin ? button("Add schedule", () => scheduleForm()) : null,
      data.items.length ? node("ul", { className: "timeline" }, data.items.map((row) =>
        node("li", {}, node("div", {}, node("strong", {}, row.name + " · Dose " + row.number),
          badge(row.active ? "active" : "archived"), paragraph(String(row.offset_days) + " days after birth"),
          row.source ? paragraph(row.source + " · " + row.version) : null),
        state.user.catalog_admin ? button("Edit schedule", () => scheduleForm(row), true) : null))) : paragraph("No configured schedules.")));
  }
  async function start() {
    layout();
    const path = location.pathname;
    try {
      state.demo = (await api("config")).demo;
      if (path === "/dashboard") {
        if (!state.token) { location.replace("/login"); return; }
        state.user = await api("me");
      }
      layout();
      if (path === "/dashboard") await (state.user.administrator ? providers() : calendar());
      else if (path === "/login" || path === "/register") account(path === "/register");
      else if (path === "/forgot-password" || path === "/reset-password") passwordPage(path === "/reset-password");
      else landing();
    } catch (error) {
      if (error.status === 401) {
        sessionStorage.removeItem("tracker-session");
        location.replace("/login");
      } else {
        note("Could not load the tracker. Refresh to try again.", true);
      }
    }
  }
  start();
})();
