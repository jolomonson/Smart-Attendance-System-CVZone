from django.shortcuts import redirect
from django.urls import reverse
from django.contrib import messages

EXEMPT_URL_NAMES = [
    "admin-profile",
    "logout",
    "login",
    "password_reset",
    "password_reset_confirm",
    "detect-admin-webcam",
    "static",
    "media",
]

ADMIN_ROLES = [
    'super_admin',
    "parish_pastor",
    "department_head",
    "ushering_head_admin",
    "usher_admin",
]

class EnsureAdminProfileCompleteMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = request.user

        if user.is_authenticated and user.role in ADMIN_ROLES:
            resolved_url_name = getattr(request.resolver_match, "url_name", "")
            is_exempt = resolved_url_name in EXEMPT_URL_NAMES

            profile_complete = all([
                user.first_name,
                user.last_name,
                user.phone_number,
                user.gender,
                user.age_range,
                user.address,
                user.city,
                user.state,
            ])

            if not is_exempt and not profile_complete:
                messages.warning(request, "Please complete your profile before accessing other pages.")
                return redirect(reverse("admin-profile"))

        return None
