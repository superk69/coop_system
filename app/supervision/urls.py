from django.urls import path

from . import views_student, views_teacher

app_name = "supervision"

urlpatterns = [
    path("student/", views_student.StudentSupervisionView.as_view(), name="student"),
    path("teacher/rounds/", views_teacher.RoundListView.as_view(), name="rounds"),
    path("teacher/rounds/<int:pk>/", views_teacher.RoundEditView.as_view(), name="round-edit"),
    path("teacher/rounds/<int:pk>/days/add/", views_teacher.DayAddView.as_view(), name="day-add"),
    path("teacher/days/<int:pk>/delete/", views_teacher.DayDeleteView.as_view(), name="day-delete"),
]
