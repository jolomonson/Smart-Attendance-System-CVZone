from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.models import Group
from django.db.models import Q
from django.contrib.auth import get_user_model
from django.http import JsonResponse
from django.urls import reverse
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.template.loader import render_to_string
from django.core.mail import EmailMultiAlternatives 
from django.conf import settings
from userauth.utils import role_based_redirect
from userauth.models import CustomUser
from datetime import date, timedelta, datetime
from userauth.models import CustomUser
from attendance.models import Attendance
from django.utils.timezone import now
from django.db.models import Count
from base.models import Department
from django.views.decorators.http import require_POST
from base.models import Department

User = get_user_model()

# Create your views here

def get_date_range(filter_option):
    today = date.today()
    if filter_option == "today":
        return today, today
    elif filter_option == "this_week":
        start = today - timedelta(days=today.weekday())
        end = today
        return start, end
    elif filter_option == "this_month":
        start = today.replace(day=1)
        end = today
        return start, end
    return today, today

@login_required
def index(request):
    if not request.user.is_superuser:
        return role_based_redirect(request.user)

    today = date.today()

    # Widget values
    total_members = CustomUser.objects.filter(role='member').count()
    total_admins = CustomUser.objects.exclude(role='member').count()
    all_departments = Department.objects.all()
    total_departments = all_departments.count()
   # All attendance records for today
    today_attendance = Attendance.objects.filter(date=today)
    # Total number of people who attended today
    total_attended_today = today_attendance.count()
    # 1. Active departments today (count of unique departments in attendance)
    active_departments_today = today_attendance.values('department').distinct().count()
    # 2. Active admins today (based on attendance.role field)
    admin_roles = [
        'super_admin',
        'parish_pastor',
        'department_head',
        'ushering_head_admin',
        'usher_admin'
    ]
    active_admins_today = today_attendance.filter(role__in=admin_roles).count()

    # 3. Active members today (based on attendance.role)
    active_members_today = today_attendance.filter(role='member').count()

    # 4. Optional: average attendance over the last 7 days
    week_ago = today - timedelta(days=7)
    recent_attendance = Attendance.objects.filter(date__gte=week_ago)

    # Number of unique days people attended in the last 7 days
    unique_days = recent_attendance.values('date').distinct().count()

    # Calculate average
    average_attendance = recent_attendance.count() // max(unique_days, 1)
    
    # Attendance by Department
    # Get time filter from request (default: this week)
    time_filter = request.GET.get('filter', 'this_week')
    today = now().date()

    if time_filter == 'this_month':
        start_date = today.replace(day=1)
        end_date = today
    elif time_filter == 'last_week':
        start_date = today - timedelta(days=today.weekday() + 7)
        end_date = start_date + timedelta(days=6)
    else:  # 'this_week'
        start_date = today - timedelta(days=today.weekday())
        end_date = today

    # Get attendance grouped by department name, including users without a department
    department_counts_raw = (
        CustomUser.objects
        .filter(attendance__date__range=[start_date, end_date])
        .values('department__name')
        .annotate(total=Count('attendance'))
    )
    department_counts = []
    for item in department_counts_raw:
        name = item['department__name'] or 'Congregation'
        department_counts.append({
            'department_name': name,
            'total': item['total']
        })
        
    # Attendance Overview card
    filter_option = request.GET.get('filter', 'today')
    start_date, end_date = get_date_range(filter_option)
    total_members = CustomUser.objects.filter(role='member').count()
    attendance_qs = Attendance.objects.filter(date__range=[start_date, end_date])
    total_attended = attendance_qs.count()
    late_threshold = datetime.strptime("07:10", "%H:%M").time()
    late_count = attendance_qs.filter(time__gt=late_threshold).count()
    present_count = total_attended - late_count
    absent_count = max(total_members - total_attended, 0)
    attended_member_ids = attendance_qs.values_list('member_id', flat=True).distinct()
    absentees = CustomUser.objects.filter(role='member').exclude(id__in=attended_member_ids)
    present_pct = round((present_count / total_members) * 100) if total_members else 0
    late_pct = round((late_count / total_members) * 100) if total_members else 0
    absent_pct = round((absent_count / total_members) * 100) if total_members else 0
    
    # Attendance Status
    department_id = request.GET.get('department')
    date_str = request.GET.get('date')

    # Base queryset
    attendances = Attendance.objects.select_related('member', 'department').order_by('-date', '-time')

    # Apply filters if present
    if department_id:
        attendances = attendances.filter(department__id=department_id)

    if date_str:
        try:
            date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
            attendances = attendances.filter(date=date_obj)
        except ValueError:
            pass  # Invalid date, ignore filter

    # Limit to latest 5
    attendances = attendances[:5]
    # For filter dropdowns
    departments = Department.objects.all()
    
    # Members
    recent_members = CustomUser.objects.filter(role='member').order_by('-date_joined')[:5]

    context = {
        "total_members": total_members,
        "total_admins": total_admins,
        "total_departments": total_departments,
        "total_attended_today": total_attended_today,
        "active_departments_today": active_departments_today,
        "active_admins_today": active_admins_today,
        "active_members_today": active_members_today,
        "average_attendance": average_attendance,
        # Attendance by department
        'department_counts': department_counts,
        'department_selected_filter': time_filter,
        # Attendance Overview
        'total_attended': total_attended,
        'present_pct': present_pct,
        'late_pct': late_pct,
        'absent_pct': absent_pct,
        'absentees': absentees,
        'selected_filter': filter_option.capitalize(),
        # Attendance Status
        'attendances': attendances,
        'departments': departments,
        'selected_department': department_id,
        'selected_date': date_str,
        # Members
        'recent_members':recent_members,
        'today':today
    }

    return render(request, 'base/home.html', context)

