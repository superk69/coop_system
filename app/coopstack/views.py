from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.core.paginator import Paginator

from . import listing, overview, weekly
from .final_report import can_submit as final_report_can_submit
from supervision.thaidate import thai_date
from .constants import EVALUATION_MAX_SCORE, REQUIRED_TRAINING_HOURS, REQUIRED_WEEKS

# Dashboard is an overview, not a work queue: its first (default) tab is "ทั้งหมด".
DASHBOARD_TABS = [
    listing.Tab(key, label, (lambda k: lambda qs: overview.filter_by_status(qs, k))(key), ("student_code",))
    for key, label in overview.STATUS_FILTERS
]
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST, require_http_methods
from .permissions import HtmxLoginMixin, company_required, teacher_required
from django.contrib import messages
from django.db.models import Count, Q, Avg, Sum
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.urls import reverse
from django.http import HttpResponse, HttpResponseForbidden, FileResponse, Http404
from datetime import date, timedelta, datetime
from django.contrib.auth.models import User
import random, string
from .utils import generate_coop_docx

# Imports จากไฟล์ภายใน App ของเรา
from .models import (
    User, Student, CompanyMaster, CompanyProfile,
    TrainingRecord, JobApplication, WeeklyReport, 
    Evaluation, Announcement, AllowedStudent, FinalReport
)
from .forms import (
    StudentRegisterForm, TrainingRecordForm, 
    JobApplicationForm, WeeklyReportForm, WeeklyReportResubmitForm, 
    EvaluationForm, AnnouncementForm, 
    TeacherVerifyJobForm, TeacherVerifyReportForm,
    TeacherCompanyCommentForm, StudentRegisterForm
)

# ==============================================================================
# 0. Home & Common Views
# ==============================================================================

def index(request):
    """ หน้าแรก: Redirect ไป Dashboard ตาม Role ของผู้ใช้ """
    if not request.user.is_authenticated:
        return redirect('login')
    
    role = request.user.role
    if role == User.Role.STUDENT:
        return redirect('student-dashboard')
    elif role == User.Role.TEACHER:
        return redirect('teacher-dashboard')
    elif role == User.Role.COMPANY:
        return redirect('company-evaluation-list')
    
    return redirect('login')


class RegisterView(View):
    """ สมัครสมาชิก (เฉพาะนักศึกษา) """
    def get(self, request):
        if request.user.is_authenticated:
            return redirect('home')
        form = StudentRegisterForm()
        return render(request, 'partials/register_modal.html', {'form': form})
    def post(self, request):
        form = StudentRegisterForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            #allowed_info = data['allowed_student_info'] # ข้อมูลจาก AllowedStudent model
            
            user = User.objects.create_user(
                username=data['username'], # ใช้รหัสนักศึกษาเป็น Username
                email=data['email'],
                password=data['password']
            )

            allowed_user = get_object_or_404(AllowedStudent, student_code=data['student_code'])
            
            user.first_name = allowed_user.firstname
            user.last_name = allowed_user.lastname
            user.save()

            # 2. สร้าง Student Profile
            Student.objects.create(
                user=user,
                student_code=allowed_user.student_code,
                firstname=allowed_user.firstname,
                lastname=allowed_user.lastname,
                major=allowed_user.major, # ดึงสาขามาใส่ให้อัตโนมัติ
                # title=allowed_user.title # ถ้ามี field คำนำหน้า
            )
            
            # 3. อัปเดตสถานะว่าลงทะเบียนแล้ว
            allowed_user.is_registered = True
            allowed_user.save()
            messages.success(request, "สมัครสมาชิกสำเร็จ กรุณาเข้าสู่ระบบ")
            if request.headers.get('HX-Request'):
                response = HttpResponse()
                response['HX-Redirect'] = reverse('login')
                return response
                
            return redirect('login')
        else:
            messages.error(request, "เกิดข้อผิดพลาด กรุณาตรวจสอบข้อมูล")
            return render(request, 'partials/register_modal.html', {'form': form})

def get_register_modal(request):
    """ ส่ง HTML Modal สมัครสมาชิกกลับไป """
    form = StudentRegisterForm()
    return render(request, 'partials/register_modal.html', {'form': form})


def get_forgot_modal(request):
    """ ส่ง HTML Modal ลืมรหัสผ่านกลับไป """
    return render(request, 'partials/forgot_modal.html')


class AnnouncementListView(LoginRequiredMixin, View):
    """ รายการประกาศข่าวสาร (ทุกคนดูได้ แต่อาจารย์เห็นปุ่มสร้าง) """
    def get(self, request):
        if request.user.role == User.Role.TEACHER:
            announcements = Announcement.objects.all()
        else:
            # นศ./บริษัท เห็นเฉพาะที่ Publish แล้ว
            announcements = Announcement.objects.filter(is_published=True)
        
        return render(request, 'common/announcement_list.html', {
            'announcements': announcements
        })

class AnnouncementCreateView(LoginRequiredMixin, View):
    """ สร้างประกาศ (เฉพาะอาจารย์) """
    def get(self, request):
        if request.user.role != User.Role.TEACHER:
            return redirect('announcement-list')
        form = AnnouncementForm()
        return render(request, 'common/announcement_form.html', {'form': form})

    def post(self, request):
        if request.user.role != User.Role.TEACHER:
            return redirect('announcement-list')
        
        form = AnnouncementForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, "สร้างประกาศเรียบร้อยแล้ว")
            return redirect('announcement-list')
        return render(request, 'common/announcement_form.html', {'form': form})


# ==============================================================================
# 1. Student System
# ==============================================================================

