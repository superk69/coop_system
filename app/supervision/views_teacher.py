import csv

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from coopstack.models import JobApplication
from coopstack.views import TeacherBaseView

from . import services
from .forms import AppointmentForm, DayForm, ResultForm, RoundForm
from .models import (AppointmentStatus, Mode, PreferredMode, SupervisionAppointment, SupervisionDay,
                     SupervisionPreference, SupervisionRound)
from .notifications import notify_student
from .thaidate import thai_date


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


# ---------------------------------------------------------------- scheduling board

NOTIFY_FIELDS = ("day_id", "time", "mode", "location", "meeting_link", "online_staff_name")


def _selected_round(request):
    pk = request.GET.get("round")
    if pk and pk.isdigit():
        rnd = SupervisionRound.objects.filter(pk=pk).first()
        if rnd:
            return rnd
    return services.open_round() or SupervisionRound.objects.first()


def _board_url(rnd):
    return f"{reverse('supervision:board')}?round={rnd.pk}"


def _hx_redirect(url):
    resp = HttpResponse(status=204)
    resp["HX-Redirect"] = url
    return resp


class BoardView(TeacherBaseView):
    template_name = "supervision/teacher/board.html"

    def get(self, request):
        rnd = _selected_round(request)
        ctx = {"round": rnd, "rounds": SupervisionRound.objects.all()}
        if rnd is None:
            return render(request, self.template_name, ctx)

        active_jobs = {j.pk: j for j in services.active_internships()}
        appts = list(SupervisionAppointment.objects.filter(day__round=rnd)
                     .exclude(status=AppointmentStatus.CANCELLED)
                     .select_related("day", "job_application__student", "job_application__company"))
        booked = {a.job_application_id for a in appts}
        online_only = set(rnd.online_only_companies.values_list("pk", flat=True))
        prefs = list(SupervisionPreference.objects.filter(round=rnd, job_application_id__in=active_jobs)
                     .prefetch_related("available_days"))
        for p in prefs:
            p.job_application = active_jobs[p.job_application_id]
            p.effective_mode = PreferredMode.ONLINE if p.job_application.company_id in online_only else p.preferred_mode
            p.effective_mode_label = PreferredMode(p.effective_mode).label

        days = []
        for day in rnd.days.all():
            day_appts = [a for a in appts if a.day_id == day.pk]
            days.append({
                "day": day,
                "appointments": day_appts,
                "onsite_used": sum(1 for a in day_appts if a.mode == Mode.ONSITE),
                "waiting": [p for p in prefs if p.job_application_id not in booked
                            and any(d.pk == day.pk for d in p.available_days.all())],
            })
        round_day_ids = {d["day"].pk for d in days}
        responded = {p.job_application_id for p in prefs
                     if any(d.pk in round_day_ids for d in p.available_days.all())}
        ctx.update({
            "days": days,
            "not_responded": [j for pk, j in active_jobs.items() if pk not in responded and pk not in booked],
            "warnings": [a for a in appts if a.mode == Mode.ONSITE and a.status == AppointmentStatus.SCHEDULED
                         and a.job_application.company_id in online_only],
        })
        return render(request, self.template_name, ctx)


class AppointmentModalView(TeacherBaseView):
    template_name = "supervision/teacher/partials/appointment_modal.html"

    def _round_for(self, request, appointment=None):
        if appointment:
            return appointment.day.round
        pk = request.GET.get("round")
        if pk and pk.isdigit() and SupervisionRound.objects.filter(pk=pk).exists():
            return SupervisionRound.objects.get(pk=pk)
        day_pk = request.POST.get("day") or request.GET.get("day")
        if day_pk and str(day_pk).isdigit():
            day = SupervisionDay.objects.filter(pk=day_pk).select_related("round").first()
            if day:
                return day.round
        return _selected_round(request)

    def _render(self, request, form, job, appointment=None, status=200):
        rnd = form.round
        pref = SupervisionPreference.objects.filter(round=rnd, job_application=job).first() if job else None
        day_pk = form["day"].value()
        not_preferred = bool(pref and day_pk and not pref.available_days.filter(pk=day_pk).exists()) or \
            (job is not None and pref is None)
        return render(request, self.template_name, {
            "form": form, "job": job, "appointment": appointment, "round": rnd, "preference": pref,
            "not_preferred": not_preferred,
            "online_only": bool(job and services.is_online_only(rnd, job)),
        }, status=status)

    def get(self, request, pk=None):
        if pk:
            appt = get_object_or_404(SupervisionAppointment, pk=pk)
            form = AppointmentForm(appt.day.round, instance=appt)
            return self._render(request, form, appt.job_application, appt)
        job = get_object_or_404(JobApplication, pk=request.GET.get("job"))
        rnd = self._round_for(request)
        pref = SupervisionPreference.objects.filter(round=rnd, job_application=job).first()
        if services.is_online_only(rnd, job):
            mode = Mode.ONLINE
        elif pref and services.effective_mode(pref) == PreferredMode.ONLINE:
            mode = Mode.ONLINE
        else:
            mode = Mode.ONSITE
        initial = {"job_application": job.pk, "day": request.GET.get("day"), "mode": mode,
                   "location": job.location or job.company.address}
        return self._render(request, AppointmentForm(rnd, initial=initial), job)

    def post(self, request, pk=None):
        with transaction.atomic():
            appt = get_object_or_404(SupervisionAppointment, pk=pk) if pk else None
            # Serialize concurrent saves (double-click, two tabs): lock the student's application and the
            # target day so the quota / one-per-round checks and the insert happen as one step.
            job_pk = appt.job_application_id if appt else request.POST.get("job_application")
            if str(job_pk).isdigit():
                list(JobApplication.objects.select_for_update().filter(pk=job_pk))
            day_pk = request.POST.get("day")
            if str(day_pk).isdigit():
                list(SupervisionDay.objects.select_for_update().filter(pk=day_pk))
            before = {f: getattr(appt, f) for f in NOTIFY_FIELDS} if appt else None
            rnd = self._round_for(request, appt)
            form = AppointmentForm(rnd, request.POST, instance=appt)
            if not form.is_valid():
                job = appt.job_application if appt else JobApplication.objects.filter(
                    pk=job_pk if str(job_pk).isdigit() else None).first()
                return self._render(request, form, job, appt)
            saved = form.save()
        if saved.status != AppointmentStatus.SCHEDULED:
            event = None  # already supervised: correcting details must not alarm the student
        elif appt is None:
            event = "created"
        else:
            event = "updated" if any(getattr(saved, f) != before[f] for f in NOTIFY_FIELDS) else None
        if event and not notify_student(saved, event):
            messages.warning(request, "บันทึกนัดแล้ว แต่ส่งอีเมลไม่สำเร็จ")
        else:
            messages.success(request, "บันทึกนัดแล้ว" + (" และแจ้งนักศึกษาทางอีเมลแล้ว" if event else ""))
        return _hx_redirect(_board_url(saved.day.round))