def chat(requests):
    return render(requests, 'base/chat.html')

# Admin roles views
@login_required
def parish_pastor(request):
    if request.user.role != 'parish_pastor':
        messages.warning(request, f"You are not allowed to access this dashboard as a {request.user.role}")
        return role_based_redirect(request.user)
    return render(request, 'base/admin-roles/parish-pastor.html')

@login_required
def department_head(request):
    if request.user.role != 'department_head':
        messages.warning(request, f"You are not allowed to access this dashboard as a {request.user.role}")
        return role_based_redirect(request.user)
    return render(request, 'base/admin-roles/department-head.html')

@login_required
def ushering_head_admin(request):
    if request.user.role != 'ushering_head_admin':
        messages.warning(request, f"You are not allowed to access this dashboard as a {request.user.role}")
        return role_based_redirect(request.user)
    return render(request, 'base/admin-roles/ushering-head-admin.html')

@login_required
def usher_admin(request):
    if request.user.role != 'usher_admin':
        messages.warning(request, f"You are not allowed to access this dashboard as a {request.user.role}")
        return role_based_redirect(request.user)
    return render(request, 'base/admin-roles/usher-admin.html')

@login_required
def calendar(requests):
    return render(requests, 'base/calendar.html')

@login_required
def department(requests):
    departments = Department.objects.all()
    
    name_query = requests.GET.get("name", "").strip()
    head_query = requests.GET.get("head", "").strip()

    if name_query:
        departments = departments.filter(name__icontains=name_query)

    if head_query:
        departments = departments.filter(
            Q(department_head__first_name__icontains=head_query) |
            Q(department_head__last_name__icontains=head_query)
        )
    
    return render(requests, 'base/department.html', {'departments':departments})

@login_required
def create_department(request):
    if request.method == "POST":
        name = request.POST.get("name")
        roles = request.POST.getlist("roles") 
        department.number_of_roles_assigned = len(roles)  

        if name and roles:
            if Department.objects.filter(name=name).exists():
                messages.error(request, "Department with this name already exists.")
            else:
                Department.objects.create(name=name, allowed_roles=roles)
                messages.success(request, "Department created successfully.")
        else:
            messages.error(request, "Please fill all required fields.")
    return redirect('department')

@require_POST
def edit_department(request, department_id):
    department = get_object_or_404(Department, id=department_id)
    department.name = request.POST.get('name')
    roles = request.POST.getlist('roles')  
    department.allowed_roles = roles 
    department.number_of_roles_assigned = len(roles)       
    department.save()
    messages.success(request, "Department updated successfully.")
    return redirect('department')

@require_POST
def delete_department(request, department_id):
    if request.user.role not in ['super_admin', 'parish_pastor']:
        messages.error(request, f'You are not authorized to delete a department as a {request.user.role}')
        return role_based_redirect(request.user)
    
    department = get_object_or_404(Department, id=department_id)
    department.delete()
    messages.success(request, "Department deleted successfully.")
    return redirect('department')

@login_required
def file_manager(requests):
    return render(requests, 'base/file-manager.html')

@login_required
def invoice(requests):
    return render(requests, 'base/invoice.html')

@login_required
def gallery(request):
    # Get only users with a face image
    members_with_images = CustomUser.objects.filter(face_image__isnull=False).exclude(face_image="")
    return render(request, 'base/gallery.html', {"members_with_images": members_with_images})

@login_required
def todo(requests):
    return render(requests, 'base/todo.html')

@login_required
def notes(requests):
    return render(requests, 'base/notes.html')

@login_required
def activity(requests):
    return render(requests, 'base/activity.html')