def download_application_form(request, job_id):
    # 1. ดึงข้อมูล
    job_app = get_object_or_404(JobApplication, id=job_id)
    
    # 2. ตรวจสอบสิทธิ์ (เหมือนเดิม)
    if job_app.student.user != request.user and not request.user.is_staff:
        return HttpResponseForbidden("คุณไม่มีสิทธิ์")
    
    if job_app.status != 'APPROVED':
        return HttpResponseForbidden("ต้องผ่านการอนุมัติก่อน")

    # 3. สร้างไฟล์ Word
    docx_buffer = generate_coop_docx(job_app)
    
    # 4. ส่งไฟล์กลับ (Content-Type สำหรับ .docx)
    filename = f"coop_form_{job_app.student.student_code}.docx"
    response = FileResponse(
        docx_buffer, 
        as_attachment=True, 
        filename=filename
    )
    # MIME Type ของ docx
    response['Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    
    return response

class StudentBaseView(HtmxLoginMixin, LoginRequiredMixin, View):
    """ Base Class สำหรับตรวจสอบว่าเป็นนักศึกษาจริงไหม """
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.role != User.Role.STUDENT:
            messages.warning(request, "ไม่มีสิทธิ์เข้าถึงหน้านี้")
            return redirect('home')
        return super().dispatch(request, *args, **kwargs)

class StudentDashboardView(StudentBaseView):
    def get(self, request):
        student = request.user.student_profile
        
        # ข้อมูลสรุป
        job_app = JobApplication.objects.filter(student=student).last()
        training_hours = sum([t.get_hours for t in TrainingRecord.objects.filter(student=student, status='APPROVED')])
        reports_count = (WeeklyReport.objects.filter(job_application=job_app).exclude(status='REJECTED').count()
                         if job_app else 0)

        final_report_obj = FinalReport.objects.filter(job_application=job_app).first() if job_app else None
        if final_report_obj:
            final_report_text = {'PENDING': "ส่งแล้ว รออาจารย์ตรวจ", 'ACKNOWLEDGED': "อาจารย์รับรองแล้ว",
                                 'REJECTED': "ไม่รับรอง — กรุณาแก้ไขแล้วส่งใหม่"}[final_report_obj.status]
        elif job_app and final_report_can_submit(job_app):
            final_report_text = "พร้อมส่งรายงานสรุปแล้ว"
        elif job_app and job_app.status == 'COMPLETED':
            final_report_text = "การฝึกสหกิจเสร็จสิ้นแล้ว (ไม่จำเป็นต้องส่งรายงานสรุป)"
        else:
            final_report_text = "ส่งได้เมื่อรายงานรายสัปดาห์รับรองครบและบริษัทส่งแบบประเมินแล้ว"

        step = 1
        status_text = "อยู่ในช่วงเก็บชั่วโมงอบรม"

        # Step 1: ตรวจสอบชั่วโมงอบรม
        if training_hours < 30:
            step = 1
            status_text = f"สะสมชั่วโมงอบรม ({training_hours}/30 ชม.)"
        
        # Step 2: อบรมครบแล้ว -> ตรวจสอบการสมัครงาน
        elif not job_app:
            step = 2
            status_text = "ผ่านเกณฑ์อบรม / รอสมัครงาน"
        else:
            
            if job_app.status == 'PENDING':
                step = 2
                status_text = "ยื่นใบสมัครแล้ว"
            
            elif job_app.status == 'REJECTED':
                step = 2
                status_text = "ไม่อนุมัติ (กรุณาสมัครใหม่)"
            
            elif job_app.status == 'CANCELLED':
                step = 2
                status_text = "ยกเลิก (กรุณาสมัครใหม่)"
            
            elif job_app.status == 'APPROVED':
                step = 3
                status_text = "กำลังปฏิบัติงาน"
            elif job_app.status == 'COMPLETED':
                step = 4
                status_text = "เสร็จสิ้นการฝึกงาน"

        from supervision.services import latest_appointment
        return render(request, 'student/dashboard.html', {
            'final_report_text': final_report_text,
            'supervision_appointment': latest_appointment(job_app),
            'student': student,
            'job_app': job_app,
            'training_hours': training_hours,
            'reports_count': reports_count,
            'required_weeks': REQUIRED_WEEKS,
            'step': step,
            'current_status_text': status_text,
        })


@login_required
def get_cancel_job_modal(request, pk):
    job = get_object_or_404(JobApplication, pk=pk, student=request.user.student_profile)
    return render(request, 'student/partials/cancel_job_modal.html', {'job': job.pk})


class StudentNewsView(LoginRequiredMixin, View):
    def get(self, request):
        # 1. รายการประกาศทั้งหมด (สำหรับแสดงฝั่งซ้าย)
        # เรียงตาม Pin ก่อน, แล้วค่อยตามวันที่ใหม่สุด
        announcements = Announcement.objects.filter(is_published=True).order_by('-is_pinned', '-created_at')
        
        # 2. รายการที่มีไฟล์แนบ (สำหรับแสดงฝั่งขวา - เอกสารดาวน์โหลด)
        # กรองเอาเฉพาะที่มีไฟล์แนบ
        documents = Announcement.objects.filter(
            is_published=True
        ).exclude(attachment='').order_by('-created_at')
        
        return render(request, 'student/news.html', {
            'announcements': announcements,
            'documents': documents
        })


class StudentTrainingView(StudentBaseView):
    def get(self, request):
        # เรียงลำดับจากใหม่ไปเก่า
        records = TrainingRecord.objects.filter(student=request.user.student_profile).order_by('-date')
        total_hours = records.filter(status='APPROVED').aggregate(Sum('get_hours'))['get_hours__sum'] or 0
        form = TrainingRecordForm()
        context = {
            'history_list': records,
            'total_hours': total_hours,
            'form': form
        }
        return render(request, 'student/training.html', context)

    def post(self, request):
        form = TrainingRecordForm(request.POST, request.FILES)
        if form.is_valid():
            training = form.save(commit=False)
            training.student = request.user.student_profile
            # Default Status is PENDING (ตั้งค่าไว้ใน Model แล้ว หรือระบุตรงนี้ก็ได้)
            training.status = 'PENDING' 
            training.save()
            messages.success(request, "บันทึกข้อมูลสำเร็จ รออาจารย์ตรวจสอบ")
            return redirect('student-training')
        
        # กรณี Form Error
        records = TrainingRecord.objects.filter(student=request.user.student_profile).order_by('-date')
        total_hours = records.filter(status='APPROVED').aggregate(Sum('get_hours'))['get_hours__sum'] or 0
        context = {
            'history_list': records,
            'total_hours': total_hours,
            'form': form
        }
        messages.error(request, "เกิดข้อผิดพลาด กรุณาตรวจสอบข้อมูล")
        return render(request, 'student/training.html', context)

@login_required
def get_training_modal(request):
    if request.user.role != User.Role.STUDENT:
        return HttpResponseForbidden()
    """ HTMX View: ส่งเฉพาะ HTML Modal """
    form = TrainingRecordForm()
    return render(request, 'partials/training_form_modal.html', {'form': form})


class StudentJobView(StudentBaseView):
    def get(self, request):
        student = request.user.student_profile
        
        total_hours = TrainingRecord.objects.filter(student=student, status='APPROVED').aggregate(Sum('get_hours'))['get_hours__sum'] or 0
        if total_hours < 30:
            messages.error(request, "คุณสมบัติไม่ผ่าน: ชั่วโมงอบรมไม่ครบ")
            return redirect('student-dashboard')
        
        REQUIRED_HOURS = 30
        is_training_passed = total_hours >= REQUIRED_HOURS
        
        # 2. ตรวจสอบสถานะการสมัครงานปัจจุบัน
        # หาใบสมัครล่าสุดที่ไม่ใช่ REJECTED (คือ PENDING, APPROVED, COMPLETED)
        active_job = JobApplication.objects.filter(
            student=student,
            status__in=['PENDING', 'APPROVED','COMPLETED'] # ❌ ไม่รวม CANCELLED, REJECTED
        ).last()
        # เตรียม Form
        form = JobApplicationForm()

        return render(request, 'student/job_application.html', {
            'student': student,
            'is_training_passed': is_training_passed,
            'current_hours': total_hours,
            'required_hours': REQUIRED_HOURS,
            'active_job': active_job,
            'form': form
        })

    def post(self, request):
        student = request.user.student_profile
        
        # Double Check ฝั่ง Server (กันคนยิง API ตรงๆ)
        total_hours = TrainingRecord.objects.filter(student=student, status='APPROVED').aggregate(Sum('get_hours'))['get_hours__sum'] or 0
        if total_hours < 30:
            messages.error(request, "คุณสมบัติไม่ผ่าน: ชั่วโมงอบรมไม่ครบ")
            return redirect('student-dashboard')

        if JobApplication.objects.filter(student=student).exclude(status__in=['REJECTED','CANCELLED']).exists():
            messages.error(request, "คุณมีใบสมัครที่กำลังดำเนินการอยู่แล้ว")
            return redirect('student-job')

        form = JobApplicationForm(request.POST)
        if form.is_valid():
            job = form.save(commit=False)
            job.student = student
            job.status = 'PENDING'
            job.save()
            messages.success(request, "ส่งใบสมัครเรียบร้อยแล้ว รออาจารย์ตรวจสอบ")
            return redirect('student-job')
        
        # กรณี Form Error ส่งค่าเดิมกลับไป
        return render(request, 'student/job_application.html', {
            'student': student,
            'is_training_passed': True, # สมมติว่าผ่านแล้วถึง Post มาได้
            'form': form
        })


# 2. ฟังก์ชันประมวลผลการยกเลิก
@login_required
def cancel_job_application(request, pk):
    if request.method == "POST":
        # ตรวจสอบว่าเป็นเจ้าของใบสมัครจริง
        job = get_object_or_404(JobApplication, pk=pk, student=request.user.student_profile)
        
        # รับเหตุผล
        reason = request.POST.get('cancel_reason')
        
        # เปลี่ยนสถานะ
        job.status = 'CANCELLED'
        job.cancel_reason = reason
        job.save()
        
        messages.success(request, "ยกเลิกการสมัครงานเรียบร้อยแล้ว คุณสามารถสมัครที่ใหม่ได้")
        
        # return กลับไปที่หน้า Dashboard หรือหน้า Job Status เพื่อรีเฟรชหน้าจอ
        # สมมติว่าใช้ชื่อ view 'student-job-status'
        return redirect('student-job')


@login_required
def search_company(request):
    query = request.GET.get('company_search', '')
    if len(query) >= 2:
        companies = CompanyMaster.objects.filter(name__icontains=query)[:5] # เอาแค่ 5 อันดับแรก
    else:
        companies = []
    
    return render(request, 'partials/company_results.html', {'companies': companies})


class ReportDetailView(StudentBaseView):
    def get(self, request, pk):
        report = get_object_or_404(WeeklyReport, pk=pk, job_application__student__user=request.user)
        # ส่ง HTML รายละเอียดไปใส่ใน Modal Container
        return render(request, 'student/partials/report_detail_modal.html', {'report': report})


class ReportResubmitView(StudentBaseView):
    """ แก้ไขรายงานที่ไม่รับรองแล้วส่งใหม่ (แก้ record เดิม เก็บเฉพาะฉบับล่าสุด) """

    def get_report(self, request, pk):
        return get_object_or_404(WeeklyReport, pk=pk, job_application__student__user=request.user, status='REJECTED')

    def get(self, request, pk):
        report = self.get_report(request, pk)
        return render(request, 'student/partials/report_resubmit_modal.html',
                      {'report': report, 'form': WeeklyReportResubmitForm(instance=report)})

    def post(self, request, pk):
        report = self.get_report(request, pk)
        form = WeeklyReportResubmitForm(request.POST, instance=report)
        if not form.is_valid():
            return render(request, 'student/partials/report_resubmit_modal.html', {'report': report, 'form': form})
        report = form.save(commit=False)
        report.status = 'PENDING'
        report.submitted_at = timezone.now()
        report.save(update_fields=['work_summary', 'problems', 'knowledge_gained', 'supervisor_feedback',
                                   'status', 'submitted_at'])
        messages.success(request, f"ส่งรายงานสัปดาห์ที่ {report.week_number} ใหม่เรียบร้อยแล้ว")
        response = HttpResponse(status=204)
        response['HX-Redirect'] = reverse('student-report')
        return response if request.headers.get('HX-Request') else redirect('student-report')


class StudentWeeklyReportView(StudentBaseView):
    """ รายการรายงาน + ฟอร์มส่งรายงาน """
    def get(self, request):
        # ต้องมี Job ที่ Approved แล้วถึงจะส่งรายงานได้
        job = JobApplication.objects.filter(student=request.user.student_profile, status__in=['APPROVED', 'COMPLETED']).last()
        
        if not job:
            messages.warning(request, "คุณต้องได้รับการอนุมัติฝึกงานก่อน จึงจะส่งรายงานได้")
            return redirect('student-dashboard')

        reports = list(WeeklyReport.objects.filter(job_application=job).order_by('week_number'))
        week = weekly.next_week(job)
        return render(request, 'student/report_list.html', {
            'job': job,
            'reports': reports,
            'sent_count': sum(r.status != 'REJECTED' for r in reports),
            'rejected_reports': [r for r in reports if r.status == 'REJECTED'],
            'next_week_number': week,
            'can_send_now': weekly.can_send(job, week),
            'next_open_date': thai_date(weekly.week_open_date(job, week), weekday=False) if week else '',
            'required_weeks': REQUIRED_WEEKS,
            'form': WeeklyReportForm(),
        })
    
    def post(self, request):
        job = JobApplication.objects.filter(student=request.user.student_profile, status__in=['APPROVED', 'COMPLETED']).last()
        if not job:
            return redirect('student-dashboard')

        form = WeeklyReportForm(request.POST)
        if form.is_valid():
            week_num = form.cleaned_data['week_number']
            if not weekly.can_send(job, week_num):
                messages.error(request, f"ยังส่งรายงานสัปดาห์ที่ {week_num} ไม่ได้ (ส่งได้หลังจบสัปดาห์นั้น และส่งตามลำดับ)")
                return redirect('student-report')
            report = form.save(commit=False)
            report.job_application = job
            try:
                with transaction.atomic():
                    report.save()
            except IntegrityError:  # same week sent twice at the same moment
                messages.error(request, f"รายงานสัปดาห์ที่ {week_num} ถูกส่งไปแล้ว")
                return redirect('student-report')
            messages.success(request, "ส่งรายงานเรียบร้อยแล้ว")
            return redirect('student-report')
        
        messages.error(request, f"รายงานไม่สำเร็จ กรุณาตรวจสอบข้อมูล")
        return redirect('student-report')


# ==============================================================================
# 2. Teacher System
# ==============================================================================

class TeacherBaseView(HtmxLoginMixin, LoginRequiredMixin, View):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.role != User.Role.TEACHER:
            return redirect('home')
        return super().dispatch(request, *args, **kwargs)

class TeacherDashboardView(TeacherBaseView):
    def get(self, request):
        # 1. รับค่า Search และ Filter
        search_query = request.GET.get('q', '')
        year_filter = request.GET.get('year', '')
        
        # 2. Query ข้อมูลพื้นฐาน (สมมติว่าดึงมาทั้งหมดก่อน)
        students = Student.objects.all().order_by('student_code')
        total_count = students.count() 
        coop_count = students.filter(job_applications__status__in=['APPROVED']).count()
        finished_count = students.filter(job_applications__status='COMPLETED').count()
        academic_year = set(students.filter(job_applications__status__in=['APPROVED','COMPLETED']).values_list('job_applications__academic_year', flat=True).distinct())
        academic_year = sorted(academic_year, reverse=True)
        academic_year.append('NONE')

        # 3. การกรอง (Filter)
        if search_query:    
            students = students.filter(
                Q(student_code__icontains=search_query) |
                Q(firstname__icontains=search_query) |
                Q(lastname__icontains=search_query) |
                Q(user__first_name__icontains=search_query) |
                Q(user__last_name__icontains=search_query)
            )
        
        if year_filter:
            if year_filter == 'NONE':
                # กรณีเลือก "ยังไม่ได้ฝึกงาน": คัดคนที่ 'มี' Job Approved ออกไป
                students = students.exclude(job_applications__status__in=['APPROVED','COMPLETED'])
            else:
                try:
                    students = students.filter(
                        job_applications__status__in=['APPROVED','COMPLETED'],
                        job_applications__academic_year=year_filter
                    )
                except ValueError:
                    pass # กรณีค่า year ไม่ถูกต้อง
            
        # 4. แท็บสถานะ + จำนวนต่อหน้า + แบ่งหน้า (ชิ้นส่วนกลาง coopstack.listing)
        base = overview.annotate_display_job(students.select_related('user').distinct())
        lst = listing.build_list(listing.list_params(request), base, DASHBOARD_TABS,
                                 reverse('teacher-dashboard'), '#student-results')
        page_obj = lst['page_obj']
        rows = overview.build_rows(page_obj.object_list)

        context = {
            **lst,
            'students': page_obj,
            'rows': rows,
            'required_weeks': REQUIRED_WEEKS,
            'required_hours': REQUIRED_TRAINING_HOURS,
            'search_query': search_query,
            'year_filter': year_filter,
            'total_count': total_count,
            'coop_count': coop_count,
            'finished_count': finished_count,
            'academic_year': academic_year
        }

        if request.headers.get('HX-Request'):
            return render(request, 'teacher/partials/student_results.html', context)
        
        return render(request, 'teacher/teacher_dashboard.html', context)


@teacher_required
def get_student_detail_modal(request, student_id):
    student = get_object_or_404(Student, pk=student_id)
    
    REQUIRED_HOURS = 30
    total_hours = TrainingRecord.objects.filter(student=student, status='APPROVED').aggregate(Sum('get_hours'))['get_hours__sum'] or 0
    training_percent = min((total_hours / REQUIRED_HOURS) * 100, 100)

    # 2. ข้อมูลงาน (Job)
    # ดึงใบสมัครล่าสุดที่ได้รับการอนุมัติ หรือใบสมัครล่าสุด
    job = JobApplication.objects.filter(student=student, status__in=['APPROVED', 'COMPLETED']).order_by('-created_at').first()
    if not job:
        job = JobApplication.objects.filter(student=student).order_by('-created_at').first()

    # 3. ข้อมูลรายงาน (Weekly Report)
    report_count = 0
    if job:
        report_count = WeeklyReport.objects.filter(job_application=job, status='ACKNOWLEDGED').count()
    report_percent = min((report_count / REQUIRED_WEEKS) * 100, 100)

    # 4. ผลประเมิน (Evaluation)
    evaluation = None
    if job:
        evaluation = getattr(job, 'evaluation', None)
    final_report_obj = FinalReport.objects.filter(job_application=job).first() if job else None

    context = {
        'final_report': final_report_obj,
        's': student,
        'job': job,
        'training': {
            'hours': total_hours,
            'required': REQUIRED_HOURS,
            'percent': int(training_percent)
        },
        'reports': {
            'count': report_count,
            'required': REQUIRED_WEEKS,
            'percent': int(report_percent)
        },
        'eval': evaluation,
        'required_weeks': REQUIRED_WEEKS,
    }
    
    return render(request, 'teacher/partials/student_detail_modal.html', context)

# ---- company management views ----

def get_company_summary_context(request):
    """All companies with intern count / years / positions, counted through JobApplication.company (FK)."""
    params = listing.list_params(request)
    search_query = params.get('q', '')
    active = Q(job_applications__status__in=['APPROVED', 'COMPLETED'])
    companies = CompanyMaster.objects.annotate(student_count=Count('job_applications', filter=active))
    all_companies = CompanyMaster.objects.count()
    if search_query:
        companies = companies.filter(Q(name__icontains=search_query) | Q(address__icontains=search_query) |
                                     Q(teacher_notes__icontains=search_query))
    context = listing.build_list(params, companies.order_by('name', 'pk'), None,
                                 reverse('teacher-company-summary'), '#company-list-container')

    page_companies = list(context['rows'])
    years, positions = {}, {}
    for cid, year, position in (JobApplication.objects
                                .filter(company__in=page_companies, status__in=['APPROVED', 'COMPLETED'])
                                .values_list('company_id', 'academic_year', 'position').distinct()):
        if year:
            years.setdefault(cid, set()).add(year)
        if position:
            positions.setdefault(cid, set()).add(position)
    for c in page_companies:
        c.years = sorted(years.get(c.pk, ()), reverse=True)
        c.positions = sorted(positions.get(c.pk, ()))
    context.update({'rows': page_companies, 'all_companies': all_companies, 'search_query': search_query})
    return context


class TeacherCompanySummaryView(TeacherBaseView):
    def get(self, request):
        if request.headers.get('HX-Request') and not request.headers.get('HX-Target') == 'modal-container':
            return render(request, 'teacher/partials/company_summary_list.html', get_company_summary_context(request))
        return render(request, 'teacher/company_summary.html', get_company_summary_context(request))

@teacher_required
def get_company_comment_modal(request, company_id):
    company = get_object_or_404(CompanyMaster, pk=company_id)
    return render(request, 'teacher/partials/company_comment_modal.html', {'company': company})

@teacher_required
@require_POST
def save_company_comment(request, company_id):
    if request.method == "POST":
        company = get_object_or_404(CompanyMaster, pk=company_id)
        comment = request.POST.get('teacher_notes')
        company.teacher_notes = comment
        company.save()
        
        # ส่งกลับเฉพาะแถวของบริษัทนั้น หรือ รีเฟรชทั้งตาราง
        # เพื่อความง่าย รีเฟรชทั้งตารางผ่าน logic เดิม
        return render(request, 'teacher/partials/company_summary_list.html', get_company_summary_context(request))

# --- Verification Section ---
#---------Training Verification Section ---------
TRAINING_TABS = [
    listing.Tab("pending", "รอตรวจ", lambda qs: qs.filter(status="PENDING"), ("date", "pk")),
    listing.Tab("approved", "ผ่าน", lambda qs: qs.filter(status="APPROVED"), ("-date", "-pk")),
    listing.Tab("rejected", "ไม่ผ่าน", lambda qs: qs.filter(status="REJECTED"), ("-date", "-pk")),
    listing.Tab("all", "ทั้งหมด", lambda qs: qs, ("-date", "-pk")),
]


def student_search_q(prefix, term):
    """Q matching a student's name (Student fields, so blank User names don't hide anyone) or code."""
    return (Q(**{f"{prefix}firstname__icontains": term}) | Q(**{f"{prefix}lastname__icontains": term}) |
            Q(**{f"{prefix}student_code__icontains": term}))


def get_training_context(request):
    params = listing.list_params(request)
    search_query = params.get('q', '')
    trainings = TrainingRecord.objects.select_related('student')
    if search_query:
        trainings = trainings.filter(student_search_q('student__', search_query) | Q(topic__icontains=search_query))
    context = listing.build_list(params, trainings, TRAINING_TABS, reverse('teacher-verify-train'),
                                 '#training-list-container')
    context['search_query'] = search_query
    return context


@teacher_required
def get_approve_modal(request, pk):
    """ ส่ง HTML Modal กลับไปแสดง """
    training = get_object_or_404(TrainingRecord, pk=pk)
    # Default ให้ get_hours เท่ากับที่ขอมา (hours)
    if training.get_hours == 0:
        training.get_hours = training.hours

    return render(request, 'teacher/partials/verify_train_modal.html', {'training': training, 'id': pk})

@teacher_required
@require_POST
def approve_training(request, pk):
    """ บันทึกผลอนุมัติ """
    if request.method == "POST":
        training = get_object_or_404(TrainingRecord, pk=pk)
        approved_hours = request.POST.get('approved_hours')

        comment = request.POST.get('teacher_comment')
        
        training.status = 'APPROVED'
        training.teacher_comment = comment
        training.get_hours = int(approved_hours) if approved_hours else training.hours
        training.save()
        
        messages.success(request, f"อนุมัติ '{training.topic}' เรียบร้อย (ให้ {training.get_hours} ชม.)")
        context = get_training_context(request)
        return render(request, 'teacher/partials/training_list.html', context)


@teacher_required
def get_reject_modal(request, pk):
    training = get_object_or_404(TrainingRecord, pk=pk)
    return render(request, 'teacher/partials/verify_train_reject_modal.html', {'training': training})


@teacher_required
@require_POST
def reject_training(request, pk):
    if request.method == "POST":
        training = get_object_or_404(TrainingRecord, pk=pk)
        # รับค่าเหตุผลการปฏิเสธ
        comment = request.POST.get('teacher_comment')
        
        training.status = 'REJECTED'
        training.get_hours = 0
        training.teacher_comment = comment # บันทึกเหตุผล
        training.save()

        messages.warning(request, f"ปฏิเสธรายการ '{training.topic}' แล้ว")
        context = get_training_context(request) 
        return render(request, 'teacher/partials/training_list.html', context)

class TeacherVerifyTrainView(TeacherBaseView):
    def get(self, request):
        if request.headers.get('HX-Request'):
            return render(request, 'teacher/partials/training_list.html', get_training_context(request))

        # 6. Full Page Load
        return render(request, 'teacher/verify_train.html', get_training_context(request))

#---------Job Verification Section ---------
JOB_TABS = [
    listing.Tab("pending", "รออนุมัติ", lambda qs: qs.filter(status="PENDING"), ("created_at", "pk")),
    listing.Tab("approved", "อนุมัติแล้ว", lambda qs: qs.filter(status__in=["APPROVED", "COMPLETED"]), ("-created_at", "-pk")),
    listing.Tab("rejected", "ไม่อนุมัติ/ยกเลิก", lambda qs: qs.filter(status__in=["REJECTED", "CANCELLED"]),
                ("-created_at", "-pk")),
    listing.Tab("all", "ทั้งหมด", lambda qs: qs, ("-created_at", "-pk")),
]


def get_job_verification_context(request):
    params = listing.list_params(request)
    search_query = params.get('q', '')
    year_filter = params.get('year', '')
    jobs = JobApplication.objects.select_related('student', 'company')
    academic_year = sorted({y for y in jobs.values_list('academic_year', flat=True) if y}, reverse=True)
    if search_query:
        jobs = jobs.filter(student_search_q('student__', search_query) | Q(company__name__icontains=search_query))
    if year_filter.isdigit():
        jobs = jobs.filter(academic_year=int(year_filter))
    context = listing.build_list(params, jobs, JOB_TABS, reverse('teacher-verify-job'), '#job-list-container')
    context.update({'search_query': search_query, 'year_filter': year_filter, 'academic_year': academic_year})
    return context


class VerifyJobListView(TeacherBaseView):
    def get(self, request):
        # HTMX Request
        if request.headers.get('HX-Request') and not request.headers.get('HX-Target') == 'modal-container':
             return render(request, 'teacher/partials/job_list.html', get_job_verification_context(request))
             
        return render(request, 'teacher/verify_job.html', get_job_verification_context(request))
    

# 3. Approve Modal Logic
@teacher_required
def get_job_approve_modal(request, pk):
    job = get_object_or_404(JobApplication, pk=pk)
    return render(request, 'teacher/partials/verify_job_approve_modal.html', {'job': job})

@teacher_required
@require_POST
def approve_job(request, pk):
    if request.method == "POST":
        job = get_object_or_404(JobApplication, pk=pk)
        note = request.POST.get('teacher_note', '-')
        
        job.status = 'APPROVED'
        job.teacher_note = note
        job.save()

        messages.success(request, f"อนุมัติให้นักศึกษาฝึกงานที่ '{job.company.name}' เรียบร้อย")
        context = get_job_verification_context(request)
        return render(request, 'teacher/partials/job_list.html', context)

# 4. Reject Modal Logic
@teacher_required
def get_job_reject_modal(request, pk):
    job = get_object_or_404(JobApplication, pk=pk)
    return render(request, 'teacher/partials/verify_job_reject_modal.html', {'job': job})

@teacher_required
@require_POST
def reject_job(request, pk):
    if request.method == "POST":
        job = get_object_or_404(JobApplication, pk=pk)
        reason = request.POST.get('teacher_note')
        
        job.status = 'REJECTED'
        job.teacher_note = reason
        job.save()
        
        messages.warning(request, f"ปฏิเสธคำร้องของ '{job.student.firstname} {job.student.lastname}' แล้ว")
        context = get_job_verification_context(request)
        return render(request, 'teacher/partials/job_list.html', context)


@teacher_required
def get_job_detail_modal(request, pk):
    job = get_object_or_404(JobApplication, pk=pk)
    return render(request, 'teacher/partials/verify_job_detail_modal.html', {'job': job})

#---------Repoirt Verification Section ---------
REPORT_TABS = [
    listing.Tab("pending", "รอตรวจ", lambda qs: qs.filter(status="PENDING"), ("submitted_at", "pk")),
    listing.Tab("acknowledged", "ตรวจแล้ว", lambda qs: qs.filter(status="ACKNOWLEDGED"), ("-submitted_at", "-pk")),
    listing.Tab("rejected", "ไม่รับรอง (รอนักศึกษาแก้)", lambda qs: qs.filter(status="REJECTED"),
                ("-submitted_at", "-pk")),
    listing.Tab("all", "ทั้งหมด", lambda qs: qs, ("-submitted_at", "-pk")),
]


def get_report_verification_context(request):
    params = listing.list_params(request)
    search_query = params.get('q', '')
    week_filter = params.get('week', '')
    year_filter = params.get('year', '')
    reports = WeeklyReport.objects.select_related('job_application__student', 'job_application__company')
    academic_year = sorted({y for y in reports.values_list('job_application__academic_year', flat=True) if y},
                           reverse=True)
    if search_query:
        reports = reports.filter(student_search_q('job_application__student__', search_query))
    if year_filter.isdigit():
        reports = reports.filter(job_application__academic_year=int(year_filter))
    if week_filter.isdigit():
        reports = reports.filter(week_number=int(week_filter))
    context = listing.build_list(params, reports, REPORT_TABS, reverse('teacher-verify-report'),
                                 '#report-list-container')
    context.update({'search_query': search_query, 'week_filter': week_filter, 'year_filter': year_filter,
                    'academic_year': academic_year, 'weeks': range(1, REQUIRED_WEEKS + 1)})
    return context


class TeacherVerifyReportView(TeacherBaseView):
    def get(self, request):
        # HTMX Request
        if request.headers.get('HX-Request') and not request.headers.get('HX-Target') == 'modal-container':
             return render(request, 'teacher/partials/report_list.html', get_report_verification_context(request))
             
        return render(request, 'teacher/verify_report.html', get_report_verification_context(request))
    

@teacher_required
def get_report_detail_modal(request, pk):
    report = get_object_or_404(WeeklyReport, pk=pk)
    return render(request, 'teacher/partials/report_detail_modal.html', {'report': report})


@teacher_required
@require_POST
def acknowledge_report(request, pk):
    if request.method == "POST":
        report = get_object_or_404(WeeklyReport, pk=pk)
        if report.status != 'PENDING':
            messages.error(request, "รายงานนี้ถูกตรวจไปแล้ว")
            return render(request, 'teacher/partials/report_list.html', get_report_verification_context(request))
        comment = request.POST.get('teacher_comment')
        
        report.status = 'ACKNOWLEDGED'
        report.teacher_comment = comment or ''
        report.save(update_fields=['status', 'teacher_comment'])  # keep submitted_at = when the student sent it
        student = report.job_application.student
        messages.success(request, f"ตรวจรายงานสัปดาห์ที่ {report.week_number} ของ {student.firstname} {student.lastname} แล้ว")
        
        # คืนค่า List ใหม่กลับไปอัปเดตหน้าจอ
        return render(request, 'teacher/partials/report_list.html', get_report_verification_context(request))
    

@teacher_required
@require_POST
def reject_report(request, pk):
    """ ไม่รับรองรายงาน พร้อมเหตุผล (บังคับ) ให้นักศึกษาแก้แล้วส่งใหม่ """
    report = get_object_or_404(WeeklyReport, pk=pk)
    reason = request.POST.get('teacher_comment', '').strip()
    if report.status != 'PENDING':
        messages.error(request, "รายงานนี้ถูกตรวจไปแล้ว")
    elif not reason:
        messages.error(request, "กรุณาระบุเหตุผลที่ไม่รับรอง")
    else:
        report.status = 'REJECTED'
        report.teacher_comment = reason
        report.save(update_fields=['status', 'teacher_comment'])
        student = report.job_application.student
        messages.success(request, f"ไม่รับรองรายงานสัปดาห์ที่ {report.week_number} ของ {student.firstname} {student.lastname} แล้ว")
    return render(request, 'teacher/partials/report_list.html', get_report_verification_context(request))


# --- Evaluation Section ---
EVAL_TABS = [
    listing.Tab("submitted", "รอรับรอง", lambda qs: qs.filter(evaluation__status="SUBMITTED"), ("created_at", "pk")),
    listing.Tab("approved", "รับรองแล้ว", lambda qs: qs.filter(evaluation__status="APPROVED"), ("-created_at", "-pk")),
    listing.Tab("incomplete", "บริษัทยังประเมินไม่เสร็จ",
                lambda qs: qs.filter(Q(evaluation__isnull=True) | Q(evaluation__status="DRAFT")), ("-created_at", "-pk")),
    listing.Tab("all", "ทั้งหมด", lambda qs: qs, ("-created_at", "-pk")),
]


def get_evaluation_list_context(request):
    """Every interning/finished student, including those whose company has not started the evaluation."""
    params = listing.list_params(request)
    search_query = params.get('q', '').strip()
    year_filter = params.get('year', '').strip()
    jobs = JobApplication.objects.filter(status__in=['APPROVED', 'COMPLETED']).select_related(
        'student', 'company', 'evaluation')
    academic_year = sorted({y for y in jobs.values_list('academic_year', flat=True) if y}, reverse=True)
    if search_query:
        jobs = jobs.filter(student_search_q('student__', search_query) | Q(company__name__icontains=search_query))
    if year_filter.isdigit():
        jobs = jobs.filter(academic_year=int(year_filter))
    context = listing.build_list(params, jobs, EVAL_TABS, reverse('teacher-verify-evaluation'),
                                 '#evaluation-list-container')
    context.update({'search_query': search_query, 'year_filter': year_filter, 'academic_year': academic_year,
                    'max_score': EVALUATION_MAX_SCORE})
    return context


class TeacherVerifyEvaluationView(TeacherBaseView):
    def get(self, request):
        # ถ้าเป็น HTMX Request ให้ส่งกลับเฉพาะส่วนตาราง+Pagination
        if request.headers.get('HX-Request') and not request.headers.get('HX-Target') == 'modal-container':
            return render(request, 'teacher/partials/evaluation_list.html', get_evaluation_list_context(request))
            
        return render(request, 'teacher/verify_evaluation.html', get_evaluation_list_context(request))


@teacher_required
def get_evaluation_detail_modal(request, job_id):
    job = get_object_or_404(JobApplication, pk=job_id)
    # พยายามดึง Evaluation (ถ้ายังไม่ประเมินจะได้ None)
    evaluation = getattr(job, 'evaluation', None)
    
    return render(request, 'teacher/partials/verify_evaluation_modal.html', {
        'job': job,
        'eval': evaluation
    })

@teacher_required
@require_POST
def acknowledge_evaluation(request, eval_id):
    """ อาจารย์กดรับทราบผลการประเมิน """
    if request.method == "POST":
        evaluation = get_object_or_404(Evaluation, pk=eval_id)
        evaluation.status = 'APPROVED' # เปลี่ยนสถานะเป็นรับรองแล้ว
        evaluation.save()
        
        # การฝึกสหกิจเสร็จสมบูรณ์เมื่ออาจารย์รับรองรายงานสรุป (ดู views_final_report) ไม่ใช่ตอนรับรองแบบประเมิน
        
        student = evaluation.job_application.student
        messages.success(request, f"รับรองผลการประเมินของ {student.firstname} {student.lastname} แล้ว")
        
        # ปิด Modal และ Refresh ตาราง
        return render(request, 'teacher/partials/evaluation_list.html', get_evaluation_list_context(request))

# ----Announcement Section----
def get_announcement_list_context(request):
    params = listing.list_params(request)
    search_query = params.get('q', '')
    news = Announcement.objects.all()
    if search_query:
        news = news.filter(Q(title__icontains=search_query) | Q(content__icontains=search_query))
    context = listing.build_list(params, news.order_by('-is_pinned', '-created_at', '-pk'), None,
                                 reverse('teacher-news'), '#news-list-container')
    context['search_query'] = search_query
    return context

class TeacherNewsView(TeacherBaseView):
    def get(self, request):
        context = get_announcement_list_context(request)
        if request.headers.get('HX-Request'):
            return render(request, 'teacher/partials/news_table.html', context)
        context['form'] = AnnouncementForm()
        return render(request, 'teacher/news.html', context)


@teacher_required
@require_POST
def create_announcement(request):
    if request.method == "POST":
        form = AnnouncementForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            # ส่งกลับรายการใหม่ (Update List)
            return redirect('teacher-news')
    
    return HttpResponse(status=400)

@teacher_required
@require_http_methods(["DELETE", "POST"])
def delete_announcement(request, pk):
    item = get_object_or_404(Announcement, pk=pk)
    item.delete()
    return render(request, 'teacher/partials/news_table.html', get_announcement_list_context(request))

# --create_company_account_view--
# --- Helper Functions ---
def get_current_year():
    now = datetime.now()
    thai_year = now.year + 543
    
    if now.month >= 5: # พฤษภาคม เป็นต้นไป
        return thai_year
    else: # มกราคม - เมษายน (ยังเป็นปีการศึกษาเก่า)
        return thai_year - 1

def generate_random_password(length=8):
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for _ in range(length))

