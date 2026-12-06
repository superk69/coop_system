# Weekly Report Review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Students send week N only after that week of the internship has ended, see the teacher's comment on the report page, and fix and resend a report the teacher rejected with a reason.

**Architecture:** A small module `coopstack/weekly.py` owns the week rule and is used by both the student page and its POST handler. `WeeklyReport` gets a third status `REJECTED`; the reason lives in `teacher_comment`; resending updates the same row through a new student endpoint. Teacher side gets one new POST endpoint and one tab; counting code excludes `REJECTED`.

**Tech Stack:** Django 5.2, HTMX 1.9.10, DaisyUI 5 / Tailwind v4 (CDN), Django TestCase.

**Spec:** `docs/superpowers/specs/2026-12-06-weekly-report-review-design.md`

## Global Constraints

- Week N of a job = `start_date + 7(N−1)` … `start_date + 7N − 1`; sendable from `start_date + 7N` (local date, `timezone.localdate()`).
- Next sendable week = existing report count + 1 (a REJECTED report still occupies its week); late sending allowed, one week at a time; max `REQUIRED_WEEKS` (16).
- Statuses: `PENDING` รอตรวจ · `ACKNOWLEDGED` รับรองแล้ว · `REJECTED` ไม่รับรอง (migration changes choices only).
- Rejection reason is required (blank/whitespace → nothing saved). Resend: only the owner, only when `REJECTED` → same row, `status=PENDING`, `submitted_at=now`, `teacher_comment` kept until the teacher reviews again.
- Counts "ส่ง X/16" (teacher overview) and the student dashboard number exclude `REJECTED`.
- No email notifications; old reports are not re-checked.
- New teacher endpoints: `@teacher_required` + `@require_POST` and listed in `KNOWN_TEACHER_ENDPOINTS` in `coopstack/test_permissions.py`. New student endpoints use `StudentBaseView` and ownership filters (404 for others).
- Tests: `supervision.tests.base.SupervisionTestCase`, factories in `supervision/tests/factories.py`; `make_job` starts 30 days ago (weeks 1–4 sendable). Run `python manage.py test --noinput`.
- Commits authored `Claude <noreply@anthropic.com>`; never commit the user's `.gitignore` change.

## Review Focus

1. Boundary day: on `start_date + 7N` week N is sendable; one day earlier it is not (Task 1 `test_open_on_boundary_day`).
2. A student edits the hidden `week_number` (sends week 9 when the next is week 5, or week 3 again) → nothing saved, error toast (Task 2 `test_post_wrong_week_refused`).
3. Resend on someone else's report, or on a PENDING/ACKNOWLEDGED one → 404, unchanged (Task 3 `test_resubmit_only_own_rejected`).
4. Teacher rejects with a whitespace-only reason, or acts on a report that is no longer PENDING (double click, two teachers) → nothing changes (Task 4 `test_reject_requires_reason`, `test_cannot_review_non_pending`).
5. Internship starting in the future / all 16 weeks sent → page shows the open date / no form, no crash (Task 2 `test_future_start_shows_open_date`, `test_all_weeks_sent_hides_form`).

---

### Task 1: Week rule module + REJECTED status

**Files:**
- Create: `app/coopstack/weekly.py`
- Modify: `app/coopstack/models.py` (`WeeklyReport.Status` add `REJECTED = 'REJECTED', 'ไม่รับรอง'`), new migration `app/coopstack/migrations/0014_weeklyreport_rejected.py` (`makemigrations coopstack -n weeklyreport_rejected`)
- Test: `app/coopstack/test_weekly_reports.py`

**Interfaces:**
- Produces:
  - `week_open_date(job: JobApplication, week: int) -> datetime.date` = `job.start_date + timedelta(days=7 * week)`
  - `next_week(job) -> int | None` — report count + 1, `None` when > `REQUIRED_WEEKS`
  - `can_send(job, week: int, today: date | None = None) -> bool` — `week == next_week(job)` and `today >= week_open_date(job, week)`; `today` defaults to `timezone.localdate()`

