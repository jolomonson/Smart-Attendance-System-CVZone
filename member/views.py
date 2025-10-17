from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from userauth.utils import role_based_redirect
from django.contrib.auth import logout

NIGERIAN_STATES = [
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa", "Benue", "Borno",
    "Cross River", "Delta", "Ebonyi", "Edo", "Ekiti", "Enugu", "Gombe", "Imo", "Jigawa", "Kaduna",
    "Kano", "Katsina", "Kebbi", "Kogi", "Kwara", "Lagos", "Nasarawa", "Niger", "Ogun", "Ondo",
    "Osun", "Oyo", "Plateau", "Rivers", "Sokoto", "Taraba", "Yobe", "Zamfara", "FCT"
]

GENDERS = ["Male", "Female"]

AGE_RANGES = [
    "Under 18", "18–24", "25–34", "35–44", "45–54", "55–64", "65 and over"
]

# Create your views here.
@login_required
def member_dashboard(request):
    if request.user.role != 'member':
        messages.warning(request, f"You are not allowed to access this dashboard as a {request.user.role}")
        return role_based_redirect(request.user)
    
    return render(request, 'member/dashboard.html')

@login_required
def edit_member(request):
    user = request.user
    if request.method == 'POST':
        data = request.POST

        # Update user details
        for field in ['first_name', 'last_name', 'phone_number', 'address', 'city', 'state', 'age_range', 'gender']:
            setattr(user, field, data.get(field))

        # Password change
        current_password = data.get("current_password")
        new_password = data.get("new_password")
        confirm_password = data.get("confirm_password")

        if current_password and new_password and confirm_password:
            if not user.check_password(current_password):
                messages.error(request, "Current password is incorrect.")
                return redirect("admin-profile")
            if new_password != confirm_password:
                messages.error(request, "New password and confirm password do not match.")
                return redirect("admin-profile")
            user.set_password(new_password)
            user.save()
            messages.success(request, "Password changed successfully! Please log in again.")
            logout(request)
            return redirect("login")

        messages.success(request, "Profile updated successfully!")
        return redirect("member-profile")
        
    context = {
        'user': user,
        'states': NIGERIAN_STATES,
        'genders': GENDERS,
        'age_ranges': AGE_RANGES,
    }
    return render(request, "userauth/member-profile.html", context)