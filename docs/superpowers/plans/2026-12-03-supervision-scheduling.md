# Supervision Scheduling (นัดหมายนิเทศ) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** New Django app `supervision`. The teacher announces supervision rounds and their days, and marks companies as online-only for each round. Students in an active internship submit the days and mode that suit them. The teacher books appointments within the on-site quota, the student gets an email, and afterwards the teacher records "supervised" with an internal comment.

**Architecture:** A self-contained app at `app/supervision/`:
- `models.py` holds the data.
- `services.py` holds every business rule: eligibility, quota, online-only, one appointment per round.
- `notifications.py` sends the emails.
- Thin class-based views with HTMX modals, matching the existing `coopstack` pages.
- `coopstack` itself is touched only for sidebar links, the dashboard card and the URL include.

**Tech Stack:**
- Django 5.2
- PostgreSQL (tests create a test DB)
- HTMX 1.9
- Tailwind v4 / DaisyUI 5 from CDN, as in the existing templates
- Django `TestCase`
- Email: Gmail SMTP from `.env`, locmem backend in tests

**Spec:** `docs/superpowers/specs/2026-12-03-supervision-scheduling-design.md`

## Global Constraints

- All UI text and emails are in Thai. Pages extend `base.html` (student) or `base_teacher.html` (teacher). Modals are loaded into `#modal_container` the way existing teacher pages do it.
- Role checks reuse `coopstack.views.StudentBaseView` and `TeacherBaseView`. Every user with `role == TEACHER` gets teacher access.
- `TIME_ZONE = "Asia/Bangkok"`. Every "today" comparison uses `django.utils.timezone.localdate()`.
- **Eligible student:** has the latest `JobApplication` with `status == "APPROVED"` and `end_date >= localdate()`.
- **Quota:** count appointments with `mode == ONSITE` and `status != CANCELLED` on the same `SupervisionDay`. The count must be `<= day.onsite_capacity` (default 4). ONLINE appointments are never counted.
- Every appointment must reference an existing `SupervisionDay`. The app never creates a day automatically.
- At most 1 non-cancelled appointment per job application per round.
- Only 1 round may have `is_open=True` at a time. Saving a round as open closes all the others.
- For a company in `round.online_only_companies`, the student's mode is forced to ONLINE, and an ONSITE appointment in that round is rejected server-side.
- `result_comment` is never shown to students, on any page or in any email.
- When email sending fails, the appointment is still saved, `notified_at` stays `None`, and the teacher sees a warning.
- Test command, from the repo root: `docker compose exec web python manage.py test supervision`. The full suite is `... test`.

## Review Focus

1. **Expired intern.** The student's `end_date` is in the past. Expected: no form on the student page, and the student does not appear in the board's "not responded" list. Tested in Task 2 (`test_expired_internship_not_eligible`) and Task 4.
2. **Editing an appointment on a full day.** Moving the 4th on-site appointment to another time on the same day must not count itself against the quota. Moving to a different full day must be blocked. Tested in Task 2 (`test_edit_same_day_excludes_self`).
3. **Tampered student POST.** A student POSTs `preferred_mode=ONSITE` for an online-only company, a day from a closed round, a past date, or a day from another round. Expected: mode saved as ONLINE, and the bad days rejected. Tested in Task 2 (`test_save_preference_rejects_*`) and Task 4.
4. **SMTP down, or student has no email.** Expected: the appointment is still saved, `notify_student` returns False, and the teacher sees a warning. Tested in Task 3.
5. **Student opens teacher URLs or another student's data.** Expected: redirect to `home`. Tested in Tasks 4 and 5.

---

### Task 1: App skeleton, models, admin, timezone

**Files:**
- Create:
  - `app/supervision/__init__.py`
  - `apps.py`
  - `models.py`
  - `admin.py`
  - `urls.py` (empty `urlpatterns`, `app_name = "supervision"`)
  - `migrations/`
  - `tests/__init__.py`
  - `tests/factories.py`
  - `tests/test_models.py`
- Modify:
  - `app/coopV2/settings.py`: add `"supervision"` to `INSTALLED_APPS`, and set `TIME_ZONE = "Asia/Bangkok"`
  - `app/coopV2/urls.py`: add `path('supervision/', include('supervision.urls'))` before the `coopstack` include

**Interfaces — Produces:**

