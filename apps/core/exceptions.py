"""
Maps Django's own ValidationError (what the service layer raises for
business-rule violations) onto DRF's 400 response shape. Without this
every such violation — an over-max score, a locked result, an
overpayment — escapes as an HTTP 500.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.views import exception_handler as drf_exception_handler


def api_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "error_dict") else exc.messages
        exc = DRFValidationError(detail=detail)
    return drf_exception_handler(exc, context)
