from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.utils.module_loading import import_string

FINANCE_GROUP = "finance officer"


def is_finance_officer(user) -> bool:
    """Plug Member A's role system via settings.FINANCE_STAFF_TEST = 'accounts.perms.is_finance_officer'."""
    hook = getattr(settings, "FINANCE_STAFF_TEST", None)
    if hook:
        return import_string(hook)(user)
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name=FINANCE_GROUP).exists())


def finance_required(view):
    """R18: only finance officers. Anonymous -> login page, other roles -> 403."""
    @wraps(view)
    def wrapper(request, *a, **kw):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not is_finance_officer(request.user):
            raise PermissionDenied
        return view(request, *a, **kw)
    return wrapper