def get_account_context(request):
    params = listing.list_params(request)
    search_query = params.get('q', '')
    year = get_current_year()
    profiles = CompanyProfile.objects.filter(academic_year=year).select_related('user', 'company')
    if search_query:
        profiles = profiles.filter(Q(company__name__icontains=search_query) |
                                   Q(user__username__icontains=search_query))
    context = listing.build_list(params, profiles.order_by('-id'), None, reverse('teacher-company-account'),
                                 '#account-list-container')
    context.update({'current_year': year, 'search_query': search_query})
    return context


class TeacherCompanyAccountView(TeacherBaseView):
    def get(self, request):
        context = get_account_context(request)
        if request.headers.get('HX-Request'):
            return render(request, 'teacher/partials/company_account_list.html', context)
        return render(request, 'teacher/company_account.html', context)
    

@teacher_required
def get_account_modal(request, pk=None):
    profile = None
    if pk:
        profile = get_object_or_404(CompanyProfile, pk=pk)
    
    # ส่งรายชื่อบริษัท Master ไปให้เลือกด้วย (กรณีสร้าง manual)
    companies = CompanyMaster.objects.all().order_by('name')
    return render(request, 'teacher/partials/company_account_modal.html', {
        'profile': profile,
        'companies': companies
    })

@teacher_required
@require_POST
@transaction.atomic
def save_account(request, pk=None):
    if request.method == "POST":
        # รับค่าจาก Form
        company_id = request.POST.get('company_id') # เลือกจาก Dropdown หรือ Hidden
        new_company_name = request.POST.get('new_company_name') # กรณีกรอกชื่อใหม่
        
        username = request.POST.get('username')
        password = request.POST.get('password')
        position = request.POST.get('position')
        phone = request.POST.get('phone')
        
        current_year = get_current_year()

        # จัดการ Company Master (หาที่มีอยู่ หรือ สร้างใหม่)
        company = None
        if company_id:
            company = CompanyMaster.objects.get(pk=company_id)
        elif new_company_name:
            company, created = CompanyMaster.objects.get_or_create(name=new_company_name)
        
        if not company:
            messages.error(request, "กรุณาระบุบริษัท")
            return render(request, 'teacher/partials/company_account_list.html', get_account_context(request))

        if pk:
            # --- Update ---
            profile = get_object_or_404(CompanyProfile, pk=pk)
            user = profile.user
            
            # Update User
            user.username = username
            if password:
                user.set_password(password)
            user.save()
            
            # Update Profile
            profile.company = company
            profile.position = position
            profile.phone = phone
            profile.save()
            
            messages.success(request, f"แก้ไขบัญชี {username} เรียบร้อย")
            
        else:
            # --- Create New ---
            # เช็คก่อนว่าบริษัทนี้มีบัญชีในปีนี้หรือยัง
            if CompanyProfile.objects.filter(company=company, academic_year=current_year).exists():
                messages.error(request, f"บริษัท {company.name} มีบัญชีในปี {current_year} แล้ว")
                return render(request, 'teacher/partials/company_account_list.html', get_account_context(request))

            # เช็ค Username ซ้ำ
            if User.objects.filter(username=username).exists():
                messages.error(request, f"Username '{username}' มีผู้ใช้งานแล้ว")
                return render(request, 'teacher/partials/company_account_list.html', get_account_context(request))

            # 1. Create User
            user = User.objects.create_user(username=username, password=password, role=User.Role.COMPANY)
            
            # 2. Create Profile
            CompanyProfile.objects.create(
                user=user,
                company=company,
                position=position,
                phone=phone,
                academic_year=current_year
            )
            messages.success(request, f"สร้างบัญชี {username} สำเร็จ")

        return render(request, 'teacher/partials/company_account_list.html', get_account_context(request))