- [ ] **Step 1: Write failing tests** (`WeekRuleTests`): job via `make_job(student, start=date(2026, 1, 5))`.
  - `test_open_date`: `week_open_date(job, 1) == date(2026, 1, 12)`, week 3 → `date(2026, 1, 26)`.
  - `test_open_on_boundary_day`: `can_send(job, 1, date(2026, 1, 12))` True; `date(2026, 1, 11)` False.
  - `test_next_week_counts_rejected`: with weeks 1 (ACKNOWLEDGED) and 2 (REJECTED) → `next_week(job) == 3`.
  - `test_only_next_week`: no reports, today far later → `can_send(job, 2, ...)` False, `can_send(job, 1, ...)` True.
  - `test_after_last_week_none`: 16 reports → `next_week(job) is None`, `can_send(job, 17, ...)` False.
- [ ] **Step 2: Run** `python manage.py test coopstack.test_weekly_reports --noinput` → FAIL (ImportError).
- [ ] **Step 3: Implement** module, status, migration.
- [ ] **Step 4: Run** → OK; `python manage.py makemigrations --check --dry-run` → "No changes detected".
- [ ] **Step 5: Commit** `feat(reports): week rule module and REJECTED status`.

### Task 2: Student page — send only finished weeks, show comments

**Files:**
- Modify: `app/coopstack/views.py` (`StudentWeeklyReportView.get/post`, `StudentDashboardView` count), `app/templates/student/report_list.html`, `app/templates/student/partials/report_status_badge.html`, `app/templates/student/partials/report_detail_modal.html`
- Test: `app/coopstack/test_weekly_reports.py`; adjust any test in `coopstack/test_student_mobile.py` broken by the new rule (fixtures there use `make_job` → weeks 1–4 open).

**Interfaces:**
- Consumes: `week_open_date`, `next_week`, `can_send` (Task 1); `supervision.thaidate.thai_date(d, weekday=False)`.
- Context added to `student/report_list.html`: `next_week_number: int | None`, `can_send_now: bool`, `next_open_date: str` (Thai date), `rejected_reports: list[WeeklyReport]`.

- [ ] **Step 1: Write failing tests** (`StudentReportPageTests`, student with `make_job(start=today − N days)`):
  - `test_week_not_finished_shows_open_date`: start = today − 3 → response contains `"สัปดาห์ที่ 1 ส่งได้ตั้งแต่"` and the Thai date of start+7; no `id="report-form"`.
  - `test_finished_week_shows_form`: start = today − 7 → `id="report-form"` present, "สัปดาห์ที่ 1".
  - `test_post_before_week_ends_refused`: start = today − 3, POST week 1 → no `WeeklyReport` created.
  - `test_post_wrong_week_refused`: start = today − 30, one report exists, POST `week_number=9` and again `week_number=1` → count stays 1.
  - `test_post_next_week_saved`: start = today − 30, POST week 1 with `work_summary` → created, PENDING.
  - `test_future_start_shows_open_date`: start = today + 10 → 200, open date shown, no form.
  - `test_all_weeks_sent_hides_form`: 16 reports → no `id="report-form"`.
  - `test_teacher_comment_shown_in_list`: ACKNOWLEDGED report with `teacher_comment="ดีมาก"` → "ดีมาก" in page (both card list and table may contain it).
  - `test_rejected_banner_with_reason`: REJECTED report with `teacher_comment="เขียนเพิ่ม"` → "ไม่รับรอง", "เขียนเพิ่ม", and the resubmit URL (`student-report-resubmit`, Task 3 — write this assertion in Task 3 instead) in page.
  - `test_badge_three_states`: badges "รอตรวจ", "รับรองแล้ว", "ไม่รับรอง".
  - `test_detail_modal_shows_comment`: student `report-detail-modal` of a REJECTED report contains the reason.
  - `test_dashboard_count_excludes_rejected`: 2 PENDING + 1 REJECTED → `reports_count == 2` in dashboard context.
