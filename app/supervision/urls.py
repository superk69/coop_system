from django.urls import path

from . import views_student

app_name = "supervision"

urlpatterns = [
    path("student/", views_student.StudentSupervisionView.as_view(), name="student"),
]
