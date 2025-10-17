from django.contrib.auth import get_user_model
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.shortcuts import render, redirect
import re, os
from userauth.models import CustomUser
from attendance.models import FaceEmbedding
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from userauth.utils import role_based_redirect, get_face_embedding, is_duplicate_face
from django.contrib import messages
from django.conf import settings
# SMTP
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.contrib.auth.hashers import make_password
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.core.files.uploadedfile import InMemoryUploadedFile

User = get_user_model()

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

# Helper Functions
def validate_password_strength(password):
    return (
        len(password) >= 8 and
        re.search(r'[A-Z]', password) and
        re.search(r'[a-z]', password) and
        re.search(r'\d', password) and
        re.search(r'[!@#$%^&*(),.?":{}|<>]', password)
    )

def login_view(request):
    if request.user.is_authenticated:
        return role_based_redirect(request, request.user)

    if request.method == 'POST':
        email = request.POST.get('email')
        password = request.POST.get('password')

        user = CustomUser.objects.filter(email=email).first()
        if not user:
            messages.error(request, 'Invalid email or password.')
            return redirect('login')

        authenticated_user = authenticate(
            request,
            username=user.username,  # keep if default backend expects username
            password=password
        )

        if authenticated_user is not None:
            login(request, authenticated_user)
            messages.success(request, f'Logged in successfully as {authenticated_user.role}')

            next_url = request.GET.get('next')
            return redirect(next_url) if next_url else role_based_redirect(authenticated_user)

        messages.error(request, 'Invalid email or password.')
        return redirect('login')

    return render(request, 'userauth/login.html')

def logout_view(request):
    logout(request)
    messages.success(request, 'Logged out successfully.')
    return redirect('login')

def claim_account(request):
    if request.method == "POST":
        face_img = request.FILES.get("face")

        if not face_img or not isinstance(face_img, InMemoryUploadedFile):
            messages.error(request, "No face image uploaded. Please try again.")
            return redirect("claim-account")

        try:
            embedding = extract_embedding(face_img)
            if embedding is None:
                messages.error(request, "No face detected. Please try again with a clearer image.")
                return redirect("claim-account")

            matched_user = find_closest_temp_user(embedding)

            # Only allow claiming if it's a temporary user
            if matched_user and matched_user.is_temporary:
                request.session["claimed_user_id"] = matched_user.id
                messages.success(request, "Face match found. You may now update your temporary profile.")
                return redirect("complete-onboarding")
            elif matched_user and not matched_user.is_temporary:
                messages.error(request, "This face is already registered with a permanent account.")
                return redirect("login")
            else:
                messages.error(request, "No match found. Please try again or contact an admin.")
                return redirect("claim-account")
        except Exception as e:
            print("Error in claim_account:", e)
            messages.error(request, "An unexpected error occurred. Please try again.")
            return redirect("claim-account")

    return render(request, "userauth/claim-account.html")

def complete_onboarding(request):
    user_id = request.session.get("claimed_user_id")
    if not user_id:
        return redirect("claim-account")

    user = CustomUser.objects.filter(id=user_id, is_temporary=True).first()
    if not user:
        return redirect("claim-account")

    if request.method == "POST":
        # Update user details
        user.first_name = request.POST.get("first_name")
        user.last_name = request.POST.get("last_name")
        user.username = request.POST.get("username")
        user.email = request.POST.get("email")
        user.phone_number = request.POST.get("phone_number")
        user.gender = request.POST.get("gender")
        user.age_range = request.POST.get("age_range")
        user.address = request.POST.get("address")
        user.city = request.POST.get("city")
        user.state = request.POST.get("state")
        user.is_temporary = False  # Mark as permanent

        # Set password
        password = request.POST.get("password")
        confirm_password = request.POST.get("confirm_password")
        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return redirect("complete-onboarding")
        user.password = make_password(password)

        # Optionally update face image (allow once)
        face_image = request.FILES.get("face_image")
        if face_image and not user.face_image:
            user.face_image = face_image

        user.save()

        # Clear session
        request.session.pop("claimed_user_id", None)

        messages.success(request, "Account claimed successfully. You may now log in.")
        return redirect("login")

    return render(request, "userauth/complete-onboarding.html", {"user": user})

def add_member(request):
    if request.method == "POST":
        data = request.POST
        face_image = request.FILES.get("face_image")

        password, confirm_password = data.get("password"), data.get("confirm_password")
        if password != confirm_password:
            messages.error(request, "Passwords do not match!")
            return render(request, 'userauth/add-member.html', {
                'form_data': data,
                'states': NIGERIAN_STATES,
                'genders': GENDERS,
                'age_ranges': AGE_RANGES,
            })

        # Password strength check
        if len(password) < 8:
            messages.error(request, "Password must be at least 8 characters long.")
            return render(request, 'userauth/add-member.html', {
                'form_data': data,
                'states': NIGERIAN_STATES,
                'genders': GENDERS,
                'age_ranges': AGE_RANGES,
            })

        # Save temporary user to get image path
        member = CustomUser(
            first_name=data.get("first_name"),
            last_name=data.get("last_name"),
            phone_number=data.get("phone_number"),
            age_range=data.get("age_range"),
            gender=data.get("gender"),
            username=data.get("username"),
            email=data.get("email"),
            password=make_password(password),
            address=data.get("address"),
            city=data.get("city"),
            state=data.get("state"),
            face_image=face_image,
            role='member',
        )

        try:
            member.save()

            # Generate face embedding (if image provided)
            if member.face_image:
                image_path = os.path.join(settings.MEDIA_ROOT, str(member.face_image))
                embedding = get_face_embedding(image_path)

                if embedding:
                    if is_duplicate_face(embedding):
                        # Delete the duplicate record to avoid clutter
                        member.delete()
                        messages.error(request, "A user with a similar face already exists!")
                        return render(request, 'userauth/add-member.html', {
                            'form_data': data,
                            'states': NIGERIAN_STATES,
                            'genders': GENDERS,
                            'age_ranges': AGE_RANGES,
                        })
                    member.user_face_embedding = embedding
                    member.save()
                else:
                    messages.warning(request, "No clear face detected in uploaded image. Please upload a clearer image.")

            messages.success(request, f"Created new member successfully - {member.username}")
            return redirect("member")

        except IntegrityError:
            messages.error(request, "Email already exists. Please use a different email.")
            return render(request, 'userauth/add-member.html', {
                'form_data': data,
                'states': NIGERIAN_STATES,
                'genders': GENDERS,
                'age_ranges': AGE_RANGES,
            })

    context = {
        'states': NIGERIAN_STATES,
        'genders': GENDERS,
        'age_ranges': AGE_RANGES,
    }
    return render(request, 'userauth/add-member.html', context)

