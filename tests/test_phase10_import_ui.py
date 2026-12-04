"""Frontend Phase 10 backend hardening for the import screens."""

from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.fees.models import Invoice
from apps.guardians.models import Guardian
from apps.imports.models import ImportBatch
from apps.imports.services import commit_import_batch, parse_and_validate_csv
from apps.pupils.models import Pupil
from apps.pupils.services import admit_pupil
from apps.tenancy.models import School
from tests.test_phase8_parent_portal import _login, _set_tenant

PUPIL_HEADER = "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"


class ImportHardeningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="StrongPass123!", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-31", is_current=True)
        self.term = Term.objects.create(school=self.school, academic_year=self.year, name="Term 1", sequence=1,
                                        start_date="2026-02-01", end_date="2026-05-01", is_current=True)
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)

    def _parse(self, entity, content):
        return parse_and_validate_csv(entity_type=entity, csv_content=content, school_id=str(self.school.id), actor=self.admin)

    def _pupils(self, *rows):
        return self._parse(ImportBatch.EntityType.PUPILS, PUPIL_HEADER + "".join(rows))

    def _reasons(self, batch):
        return {r.row_number: [e["reason"] for e in r.errors] for r in batch.rows.all()}

    def test_excel_byte_order_mark_does_not_break_the_first_column(self):
        b = self._pupils("A1,Amina,Namuli,,2014-03-02,F,P5,2026-01-10\n")
        b = self._parse(ImportBatch.EntityType.PUPILS, "﻿" + PUPIL_HEADER + "A2,Brian,S,,2014-03-02,M,P5,2026-01-10\n")
        self.assertEqual(b.summary["valid_count"], 1)

    def test_headers_are_matched_loosely(self):
        b = self._parse(ImportBatch.EntityType.PUPILS, "Admission Number, First Name ,LAST NAME,Class Level\nA1,Amina,N,p5\n")
        self.assertEqual(b.summary["valid_count"], 1)  # also proves class "p5" matches "P5"

    def test_missing_required_column_is_a_clear_error_not_a_pile_of_flagged_rows(self):
        with self.assertRaisesMessage(ValidationError, "class_level"):
            self._parse(ImportBatch.EntityType.PUPILS, "admission_number,first_name,last_name\nA1,A,B\n")
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_empty_and_oversized_files_are_rejected(self):
        with self.assertRaises(ValidationError):
            self._parse(ImportBatch.EntityType.PUPILS, PUPIL_HEADER)
        big = PUPIL_HEADER + "".join(f"A{i},A,B,,,,P5,\n" for i in range(3001))
        with self.assertRaises(ValidationError):
            self._parse(ImportBatch.EntityType.PUPILS, big)

    def test_sex_is_normalised_and_garbage_is_flagged(self):
        b = self._pupils("A1,A,B,,,M,P5,\n", "A2,A,B,,,Female,P5,\n", "A3,A,B,,,x,P5,\n")
        self.assertEqual(self._reasons(b), {1: [], 2: [], 3: ["unrecognised_value"]})
        self.assertEqual(sorted(r.normalized_data["sex"] for r in b.rows.all() if r.status == "valid"), ["female", "male"])

    def test_future_dates_are_flagged(self):
        b = self._pupils("A1,A,B,,2999-01-01,F,P5,\n")
        self.assertEqual(self._reasons(b), {1: ["date_in_future"]})

    def test_guardian_whose_phone_belongs_to_someone_else_is_flagged_and_commit_does_not_crash(self):
        pupil = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A1", first_name="A", last_name="B",
                            academic_year=self.year, class_level=self.p5)
        Guardian.objects.create(school=self.school, first_name="Old", last_name="Mum", phone="0700111222")
        csv = ("first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
               "New,Mum,0700 111 222,,,A1,mother\nOther,Dad,0700999000,,,A1,father\nBad,Rel,0700888000,,,A1,uncle\n")
        b = self._parse(ImportBatch.EntityType.GUARDIANS, csv)
        self.assertEqual(self._reasons(b), {1: ["phone_belongs_to_someone_else"], 2: [], 3: ["unrecognised_value"]})
        b = commit_import_batch(batch=b, actor=self.admin)
        self.assertEqual(b.summary["committed_count"], 1)
        self.assertEqual(Guardian.objects.count(), 2)
        self.assertEqual(pupil.pupil_guardians.count(), 1)

    def test_opening_balance_cannot_be_imported_twice_for_the_same_term(self):
        admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A1", first_name="A", last_name="B",
                    academic_year=self.year, class_level=self.p5)
        csv = "pupil_admission_number,opening_balance_minor_units\nA1,150000\n"
        first = commit_import_batch(batch=self._parse(ImportBatch.EntityType.OPENING_BALANCES, csv), actor=self.admin, term=self.term)
        self.assertEqual(first.summary["committed_count"], 1)
        again = self._parse(ImportBatch.EntityType.OPENING_BALANCES, csv)
        with self.assertRaisesMessage(ValidationError, "already have an opening balance"):
            commit_import_batch(batch=again, actor=self.admin, term=self.term)
        self.assertEqual(Invoice.objects.get(pupil__admission_number="A1").total_amount_minor_units, 150000)

    def test_zero_balance_is_flagged_and_thousands_separators_accepted(self):
        admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A1", first_name="A", last_name="B",
                    academic_year=self.year, class_level=self.p5)
        admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A2", first_name="A", last_name="B",
                    academic_year=self.year, class_level=self.p5)
        b = self._parse(ImportBatch.EntityType.OPENING_BALANCES, 'pupil_admission_number,opening_balance_minor_units\nA1,0\nA2,"150,000"\n')
        self.assertEqual(self._reasons(b), {1: ["zero_amount"], 2: []})

    def test_api_returns_400_not_500_for_bad_files_and_404_for_unknown_template(self):
        staff = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        r = staff.post("/api/v1/imports/upload/", {"entity_type": "pupils", "csv_content": "a,b\n1,2\n"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("class_level", str(r.data))
        self.assertEqual(staff.get("/api/v1/imports/templates/nonsense/").status_code, 404)
        self.assertEqual(staff.get("/api/v1/imports/templates/pupils/").status_code, 200)