Choice classes in `supervision.models`:
- `Mode(TextChoices)`: `ONSITE="ONSITE","ไปที่บริษัท"`, `ONLINE="ONLINE","ออนไลน์"`
- `PreferredMode(TextChoices)`: `ONSITE`, `ONLINE`, `EITHER="EITHER","ได้ทั้งสองแบบ"`
- `AppointmentStatus(TextChoices)`: `SCHEDULED="SCHEDULED","นัดแล้ว"`, `DONE="DONE","นิเทศแล้ว"`, `CANCELLED="CANCELLED","ยกเลิก"`

`SupervisionRound`:

| Field | Definition |
|---|---|
| `name` | `CharField(200)` |
| `academic_year` | `IntegerField(default=coopstack.models.current_academic_year)` |
| `announcement` | `TextField(blank)` |
| `is_open` | `BooleanField(default=False)` |
| `online_only_companies` | `ManyToMany(CompanyMaster, blank, related_name="online_only_rounds")` |
| `created_at` | auto |

- `save()` closes the other rounds when `is_open` is true.
- `Meta.ordering = ["-created_at"]`

`SupervisionDay`:

| Field | Definition |
|---|---|
| `round` | `FK(SupervisionRound, CASCADE, related_name="days")` |
| `date` | `DateField` |
| `onsite_capacity` | `PositiveSmallIntegerField(default=4)` |
| `note` | `CharField(200, blank)` |
| `created_at` | auto |

- `UniqueConstraint(round, date)`
- `ordering = ["date"]`

`SupervisionPreference`:

| Field | Definition |
|---|---|
| `round` | `FK(SupervisionRound, CASCADE, related_name="preferences")` |
| `job_application` | `FK(JobApplication, CASCADE, related_name="supervision_preferences")` |
| `available_days` | `M2M(SupervisionDay, related_name="preferences")` |
| `preferred_mode` | `PreferredMode` choices |
| `note` | `TextField(blank)` |
| `updated_at` | auto |

- `UniqueConstraint(round, job_application)`

`SupervisionAppointment`:

| Field | Definition |
|---|---|
| `job_application` | `FK(JobApplication, CASCADE, related_name="supervision_appointments")` |
| `day` | `FK(SupervisionDay, PROTECT, related_name="appointments")` |
| `time` | `TimeField` |
| `mode` | `Mode` choices |
| `location` | `TextField(blank)` |
| `meeting_link` | `URLField(blank)` |
| `online_staff_name` | `CharField(100, blank)` |
| `status` | `AppointmentStatus` choices, default `SCHEDULED` |
| `result_comment` | `TextField(blank)` |
| `supervised_at` | `DateTimeField(null)` |
| `notified_at` | `DateTimeField(null)` |
| `created_at`, `updated_at` | auto |

- `round` property returns `self.day.round`.
- `ordering = ["day__date", "time"]`

Test factories in `supervision/tests/factories.py`:
- `make_teacher(username="t1") -> User`
- `make_student(code="660001", email="s@ubu.ac.th") -> Student` (also creates the User with role STUDENT)
- `make_company(name="ACME") -> CompanyMaster`
- `make_job(student, company=None, status="APPROVED", start=today-30d, end=today+60d) -> JobApplication`
- `make_round(open=True, **kw) -> SupervisionRound`
- `make_day(round, date=today+7d, capacity=4) -> SupervisionDay`

- [ ] **Step 1: Write the failing tests.** In `tests/test_models.py`:
  - `test_opening_round_closes_others`: create `r1` open, then `r2` open. Expect `r1.refresh_from_db().is_open is False` and `r2.is_open is True`.
  - `test_day_unique_per_round`: a second `make_day` for the same round and date raises `IntegrityError`.
  - `test_preference_unique_per_round_and_job`: a second preference for the same round and job raises `IntegrityError`.
  - `test_appointment_round_property`: `appt.round == day.round`.
  - `test_time_zone_bangkok`: `settings.TIME_ZONE == "Asia/Bangkok"`.
- [ ] **Step 2: Run and see them fail.** Run `docker compose exec web python manage.py test supervision`. Expected: errors on import (`supervision` does not exist yet).
- [ ] **Step 3: Implement the skeleton and models.** Add the app, models, admin (register all 4; `SupervisionAppointmentAdmin` gets `list_display` and `list_filter` on status and mode) and the settings changes. Then run `makemigrations supervision`.
- [ ] **Step 4: Run the tests again.** Expected: 5 tests pass. Also run the full `test`; the password reset tests must still pass.
- [ ] **Step 5: Commit.** `git add app/supervision app/coopV2 && git commit -m "feat(supervision): models, admin, Bangkok timezone"`

