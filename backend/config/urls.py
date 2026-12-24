from django.urls import path
from core import views
urlpatterns = [
    path("api/health/", views.health),
    path("api/bootstrap/", views.bootstrap),
    path("api/auth/login/", views.password_login),
    path("api/auth/verify/", views.verify_otp),
    path("api/auth/logout/", views.logout_view),
    path("api/branding/", views.branding_update),
    path("api/logo/", views.logo),
]
