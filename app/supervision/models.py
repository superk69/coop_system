from django.db import models

from coopstack.models import CompanyMaster, JobApplication, current_academic_year


class Mode(models.TextChoices):
    ONSITE = "ONSITE", "ไปที่บริษัท"
    ONLINE = "ONLINE", "ออนไลน์"


class PreferredMode(models.TextChoices):
    ONSITE = "ONSITE", "ไปที่บริษัท"
    ONLINE = "ONLINE", "ออนไลน์"
    EITHER = "EITHER", "ได้ทั้งสองแบบ"


class AppointmentStatus(models.TextChoices):
    SCHEDULED = "SCHEDULED", "นัดแล้ว"
    DONE = "DONE", "นิเทศแล้ว"
    CANCELLED = "CANCELLED", "ยกเลิก"


class SupervisionRound(models.Model):
    name = models.CharField(max_length=200, verbose_name="ชื่อรอบนิเทศ")
    academic_year = models.IntegerField(default=current_academic_year, verbose_name="ปีการศึกษา")
    announcement = models.TextField(blank=True, verbose_name="ข้อความประกาศถึงนักศึกษา")
    is_open = models.BooleanField(default=False, verbose_name="เปิดรับคำตอบจากนักศึกษา")
    online_only_companies = models.ManyToManyField(
        CompanyMaster, blank=True, related_name="online_only_rounds", verbose_name="บริษัทที่นิเทศได้เฉพาะออนไลน์"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "รอบนิเทศ"
        verbose_name_plural = "รอบนิเทศ"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_open:
            SupervisionRound.objects.exclude(pk=self.pk).filter(is_open=True).update(is_open=False)

    def __str__(self):
        return self.name


class SupervisionDay(models.Model):
    round = models.ForeignKey(SupervisionRound, on_delete=models.CASCADE, related_name="days", verbose_name="รอบนิเทศ")
    date = models.DateField(verbose_name="วันที่")
    onsite_capacity = models.PositiveSmallIntegerField(default=4, verbose_name="โควตาไปที่บริษัท (คน)")
    note = models.CharField(max_length=200, blank=True, verbose_name="หมายเหตุ")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["round", "date"], name="uniq_supervision_day_per_round")]
        verbose_name = "วันนิเทศ"
        verbose_name_plural = "วันนิเทศ"

    def __str__(self):
        return f"{self.date:%d/%m/%Y} ({self.round})"


class SupervisionPreference(models.Model):
    round = models.ForeignKey(SupervisionRound, on_delete=models.CASCADE, related_name="preferences")
    job_application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="supervision_preferences")
    available_days = models.ManyToManyField(SupervisionDay, related_name="preferences", verbose_name="วันที่สะดวก")
    preferred_mode = models.CharField(max_length=10, choices=PreferredMode.choices, verbose_name="รูปแบบที่สะดวก")
    note = models.TextField(blank=True, verbose_name="หมายเหตุ")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["round", "job_application"], name="uniq_supervision_pref_per_round")
        ]
        verbose_name = "วันที่นักศึกษาสะดวก"
        verbose_name_plural = "วันที่นักศึกษาสะดวก"


class SupervisionAppointment(models.Model):
    job_application = models.ForeignKey(
        JobApplication, on_delete=models.CASCADE, related_name="supervision_appointments", verbose_name="นักศึกษา/การฝึกงาน"
    )
    day = models.ForeignKey(SupervisionDay, on_delete=models.PROTECT, related_name="appointments", verbose_name="วันนิเทศ")
    time = models.TimeField(verbose_name="เวลา")
    mode = models.CharField(max_length=10, choices=Mode.choices, verbose_name="รูปแบบ")
    location = models.TextField(blank=True, verbose_name="สถานที่")
    meeting_link = models.URLField(blank=True, verbose_name="ลิงก์ประชุมออนไลน์")
    online_staff_name = models.CharField(max_length=100, blank=True, verbose_name="เจ้าหน้าที่ผู้นิเทศออนไลน์")
    status = models.CharField(
        max_length=10, choices=AppointmentStatus.choices, default=AppointmentStatus.SCHEDULED, verbose_name="สถานะ"
    )
    result_comment = models.TextField(blank=True, verbose_name="ผล/ความเห็นของอาจารย์ (ภายใน)")
    supervised_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["day__date", "time"]
        verbose_name = "นัดนิเทศ"
        verbose_name_plural = "นัดนิเทศ"

    def clean(self):
        from .services import validate_appointment
        validate_appointment(self)

    @property
    def round(self):
        return self.day.round

    def __str__(self):
        return f"{self.job_application.student} - {self.day.date} {self.time}"