# Member Management
@login_required
def members_grid(requests):
    members = CustomUser.objects.filter(role='member')
    return render(requests, 'base/member-management/members-grid.html', {'members': members})

@login_required
def members_list(requests):
    if requests.user.role not in ['super_admin', 'parish_pastor', 'ushering_head_admin']:
        messages.error(requests, f'You are not authorized to access member\'s list as a {requests.user.role}')
        return role_based_redirect(requests.user)
    else:
        members = CustomUser.objects.filter(role='member')
    return render(requests, 'base/member-management/members-list.html', {'members': members})

@login_required
def delete_member(request, member_id):
    if request.user.role not in ['super_admin', 'parish_pastor']:
        messages.error(request, f'You are not authorized to delete a member as a {request.user.role}')
        return role_based_redirect(request.user)
    else:
        member = get_object_or_404(CustomUser, id=member_id)
        member.delete()
        messages.success(request, "Member deleted successfully.")
        return redirect('members-list')  

@login_required
def edit_member(request, member_id):
    if request.user.role not in ['super_admin', 'parish_pastor']:
        messages.error(request, f'You are not authorized to edit a member as a {request.user.role}')
        return role_based_redirect(request.user)
    else:
        member = get_object_or_404(CustomUser, id=member_id)
        
        if request.method == "POST":
            # Get form data
            member.first_name = request.POST.get("first_name")
            member.last_name = request.POST.get("last_name")
            member.age_range = request.POST.get("age_range")
            member.gender = request.POST.get("gender")
            member.username = request.POST.get("username")
            member.email = request.POST.get("email")
            member.address = request.POST.get("address")
            member.city = request.POST.get("city")
            member.state = request.POST.get("state")
            member.save()
            messages.success(request, "Member details updated successfully!")
            return redirect("members-list")
    
    return render(request, "base/member-management/members-list.html", {"member": member})
    
# Usher Management
@login_required
def manage_usher(request):
    if not (request.user.is_superuser or request.user.role in ['super_admin', 'parish_pastor', 'ushering_head_admin']):
        messages.error(request, 'You are not authorized to manage usher accounts.')
        return redirect('home')

    # Filter usher departments (you can customize this list as needed)
    usher_departments = Department.objects.filter(name__in=['Ushering', 'Security', 'Protocol'])

    if request.method == 'POST':
        email = request.POST.get('email')
        dept_id = request.POST.get('department')
        role = request.POST.get('role')

        department = get_object_or_404(Department, id=dept_id)

        if role not in department.allowed_roles:
            messages.error(request, f"'{role}' is not allowed for department '{department.name}'.")
            return redirect('manage-usher')

        user, created = User.objects.get_or_create(
            email=email,
            defaults={'username': email.split('@')[0], 'is_staff': True}
        )

        if not created and user.role:
            messages.warning(request, 'Usher already has an assigned role.')
            return redirect('manage-usher')

        user.role = role
        user.department = department
        user.is_staff = True

        if not department.department_head:
            department.department_head = user
            user.is_department_head = True
            department.save()

        user.save()
        department.update_stats()

        send_password_setup_email(user, request)
        messages.success(request, f"{role.replace('_', ' ').title()} created and assigned to {department.name}.")
        return redirect('manage-usher')

    # Get only usher roles (optional: adjust this logic)
    ushers = User.objects.filter(role__in=['usher', 'usher_admin', 'ushering_head_admin', 'protocol_admin'], is_staff=True)

    context = {
        'ushers': ushers,
        'departments': usher_departments,
        'role_choices': User.ROLE_CHOICES,
    }
    return render(request, 'base/usher-management/manage-usher.html', context)

@login_required
def usher_grid(requests):
    if requests.user.role not in ['super_admin', 'parish_pastor', 'ushering_head_admin']:
        messages.error(requests, f'You are not authorized to view usher\'s grid as a {requests.user.role}')
        return role_based_redirect(requests.user)
    return render(requests, 'base/usher-management/usher-grid.html')

@login_required
def usher_list(requests):
    if requests.user.role not in ['super_admin', 'parish_pastor', 'ushering_head_admin']:
        messages.error(requests, f'You are not authorized to view usher\'s list as a {requests.user.role}')
        return role_based_redirect(requests.user)
    return render(requests, 'base/usher-management/usher-list.html')

@login_required
def edit_usher(request, admin_id):
    if request.user.is_superuser or request.user.role in ['super_admin', 'parish_pastor']:
        usher = get_object_or_404(User, id=admin_id)

        if request.method == 'POST':
            department_id = request.POST.get('department')
            role = request.POST.get('role')

            if department_id:
                try:
                    department = Department.objects.get(id=department_id)
                    usher.department = department
                except Department.DoesNotExist:
                    messages.error(request, "Selected department does not exist.")
                    return redirect('manage-usher')

            if role:
                usher.role = role

            usher.save()
            messages.success(request, f'{usher.email} usher details updated successfully.')
            return redirect('manage-usher')

        # Add this for GET requests (if needed for modal debug or standalone edit view)
        return render(request, 'base/usher-management/manage-usher.html', {'usher': usher})
    else:
        messages.error(request, f'You are not authorized to edit an usher account as a {request.user.role}')
        return role_based_redirect(request.user)

