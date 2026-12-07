"""Final internship report: student send/view/resend, teacher review (approve completes the internship)."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from . import final_report
from .forms import FinalReportForm
from .models import FinalReport, JobApplication
from .views import StudentBaseView


def student_job(request):
    """The student's latest approved/completed internship, or None."""
    return (JobApplication.objects.filter(student__user=request.user, status__in=['APPROVED', 'COMPLETED'])
            .order_by('-created_at', '-pk').first())


class StudentFinalReportView(StudentBaseView):
    template = 'student/final_report.html'

    def context(self, job, form=None):
        report = FinalReport.objects.filter(job_application=job).first()
        return {
            'job': job,
            'report': report,
            'requirements': final_report.requirements(job),
            'can_submit': report is None and final_report.can_submit(job),
            'form': form or FinalReportForm(),
        }

    def get(self, request):
        job = student_job(request)
        if not job:
            messages.warning(request, "คุณต้องได้รับการอนุมัติฝึกงานก่อน จึงจะส่งรายงานสรุปได้")
            return redirect('student-dashboard')
        return render(request, self.template, self.context(job))

    def post(self, request):
        job = student_job(request)
        if not job:
            return redirect('student-dashboard')
        if not final_report.can_submit(job):
            messages.error(request, "ยังส่งรายงานสรุปไม่ได้ (ต้องมีรายงานรายสัปดาห์รับรองครบและบริษัทส่งแบบประเมินแล้ว)")
            return redirect('student-final-report')
        form = FinalReportForm(request.POST)
        if not form.is_valid():
            messages.error(request, "กรุณากรอกข้อมูลให้ครบถ้วน")
            return render(request, self.template, self.context(job, form))
        report = form.save(commit=False)
        report.job_application = job
        report.submitted_at = timezone.now()
        try:
            with transaction.atomic():
                report.save()
        except IntegrityError:  # sent twice at the same moment
            messages.error(request, "ส่งรายงานสรุปไปแล้ว")
            return redirect('student-final-report')
        messages.success(request, "ส่งรายงานสรุปเรียบร้อยแล้ว รออาจารย์ตรวจ")
        return redirect('student-final-report')


class StudentFinalReportResubmitView(StudentBaseView):
    """ แก้ไขรายงานสรุปที่ไม่รับรองแล้วส่งใหม่ (ฉบับเดิม) """
    template = 'student/final_report_resubmit.html'

    def get_report(self, request):
        report = (FinalReport.objects.filter(job_application__student__user=request.user, status='REJECTED')
                  .select_related('job_application').first())
        if report is None:
            raise Http404
        return report

    def get(self, request):
        report = self.get_report(request)
        return render(request, self.template, {'report': report, 'form': FinalReportForm(instance=report)})

    def post(self, request):
        report = self.get_report(request)
        form = FinalReportForm(request.POST, instance=report)
        if not form.is_valid():
            messages.error(request, "กรุณากรอกข้อมูลให้ครบถ้วน")
            return render(request, self.template, {'report': report, 'form': form})
        report = form.save(commit=False)
        report.status = 'PENDING'
        report.submitted_at = timezone.now()
        report.save()
        messages.success(request, "ส่งรายงานสรุปใหม่เรียบร้อยแล้ว รออาจารย์ตรวจ")
        return redirect('student-final-report')
