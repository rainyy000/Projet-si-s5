import logging
from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger("finance.audit")


def log(action, obj=None, user=None, details=""):
    """Writes a sensitive-action entry. Plug Member A's AUDIT_LOG via FINANCE_AUDIT_HOOK."""
    hook = getattr(settings, "FINANCE_AUDIT_HOOK", None)
    if hook:
        import_string(hook)(action=action, obj=obj, user=user, details=details)
    else:
        logger.info("%s | %s | user=%s | %s", action, obj, getattr(user, "pk", None), details)
