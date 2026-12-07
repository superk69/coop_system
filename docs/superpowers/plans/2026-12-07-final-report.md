# Final Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Students submit a 7-heading final internship report once all 16 weekly reports are approved and the company has submitted its evaluation; teachers approve or reject it with a reason; the internship becomes COMPLETED only when the final report is approved.

**Architecture:** New model `FinalReport` (OneToOne `JobApplication`, related_name `final_report`) plus a small rules module `coopstack/final_report.py`. Student and teacher views live in a new `coopstack/views_final_report.py` (views.py is already ~1300 lines). Teacher list uses the shared listing (`coopstack/listing.py`). `acknowledge_evaluation` stops setting COMPLETED.

**Tech Stack:** Django 5.2, HTMX 1.9.10, DaisyUI 5 / Tailwind v4 (CDN), Django TestCase.

**Spec:** `docs/superpowers/specs/2026-12-07-final-report-design.md`

## Global Constraints

- Fields (Thai labels verbatim): `has_welfare` "มีสวัสดิการหรือไม่" (BooleanField, required choice ใช่/ไม่ใช่ via RadioSelect, `null=False`); `welfare_detail` "รายละเอียดสวัสดิการ" (required iff `has_welfare`); `how_applied` "สมัครงานที่บริษัทนี้ได้อย่างไร"; `assigned_work` "งานที่ได้รับมอบหมาย"; `knowledge_gained` "เทคโนโลยี หรือความรู้ที่ได้จากที่ฝึกงาน"; `work_detail` "รายละเอียดงานที่ทำ โดยสังเขป รวมเทคนิคที่ใช้"; `mentor_opinion` "ความคิดเห็นต่อพี่เลี้ยง"; `company_opinion` "ความคิดเห็นต่อบริษัท" — all TextField, the six without welfare required.
- Status choices `PENDING` รอตรวจ · `ACKNOWLEDGED` รับรองแล้ว · `REJECTED` ไม่รับรอง; plus `teacher_comment` (blank), `submitted_at` (set on send and resend), `reviewed_at` (null).
- Eligible to send = job status APPROVED or COMPLETED, no FinalReport yet, ACKNOWLEDGED weekly reports ≥ `REQUIRED_WEEKS` (16), and `job.evaluation.status in ("SUBMITTED","APPROVED")`.
- Approve → FinalReport ACKNOWLEDGED + `reviewed_at`; job APPROVED → COMPLETED, in one `transaction.atomic`. Jobs already COMPLETED stay COMPLETED. Reject requires a non-blank reason; both actions only when PENDING. Resend only by the owner when REJECTED → same row, PENDING, `submitted_at=now`.
- `acknowledge_evaluation` no longer changes `JobApplication.status`.
- Teacher endpoints `@teacher_required` + `@require_POST` (modal: `@teacher_required`) and listed in `KNOWN_TEACHER_ENDPOINTS`; student URLs added to `NON_TEACHER_URL_NAMES` in `coopstack/test_permissions.py`. Student views subclass `StudentBaseView` and filter by `job_application__student__user=request.user` (others → 404).
- No new item in the student bottom nav. Student pages usable at 360/390 px (buttons ≥ 44 px, no horizontal scroll). No email, no export.
- Tests: `SupervisionTestCase` + factories; run `python manage.py test --noinput`. Commits authored `Claude <noreply@anthropic.com>`; check `git branch --show-current` == `feature/final-report` before committing on the user's machine; never commit `.gitignore`.

## Review Focus

1. Student with 16 weekly reports where some are PENDING/REJECTED, or evaluation still DRAFT → not eligible, checklist shows what is missing (Task 1 `test_requirements_*`, Task 2 `test_page_shows_missing_items`).
2. `has_welfare=True` with blank detail → form error; `has_welfare=False` with detail → saved, detail ignored or kept (decide: cleared to "") (Task 1 `test_form_welfare_detail_required_when_yes`, `test_form_clears_detail_when_no`).
3. Double submit / POST when a report already exists, or POST while not eligible → no second row, no 500 (Task 2 `test_post_twice_one_row`, `test_post_not_eligible_refused`).
4. Teacher approves a final report of a job that is already COMPLETED (legacy) → stays COMPLETED, no error; approving twice → nothing changes (Task 3 `test_approve_legacy_completed`, `test_cannot_review_non_pending`).
5. Teacher approving the company evaluation no longer completes the internship; the existing test that expected COMPLETED is updated (Task 3 `test_eval_ack_does_not_complete`).