@teacher_required
@require_http_methods(["DELETE", "POST"])
@transaction.atomic
def delete_account(request, pk):
    profile = get_object_or_404(CompanyProfile, pk=pk)
    user = profile.user
    
    # ลบ User (Profile จะถูกลบตามเพราะ on_delete=CASCADE)
    user.delete()
    
    return render(request, 'teacher/partials/company_account_list.html', get_account_context(request))

@teacher_required
@require_POST
@transaction.atomic
def auto_generate_accounts(request):
    current_year = get_current_year()
    
    # ดึงชื่อบริษัทจากใบสมัครงานที่อนุมัติแล้วในปีนี้
    # สมมติ JobApplication เชื่อมกับ CompanyMaster หรือเก็บชื่อไว้
    # กรณีเก็บเป็นชื่อ (CharField) ต้องเอามา map กับ CompanyMaster
    job_companies = JobApplication.objects.filter(status='APPROVED').values_list('company__name', flat=True).distinct()
    
    created_count = 0
    
    for comp_name in job_companies:
        # 1. หาหรือสร้าง CompanyMaster
        company, _ = CompanyMaster.objects.get_or_create(name=comp_name)
        
        # 2. เช็คว่ามี Profile หรือยัง
        if not CompanyProfile.objects.filter(company=company, academic_year=current_year).exists():
            # Generate Username (เช่น comp_abc123)
            clean_name = "".join(e for e in company.name if e.isalnum())[:8]
            username = f"{clean_name.lower()}_{random.randint(100,999)}"
            password = generate_random_password(8)
            
            # Create User & Profile
            if not User.objects.filter(username=username).exists():
                user = User.objects.create_user(username=username, password=password, role=User.Role.COMPANY)
                
                CompanyProfile.objects.create(
                    user=user,
                    company=company,
                    position="HR / ผู้ดูแล",
                    academic_year=current_year
                )
                
                # Note: อาจต้องบันทึก password (plaintext) ไว้ชั่วคราวเพื่อแจ้งบริษัท 
                # หรือใช้วิธีส่ง email reset password แต่ในที่นี้จะโชว์หน้าเว็บตาม requirement เดิม
                # (การเก็บ plaintext password ไม่แนะนำใน production แต่ทำตาม flow เดิมเพื่อความสะดวก)
                
                created_count += 1
    
    if created_count > 0:
        messages.success(request, f"สร้างบัญชีอัตโนมัติสำเร็จ {created_count} รายการ")
    else:
        messages.info(request, "ข้อมูลครบถ้วนแล้ว ไม่มีบัญชีที่ต้องสร้างเพิ่ม")

    return render(request, 'teacher/partials/company_account_list.html', get_account_context(request))

