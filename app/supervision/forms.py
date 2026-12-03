from django import forms
from django.utils import timezone

from .models import PreferredMode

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
        if online_only:
            f = self.fields["preferred_mode"]
            f.disabled = True
            f.initial = PreferredMode.ONLINE