---

### Task 1: Model, form and eligibility rules

**Files:**
- Modify: `app/coopstack/models.py` (add `FinalReport`), migration `0015_finalreport` (`makemigrations coopstack -n finalreport`), `app/coopstack/admin.py` (register, list_display student/status)
- Create: `app/coopstack/final_report.py`, `app/coopstack/test_final_report.py`
- Modify: `app/coopstack/forms.py` (`FinalReportForm`)

**Interfaces:**
- `FinalReport` per Global Constraints; `__str__` → "รายงานสรุป <firstname>".
- `final_report.requirements(job) -> list[tuple[str, bool]]` — exactly two items, in order: `(f"รายงานรายสัปดาห์รับรองแล้ว {n}/{REQUIRED_WEEKS}", n >= REQUIRED_WEEKS)`, `("สถานประกอบการส่งแบบประเมินแล้ว", submitted)`; for an unsubmitted evaluation the label is `"สถานประกอบการยังไม่ส่งแบบประเมิน"`.
- `final_report.can_submit(job) -> bool` — eligibility rule in Global Constraints.
- `FinalReportForm(ModelForm)`: the 8 student fields, Thai labels, `has_welfare` as RadioSelect `[(True,"มี"),(False,"ไม่มี")]` (TypedChoiceField coerce to bool, required), textareas `textarea textarea-bordered w-full h-28`; `clean()` → error on `welfare_detail` "กรุณาระบุรายละเอียดสวัสดิการ" when yes and blank; clears it when no.

- [ ] **Step 1: Write failing tests** (`FinalReportRuleTests`, `FinalReportFormTests`): helper builds a job with N ACKNOWLEDGED weekly reports and an Evaluation with a given status.
  - `test_requirements_ok`: 16 ACKNOWLEDGED + SUBMITTED → both True, `can_submit` True; APPROVED evaluation also True.
  - `test_requirements_counts_only_acknowledged`: 14 ACKNOWLEDGED + 1 PENDING + 1 REJECTED → first item `("รายงานรายสัปดาห์รับรองแล้ว 14/16", False)`, `can_submit` False.
  - `test_requirements_evaluation_missing_or_draft`: no Evaluation / DRAFT → second item `("สถานประกอบการยังไม่ส่งแบบประเมิน", False)`.
  - `test_cannot_submit_twice`: eligible job with an existing FinalReport → False.
  - `test_cannot_submit_pending_job`: job status PENDING → False.
  - `test_form_valid`, `test_form_welfare_detail_required_when_yes`, `test_form_clears_detail_when_no`, `test_form_requires_all_six_texts` (blank `mentor_opinion` → error).
- [ ] **Step 2: Run** `python manage.py test coopstack.test_final_report --noinput` → FAIL (ImportError).
- [ ] **Step 3: Implement** per Interfaces.
- [ ] **Step 4: Run** → OK; `makemigrations --check --dry-run` → "No changes detected".
- [ ] **Step 5: Commit** `feat(final-report): model, form and eligibility rules`.

### Task 2: Student page

**Files:**
- Create: `app/coopstack/views_final_report.py` (`StudentFinalReportView(StudentBaseView)` get/post, `StudentFinalReportResubmitView(StudentBaseView)` get/post), `app/templates/student/final_report.html`
- Modify: `app/coopstack/urls.py` (`student/final-report/` name `student-final-report`; `student/final-report/resubmit/` name `student-final-report-resubmit`), `app/templates/student/dashboard.html` (card linking to the page with the current state), `app/templates/student/report_list.html` (link at the bottom), `app/coopstack/views.py` `StudentDashboardView` (context `final_report`, status text in step 3: "รอส่งรายงานสรุป" / "รายงานสรุปรอตรวจ" / "รายงานสรุปไม่ผ่าน กรุณาแก้ไข"), `app/coopstack/test_permissions.py` (`NON_TEACHER_URL_NAMES`)
- Test: `app/coopstack/test_final_report.py`

