from django.urls import path
from . import views
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy

# Create your views here.
urlpatterns = [
    path('', views.index, name='home'),
    path('chat/', views.chat, name='chat'),
    path('calendar/', views.calendar, name='calendar'),
    path('file-manager/', views.file_manager, name='file-manager'),
    
    # Departments
    path('department/', views.department, name='department'),
    path('create-department/', views.create_department, name='create-department'),
    path('edit-department/<int:department_id>/', views.edit_department, name='edit-department'),
    path('delete-department/<int:department_id>/', views.delete_department, name='delete-department'),

    path('invoice/', views.invoice, name='invoice'),
    path('gallery/', views.gallery, name='gallery'),
    path('todo/', views.todo, name='todo'),
    path('notes/', views.notes, name='notes'),
    path('activity/', views.activity, name='activity'),
    
    #Admin-roles profiles
    path('parish-pastor/', views.parish_pastor, name='parish-pastor'),
    path('department-head/', views.department_head, name='department-head'),
    path('ushering-head-admin/', views.ushering_head_admin, name='ushering-head-admin'),
    path('usher-admin/', views.usher_admin, name='usher-admin'),
    
    # Members
    path('members-grid/', views.members_grid, name='members-grid'),
    path('members-list/', views.members_list, name='members-list'),
    path("edit-member/<int:member_id>/", views.edit_member, name="edit-member"),
    path('delete-member/<int:member_id>/', views.delete_member, name='delete-member'),

    # Usher Management
    path('manage-usher/', views.manage_usher, name='manage-usher'),
    path('usher-grid/', views.usher_grid, name='usher-grid'),
    path('usher-list/', views.usher_list, name='usher-list'),
    path('edit-usher/<int:admin_id>/', views.edit_usher, name='edit-usher'),
    path('delete-usher/<int:admin_id>/', views.delete_usher, name='delete-usher'),
    
    # Admin Management
    path('manage-admin/', views.manage_admin, name='manage-admin'),
    path('edit-admin/<int:admin_id>/', views.edit_admin, name='edit-admin'),
    path('delete-admin/<int:admin_id>/', views.delete_admin, name='delete-admin'),
    path(
    'password_reset_confirm/<uidb64>/<token>/',
    auth_views.PasswordResetConfirmView.as_view(
        template_name='base/registration/password_reset_confirm.html',
        success_url=reverse_lazy('login')
    ),
    name='password_reset_confirm',
),
]
