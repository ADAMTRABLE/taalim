"""Puts the Phase 11 demo school back to a clean state so e2e_phase11.py can be re-run:  python manage.py shell < scripts/reset_phase11_demo.py"""
from apps.tenancy.models import School, SchoolConfig
from apps.core.tenant_context import set_current_school_id
from apps.core.db import sync_db_session_tenant
from apps.welfare.models import DisciplineRecord, MedicalRecord
from apps.documents.models import Document
from apps.library.models import LibraryBook
from apps.inventory.models import InventoryItem
from apps.transport.models import TransportRoute

school = School.objects.get(short_code="kjs")
set_current_school_id(str(school.id)); sync_db_session_tenant(str(school.id))
for model in (DisciplineRecord, MedicalRecord, Document, LibraryBook, InventoryItem, TransportRoute):
    model.objects.all().delete()
SchoolConfig.objects.filter(school=school).update(features_enabled={})
print("phase 11 demo data reset")
