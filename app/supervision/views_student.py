from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render

from coopstack.views import StudentBaseView

from . import services
from .forms import PreferenceForm
from .models import SupervisionPreference


class StudentSupervisionView(StudentBaseView):
    template_name = "supervision/student.html"

    def _context(self, request, form=None):
        student = request.user.student_profile
        job = services.current_internship(student)
        rnd = services.open_round()
        ctx = {"job": job, "round": rnd, "appointment": None, "form": None, "online_only": False}
        if job is None:
            ctx["appointment"] = None
            return ctx
        ctx["appointment"] = services.latest_appointment(job)
        if rnd is None or services.active_appointment(job, rnd):
            return ctx
        online_only = services.is_online_only(rnd, job)
        ctx["online_only"] = online_only
        if form is None:
            initial = {}
            pref = SupervisionPreference.objects.filter(round=rnd, job_application=job).first()
            if pref:
                initial = {"available_days": list(pref.available_days.all()),
                           "preferred_mode": pref.preferred_mode, "note": pref.note}
                ctx["preference"] = pref
            form = PreferenceForm(rnd, job, online_only, initial=initial)
        ctx["form"] = form
        return ctx

    def get(self, request):
        return render(request, self.template_name, self._context(request))

    def post(self, request):
        ctx = self._context(request)
        form = ctx["form"]
        if form is None:  # not eligible / no open round / already booked
            messages.warning(request, "ไม่สามารถบันทึกได้ในขณะนี้")
            return redirect("supervision:student")
        form = PreferenceForm(form.round, form.job_application, form.online_only, data=request.POST)
        if form.is_valid():
            try:
                services.save_preference(form.round, form.job_application, form.cleaned_data["available_days"],
                                         form.cleaned_data["preferred_mode"], form.cleaned_data["note"])
            except ValidationError as e:
                form.add_error(None, e)
            else:
                messages.success(request, "บันทึกวันที่สะดวกแล้ว")
                return redirect("supervision:student")
        return render(request, self.template_name, self._context(request, form=form))
