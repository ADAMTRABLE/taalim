from django.contrib import admin

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ("name", "school", "start_date", "end_date", "is_current", "status")
    list_filter = ("is_current", "status")


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    list_display = ("name", "academic_year", "sequence", "start_date", "end_date", "is_current")


@admin.register(ClassLevel)
class ClassLevelAdmin(admin.ModelAdmin):
    list_display = ("name", "school", "sequence", "curriculum_mode")


@admin.register(Stream)
class StreamAdmin(admin.ModelAdmin):
    list_display = ("class_level", "name", "academic_year", "capacity")


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "school", "is_thematic_group")


@admin.register(ClassSubject)
class ClassSubjectAdmin(admin.ModelAdmin):
    list_display = ("class_level", "subject", "academic_year")