class AppointmentCancelView(TeacherBaseView):
    def post(self, request, pk):
        appt = get_object_or_404(SupervisionAppointment, pk=pk)
        if appt.status == AppointmentStatus.SCHEDULED:
            appt.status = AppointmentStatus.CANCELLED
            appt.save(update_fields=["status", "updated_at"])
            if notify_student(appt, "cancelled"):
                messages.success(request, "ยกเลิกนัดและแจ้งนักศึกษาแล้ว")
            else:
                messages.warning(request, "ยกเลิกนัดแล้ว แต่ส่งอีเมลไม่สำเร็จ")
        return _hx_redirect(_board_url(appt.day.round))


# ---------------------------------------------------------------- list, results, export


def _filtered_appointments(request):
    qs = (SupervisionAppointment.objects.select_related("day__round", "job_application__student",
                                                        "job_application__company"))
    rnd = request.GET.get("round")
    if rnd and rnd.isdigit():
        qs = qs.filter(day__round_id=rnd)
    status = request.GET.get("status")
    if status in AppointmentStatus.values:
        qs = qs.filter(status=status)
    mode = request.GET.get("mode")
    if mode in Mode.values:
        qs = qs.filter(mode=mode)
    return qs


class AppointmentListView(TeacherBaseView):
    def get(self, request):
        return render(request, "supervision/teacher/appointments.html", {
            "appointments": _filtered_appointments(request),
            "rounds": SupervisionRound.objects.all(),
            "statuses": AppointmentStatus.choices, "modes": Mode.choices,
            "query": request.GET.urlencode(),
        })


class ResultModalView(TeacherBaseView):
    template_name = "supervision/teacher/partials/result_modal.html"

    def get(self, request, pk):
        appt = get_object_or_404(SupervisionAppointment, pk=pk)
        form = ResultForm(initial={"result_comment": appt.result_comment})
        return render(request, self.template_name, {"appointment": appt, "form": form})

    def post(self, request, pk):
        appt = get_object_or_404(SupervisionAppointment, pk=pk)
        form = ResultForm(request.POST)
        if form.is_valid():
            try:
                services.record_result(appt, form.cleaned_data["result_comment"])
            except ValidationError as e:
                form.add_error(None, e)
            else:
                messages.success(request, "บันทึกผลนิเทศแล้ว")
                return _hx_redirect(reverse("supervision:appointments"))
        return render(request, self.template_name, {"appointment": appt, "form": form})


CSV_HEADER = ["วันที่", "เวลา", "รหัสนักศึกษา", "ชื่อ-สกุล", "บริษัท", "รูปแบบ", "สถานที่/ลิงก์", "เจ้าหน้าที่", "สถานะ"]


class AppointmentExportView(TeacherBaseView):
    def get(self, request):
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="supervision_appointments.csv"'
        resp.write("﻿")  # BOM so Excel opens Thai text correctly
        writer = csv.writer(resp)
        writer.writerow(CSV_HEADER)
        for a in _filtered_appointments(request):  # result_comment intentionally excluded
            s = a.job_application.student
            writer.writerow([
                thai_date(a.day.date, weekday=False), a.time.strftime("%H:%M"), s.student_code,
                f"{s.firstname} {s.lastname}", a.job_application.company.name, a.get_mode_display(),
                a.meeting_link if a.mode == Mode.ONLINE else a.location,
                a.online_staff_name, a.get_status_display(),
            ])
        return resp