# ==============================================================================
# 3. Company System
# ==============================================================================

class CompanyBaseView(HtmxLoginMixin, LoginRequiredMixin, View):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.role != User.Role.COMPANY:
            return redirect('home')
        return super().dispatch(request, *args, **kwargs)

class CompanyEvaluationListView(CompanyBaseView):
    def get(self, request):
        # ดึง Profile ของบริษัทที่ Login อยู่
        try:
            company_profile = request.user.company_profile
        except CompanyProfile.DoesNotExist:
            messages.error(request, "บัญชีนี้ไม่มีสิทธิ์เข้าถึง")
            return render(request, 'auth/login.html')

        # ดึงรายชื่อนักศึกษาที่ 'Approved' ให้มาฝึกงานที่บริษัทนี้ในปีการศึกษาปัจจุบัน
        students = company_jobs(company_profile).select_related('student__user', 'evaluation')

        return render(request, 'company/evaluation_list.html', {'students': students, 'company': company_profile.company})

# --- HTMX Views ---
def company_jobs(profile):
    """Jobs a company account may see and evaluate: its company, its academic year, approved/completed."""
    return JobApplication.objects.filter(company_id=profile.company_id, academic_year=profile.academic_year,
                                         status__in=['APPROVED', 'COMPLETED'])


