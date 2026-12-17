from datetime import date, timedelta
from uuid import uuid4

from django.core import signing
from django.test import TestCase, override_settings
from django.utils.timezone import localdate, now

from .auth import DEMO_GUARDIAN, DEMO_WORKER
from .models import Appointment, Child, Correction, DemoAccount, Dose, Schedule, Vaccine


@override_settings(DEMO=True)
class TrackerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        call_command("seed_demo")
        cls.child = Child.objects.get(name="Demo Profile 01")
        cls.unassigned = Child.objects.create(name="Other Fictional Profile", sector="Other Demo Sector",
            birth_date=localdate(), guardian_id="00000000-0000-4000-8000-000000000099")

    def login(self, role):
        email = "worker@demo.example" if role == "worker" else "guardian@demo.example"
        self.client.defaults.pop("HTTP_AUTHORIZATION", None)
        response = self.client.post("/api/auth/login", {"email": email, "password": "Classroom13!"},
                                    content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.client.defaults["HTTP_AUTHORIZATION"] = "Bearer " + response.json()["access_token"]

    def write(self, url, data, method="post"):
        return getattr(self.client, method)(url, data, content_type="application/json")

    def detail(self, child=None):
        return f"/api/profiles/{(child or self.child).pk}"

    def pending_dose(self):
        return self.child.doses.filter(given_date__isnull=True).order_by("pk").first()

    def test_signup_confirmation_resend_and_login(self):
        payload = {"email": "new@demo.example", "password": "ValidExample13!",
                   "role": "worker", "account_type": "guardian"}
        invalid_type = self.write("/api/auth/signup", {**payload, "account_type": "administrator"})
        self.assertEqual(invalid_type.status_code, 400)
        signup = self.write("/api/auth/signup", payload)
        self.assertEqual(signup.status_code, 200)
        self.assertEqual(self.write("/api/auth/login", payload).status_code, 400)
        invalid = self.write("/api/auth/confirm", {"email": payload["email"], "code": "invalid"})
        self.assertEqual(invalid.status_code, 400)
        resend = self.write("/api/auth/resend", {"email": payload["email"]})
        result = self.write("/api/auth/confirm", {"email": payload["email"], "code": resend.json()["demo_code"]})
        self.assertEqual(result.status_code, 200)
        login = self.write("/api/auth/login", payload)
        self.client.defaults["HTTP_AUTHORIZATION"] = "Bearer " + login.json()["access_token"]
        account = self.client.get("/api/me").json()
        self.assertFalse(account["worker"])
        self.assertFalse(account["administrator"])
        self.assertEqual(account["account_type"], "guardian")
        self.assertEqual(self.client.get("/api/profiles").json()["items"], [])

    def test_guardian_isolated_from_other_profiles_and_worker_actions(self):
        self.login("guardian")
        self.assertEqual(self.client.get(self.detail()).status_code, 200)
        self.assertEqual(self.client.get(self.detail(self.unassigned)).status_code, 404)
        self.assertEqual(self.write(self.detail(self.unassigned), {"name": "Changed"}, "patch").status_code, 404)
        self.assertEqual(self.write(self.detail() + "/appointments", {}).status_code, 403)
        self.assertEqual(self.write(self.detail() + f"/doses/{self.pending_dose().pk}", {}, "patch").status_code, 403)
        self.assertEqual(self.client.get("/api/catalog").status_code, 403)

    def test_guardian_can_accept_read_only_access_and_owner_can_revoke_it(self):
        self.login("guardian")
        owner_auth = self.client.defaults["HTTP_AUTHORIZATION"]
        guardian = DemoAccount.objects.create(email="share@demo.example", uuid=uuid4(),
                                              account_type="guardian", confirmed=True)
        invite = self.detail() + "/guardian-shares"
        self.assertEqual(self.write(invite, {"guardian_id": str(guardian.uuid)}).status_code, 201)
        self.assertEqual(self.write(invite, {"guardian_id": str(guardian.uuid)}).status_code, 409)
        share = self.client.get(invite).json()["items"][0]["id"]
        self.assertEqual(self.write("/api/guardian-shares", {"share_id": share, "action": "accept"}, "patch").status_code, 403)

        token = signing.dumps([str(guardian.uuid), guardian.session_version], salt="tracker-session")
        self.client.defaults["HTTP_AUTHORIZATION"] = "Bearer " + token
        self.assertEqual(self.client.get(self.detail()).status_code, 404)
        self.assertEqual(self.client.get("/api/guardian-shares").json()["items"][0]["id"], share)
        self.assertEqual(self.write("/api/guardian-shares", {"share_id": share, "action": "accept"}, "patch").status_code, 200)
        self.assertEqual(self.client.get(self.detail()).status_code, 200)
        self.assertEqual([item["id"] for item in self.client.get("/api/profiles").json()["items"]], [self.child.pk])
        self.assertEqual(self.write(self.detail(), {"name": "Changed"}, "patch").status_code, 403)
        self.assertEqual(self.write(invite, {"guardian_id": str(uuid4())}).status_code, 404)
        self.assertEqual(self.write("/api/guardian-shares", {"share_id": share, "action": "revoke"}, "patch").status_code, 404)

        self.client.defaults["HTTP_AUTHORIZATION"] = owner_auth
        self.assertEqual(self.write("/api/guardian-shares", {"share_id": share, "action": "revoke"}, "patch").status_code, 200)
        self.client.defaults["HTTP_AUTHORIZATION"] = "Bearer " + token
        self.assertEqual(self.client.get(self.detail()).status_code, 404)

    def test_worker_isolated_from_unassigned_profiles(self):
        self.login("worker")
        self.assertTrue(self.client.get("/api/me").json()["worker"])
        self.assertEqual(self.client.get(self.detail(self.unassigned)).status_code, 404)
        self.assertEqual(self.write(self.detail(self.unassigned) + "/appointments", {}).status_code, 404)
        rows = self.client.get("/api/profiles").json()["items"]
        self.assertEqual(len(rows), 10)
        self.assertNotIn(self.unassigned.pk, [row["id"] for row in rows])

    def test_guardian_creates_profile_and_server_generates_dates(self):
        self.login("guardian")
        birth = localdate()
        response = self.write("/api/profiles", {"name": "New Example", "birth_date": str(birth), "sector": "Demo West",
                                               "guardian_id": DEMO_WORKER})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["guardian_id"], DEMO_GUARDIAN)
        reference = "/api/profiles/" + str(response.json()["id"])
        rows = self.client.get(reference).json()["doses"]
        self.assertEqual([row["status"] for row in rows], ["due", "upcoming", "upcoming"])
        self.assertEqual(rows[1]["due_date"], str(birth + timedelta(days=30)))
        updated = self.write(reference, {"name": "Updated", "sector": "Demo West", "birth_date": str(birth - timedelta(days=1))}, "patch")
        self.assertEqual(updated.json()["doses"][0]["status"], "overdue")

    def test_invalid_birth_date_unauthenticated_and_wrong_origin(self):
        self.assertEqual(self.client.get("/api/profiles").status_code, 401)
        self.login("guardian")
        self.assertEqual(self.write("/api/profiles", {"name": "Future", "birth_date": "2999-01-01", "sector": "Demo"}).status_code, 400)
        self.assertEqual(self.client.post("/api/profiles", {}, content_type="application/json",
                                          HTTP_ORIGIN="https://untrusted.example").status_code, 403)

    def test_worker_records_and_corrects_without_duplicate(self):
        self.login("worker")
        dose = self.pending_dose()
        url = self.detail() + f"/doses/{dose.pk}"
        payload = {"given_date": str(localdate())}
        first = self.write(url, payload, "patch")
        self.assertEqual((first.status_code, first.json()["status"]), (200, "completed"))
        second = self.write(url, payload, "patch")
        self.assertEqual(second.status_code, 400)
        self.assertIn("already", second.json()["error"])
        revised = str(localdate() - timedelta(days=1))
        changed = self.write(url, {"action": "correct", "given_date": revised, "reason": "Demo transcription correction"}, "patch")
        self.assertEqual((changed.status_code, changed.json()["given_date"]), (200, revised))
        self.assertEqual(Correction.objects.get(dose=dose).previous_date, localdate())
        self.assertEqual(self.write(self.detail() + "/doses/999999", payload, "patch").status_code, 404)

    def test_appointments_status_is_independent_of_doses(self):
        self.login("worker")
        root = self.detail() + "/appointments"
        first = self.write(root, {"starts_at": (now() + timedelta(days=3)).isoformat()})
        self.assertEqual(first.status_code, 201)
        url = root + "/" + str(first.json()["id"])
        adjusted = self.write(url, {"action": "reschedule", "starts_at": (now() + timedelta(days=4)).isoformat()}, "patch")
        self.assertEqual(adjusted.status_code, 200)
        self.assertEqual(self.write(url, {"action": "attended"}, "patch").status_code, 400)
        Appointment.objects.filter(pk=first.json()["id"]).update(starts_at=now() - timedelta(hours=1))
        final = self.write(url, {"action": "attended"}, "patch")
        self.assertEqual(final.json()["status"], "attended")
        self.assertIsNone(Dose.objects.get(pk=self.pending_dose().pk).given_date)

    def test_catalog_changes_open_dates_and_preserves_completed_record(self):
        self.login("worker")
        response = self.write("/api/catalog", {"name": "Practice Vaccine B", "number": 1, "offset_days": 17})
        self.assertEqual(response.status_code, 201)
        added = next(row for row in response.json()["items"] if row["name"] == "Practice Vaccine B")
        row = self.write("/api/catalog/" + str(added["id"]), {"offset_days": 27, "active": True}, "patch")
        self.assertEqual(row.status_code, 200)
        generated = self.child.doses.get(schedule_id=added["id"])
        self.assertEqual(generated.due_date, self.child.birth_date + timedelta(days=27))
        completed = self.child.doses.get(given_date__isnull=False)
        self.write("/api/catalog/" + str(completed.schedule_id), {"offset_days": 5, "active": False}, "patch")
        completed.refresh_from_db()
        self.assertEqual(completed.due_date, self.child.birth_date)

    def test_search_filter_pagination_and_sector_analytics(self):
        self.login("guardian")
        self.write("/api/profiles", {"name": "Zulu Practice", "birth_date": str(localdate()), "sector": "Demo West"})
        page = self.client.get("/api/profiles")
        self.assertEqual(page.json()["next"], 2)
        self.assertEqual(self.client.get("/api/profiles?page=2").json()["items"][0]["name"], "Zulu Practice")
        rows = self.client.get("/api/profiles?q=zulu&status=due").json()["items"]
        self.assertEqual(len(rows), 1)
        self.login("worker")
        self.assertEqual({row["sector"] for row in self.client.get("/api/analytics/overdue").json()["items"]},
                         {"Demo North", "Demo South"})

    def test_password_reset_is_single_use_and_revokes_sessions(self):
        self.login("guardian")
        email = "guardian@demo.example"
        result = self.write("/api/auth/forgot", {"email": email})
        token = result.json()["demo_reset_path"].split("=")[1]
        data = {"token": token, "password": "NewClassroom13!"}
        self.assertEqual(self.write("/api/auth/reset", data).status_code, 200)
        self.assertEqual(self.write("/api/auth/reset", data).status_code, 400)
        self.assertEqual(self.client.get("/api/me").status_code, 401)
        self.assertEqual(self.write("/api/auth/login", {"email": email, "password": data["password"]}).status_code, 200)

    def test_provider_approval_requires_administrator(self):
        self.login("guardian")
        self.assertEqual(self.write("/api/me", {"request_provider": True}, "patch").status_code, 200)
        self.assertEqual(self.client.get("/api/providers").status_code, 403)
        result = self.write("/api/auth/login", {"email": "admin@demo.example", "password": "Classroom13!"})
        self.client.defaults["HTTP_AUTHORIZATION"] = "Bearer " + result.json()["access_token"]
        user = next(item for item in self.client.get("/api/providers").json()["items"]
                    if item["email"] == "guardian@demo.example")
        approval = self.write("/api/providers", {"user_id": user["id"], "action": "approve", "label": "Test provider"}, "patch")
        self.assertEqual(approval.status_code, 200)
        self.login("guardian")
        self.assertTrue(self.client.get("/api/me").json()["worker"])
        self.assertEqual(self.client.get("/api/profiles").json()["items"], [])

    def test_appointment_and_dose_persist_with_calendar_scope(self):
        self.login("worker")
        dose = self.pending_dose()
        payload = {"starts_at": (now() + timedelta(days=3)).isoformat(), "clinic": "Demo clinic", "dose_id": dose.pk}
        result = self.write(self.detail() + "/appointments", payload)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json()["number"], dose.schedule.number)
        self.login("guardian")
        result = self.client.get("/api/queue", {"profile": self.child.pk}).json()
        self.assertTrue(any(item["clinic"] == "Demo clinic" for item in result["appointments"]))
        self.assertEqual(self.client.get("/api/queue", {"profile": self.unassigned.pk}).status_code, 404)

    def test_shell_and_print_assets(self):
        for route in ("/", "/login", "/register", "/dashboard"):
            self.assertEqual(self.client.get(route).status_code, 200)
        css = b"".join(self.client.get("/assets/tracker.css").streaming_content)
        script = b"".join(self.client.get("/assets/tracker.js").streaming_content)
        self.assertIn(b"@media print", css)
        self.assertIn(b"@media(max-width:600px)", css)
        self.assertIn(b"window.print()", script)
        self.assertEqual(self.client.get("/assets/settings.py").status_code, 404)