---

### Task 2: Business rules (`services.py`)

**Files:**
- Create: `app/supervision/services.py`, `app/supervision/tests/test_services.py`
- Modify: `app/supervision/models.py` (add `SupervisionAppointment.clean()`, which calls `services.validate_appointment(self)`)

**Interfaces:**
- **Consumes:** the Task 1 models and factories.
- **Produces:** these functions in `supervision.services`. All of them take an optional `today` that defaults to `timezone.localdate()`.

| Function | Returns / does |
|---|---|
| `current_internship(student, today=None)` | `JobApplication \| None`. The latest by `-created_at` with status APPROVED. Returns `None` if its `end_date < today`. |
| `active_internships(today=None)` | `QuerySet[JobApplication]`. APPROVED with `end_date >= today`, select_related student and company. |
| `open_round()` | `SupervisionRound \| None` |
| `is_online_only(round, job_application)` | `bool` |
| `effective_mode(preference)` | `str`. `PreferredMode.ONLINE` if online-only, otherwise `preference.preferred_mode`. |
| `onsite_count(day, exclude_pk=None)` | `int` |
| `active_appointment(job_application, round)` | `SupervisionAppointment \| None`. The non-cancelled appointment on any day of that round. |
| `validate_appointment(appt)` | `None`. Raises `ValidationError` (details below). |
| `save_preference(round, job_application, days, preferred_mode, note, today=None)` | `SupervisionPreference`. Raises `ValidationError` (details below). |
| `record_result(appointment, comment)` | `SupervisionAppointment`. Sets status DONE and `supervised_at = timezone.now()`. Rejects a CANCELLED appointment. |

`validate_appointment(appt)` raises `ValidationError` with these Thai messages:
- `"บริษัทนี้นิเทศได้เฉพาะออนไลน์ในรอบนี้"`: the mode is ONSITE and the company is online-only.
- `"วันนี้นัดไปที่บริษัทครบโควตาแล้ว (n/cap)"`: ONSITE, and `onsite_count(day, exclude_pk=appt.pk) >= capacity`.
- `"นักศึกษามีนัดในรอบนี้อยู่แล้ว"`: another active appointment exists in the round. Excludes itself; skipped when `appt.status == CANCELLED`.

`save_preference(...)` raises `ValidationError` when:
- the round is not open
- the job is not eligible
- any day is from a different round
- any day's `date < today`
- the job already has an active appointment in this round

It forces `preferred_mode` to ONLINE when the company is online-only. It upserts on `(round, job_application)` and replaces the days with `.set()`.

- [ ] **Step 1: Write the failing tests** in `tests/test_services.py`:
  - **Eligibility:** `test_current_internship_approved_active`, `test_expired_internship_not_eligible` (`end = today-1`), `test_pending_not_eligible`.
  - **Quota:**
    - `test_quota_blocks_fifth_onsite`: 4 ONSITE appointments on a day with capacity 4; a 5th ONSITE fails `full_clean()` with a message containing `"ครบโควตา"`.
    - `test_online_not_counted`: 4 ONSITE plus 1 ONLINE is valid.
    - `test_cancelled_not_counted`.
    - `test_edit_same_day_excludes_self`: changing the time of the 4th appointment is still valid.
  - **Online-only:** `test_onsite_rejected_for_online_only_company`, `test_effective_mode_online_only`.
  - `test_one_active_appointment_per_round`: a second appointment in another day of the same round is invalid. One after cancelling the first is valid.
  - **Preferences:**
    - `test_save_preference_forces_online`
    - `test_save_preference_rejects_closed_round`
    - `test_save_preference_rejects_past_day`
    - `test_save_preference_rejects_other_round_day`
    - `test_save_preference_rejects_when_appointment_exists`
    - `test_save_preference_updates_existing`: second call results in 1 row and the new days.
  - `test_record_result_sets_done`: `supervised_at` is set; `record_result` on a CANCELLED appointment raises `ValidationError`.
- [ ] **Step 2: Run and see them fail.** Run `... test supervision.tests.test_services`. Expected: ImportError or failures.
- [ ] **Step 3: Implement `services.py`** and `SupervisionAppointment.clean()`.
- [ ] **Step 4: Run again.** Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(supervision): eligibility, quota and preference rules"`

---

### Task 3: Email notifications

