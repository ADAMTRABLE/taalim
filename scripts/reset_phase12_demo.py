"""Puts the demo school back to the state e2e_phase12.py expects (run via manage.py shell). Test data only:  python manage.py shell < scripts/reset_phase12_demo.py"""
from apps.core.tenant_context import set_current_school_id
from apps.core.db import sync_db_session_tenant
from apps.tenancy.models import School
S = School.objects.get(short_code="kjs"); set_current_school_id(str(S.id)); sync_db_session_tenant(str(S.id))
from apps.academics_structure.models import Term
from apps.assessments.models import ReportCard, TermResult
from apps.fees.models import FeeStructure, Invoice
from apps.payments.models import Payment
from apps.payments.services import recompute_invoice_status
Payment.objects.all().delete()  # demo data only: every payment, so Amina owes the full UGX 620,000 again
ReportCard.objects.all().delete(); TermResult.objects.all().delete()
Invoice.objects.filter(term__name="Term 3 demo").delete(); FeeStructure.objects.filter(name="P5 T3 demo").delete(); Term.objects.filter(name="Term 3 demo").delete()
for inv in Invoice.objects.all(): recompute_invoice_status(inv)
print("phase 12 demo reset")