def company_job_or_404(request, job_id):
    """The job only if it belongs to the logged-in company and is approved/completed; otherwise Http404."""
    profile = CompanyProfile.objects.filter(user=request.user).first()
    if profile is None:
        raise Http404
    return get_object_or_404(company_jobs(profile), pk=job_id)


@company_required
def get_evaluation_modal(request, job_id):
    job = company_job_or_404(request, job_id)
    eval_obj, created = Evaluation.objects.get_or_create(job_application=job)
    
    # สร้าง Form โดยดึงค่าจาก eval_obj มาแสดง (Instance)
    form = EvaluationForm(instance=eval_obj)
    
    context = {
        'job': job,
        'eval': eval_obj,
        'form': form, # ส่ง form ไปที่ template
        'is_readonly': eval_obj.status == 'APPROVED'
    }
    return render(request, 'company/partials/evaluation_modal.html', context)

# ... (ส่วน save_evaluation) ...
@company_required
@require_POST
def save_evaluation(request, job_id):
    if request.method == "POST":
        job = company_job_or_404(request, job_id)
        eval_obj = get_object_or_404(Evaluation, job_application=job)

        if eval_obj.status == 'APPROVED':
            messages.error(request, "ไม่สามารถแก้ไขผลประเมินที่รับรองแล้วได้")
            return render(request, 'company/partials/evaluation_row.html', {'s': job})

        # ใช้ Form รับค่าและ Validate
        form = EvaluationForm(request.POST, instance=eval_obj)
        
        if form.is_valid():
            evaluation = form.save(commit=False)
            evaluation.status = 'SUBMITTED' # เปลี่ยนสถานะเมื่อบันทึก
            evaluation.save() # model จะคำนวณ total_score เองใน method save()
            
            messages.success(request, f"บันทึกผลประเมินเรียบร้อย")
            return render(request, 'company/partials/evaluation_row.html', {'s': job})
        else:
            # กรณี Form ไม่ผ่าน (เช่น กรอกไม่ครบ)
            # ใน HTMX อาจจะต้อง return modal เดิมพร้อม error แต่เพื่อความง่ายจะแจ้งเตือนแทน
            messages.error(request, "กรุณากรอกข้อมูลให้ครบถ้วน")
            context = {
                'job': job,
                'eval': eval_obj,
                'form': form, # ส่ง form ที่มี error กลับไป
                'is_readonly': False
            }
            # Swap modal เดิมด้วยตัวที่มี error message
            return render(request, 'company/partials/evaluation_modal.html', context)