**Files:**
- Create:
  - `app/supervision/notifications.py`
  - `app/supervision/templates/supervision/email/appointment_subject.txt`
  - `appointment_body.txt`
  - `appointment_body.html`
  - `app/supervision/tests/test_notifications.py`

**Interfaces:**
- **Consumes:** the Task 1 models.
- **Produces:** `notify_student(appointment, event: str) -> bool` in `supervision.notifications`.
  - `event` is one of `"created"`, `"updated"`, `"cancelled"`.
  - Recipient: `appointment.job_application.student.user.email`.
  - Builds the message with `EmailMultiAlternatives` (text plus HTML).
  - On success, sets `notified_at = now()` (saved with `update_fields`) and returns True.
  - Returns False without raising when the email is blank or `send()` raises.
- **Email subject** follows the event:
  - created: `"[ระบบสหกิจศึกษา] นัดหมายนิเทศ"`
  - updated: `"[ระบบสหกิจศึกษา] เปลี่ยนแปลงนัดหมายนิเทศ"`
  - cancelled: `"[ระบบสหกิจศึกษา] ยกเลิกนัดหมายนิเทศ"`
- **Email body** includes the date (Thai format `j F Y`), time, the mode display, and either the location (ONSITE) or `meeting_link` plus `online_staff_name` (ONLINE). It never includes `result_comment`.

- [ ] **Step 1: Write the failing tests** (`@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")`):
  - `test_created_email_sent_and_marked`: outbox has 1 message, the recipient is correct, the subject contains `"นัดหมายนิเทศ"`, and `notified_at` is not None.
  - `test_online_email_has_link_and_staff`
  - `test_email_never_contains_result_comment`: set `result_comment="SECRET-NOTE"`; `"SECRET-NOTE"` must not be in the body or the HTML alternative.
  - `test_no_email_returns_false`
  - `test_send_failure_returns_false`: patch `EmailMultiAlternatives.send` to raise `SMTPException`. Expect False and `notified_at` None.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement** the module and templates, styled like `templates/auth/password_reset_email.html`.
- [ ] **Step 4: Run again.** Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(supervision): appointment emails"`

---

### Task 4: Student page and dashboard card

**Files:**
- Create:
  - `app/supervision/forms.py` (`PreferenceForm` only in this task)
  - `app/supervision/views_student.py`
  - `app/supervision/templates/supervision/student.html`
  - `app/supervision/templates/supervision/partials/appointment_card.html`
  - `app/supervision/tests/test_student_views.py`
- Modify:
  - `app/supervision/urls.py`
  - `app/templates/base.html`: add a sidebar item "นัดนิเทศ" after "ส่งรายงานประจำสัปดาห์", linking `{% url 'supervision:student' %}`
  - `app/coopstack/views.py`: in `StudentDashboardView.get`, add context `supervision_appointment` from `services.active_appointment(job_app, open_round())`, falling back to the latest non-cancelled appointment
  - `app/templates/student/dashboard.html`: include `appointment_card.html` when it is set

