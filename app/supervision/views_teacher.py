from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from coopstack.views import TeacherBaseView

from .forms import DayForm, RoundForm
from .models import AppointmentStatus, SupervisionDay, SupervisionRound


class RoundListView(TeacherBaseView):
    template_name = "supervision/teacher/rounds.html"

    def get(self, request):
        return render(request, self.template_name, {"rounds": SupervisionRound.objects.all(), "form": RoundForm()})

    def post(self, request):
        form = RoundForm(request.POST)
        if form.is_valid():
            rnd = form.save()
            messages.success(request, "สร้างรอบนิเทศแล้ว เพิ่มวันนิเทศได้ด้านล่าง")
            return redirect("supervision:round-edit", pk=rnd.pk)
        return render(request, self.template_name, {"rounds": SupervisionRound.objects.all(), "form": form})


def _day_list(request, rnd, form=None, error=None):
    return render(request, "supervision/teacher/partials/day_list.html",
                  {"round": rnd, "days": rnd.days.all(), "day_form": form or DayForm(rnd), "error": error})


class RoundEditView(TeacherBaseView):
    template_name = "supervision/teacher/round_edit.html"

    def _render(self, request, rnd, form):
        return render(request, self.template_name,
                      {"round": rnd, "form": form, "days": rnd.days.all(), "day_form": DayForm(rnd)})

    def get(self, request, pk):
        rnd = get_object_or_404(SupervisionRound, pk=pk)
        return self._render(request, rnd, RoundForm(instance=rnd))

    def post(self, request, pk):
        rnd = get_object_or_404(SupervisionRound, pk=pk)
        form = RoundForm(request.POST, instance=rnd)
        if form.is_valid():
            form.save()
            messages.success(request, "บันทึกรอบนิเทศแล้ว")
            return redirect("supervision:round-edit", pk=rnd.pk)
        return self._render(request, rnd, form)


class DayAddView(TeacherBaseView):
    def post(self, request, pk):
        rnd = get_object_or_404(SupervisionRound, pk=pk)
        form = DayForm(rnd, request.POST)
        if form.is_valid():
            form.save()
            return _day_list(request, rnd)
        return _day_list(request, rnd, form=form)


class DayDeleteView(TeacherBaseView):
    def post(self, request, pk):
        day = get_object_or_404(SupervisionDay, pk=pk)
        rnd = day.round
        if day.appointments.exclude(status=AppointmentStatus.CANCELLED).exists():
            return _day_list(request, rnd, error="ลบไม่ได้: มีนัดในวันนี้")
        day.appointments.all().delete()  # only cancelled ones remain
        day.delete()
        return _day_list(request, rnd)