**Interfaces:**
- Job lookup: latest `JobApplication` of the student with status APPROVED/COMPLETED (same as the weekly report page); none → redirect to `student-dashboard` with the existing warning style.
- Page states: no report & not eligible → checklist from `requirements(job)` (✓/✗), `id="final-report-checklist"`; eligible → form `id="final-report-form"` (POST to the same URL, full page, `hx-boost` not needed); report exists → read-only view `id="final-report-view"` with status badge (reuse colors of `student/partials/report_status_badge.html` semantics) and teacher comment; REJECTED → red box with reason + button to `student-final-report-resubmit`.
- POST: `can_submit(job)` and form valid → create PENDING, `submitted_at=now`, success message, redirect to the page; not eligible → error message "ยังส่งรายงานสรุปไม่ได้", no row; invalid → re-render with errors.
- Resubmit: GET form prefilled (only when own report is REJECTED, else 404); POST → same row PENDING, `submitted_at=now`, comment kept, redirect.
- Welfare detail field hidden unless "มี" is chosen (small inline script toggling `hidden`; field stays in the DOM so errors show).

- [ ] **Step 1: Write failing tests** (`StudentFinalReportPageTests`):
  - `test_page_shows_missing_items`: 10 ACKNOWLEDGED, no evaluation → `final-report-checklist` with "10/16" and "ยังไม่ส่งแบบประเมิน"; no `final-report-form`.
  - `test_eligible_shows_form`: eligible → `final-report-form` and all 8 Thai labels.
  - `test_post_creates_pending`: eligible, valid POST → one FinalReport PENDING, `submitted_at` set, redirect.
  - `test_post_twice_one_row`: second POST → still one row.
  - `test_post_not_eligible_refused`: not eligible POST → zero rows.
  - `test_view_after_submit`: page shows `final-report-view`, "รอตรวจ".
  - `test_rejected_shows_reason_and_resubmit`: REJECTED with reason → reason and `reverse("student-final-report-resubmit")` in page.
  - `test_resubmit_updates_same_row`: POST new text → same pk, PENDING, `submitted_at` later, comment kept.
  - `test_resubmit_404_unless_rejected`: PENDING/ACKNOWLEDGED/none → 404.
  - `test_other_students_report_not_shown`: student B's report never appears for A.
  - `test_dashboard_card_and_status_text`: dashboard contains `reverse("student-final-report")`; with PENDING report, status text "รายงานสรุปรอตรวจ".
- [ ] **Step 2: Run** `python manage.py test coopstack.test_final_report --noinput` → new tests FAIL.
- [ ] **Step 3: Implement** per Interfaces.
- [ ] **Step 4: Run** `python manage.py test coopstack --noinput` → OK.
- [ ] **Step 5: Commit** `feat(final-report): student page to send, view and resend the final report`.

### Task 3: Teacher review page and completion rule

**Files:**
- Modify: `app/coopstack/views_final_report.py` (`FINAL_REPORT_TABS`, `get_final_report_context(request)`, `TeacherVerifyFinalReportView(TeacherBaseView)`, `get_final_report_modal`, `acknowledge_final_report`, `reject_final_report`), `app/coopstack/urls.py` (`teacher/verify-final-report/` `teacher-verify-final-report`; `htmx/final-report/modal/<int:pk>/` `get-final-report-modal`; `htmx/final-report/acknowledge/<int:pk>/` `acknowledge-final-report`; `htmx/final-report/reject/<int:pk>/` `reject-final-report`), `app/coopstack/views.py` (`acknowledge_evaluation`: remove the job→COMPLETED lines; `get_student_detail_modal` adds `final_report` to context), `app/templates/teacher/partials/student_detail_modal.html` (final report status line), `app/templates/base_teacher.html` (sidebar item "ตรวจรายงานสรุป" after "ตรวจรายงาน"), `app/coopstack/test_permissions.py` (`KNOWN_TEACHER_ENDPOINTS` += the three htmx names), `app/coopstack/test_teacher_pages.py` (`test_acknowledge_sets_completed_and_keeps_tab` → expects job status unchanged APPROVED; rename `test_acknowledge_eval_keeps_tab`)
- Create: `app/templates/teacher/verify_final_report.html`, `app/templates/teacher/partials/final_report_list.html`, `app/templates/teacher/partials/final_report_modal.html`
- Test: `app/coopstack/test_final_report.py`, and add `"/teacher/verify-final-report/"` to `TEACHER_PAGES` and `TABBED_TEACHER_PAGES` in `app/scripts/ui_mobile_check.py`

