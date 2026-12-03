from django.urls import path

from . import views_student, views_teacher

app_name = "supervision"

urlpatterns = [
    path("student/", views_student.StudentSupervisionView.as_view(), name="student"),
    path("teacher/", views_teacher.BoardView.as_view(), name="board"),
    path("teacher/appointments/", views_teacher.AppointmentListView.as_view(), name="appointments"),
    path("teacher/appointments/export.csv", views_teacher.AppointmentExportView.as_view(), name="export"),
    path("teacher/appointments/<int:pk>/result/", views_teacher.ResultModalView.as_view(), name="result"),
    path("teacher/appointments/new/", views_teacher.AppointmentModalView.as_view(), name="appointment-new"),
    path("teacher/appointments/<int:pk>/", views_teacher.AppointmentModalView.as_view(), name="appointment-edit"),
    path("teacher/appointments/<int:pk>/cancel/", views_teacher.AppointmentCancelView.as_view(),
         name="appointment-cancel"),
    path("teacher/rounds/", views_teacher.RoundListView.as_view(), name="rounds"),
    path("teacher/rounds/<int:pk>/", views_teacher.RoundEditView.as_view(), name="round-edit"),
    path("teacher/rounds/<int:pk>/days/add/", views_teacher.DayAddView.as_view(), name="day-add"),
    path("teacher/days/<int:pk>/delete/", views_teacher.DayDeleteView.as_view(), name="day-delete"),
]
