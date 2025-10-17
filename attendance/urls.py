from django.urls import path
from . import views

# Create your views here.
urlpatterns = [
    # Attendance
    path('take-attendance/', views.take_attendance, name='take-attendance'),
    path('attendance-admin/', views.attendance_admin, name='attendance-admin'),
    path('attendance-member/', views.attendance_member, name='attendance-member'),
    path('attendance-table/', views.attendance_table, name='attendance-table'),
    path('attendance-report/', views.attendance_report, name='attendance-report'),
    path("video-feed/", views.video_feed, name="video-feed"),
    path('attendance-chart/', views.attendance_chart, name='attendance-chart'),
    path('attendance-metrics-data/', views.attendance_metrics_data, name='attendance_metrics_data'),
    path('attendance/export/pdf/', views.export_attendance_pdf, name='export_attendance_pdf'),
    path('attendance/export/excel/', views.export_attendance_excel, name='export_attendance_excel'),

]
