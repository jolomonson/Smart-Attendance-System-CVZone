from datetime import timedelta
from django.utils.timezone import now
from .models import Attendance
from django.utils.dateparse import parse_date

def get_filtered_attendance_queryset(request):
    queryset = Attendance.objects.select_related('member')
    selected_date = request.GET.get('date')
    role = request.GET.get('role')
    sort = request.GET.get('sort')

    if selected_date:
        try:
            parsed_date = parse_date(selected_date)
            queryset = queryset.filter(date=parsed_date)
        except ValueError:
            pass

    if role:
        queryset = queryset.filter(role=role)

    if sort == 'recent':
        queryset = queryset.order_by('-date', '-time')
    elif sort == 'asc':
        queryset = queryset.order_by('date', 'time')
    elif sort == 'desc':
        queryset = queryset.order_by('-date', '-time')
    elif sort == 'last_7_days':
        last_7_days = now().date() - timedelta(days=7)
        queryset = queryset.filter(date__gte=last_7_days)
    elif sort == 'last_month':
        today = now().date()
        first_day_of_this_month = today.replace(day=1)
        last_day_of_last_month = first_day_of_this_month - timedelta(days=1)
        first_day_of_last_month = last_day_of_last_month.replace(day=1)
        queryset = queryset.filter(date__range=(first_day_of_last_month, last_day_of_last_month))
    
    return queryset
