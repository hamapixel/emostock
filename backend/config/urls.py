from django.urls import path
from core import views, employees
urlpatterns = [
    path("api/health/", views.health),
    path("api/bootstrap/", views.bootstrap),
    path("api/auth/login/", views.password_login),
    path("api/auth/verify/", views.verify_otp),
    path("api/auth/logout/", views.logout_view),
    path("api/auth/change-initial-password/", views.change_initial_password),
    path("api/employees/options/", employees.employee_options),
    path("api/employees/", employees.employees_list),
    path("api/employees/<int:user_id>/", employees.employee_detail),
    path("api/employees/<int:user_id>/status/", employees.employee_status),
    path("api/employees/<int:user_id>/password/", employees.employee_reset),
    path("api/branding/", views.branding_update),
    path("api/logo/", views.logo),
]