**Interfaces:**
- **Consumes:** `current_internship`, `open_round`, `is_online_only`, `active_appointment`, `save_preference`.
- **Produces:**
  - URL `supervision:student` at `student/`, view `StudentSupervisionView(StudentBaseView)`.
  - GET renders the page. POST calls `save_preference` and redirects back with `messages.success("บันทึกวันที่สะดวกแล้ว")`, or re-renders with errors.
  - `PreferenceForm(round, job_application, data=None)` with fields `available_days` (ModelMultipleChoiceField + CheckboxSelectMultiple, queryset = the round's days with `date >= today`, required), `preferred_mode` (disabled with initial ONLINE when online-only) and `note`.
- **Page states:**
  - Not eligible: "ยังไม่อยู่ในช่วงฝึกงาน".
  - No open round and no appointment: "ยังไม่มีประกาศรอบนิเทศ".
  - Appointment exists: the card is shown and the form is hidden.
  - Otherwise: the round name and announcement, then the form, with the text "วันที่เลือกเป็นวันที่สะดวก อาจารย์จะยืนยันนัดอีกครั้ง".
  - The card shows the status display; when DONE it shows only "นิเทศแล้ว".

- [ ] **Step 1: Write the failing tests:**
  - `test_teacher_redirected`
  - `test_not_eligible_message`
  - `test_no_open_round_message`
  - `test_submit_preference_saves`: 2 days, mode EITHER, giving a 302 and the DB row.
  - `test_online_only_shows_locked_and_saves_online`: POST `preferred_mode=ONSITE`, and the stored value is ONLINE.
  - `test_past_day_rejected`: a day from yesterday is POSTed by id, giving a 200 with a form error and no row.
  - `test_appointment_card_hides_result_comment`: DONE appointment with `result_comment="SECRET-NOTE"`; the response contains "นิเทศแล้ว" and not "SECRET-NOTE".
  - `test_dashboard_shows_card`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement** the form, view, URL, templates, sidebar link and dashboard context.
- [ ] **Step 4: Run** `test supervision` and then the full `test`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(supervision): student preference page and dashboard card"`

---

### Task 5: Teacher — rounds, days, online-only companies

**Files:**
- Create:
  - `app/supervision/views_teacher.py` (the round and day views go in this task)
  - `templates/supervision/teacher/rounds.html`
  - `templates/supervision/teacher/round_edit.html`
  - `templates/supervision/teacher/partials/day_list.html`
  - `app/supervision/tests/test_teacher_rounds.py`
- Modify:
  - `forms.py`: add `RoundForm` with fields `name`, `academic_year`, `announcement`, `is_open`, and `online_only_companies` (`CheckboxSelectMultiple`, queryset = companies of `active_internships()` plus those already selected, distinct, ordered by name)
  - `forms.py`: add `DayForm` with `date`, `onsite_capacity` (min 1) and `note`
  - `urls.py`
  - `app/templates/base_teacher.html`: add a sidebar item "นัดนิเทศ" linking `supervision:board`

**Interfaces — Produces:**

| Name | Path | View | Behaviour |
|---|---|---|---|
| `supervision:rounds` | `teacher/rounds/` | `RoundListView` | lists rounds; "สร้างรอบใหม่" form posts here |
| `supervision:round-edit` | `teacher/rounds/<int:pk>/` | `RoundEditView` | edits the round; shows its days and the add-day form |
| `supervision:day-add` | `teacher/rounds/<int:pk>/days/add/` | `DayAddView` | HTMX POST, returns `day_list.html` |
| `supervision:day-delete` | `teacher/days/<int:pk>/delete/` | `DayDeleteView` | HTMX POST; refuses with the message "ลบไม่ได้: มีนัดในวันนี้" if non-cancelled appointments exist; otherwise deletes; returns `day_list.html` |

All views subclass `TeacherBaseView`.

- [ ] **Step 1: Write the failing tests:**
  - `test_student_redirected_from_rounds`
  - `test_create_round_open_closes_previous`
  - `test_set_online_only_companies`: POST with company ids, then `round.online_only_companies` matches.
  - `test_add_day`
  - `test_duplicate_day_shows_error`: 200 with an error, no IntegrityError 500.
  - `test_delete_day_with_appointment_refused`
  - `test_delete_empty_day`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(supervision): teacher round and day management"`

---

### Task 6: Teacher — scheduling board and appointments

**Files:**
- Modify: `views_teacher.py`, `forms.py`, `urls.py`
- Create:
  - `templates/supervision/teacher/board.html`
  - `templates/supervision/teacher/partials/appointment_modal.html`
  - `app/supervision/tests/test_teacher_board.py`

**Interfaces:**
- **Consumes:** `active_internships`, `effective_mode`, `onsite_count`, `active_appointment`, `notify_student`, and the model `full_clean()`.
- **Produces:**
  - `AppointmentForm(round, data=None, instance=None, initial=None)`: a ModelForm with fields `job_application` (hidden), `day` (queryset limited to `round.days`), `time`, `mode`, `location`, `meeting_link` and `online_staff_name`. Its `clean()` calls `instance.full_clean()` so service errors show as form errors.
  - **Board:** `supervision:board` at `teacher/` (`?round=<id>`, default the latest round), view `BoardView`. Context:
    - `round`
    - `rounds`
    - `days`: a list of dicts `{day, onsite_used, appointments, waiting}`. `waiting` holds the preferences that selected this day and whose job has no active appointment. Each entry shows the student name, company, `job.location or company.address`, the `effective_mode` display and the note.
    - `not_responded`: active internships with no preference in the round and no active appointment.
    - `warnings`: ONSITE appointments for companies that are now online-only.
  - **Appointment modal:** `supervision:appointment-new` at `teacher/appointments/new/?job=<id>&day=<id>`, and `supervision:appointment-edit` at `teacher/appointments/<int:pk>/`. View `AppointmentModalView`.
    - GET returns the modal. Initial values: the mode comes from `effective_mode` (EITHER becomes ONSITE); the location is `job.location or company.address`.
    - The modal shows the warning "ไม่ตรงกับวันที่นักศึกษาสะดวก" when the preference does not include the day.
    - A valid POST saves the appointment and calls `notify_student(appt, "created" | "updated")`. It sends "updated" only when day, time, mode, location, meeting_link or online_staff_name changed. If that returns False, it adds `messages.warning("บันทึกนัดแล้ว แต่ส่งอีเมลไม่สำเร็จ")`. It responds with the header `HX-Redirect` to the board URL.
    - An invalid POST re-renders the modal with errors (status 200).
  - **Cancel:** `supervision:appointment-cancel` at `teacher/appointments/<int:pk>/cancel/`. POST sets CANCELLED and calls `notify_student(appt, "cancelled")`.

- [ ] **Step 1: Write the failing tests:**
  - `test_board_groups_by_day_with_quota_counts`
  - `test_board_lists_not_responded_excluding_expired`: one active and one expired intern; only the active one is listed.
  - `test_create_appointment_sends_email`: locmem; 1 outbox message; `HX-Redirect` header present.
  - `test_create_over_quota_shows_error`: 200; contains "ครบโควตา"; nothing saved.
  - `test_onsite_for_online_only_shows_error`
  - `test_day_outside_round_rejected`: POST a day id from another round; a form error.
  - `test_edit_time_sends_updated_email`
  - `test_edit_without_change_sends_no_email`
  - `test_cancel_sends_cancel_email`
  - `test_email_failure_still_saves_and_warns`: patch `notify_student` to return False; the appointment exists and the warning message is present.
  - `test_board_warns_onsite_now_online_only`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(supervision): scheduling board and appointment modal"`

---

### Task 7: Teacher — appointment list, record result, CSV export

**Files:**
- Modify: `views_teacher.py`, `forms.py` (add `ResultForm` with field `result_comment`, required), `urls.py`
- Create:
  - `templates/supervision/teacher/appointments.html`
  - `partials/result_modal.html`
  - `app/supervision/tests/test_teacher_results.py`

**Interfaces — Produces:**

| Name | Path | View | Behaviour |
|---|---|---|---|
| `supervision:appointments` | `teacher/appointments/` | `AppointmentListView` | filters `?round=`, `?status=`, `?mode=` |
| `supervision:result` | `teacher/appointments/<int:pk>/result/` | `ResultModalView` | GET modal; POST calls `services.record_result` and returns `HX-Redirect` to the list. **Sends no email.** |
| `supervision:export` | `teacher/appointments/export.csv` | `AppointmentExportView` | same filters as the list |

CSV export details:
- Encoded in UTF-8 with a BOM, so Excel shows Thai correctly.
- Header row: `วันที่,เวลา,รหัสนักศึกษา,ชื่อ-สกุล,บริษัท,รูปแบบ,สถานที่/ลิงก์,เจ้าหน้าที่,สถานะ`.
- `result_comment` is excluded.

- [ ] **Step 1: Write the failing tests:**
  - `test_record_result_marks_done_no_email`: outbox stays empty.
  - `test_result_requires_comment`
  - `test_list_filters_by_mode`
  - `test_export_online_only_csv`: `?mode=ONLINE`. The content starts with `"﻿"`, contains the header, lists only ONLINE rows, and has no `result_comment` text.
  - `test_student_cannot_export`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(supervision): record results and CSV export"`

---

### Task 8: End-to-end check

**Files:** none new, unless you fix something found here.

- [ ] **Step 1: Run everything.** Run `docker compose exec web python manage.py migrate && docker compose exec web python manage.py test`. Expected: all tests pass, with no pending migrations (`makemigrations --check` exits 0).
- [ ] **Step 2: Manual run-through on a copy of the DB.** Teacher, then student, then teacher:
  1. Create a round, add 2 days, mark 1 company as online-only.
  2. As a student, submit preferences.
  3. On the board, book on-site appointments up to the quota.
  4. Book one online appointment.
  5. Try a 5th on-site appointment and confirm it is blocked.
  6. Check the email arrives (console log or Gmail).
  7. Record a result.
  8. As the student, confirm the comment is not visible.
  9. Export the CSV and open it in Excel.

  Expected: every step behaves as the spec describes.
- [ ] **Step 3: Commit any fixes.**