@login_required
def admin_profile(request):
    user = request.user

    if request.method == "POST":
        data = request.POST
        face_image = request.FILES.get("face_image")

        # Update basic info
        for field in ['first_name', 'last_name', 'phone_number', 'address', 'city', 'state', 'age_range', 'gender']:
            setattr(user, field, data.get(field))

        # Password update
        current_password = data.get("current_password")
        new_password = data.get("new_password")
        confirm_password = data.get("confirm_password")

        if current_password and new_password and confirm_password:
            if not user.check_password(current_password):
                messages.error(request, "Current password is incorrect.")
                return render(request, "userauth/admin-profile.html", {
                    'user': user,
                    'states': NIGERIAN_STATES,
                    'genders': GENDERS,
                    'age_ranges': AGE_RANGES,
                    'form_data': data
                })

            if new_password != confirm_password:
                messages.error(request, "New password and confirm password do not match.")
                return render(request, "userauth/admin-profile.html", {
                    'user': user,
                    'states': NIGERIAN_STATES,
                    'genders': GENDERS,
                    'age_ranges': AGE_RANGES,
                    'form_data': data
                })

            user.set_password(new_password)

        # ✅ Handle face embedding update
        if face_image:
            embedding = get_face_embedding(face_image)
            if embedding is None:
                messages.error(request, "No valid face detected in the uploaded image.")
                return redirect("admin-profile")

            # ✅ Check for duplicates among all other admins
            if is_duplicate_face(embedding, exclude_user_id=user.id):
                messages.error(request, "A similar face already exists in the system. Update denied.")
                return redirect("admin-profile")

            # ✅ Save or update admin face embedding
            face_obj, created = FaceEmbedding.objects.get_or_create(user=user)
            face_obj.embedding = embedding.tolist() if hasattr(embedding, 'tolist') else embedding
            face_obj.save()
            messages.success(request, "Face embedding updated successfully!")

        # Save profile changes
        user.full_clean()
        user.save()

        messages.success(request, "Profile updated successfully!")
        return redirect("admin-profile")

    # GET request
    context = {
        'user': user,
        'states': NIGERIAN_STATES,
        'genders': GENDERS,
        'age_ranges': AGE_RANGES,
    }
    return render(request, "userauth/admin-profile.html", context)

@login_required    
def member_profile(request):
    return render(request, 'userauth/member-profile.html')

def forgot_password_view(request):
    if request.method == 'POST':
        email = request.POST.get('email')
        try:
            user = User.objects.get(email=email)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_link = request.build_absolute_uri(f'/reset-password/{uid}/{token}/')

            send_mail(
                subject="Password Reset Request",
                message=f"Click the link to reset your password: {reset_link}",
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[email],
            )
            messages.success(request, "Password reset link sent to your email.")
            return redirect('forgot_password')

        except User.DoesNotExist:
            messages.error(request, "No account found with that email.")
            return redirect('forgot_password')

    return render(request, 'userauth/forgot_password.html')

def reset_password_view(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (User.DoesNotExist, ValueError, TypeError):
        user = None

    if user is not None and default_token_generator.check_token(user, token):
        if request.method == 'POST':
            password = request.POST.get('password')
            confirm_password = request.POST.get('confirm_password')

            if password != confirm_password:
                messages.error(request, "Passwords do not match.")
                return redirect(request.path)

            if len(password) < 8 or not any(x.isupper() for x in password) or not any(x.islower() for x in password) or not any(x.isdigit() for x in password):
                messages.error(request, "Password must be strong: include upper/lowercase letters and digits.")
                return redirect(request.path)

            user.set_password(password)
            user.save()
            messages.success(request, "Password reset successfully. You can now log in.")
            return redirect('login')

        return render(request, 'userauth/reset_password.html')

    else:
        messages.error(request, "Invalid or expired reset link.")
        return redirect('forgot_password')

def handler404(request, exception, template_name="userauth/errors/404.html"):
    return render(request, template_name, status=404)

def handler500(request, template_name="userauth/errors/500.html"):
    return render(request, template_name, status=500)

def handler403(request, exception, template_name="userauth/errors/403.html"):
    return render(request, template_name, status=403)

def handler400(request, exception, template_name="userauth/errors/400.html"):
    return render(request, template_name, status=400)

# Further implementation
# For invalid login details, go further by specifying the login detail that is not correct
# (e.g if the email has a typo, error message be like "Invalid email, why?-  looks like you added a wrong character in your email address" or if the email or password doesn;t even exist, y
# error messagge be like - Are you sure you have an account with us? Your email/password is new in our database)