"""Final internship report: student send/view/resend, teacher review (approve completes the internship)."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import final_report, listing
from .forms import FinalReportForm
from .models import FinalReport, JobApplication
from .permissions import teacher_required
from .views import StudentBaseView, TeacherBaseView, student_search_q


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
        if FinalReport.objects.filter(job_application=job).exists():
            messages.info(request, "ส่งรายงานสรุปไปแล้ว")
            return redirect('student-final-report')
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
        """The REJECTED report of the internship the student page shows (latest approved/completed job)."""
        job = student_job(request)
        report = FinalReport.objects.filter(job_application=job, status='REJECTED').first() if job else None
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


# ---------------------------------------------------------------- teacher

FINAL_REPORT_TABS = [
    listing.Tab("pending", "รอตรวจ", lambda qs: qs.filter(status="PENDING"), ("submitted_at", "pk")),
    listing.Tab("acknowledged", "รับรองแล้ว", lambda qs: qs.filter(status="ACKNOWLEDGED"), ("-submitted_at", "-pk")),
    listing.Tab("rejected", "ไม่รับรอง (รอนักศึกษาแก้)", lambda qs: qs.filter(status="REJECTED"),
                ("-submitted_at", "-pk")),
    listing.Tab("all", "ทั้งหมด", lambda qs: qs, ("-submitted_at", "-pk")),
]


def get_final_report_context(request):
    params = listing.list_params(request)
    search_query = params.get('q', '').strip()
    year_filter = params.get('year', '').strip()
    reports = FinalReport.objects.select_related('job_application__student', 'job_application__company')
    academic_year = sorted({y for y in reports.values_list('job_application__academic_year', flat=True) if y},
                           reverse=True)
    if search_query:
        reports = reports.filter(student_search_q('job_application__student__', search_query)
                                 | Q(job_application__company__name__icontains=search_query))
    if year_filter.isdigit():
        reports = reports.filter(job_application__academic_year=int(year_filter))
    context = listing.build_list(params, reports, FINAL_REPORT_TABS, reverse('teacher-verify-final-report'),
                                 '#final-report-list-container')
    context.update({'search_query': search_query, 'year_filter': year_filter, 'academic_year': academic_year})
    return context


class TeacherVerifyFinalReportView(TeacherBaseView):
    def get(self, request):
        context = get_final_report_context(request)
        if request.headers.get('HX-Request'):
            return render(request, 'teacher/partials/final_report_list.html', context)
        return render(request, 'teacher/verify_final_report.html', context)


def _list_response(request):
    return render(request, 'teacher/partials/final_report_list.html', get_final_report_context(request))


@teacher_required
def get_final_report_modal(request, pk):
    report = get_object_or_404(FinalReport.objects.select_related('job_application__student',
                                                                  'job_application__company'), pk=pk)
    return render(request, 'teacher/partials/final_report_modal.html', {'report': report})


@teacher_required
@require_POST
def acknowledge_final_report(request, pk):
    """ รับรองรายงานสรุป → การฝึกสหกิจเสร็จสมบูรณ์ (COMPLETED) """
    with transaction.atomic():
        report = get_object_or_404(FinalReport.objects.select_for_update(), pk=pk)
        if report.status != 'PENDING':
            messages.error(request, "รายงานนี้ถูกตรวจไปแล้ว")
            return _list_response(request)
        if report.job_application.status not in ('APPROVED', 'COMPLETED'):
            messages.error(request, "รับรองไม่ได้: การฝึกสหกิจนี้ถูกยกเลิกหรือไม่ได้อยู่ในสถานะอนุมัติ")
            return _list_response(request)
        report.status = 'ACKNOWLEDGED'
        report.teacher_comment = request.POST.get('teacher_comment', '').strip()
        report.reviewed_at = timezone.now()
        report.save(update_fields=['status', 'teacher_comment', 'reviewed_at'])
        job = report.job_application
        if job.status == 'APPROVED':
            job.status = 'COMPLETED'
            job.save(update_fields=['status'])
    student = job.student
    messages.success(request, f"รับรองรายงานสรุปของ {student.firstname} {student.lastname} แล้ว — การฝึกสหกิจเสร็จสมบูรณ์")
    return _list_response(request)


@teacher_required
@require_POST
def reject_final_report(request, pk):
    """ ไม่รับรองรายงานสรุป พร้อมเหตุผล (บังคับ) """
    with transaction.atomic():
        report = get_object_or_404(FinalReport.objects.select_for_update(), pk=pk)
        reason = request.POST.get('teacher_comment', '').strip()
        if report.status != 'PENDING':
            messages.error(request, "รายงานนี้ถูกตรวจไปแล้ว")
        elif not reason:
            messages.error(request, "กรุณาระบุเหตุผลที่ไม่รับรอง")
        else:
            report.status = 'REJECTED'
            report.teacher_comment = reason
            report.reviewed_at = timezone.now()
            report.save(update_fields=['status', 'teacher_comment', 'reviewed_at'])
            student = report.job_application.student
            messages.success(request, f"ไม่รับรองรายงานสรุปของ {student.firstname} {student.lastname} แล้ว")
    return _list_response(request)
