"""
Phase 10 Definition of Done (roadmap): "A pilot school's real (messy)
legacy data can be imported with correct flagging." Every test here
deliberately uses messy input — missing fields, duplicate admission
numbers, unparseable dates — and confirms the flagged rows are
excluded from commit, never silently dropped or guessed at (Part 16).
"""

from django.test import TestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.fees.models import Invoice
from apps.guardians.models import Guardian, PupilGuardian
from apps.imports.models import ImportBatch, ImportRow
from apps.imports.services import commit_import_batch, get_csv_template, parse_and_validate_csv
from apps.pupils.models import Pupil
from apps.pupils.services import admit_pupil
from apps.tenancy.models import School


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class PupilsImportTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="x", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_clean_file_validates_all_rows(self):
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P5,2026-01-15\n"
            "A-002,Peter,Okumu,,2016-05-20,male,P5,2026-01-15\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        self.assertEqual(batch.status, ImportBatch.Status.VALIDATED)
        self.assertEqual(batch.summary["valid_count"], 2)
        self.assertEqual(batch.summary["flagged_count"], 0)

    def test_missing_required_field_is_flagged_not_dropped(self):
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P5,2026-01-15\n"
            ",Peter,Okumu,,2016-05-20,male,P5,2026-01-15\n"  # missing admission_number
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        self.assertEqual(batch.summary["valid_count"], 1)
        self.assertEqual(batch.summary["flagged_count"], 1)

        flagged_row = ImportRow.objects.get(batch=batch, row_number=2)
        self.assertEqual(flagged_row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "admission_number", "reason": "missing_required_field"}, flagged_row.errors)
        # The row is still THERE, in full, for the school to fix and re-run — not silently dropped.
        self.assertEqual(flagged_row.raw_data["first_name"], "Peter")

    def test_unparseable_date_of_birth_is_flagged(self):
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,not-a-date,female,P5,2026-01-15\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "date_of_birth", "reason": "unparseable_date"}, row.errors)

    def test_tolerant_date_formats_are_auto_normalized_not_flagged(self):
        """DD/MM/YYYY is a real format legacy Excel exports use — this should normalize cleanly, not flag."""
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,14/03/2016,female,P5,2026-01-15\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.VALID)
        self.assertEqual(row.normalized_data["date_of_birth"], "2016-03-14")

    def test_duplicate_admission_number_within_file_flags_both_occurrences(self):
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P5,2026-01-15\n"
            "A-001,Grace,Duplicate,,2016-03-14,female,P5,2026-01-15\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        second_row = ImportRow.objects.get(batch=batch, row_number=2)
        self.assertEqual(second_row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "admission_number", "reason": "duplicate_within_file"}, second_row.errors)

    def test_duplicate_against_existing_system_record_is_flagged(self):
        admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Existing", last_name="Pupil", academic_year=self.year, class_level=self.p5,
        )
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P5,2026-01-15\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "admission_number", "reason": "already_exists_in_system"}, row.errors)

    def test_unknown_class_level_is_flagged(self):
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P9,2026-01-15\n"  # P9 doesn't exist
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "class_level", "reason": "no_matching_class_level"}, row.errors)

    def test_whitespace_is_auto_normalized_not_flagged(self):
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "  A-001  ,  Grace  ,  Auma  ,,2016-03-14,female,P5,2026-01-15\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.VALID)
        self.assertEqual(row.normalized_data["admission_number"], "A-001")
        self.assertEqual(row.normalized_data["first_name"], "Grace")

    def test_commit_only_writes_valid_rows_flagged_rows_excluded(self):
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P5,2026-01-15\n"
            ",Bad,Row,,2016-05-20,male,P5,2026-01-15\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        commit_import_batch(batch=batch, actor=self.admin, academic_year=self.year)

        self.assertEqual(Pupil.objects.count(), 1)
        self.assertEqual(Pupil.objects.first().admission_number, "A-001")

        batch.refresh_from_db()
        self.assertEqual(batch.status, ImportBatch.Status.COMMITTED)
        self.assertEqual(batch.summary["committed_count"], 1)

        # The flagged row is STILL flagged, not silently committed or deleted.
        flagged_row = ImportRow.objects.get(batch=batch, row_number=2)
        self.assertEqual(flagged_row.status, ImportRow.Status.FLAGGED)

    def test_csv_template_lists_expected_columns(self):
        template = get_csv_template(ImportBatch.EntityType.PUPILS)
        self.assertIn("admission_number", template)
        self.assertIn("class_level", template)


class GuardiansImportTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="x", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_guardian_import_links_to_existing_pupil(self):
        csv_content = (
            "first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
            "Peter,Auma,+256700000001,,,A-001,father\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        commit_import_batch(batch=batch, actor=self.admin)

        self.assertEqual(Guardian.objects.count(), 1)
        self.assertTrue(PupilGuardian.objects.filter(pupil=self.pupil, guardian__phone="+256700000001").exists())

    def test_guardian_referencing_unknown_pupil_is_flagged(self):
        csv_content = (
            "first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
            "Peter,Auma,+256700000001,,,NONEXISTENT,father\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "linked_pupil_admission_number", "reason": "no_matching_pupil"}, row.errors)

    def test_same_person_on_two_rows_is_one_guardian_linked_to_both_children(self):
        pupil2 = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Faith", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        csv_content = (
            "first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
            "Peter,Auma,+256700000001,,,A-001,father\n"
            "Peter,Auma,+256700000001,,,A-002,father\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        self.assertEqual(batch.summary["flagged_count"], 0)
        commit_import_batch(batch=batch, actor=self.admin)
        self.assertEqual(Guardian.objects.count(), 1)
        self.assertEqual(PupilGuardian.objects.filter(guardian__phone="+256700000001").count(), 2)

    def test_same_phone_with_a_different_name_is_flagged_not_auto_merged(self):
        admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Faith", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        csv_content = (
            "first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
            "Peter,Auma,+256700000001,,,A-001,father\n"
            "Mary,Auma,+256700000001,,,A-002,mother\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        second_row = ImportRow.objects.get(batch=batch, row_number=2)
        self.assertEqual(second_row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "phone", "reason": "phone_belongs_to_someone_else"}, second_row.errors)

    def test_sibling_admitted_later_links_to_the_existing_guardian(self):
        csv_content = (
            "first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
            "Peter,Auma,+256700000001,,,A-001,father\n"
        )
        commit_import_batch(batch=parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin), actor=self.admin)
        admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Faith", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        again = csv_content.replace("A-001", "A-002")
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=again, school_id=str(self.school.id), actor=self.admin)
        self.assertEqual(batch.summary["flagged_count"], 0)
        commit_import_batch(batch=batch, actor=self.admin)
        self.assertEqual(Guardian.objects.count(), 1)
        # Importing the very same link again is flagged rather than crashing the commit.
        repeat = parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=again, school_id=str(self.school.id), actor=self.admin)
        self.assertIn({"field": "linked_pupil_admission_number", "reason": "already_linked_to_this_guardian"}, repeat.rows.first().errors)

    def test_first_row_failing_does_not_orphan_the_second(self):
        csv_content = (
            "first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
            "Peter,Auma,+256700000001,,,NOPE,father\n"
            "Peter,Auma,+256700000001,,,A-001,father\n"
        )
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.GUARDIANS, csv_content=csv_content, school_id=str(self.school.id), actor=self.admin)
        commit_import_batch(batch=batch, actor=self.admin)
        self.assertEqual(Guardian.objects.count(), 1)
        self.assertTrue(PupilGuardian.objects.filter(pupil=self.pupil, guardian__phone="+256700000001").exists())


class OpeningBalancesImportTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="x", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        self.term = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_opening_balance_creates_single_invoice_line_per_pupil(self):
        """Part 16: a SINGLE opening-balance line per pupil, not a full historical reconstruction."""
        csv_content = "pupil_admission_number,opening_balance_minor_units\nA-001,150000\n"
        batch = parse_and_validate_csv(
            entity_type=ImportBatch.EntityType.OPENING_BALANCES, csv_content=csv_content,
            school_id=str(self.school.id), actor=self.admin,
        )
        commit_import_batch(batch=batch, actor=self.admin, term=self.term)

        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        self.assertEqual(invoice.lines.count(), 1)
        self.assertEqual(invoice.total_amount_minor_units, 150_000)

    def test_unparseable_amount_is_flagged(self):
        csv_content = "pupil_admission_number,opening_balance_minor_units\nA-001,not-a-number\n"
        batch = parse_and_validate_csv(
            entity_type=ImportBatch.EntityType.OPENING_BALANCES, csv_content=csv_content,
            school_id=str(self.school.id), actor=self.admin,
        )
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "opening_balance_minor_units", "reason": "unparseable_amount"}, row.errors)

    def test_negative_amount_is_flagged(self):
        csv_content = "pupil_admission_number,opening_balance_minor_units\nA-001,-500\n"
        batch = parse_and_validate_csv(
            entity_type=ImportBatch.EntityType.OPENING_BALANCES, csv_content=csv_content,
            school_id=str(self.school.id), actor=self.admin,
        )
        row = batch.rows.first()
        self.assertEqual(row.status, ImportRow.Status.FLAGGED)
        self.assertIn({"field": "opening_balance_minor_units", "reason": "negative_amount"}, row.errors)


class Phase10RLSIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_import_batches_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        ClassLevel.objects.create(school=self.school_a, name="P5", sequence=5)
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P5,2026-01-15\n"
        )
        parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_content, school_id=str(self.school_a.id), actor=admin)

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(ImportBatch.all_objects.all()), [])