- [ ] **Step 2: Run** `python manage.py test coopstack.test_weekly_reports --noinput` → new tests FAIL.
- [ ] **Step 3: Implement.** GET builds the context above. POST: `form.is_valid()` and `can_send(job, form.cleaned_data['week_number'])` else `messages.error("ยังส่งรายงานสัปดาห์นี้ไม่ได้")` and redirect, nothing saved. Template: replace the form `<details>` with the "ส่งได้ตั้งแต่" notice when `not can_send_now` (and hide entirely when `next_week_number` is None); rejected banner (`alert alert-error`) above the history; teacher comment line (`💬 อาจารย์: …`) under each card/row when set; badge partial gets 3 states (`badge-success` รับรองแล้ว / `badge-warning` รอตรวจ / `badge-error` ไม่รับรอง); progress counters on the page use the non-rejected count.
- [ ] **Step 4: Run** `python manage.py test coopstack --noinput` → OK.
- [ ] **Step 5: Commit** `feat(reports): students send finished weeks only and see teacher comments`.

### Task 3: Student resubmits a rejected report

**Files:**
- Modify: `app/coopstack/forms.py` (`WeeklyReportResubmitForm(WeeklyReportForm)` with `Meta.fields` = the four text fields, no `week_number`), `app/coopstack/views.py` (`ReportResubmitView(StudentBaseView)`), `app/coopstack/urls.py` (`path('student/report/<int:pk>/resubmit/', …, name='student-report-resubmit')`), `app/templates/student/partials/report_resubmit_modal.html` (new), `app/templates/student/report_list.html` (button in banner), `app/coopstack/test_permissions.py` (`student-report-resubmit` added to `NON_TEACHER_URL_NAMES`)
- Test: `app/coopstack/test_weekly_reports.py`

**Interfaces:**
- `GET student-report-resubmit pk` → modal (into `#modal_container`, same pattern as `report-detail-modal`) with the form prefilled from the report and the teacher's reason shown on top.
- `POST` → validate; save same row with `status='PENDING'`, `submitted_at=timezone.now()` (use `update_fields` incl. `submitted_at`; `auto_now_add` only applies on insert), `teacher_comment` unchanged; `messages.success`; response `HX-Redirect` to `student-report` (HTMX) or redirect.
- Lookup: `get_object_or_404(WeeklyReport, pk=pk, job_application__student__user=request.user, status='REJECTED')`.

- [ ] **Step 1: Write failing tests** (`ResubmitTests`):
  - `test_banner_links_resubmit`: page with a REJECTED report contains `reverse("student-report-resubmit", args=[r.pk])`.
  - `test_resubmit_form_prefilled`: GET → 200, contains the old `work_summary` and the reason.
  - `test_resubmit_updates_same_row`: POST new `work_summary` → same pk, text updated, `status == "PENDING"`, `submitted_at` later than before (set the old value back 2 days with `.update()` first), `teacher_comment` unchanged, `WeeklyReport.objects.count()` unchanged.
  - `test_resubmit_only_own_rejected`: other student's REJECTED report → 404 GET and POST; own PENDING and ACKNOWLEDGED → 404; contents unchanged.
  - `test_resubmit_blank_summary_rejected`: POST empty `work_summary` → status stays REJECTED.
- [ ] **Step 2: Run** → FAIL (NoReverseMatch).
- [ ] **Step 3: Implement** per Interfaces.
- [ ] **Step 4: Run** `python manage.py test coopstack --noinput` → OK (guard test passes with the new name in `NON_TEACHER_URL_NAMES`).
- [ ] **Step 5: Commit** `feat(reports): students fix and resend rejected reports`.

### Task 4: Teacher rejects with a reason; tab; overview counts