**Interfaces:**
- Listing: `listing.build_list(params, qs, FINAL_REPORT_TABS, reverse('teacher-verify-final-report'), '#final-report-list-container')`; qs `FinalReport.objects.select_related('job_application__student', 'job_application__company')`; search `student_search_q('job_application__student__', q) | Q(job_application__company__name__icontains=q)`; year filter `job_application__academic_year`. Tabs: `pending` รอตรวจ (`submitted_at`, `pk`) · `acknowledged` รับรองแล้ว · `rejected` ไม่รับรอง (รอนักศึกษาแก้) · `all` ทั้งหมด (others `-submitted_at`, `-pk`). Page and partial follow `teacher/verify_report.html` / `teacher/partials/report_list.html` (list state, tabs, per-page, pagination, toast).
- Modal: 8 answers; PENDING → textarea `teacher_comment` + buttons "รับรอง" (`hx-post` acknowledge) / "ไม่รับรอง" (`hx-post` reject, empty reason blocked with `hx-on:htmx:confirm` like the weekly report modal), both `hx-target="#final-report-list-container" hx-include="#list-state"`; shows a previous reason as "เหตุผลที่เคยไม่รับรอง"; REJECTED/ACKNOWLEDGED → read-only box.
- `acknowledge_final_report`: PENDING only; atomic: report ACKNOWLEDGED, `teacher_comment` = posted text (stripped), `reviewed_at=now`; job APPROVED → COMPLETED; success toast "รับรองรายงานสรุปของ … แล้ว — การฝึกสหกิจเสร็จสมบูรณ์"; returns the list partial.
- `reject_final_report`: PENDING only and reason required (else error toast, unchanged); REJECTED + reason + `reviewed_at`.

- [ ] **Step 1: Write failing tests** (`TeacherFinalReportTests`):
  - `test_list_tabs`: one of each status → `tab_counts == {"pending":1,"acknowledged":1,"rejected":1,"all":3}`.
  - `test_search_by_student_code` → only that row.
  - `test_approve_completes_internship`: PENDING, job APPROVED → report ACKNOWLEDGED, `reviewed_at` set, job COMPLETED.
  - `test_approve_legacy_completed`: job already COMPLETED → stays COMPLETED, report ACKNOWLEDGED.
  - `test_reject_requires_reason` / `test_reject_with_reason` (job stays APPROVED).
  - `test_cannot_review_non_pending`: REJECTED → acknowledge/reject POST → unchanged.
  - `test_modal_buttons_only_when_pending`.
  - `test_eval_ack_does_not_complete`: `acknowledge-evaluation` on a SUBMITTED evaluation → evaluation APPROVED, job stays APPROVED.
  - `test_student_detail_modal_shows_final_report_status`.
  - `test_sidebar_link`: teacher dashboard contains `reverse("teacher-verify-final-report")`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** per Interfaces; update `test_teacher_pages.py` as listed.
- [ ] **Step 4: Run** `python manage.py test coopstack --noinput` → OK.
- [ ] **Step 5: Commit** `feat(final-report): teacher review page; internship completes on final report approval`.

### Task 4: Whole-suite and browser verification

- [ ] **Step 1:** `python manage.py migrate` on the dev DB; `python manage.py test --noinput` → all OK.
- [ ] **Step 2:** `python scripts/ui_mobile_check.py ... --cdn-dir /tmp/cdn` → OK (includes the new teacher page).
- [ ] **Step 3:** Browser: make stu1 eligible (16 ACKNOWLEDGED + SUBMITTED evaluation) → at 390 px the checklist/form works, welfare detail toggles, submit → teacher rejects with reason → student resends → teacher approves → student dashboard shows "เสร็จสิ้นการฝึกงาน"; also a non-eligible student sees the checklist. No JS errors, no 4xx/5xx except intended.
- [ ] **Step 4:** Commit any fixes; final review.