@login_required  
def delete_usher(request, admin_id):
    if request.user.role not in ['super_admin', 'parish_pastor', 'ushering_head_admin']:
        messages.error(request, f'You are not authorized to delete an admin account with the role: {request.user.role}')
        return role_based_redirect(request.user)
    
    usher = get_object_or_404(CustomUser, id=admin_id)

    # Prevent deletion of super_admin accounts
    if usher.role == 'ushering_head_admin' or usher.is_superuser:
        messages.error(request, 'You are not allowed to delete an Ushering Head Admin account.')
        return role_based_redirect(request.user)

    usher.delete()
    messages.success(request, f'{usher.username} usher deleted successfully.')
    return redirect('manage-usher')

# Admin Management
@login_required
def manage_admin(request):
    if not (request.user.is_superuser or request.user.role in ['super_admin', 'parish_pastor']):
        messages.error(request, 'You are not authorized to manage admin accounts.')
        return redirect('home')

    if request.method == 'POST':
        email = request.POST.get('email')
        dept_id = request.POST.get('department')
        role = request.POST.get('role')

        department = get_object_or_404(Department, id=dept_id)

        if role not in department.allowed_roles:
            messages.error(request, f"'{role}' is not allowed for department '{department.name}'.")
            return redirect('manage-admin')

        user, created = User.objects.get_or_create(
            email=email,
            defaults={'username': email.split('@')[0], 'is_staff': True}
        )

        if not created and user.role:
            messages.warning(request, 'User already has an assigned role.')
            return redirect('manage-admin')

        user.role = role
        user.department = department
        user.is_staff = True

        if not department.department_head:
            department.department_head = user
            user.is_department_head = True
            department.save()

        user.save()
        department.update_stats()

        send_password_setup_email(user, request)
        messages.success(request, f"{role.replace('_', ' ').title()} created and assigned to {department.name}.")
        return redirect('manage-admin')

    departments = Department.objects.all().order_by('name')
    admins = User.objects.filter(is_staff=True).distinct()
    context = {'admins': admins, 'departments': departments, 'role_choices': User.ROLE_CHOICES}
    return render(request, 'base/admin-management/manage-admin.html', context)

def send_password_setup_email(user, request):
    token = default_token_generator.make_token(user)
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    password_setup_url = request.build_absolute_uri(
        reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
    )

    subject = 'Set up your password'
    context = {'user': user, 'password_setup_url': password_setup_url}
    html_message = render_to_string('base/emails/password_setup_email.html', context)

    email = EmailMultiAlternatives(subject, '', settings.DEFAULT_FROM_EMAIL, [user.email])
    email.attach_alternative(html_message, "text/html")
    email.send()

@login_required
def edit_admin(request, admin_id):
    if request.user.is_superuser or request.user.role in ['super_admin', 'parish_pastor']:
        admin = get_object_or_404(User, id=admin_id)

        if request.method == 'POST':
            department_id = request.POST.get('department')
            role = request.POST.get('role')

            if department_id:
                try:
                    department = Department.objects.get(id=department_id)
                    admin.department = department
                except Department.DoesNotExist:
                    messages.error(request, "Selected department does not exist.")
                    return redirect('manage-admin')

            if role:
                admin.role = role

            admin.save()
            messages.success(request, f'{admin.email} admin details updated successfully.')
            return redirect('manage-admin')

        # Add this for GET requests (if needed for modal debug or standalone edit view)
        return render(request, 'base/admin-management/manage-admin.html', {'admin': admin})
    else:
        messages.error(request, f'You are not authorized to edit an admin account as a {request.user.role}')
        return role_based_redirect(request.user)
  
@login_required  
def delete_admin(request, admin_id):
    if request.user.role not in ['super_admin', 'parish_pastor']:
        messages.error(request, f'You are not authorized to delete an admin account with the role: {request.user.role}')
        return role_based_redirect(request.user)
    
    admin = get_object_or_404(CustomUser, id=admin_id)

    # Prevent deletion of super_admin accounts
    if admin.role == 'super_admin' or admin.is_superuser:
        messages.error(request, 'You are not allowed to delete a Super Admin account.')
        return role_based_redirect(request.user)

    admin.delete()
    messages.success(request, f'{admin.username} admin deleted successfully.')
    return redirect('manage-admin')