**Files:**
- Modify: `app/coopstack/views.py` (`reject_report`, `acknowledge_report` PENDING-only, `REPORT_TABS`), `app/coopstack/urls.py` (`path('htmx/report/reject/<int:pk>/', views.reject_report, name='reject-report')`), `app/templates/teacher/partials/report_detail_modal.html`, `app/coopstack/overview.py` (`OverviewRow.reports_rejected: int`; `sent` excludes REJECTED), `app/templates/teacher/partials/student_results.html` (badge "ไม่รับรอง N" `badge-error`), `app/coopstack/test_permissions.py` (`reject-report` in `KNOWN_TEACHER_ENDPOINTS`)
- Test: `app/coopstack/test_weekly_reports.py`, existing `test_teacher_pages.py` / `test_teacher_overview.py` tab-count expectations updated for the new tab.

**Interfaces:**
- `reject_report(request, pk)`: `@teacher_required @require_POST`; `reason = request.POST.get('teacher_comment', '').strip()`; blank → `messages.error("กรุณาระบุเหตุผลที่ไม่รับรอง")`, unchanged; else `status='REJECTED'`, `teacher_comment=reason`, `save(update_fields=['status','teacher_comment'])`, `messages.success`; returns `teacher/partials/report_list.html` with `get_report_verification_context(request)` (same as `acknowledge_report`).
- Both `acknowledge_report` and `reject_report` act only when `report.status == 'PENDING'`; otherwise `messages.error("รายงานนี้ถูกตรวจไปแล้ว")` and return the list unchanged.
- `REPORT_TABS` order: pending "รอตรวจ" · acknowledged "ตรวจแล้ว" · **rejected "ไม่รับรอง (รอนักศึกษาแก้)"** (`status="REJECTED"`, order `("-submitted_at","-pk")`) · all.
- Modal: PENDING → one form, textarea `teacher_comment` (label "ความเห็น / เหตุผล"), buttons "รับรอง" (`hx-post` acknowledge) and "ไม่รับรอง" (`hx-post` reject, `btn-error`), both `hx-target="#report-list-container" hx-include="#list-state"`; if the PENDING report has a previous `teacher_comment`, show it as "เหตุผลที่เคยไม่รับรอง". REJECTED → read-only red box with the reason. ACKNOWLEDGED → as today.

- [ ] **Step 1: Write failing tests** (`TeacherReviewTests`, teacher logged in):
  - `test_reject_with_reason`: POST reason → REJECTED, comment saved, 200, response renders the report list.
  - `test_reject_requires_reason`: POST `"   "` → still PENDING.
  - `test_cannot_review_non_pending`: REJECTED report → POST acknowledge and POST reject → status unchanged.
  - `test_rejected_tab`: one each of 3 statuses → `tab_counts == {"pending":1,"acknowledged":1,"rejected":1,"all":3}` (reuse the helper from `test_teacher_pages.py`).
  - `test_resubmitted_back_in_pending`: REJECTED → resubmit (Task 3 view) → appears in pending tab.
  - `test_modal_buttons`: PENDING modal contains `reverse("reject-report", …)` and `reverse("acknowledge-report", …)`; REJECTED modal contains the reason and neither URL.
  - `test_overview_counts_exclude_rejected`: build_rows for a student with 2 ACKNOWLEDGED + 1 REJECTED + 1 PENDING → `reports_sent == 3`, `reports_pending == 1`, `reports_rejected == 1`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** per Interfaces; keep overview query count constant (one annotate with three filtered Counts).
- [ ] **Step 4: Run** `python manage.py test coopstack --noinput` → OK.
- [ ] **Step 5: Commit** `feat(reports): teachers reject reports with a reason`.

### Task 5: Whole-suite and browser verification

- [ ] **Step 1:** `python manage.py test --noinput` → all OK.
- [ ] **Step 2:** `python scripts/ui_mobile_check.py --base http://127.0.0.1:8765 --student stu1 --teacher teacher --password … --cdn-dir /tmp/cdn` → OK.
- [ ] **Step 3:** Browser: teacher rejects a report with a reason → student page (390 px) shows the red banner → student resends → teacher sees it in "รอตรวจ" with the old reason → approves with a comment → student sees the comment. No JS errors, no 4xx/5xx.
- [ ] **Step 4:** Commit any fixes; final review.
