from django import forms
from django.db import models
from django.utils import timezone

from .models import Mode, PreferredMode

INPUT = "input input-bordered w-full"


class PreferenceForm(forms.Form):
    available_days = forms.ModelMultipleChoiceField(
        queryset=None, widget=forms.CheckboxSelectMultiple(attrs={"class": "checkbox checkbox-primary"}), label="วันที่สะดวก",
        error_messages={"required": "กรุณาเลือกวันที่สะดวกอย่างน้อย 1 วัน",
                        "invalid_choice": "วันที่เลือกไม่สามารถใช้ได้",
                        "invalid_pk_value": "วันที่เลือกไม่สามารถใช้ได้"},
    )
    preferred_mode = forms.ChoiceField(choices=PreferredMode.choices, widget=forms.RadioSelect(attrs={"class": "radio radio-primary"}),
                                       label="รูปแบบที่สะดวก", initial=PreferredMode.EITHER)
    note = forms.CharField(required=False, label="หมายเหตุ (ถ้ามี)",
                           widget=forms.Textarea(attrs={"rows": 3, "class": "textarea textarea-bordered w-full",
                                                        "placeholder": "เช่น สะดวกช่วงบ่าย, พี่เลี้ยงไม่อยู่วันศุกร์"}))

    def __init__(self, round, job_application, online_only=False, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.round = round
        self.job_application = job_application
        self.online_only = online_only
        self.fields["available_days"].queryset = round.days.filter(date__gte=timezone.localdate())
        self.fields["available_days"].label_from_instance = _day_label
        if online_only:
            f = self.fields["preferred_mode"]
            f.disabled = True
            f.initial = PreferredMode.ONLINE


class RoundForm(forms.ModelForm):
    class Meta:
        from .models import SupervisionRound
        model = SupervisionRound
        fields = ["name", "academic_year", "announcement", "is_open", "online_only_companies"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT, "placeholder": "เช่น นิเทศภาคเรียนที่ 2/2569"}),
            "academic_year": forms.NumberInput(attrs={"class": INPUT}),
            "announcement": forms.Textarea(attrs={"rows": 3, "class": "textarea textarea-bordered w-full"}),
            "is_open": forms.CheckboxInput(attrs={"class": "toggle toggle-primary"}),
            "online_only_companies": forms.CheckboxSelectMultiple(attrs={"class": "checkbox checkbox-sm"}),
        }

    def __init__(self, *args, **kwargs):
        from coopstack.models import CompanyMaster

        from .services import active_internships
        super().__init__(*args, **kwargs)
        active_ids = active_internships().values_list("company_id", flat=True)
        selected_ids = self.instance.online_only_companies.values_list("pk", flat=True) if self.instance.pk else []
        self.fields["online_only_companies"].queryset = (
            CompanyMaster.objects.filter(models.Q(pk__in=active_ids) | models.Q(pk__in=selected_ids))
            .distinct().order_by("name"))


class DayForm(forms.ModelForm):
    class Meta:
        from .models import SupervisionDay
        model = SupervisionDay
        fields = ["date", "onsite_capacity", "note"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date", "class": INPUT}, format="%Y-%m-%d"),
            "onsite_capacity": forms.NumberInput(attrs={"class": INPUT, "min": 1}),
            "note": forms.TextInput(attrs={"class": INPUT, "placeholder": "เช่น สายอีสาน"}),
        }

    def __init__(self, round, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.round = round

    def clean_onsite_capacity(self):
        v = self.cleaned_data["onsite_capacity"]
        if v is None or v < 1:
            raise forms.ValidationError("โควตาต้องอย่างน้อย 1 คน")
        return v

    def clean_date(self):
        d = self.cleaned_data["date"]
        if self.round.days.filter(date=d).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("มีวันนี้ในรอบแล้ว")
        return d

    def save(self, commit=True):
        self.instance.round = self.round
        return super().save(commit)


class AppointmentForm(forms.ModelForm):
    class Meta:
        from .models import SupervisionAppointment
        model = SupervisionAppointment
        fields = ["job_application", "day", "time", "mode", "location", "meeting_link", "online_staff_name"]
        widgets = {
            "job_application": forms.HiddenInput,
            "day": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "time": forms.TimeInput(attrs={"type": "time", "class": INPUT}, format="%H:%M"),
            "mode": forms.RadioSelect(attrs={"class": "radio radio-primary"}),
            "location": forms.Textarea(attrs={"rows": 2, "class": "textarea textarea-bordered w-full"}),
            "meeting_link": forms.URLInput(attrs={"class": INPUT, "placeholder": "https://meet.google.com/..."}),
            "online_staff_name": forms.TextInput(attrs={"class": INPUT}),
        }

    def __init__(self, round, *args, **kwargs):
        from .services import active_internships
        super().__init__(*args, **kwargs)
        self.round = round
        self.fields["day"].queryset = round.days.all()
        self.fields["day"].label_from_instance = _day_label
        self.fields["day"].empty_label = None
        self.fields["mode"].choices = Mode.choices  # no blank "---------" radio
        if self.instance.pk:
            self.fields["job_application"].disabled = True
        else:
            self.fields["job_application"].queryset = active_internships()
            self.fields["job_application"].error_messages["invalid_choice"] = \
                "นักศึกษาคนนี้ไม่อยู่ในช่วงฝึกงาน"


def _day_label(day):
    from .thaidate import thai_date
    return thai_date(day.date) + (f" — {day.note}" if day.note else "")


class ResultForm(forms.Form):
    result_comment = forms.CharField(
        label="ผล/ความเห็นของอาจารย์ (นักศึกษาจะไม่เห็น)",
        widget=forms.Textarea(attrs={"rows": 5, "class": "textarea textarea-bordered w-full"}),
        error_messages={"required": "กรุณาบันทึกผลหรือความเห็น"},
    )
