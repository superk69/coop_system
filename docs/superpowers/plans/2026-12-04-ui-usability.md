# UI Usability (Student Mobile + Teacher Overview) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the student pages easy to use on a phone, and give teachers a dense, fast overview table with every student's progress.

**Architecture:**
- **Student side:** template-level mobile-first rework, plus a bottom nav partial in `base.html`.
- **Teacher side:** a new query module, `coopstack/overview.py`, builds one row of data per student using a fixed number of queries. `TeacherDashboardView` uses it.
- **Shared value:** the week count `REQUIRED_WEEKS = 16` lives in `coopstack/constants.py`.
- **Not changed:** no URL changes, no model changes.

**Tech Stack:**
- Django 5.2
- HTMX 1.9
- Tailwind v4 browser build / DaisyUI 5 from CDN (unchanged)
- Django `TestCase`
- Playwright for the phone-size browser check

**Spec:** `docs/superpowers/specs/2026-12-04-ui-usability-design.md`

## Global Constraints

- **Language:** all UI text is Thai. Remove English labels on the pages touched, e.g. "Dashboard Student", "(Work Summary)", "View".
- **Phone width:** student pages must work at 360–430px. No horizontal scroll, and no text or status cut off.
- **Tap targets:** primary buttons and inputs are at least 44px tall (`min-h-11`).
- **Desktop:** student pages keep their current desktop layout (`lg:` and up). Cards replace tables only below `lg`.
- **Weeks:** the internship is **16 weeks**. Every place that shows weeks uses `coopstack.constants.REQUIRED_WEEKS`. The training target is `REQUIRED_TRAINING_HOURS = 30`.
- **No breaking changes:** no URL names change, and no context names used by other templates or HTMX endpoints change.
- **Out of scope:** company pages and teacher pages other than `teacher/dashboard/` (except the 16-week constant in the detail modal).
- **Tests:** run them with `python manage.py test` from `app/`, against PostgreSQL.
- **Git:** commits are authored by `Claude <noreply@anthropic.com>` (repo-local config).

## Review Focus

1. **Student with no approved application taps "รายงาน" in the bottom nav.** Expected: redirect to the dashboard with the existing warning, not an error. Tested in Task 4: `test_report_page_without_job_redirects_with_message`.
2. **Teacher sends `per_page=abc`, `per_page=1000` or `status=bogus`.** Expected: the page falls back to 25 per page and to the "all" status, with no error. Tested in Task 7: `test_invalid_per_page_and_status_fall_back`.
3. **Very long Thai topic or company names at 360px.** Expected: the text wraps, and there is no horizontal overflow. Checked in Task 8 with a 120-character topic.
4. **Student whose newest application is REJECTED but who has an older COMPLETED one.** Expected: the row shows the COMPLETED application's company, reports and evaluation. Tested in Task 6: `test_display_job_prefers_approved_or_completed`.
5. **Training or report form submitted with errors on a phone.** Expected: the collapsed form opens and shows the errors. Tested in Tasks 3 and 4: `test_form_errors_render_form_open`.

---

### Task 1: Shared constants + dashboard report-count bug

**Files:**
- Create: `app/coopstack/constants.py`
- Modify:
  - `app/coopstack/views.py`: `StudentDashboardView.get` (context), `StudentWeeklyReportView.get` (context), `get_student_detail_modal` (`REQUIRED_WEEKS`)
  - `app/templates/student/dashboard.html` (lines ~165-180)
  - `app/templates/student/report_list.html` (lines ~45-60)
  - `app/templates/teacher/partials/student_detail_modal.html` (line ~101)
- Test: `app/coopstack/test_ui_constants.py`

**Interfaces — Produces:**
- `coopstack.constants.REQUIRED_WEEKS = 16` and `REQUIRED_TRAINING_HOURS = 30`.
- Context key `required_weeks` in the student dashboard, the report page and the teacher detail modal.
- The dashboard context keeps the key `reports_count`. The template reads `reports_count`; that mismatch with `report_count` was the bug.

- [ ] **Step 1: Write the failing tests.** Use `supervision.tests.base.SupervisionTestCase` and `supervision.tests.factories`.
  - `test_dashboard_shows_submitted_report_count`: a student with an APPROVED job and 4 `WeeklyReport`s. The dashboard response contains `4` inside the element `id="dashboard-report-count"`, and `/ 16`.
  - `test_report_page_shows_16_weeks`: the report page contains `/ 16`.
  - `test_teacher_detail_modal_uses_16_weeks`: the teacher GETs `get-student-detail-modal`; the response contains `/ 16`.
- [ ] **Step 2: Run and see them fail.** Run `python manage.py test coopstack.test_ui_constants`. Expected: FAIL; the dashboard count is missing because the template reads `report_count`.
- [ ] **Step 3: Implement.**
  - Add the constants.
  - Pass `required_weeks` in all three views.
  - The dashboard template uses `{{ reports_count }}` in `id="dashboard-report-count"`.
  - Progress-bar widths use `{% widthratio reports_count required_weeks 100 %}`; drop `mul:6.25`.
  - Replace the hard-coded `16` in the report page and the modal with `required_weeks`.
- [ ] **Step 4: Run** the task's tests and the full `python manage.py test`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -m "fix(student): dashboard report count; single 16-week constant"`

---

### Task 2: Student bottom navigation

**Files:**
- Create: `app/templates/partials/student_bottom_nav.html`
- Modify: `app/templates/base.html`
- Test: `app/coopstack/test_student_mobile.py` (shared by Tasks 2–5)

**Interfaces — Produces:**
- Element `<nav id="student-bottom-nav" class="... lg:hidden fixed bottom-0 inset-x-0 ...">` containing exactly 5 links, in this order:

  | Label | URL name |
  |---|---|
  | หน้าแรก | `student-dashboard` |
  | อบรม | `student-training` |
  | สมัครงาน | `student-job` |
  | รายงาน | `student-report` |
  | นิเทศ | `supervision:student` |

- The current page's link has `aria-current="page"`. It is matched on `request.resolver_match.view_name`; every `supervision:*` view counts as นิเทศ.
- The main content gets bottom padding below `lg` (`pb-24 lg:pb-0`) so the nav never covers content.
- Each link is at least 44px tall and shows an icon plus a Thai label.

- [ ] **Step 1: Write the failing tests:**
  - `test_bottom_nav_has_five_links_in_order`: parse the hrefs inside `#student-bottom-nav` from the dashboard response with a regex; they equal `[reverse(n) for n in NAV]`.
  - `test_bottom_nav_marks_current_page`: on `student-training`, exactly one `aria-current="page"` is inside the nav, and it is on the training link.
  - `test_bottom_nav_marks_supervision`: on `supervision:student`, the นิเทศ link is current.
- [ ] **Step 2: Run and see them fail.** Run `python manage.py test coopstack.test_student_mobile`. Expected: FAIL (no nav).
- [ ] **Step 3: Implement** the partial and include it in `base.html`, just before `</body>`.
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(student): bottom navigation on mobile"`

---

### Task 3: Training page — status first, cards on mobile, collapsible form

**Files:**
- Modify: `app/templates/student/training.html`, `app/coopstack/views.py` (`StudentTrainingView.post` error path)
- Test: `app/coopstack/test_student_mobile.py`

**Interfaces — Produces:**
- Page order below `lg`: summary card (hours `x / 30`) → history → add form.
- History has two renderings:
  - Below `lg`: `<ul id="training-cards" class="lg:hidden">`, one `<li>` per record, showing the full topic, the date, hours (`get_hours / hours`) and a status badge with `record.get_status_display`.
  - `lg` and up: the existing table, wrapped in `hidden lg:block`.
- The form sits in `<details id="training-form">`, with summary text "+ เพิ่มรายการอบรม". On `lg` the form body is always shown, whether or not the details is open: a small CSS rule in the template, the implementer's choice. It is rendered with the `open` attribute when `form.errors`.
- `StudentTrainingView.post`, error path: compute `total_hours` with `get_hours`, the same as GET. The current code sums `hours`, which shows the wrong total after a failed submit.

- [ ] **Step 1: Write the failing tests:**
  - `test_training_cards_show_full_topic_and_status`: 2 records, one APPROVED and one REJECTED, with a 120-character topic. `#training-cards` contains the full topic and the Thai status labels "อนุมัติแล้ว"-style text from `get_status_display` for both.
  - `test_training_form_collapsed_by_default`: the response has `id="training-form"` without `open`.
  - `test_form_errors_render_form_open`: POST with an empty topic; the response has `<details id="training-form"` with `open`.
  - `test_training_error_path_total_uses_granted_hours`: an APPROVED record with `hours=10, get_hours=6`, then an invalid POST; the context `total_hours == 6`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(student): mobile-first training page"`

---

### Task 4: Weekly report page — history as cards, week number, collapsible form

**Files:**
- Modify: `app/templates/student/report_list.html`
- Test: `app/coopstack/test_student_mobile.py`

**Interfaces — Produces:**
- Page order below `lg`: progress (`x / 16`) → history → form.
- History below `lg`: `<ul id="report-cards" class="lg:hidden">`. Each card shows "สัปดาห์ที่ {{ report.week_number }}", the work summary truncated to 80 characters, a status badge (`get_status_display`), and a button "ดูรายละเอียด" (`min-h-11`, same `hx-get` as today).
- `lg` and up: the existing table inside `hidden lg:block`.
- The form sits in `<details id="report-form">`. Its summary reads "+ ส่งรายงานสัปดาห์ที่ {{ next_week_number }}". It is always visible on `lg`, and has `open` on errors.
- Field labels become Thai only (drop "(Work Summary)" etc.).

- [ ] **Step 1: Write the failing tests:**
  - `test_report_cards_show_week_number_and_detail_button`: 3 reports. `#report-cards` contains "สัปดาห์ที่ 1", "สัปดาห์ที่ 3" and 3 occurrences of "ดูรายละเอียด".
  - `test_report_labels_thai_only`: the response does not contain "Work Summary" or ">View<".
  - `test_report_page_without_job_redirects_with_message`: a student with no approved job is redirected to `student-dashboard`, and the message contains "ต้องได้รับการอนุมัติ".
  - `test_report_form_summary_shows_next_week`: with 3 reports, the response contains "ส่งรายงานสัปดาห์ที่ 4".
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(student): mobile-first weekly report page"`

---

### Task 5: Dashboard heading and stepper, job page, supervision page polish

**Files:**
- Modify:
  - `app/templates/student/dashboard.html`
  - `app/templates/student/job_application.html`
  - `app/supervision/templates/supervision/student.html`
- Test: `app/coopstack/test_student_mobile.py`

**Interfaces — Produces:**
- **Dashboard heading:** "ภาพรวมของฉัน", replacing "Dashboard Student".
- **Stepper:** `steps steps-vertical sm:steps-horizontal`, with step labels on one line each.
- **Job page:** any `<table>` gets the same treatment as Task 3 (cards below `lg`, the table at `lg`+). Primary buttons are `min-h-11`. English labels become Thai.
- **Supervision student page:** checkbox and radio rows are `min-h-11`. Nothing else changes.

- [ ] **Step 1: Write the failing tests:**
  - `test_dashboard_heading_thai`: contains "ภาพรวมของฉัน" and not "Dashboard Student".
  - `test_dashboard_stepper_vertical_on_mobile`: contains `steps-vertical`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(student): Thai dashboard heading, mobile stepper, job/supervision polish"`

---

### Task 6: Teacher overview data (`coopstack/overview.py`)

**Files:**
- Create: `app/coopstack/overview.py`
- Test: `app/coopstack/test_teacher_overview.py`

**Interfaces:**
- **Consumes:** `REQUIRED_WEEKS` and `REQUIRED_TRAINING_HOURS` (Task 1). Models `SupervisionAppointment` and `AppointmentStatus` from the `supervision` app.
- **Produces:**
  - `STATUS_FILTERS`: list of `(key, thai_label)`:

    | Key | Label | Matches |
    |---|---|---|
    | `all` | ทั้งหมด | everyone |
    | `none` | ยังไม่สมัคร | no application |
    | `pending` | รออนุมัติ | display job PENDING |
    | `rejected` | ไม่อนุมัติ/ยกเลิก | display job REJECTED or CANCELLED |
    | `active` | กำลังฝึก | display job APPROVED |
    | `done` | เสร็จสิ้น | display job COMPLETED |

  - `annotate_display_job(students_qs) -> QuerySet[Student]`: adds `display_job_id` and `display_status` through `Subquery`/`Coalesce`. The display job is the latest by `-created_at` with status APPROVED or COMPLETED; if there is none, the latest application of any status. Both annotations are NULL when the student has no applications.
  - `filter_by_status(qs, key) -> QuerySet`: filters on `display_status` per the table above. An unknown key behaves like `all`.
  - `@dataclass OverviewRow` with these fields:

    | Field | Type | Meaning |
    |---|---|---|
    | `student` | `Student` | |
    | `job` | `JobApplication \| None` | the display job |
    | `status_key` | `str` | one of the filter keys except `all` |
    | `status_label` | `str` | Thai label |
    | `company_name` | `str` | `""` if no job |
    | `training_hours` | `int` | sum of `get_hours` of APPROVED records |
    | `reports_sent` | `int` | |
    | `reports_pending` | `int` | count with status PENDING |
    | `supervision_label` | `str` | |
    | `supervision_online` | `bool` | |
    | `evaluation_label` | `str` | |
    | `evaluation_score` | `int \| None` | |
    | `evaluation_approved` | `bool` | |

  - `build_rows(students: Sequence[Student]) -> list[OverviewRow]`: students must come from `annotate_display_job`. It uses a constant number of queries, whatever the page size.
- **Supervision cell:**
  - Any DONE appointment for the display job → "นิเทศแล้ว".
  - Otherwise, the earliest SCHEDULED appointment → its date in Thai short form (`supervision.thaidate.thai_date(d, weekday=False)`), with `supervision_online` set from its mode.
  - Otherwise, status `active` → "ยังไม่นัด".
  - Otherwise → "—".
  - CANCELLED appointments are ignored.
- **Evaluation cell:**
  - SUBMITTED or APPROVED → `evaluation_score = total_score` and `evaluation_label = str(score)`; `evaluation_approved` is true for APPROVED.
  - DRAFT → "กำลังประเมิน".
  - Status `active`/`done` with no evaluation → "ยังไม่ประเมิน".
  - Otherwise → "—".

- [ ] **Step 1: Write the failing tests:**
  - `test_display_job_prefers_approved_or_completed`: an older COMPLETED job at company "Old", then a newer REJECTED job at "New". The row has `status_key == "done"` and `company_name == "Old"`.
  - `test_status_buckets_and_filter`: one student per state (none, PENDING, REJECTED, CANCELLED, APPROVED, COMPLETED). Each `filter_by_status` key returns exactly the expected codes, `rejected` returns 2, and `bogus` returns all 6.
  - `test_reports_sent_and_pending`: 5 reports, 2 PENDING → `reports_sent == 5`, `reports_pending == 2`.
  - `test_training_hours_sum_granted_only`: APPROVED `get_hours` of 10 and 6, plus a PENDING record with 8 → `16`.
  - `test_supervision_cell_states`:
    - DONE → "นิเทศแล้ว"
    - SCHEDULED online → the Thai date, with `supervision_online` True
    - active with no appointment → "ยังไม่นัด"
    - a CANCELLED-only appointment on an active job → "ยังไม่นัด"
    - no job → "—"
  - `test_evaluation_cell_states`:
    - APPROVED with score 70 → `"70"` and approved True
    - SUBMITTED → score shown, approved False
    - DRAFT → "กำลังประเมิน"
    - active with no evaluation → "ยังไม่ประเมิน"
    - pending → "—"
  - `test_build_rows_query_count_constant`: build rows for 5 students, then for 30 (all active, with reports, appointments and evaluations). Use `CaptureQueriesContext`; both counts are equal.
- [ ] **Step 2: Run and see them fail.** Run `python manage.py test coopstack.test_teacher_overview`. Expected: ImportError.
- [ ] **Step 3: Implement.** Approach: `build_rows` makes one batched query per relation (jobs `in_bulk` with `company`; reports aggregated with `values('job_application').annotate(Count, Count(filter=PENDING))`; training aggregated per student; appointments and evaluations filtered by `job_application__in`) and assembles the rows in Python.
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): overview row builder with constant query count"`

---

### Task 7: Teacher overview view + table

**Files:**
- Modify:
  - `app/coopstack/views.py` (`TeacherDashboardView.get`)
  - `app/templates/teacher/teacher_dashboard.html` (filter form)
  - `app/templates/teacher/partials/student_results.html` (table + pagination)
- Test: `app/coopstack/test_teacher_overview.py`

**Interfaces:**
- **Consumes:** `annotate_display_job`, `filter_by_status`, `build_rows`, `STATUS_FILTERS` (Task 6).
- **Produces:**
  - Query params: `q`, `year` (both unchanged), `status` (from `STATUS_FILTERS`, default `all`), `per_page` (one of `25`, `50`, `100`, default 25; anything else becomes 25), `page`.
  - Context: `rows` (`list[OverviewRow]` for the page), `page_obj`, `status_filters`, `status`, `per_page`, `per_page_options = [25, 50, 100]`, `querystring` (the current params without `page`, url-encoded), and the existing `search_query`, `year_filter`, `total_count`, `coop_count`, `finished_count`, `academic_year`, `required_weeks`.
  - Filter form: new `<select name="status">` and `<select name="per_page">`, both in the existing `hx-get` form.
  - Every pagination link is `?page=N&{{ querystring }}`.
- **Table columns, in order:** รหัส · ชื่อ-สกุล (with a status badge underneath) · บริษัท · อบรม (`x/30`, ✓ when ≥ 30) · รายงาน (`ส่ง x/16`, a progress bar, and badge "รอตรวจ n" when `n > 0`) · นิเทศ · ประเมิน (score, ✓ when approved) · ดูข้อมูล button.
- The whole `<tr>` also has the same `hx-get` to `get-student-detail-modal`, with `class="cursor-pointer"`.
- Below `lg` the table scrolls horizontally inside `overflow-x-auto`.

- [ ] **Step 1: Write the failing tests:**
  - `test_default_25_per_page`: 30 students → 25 rows in `context["rows"]`.
  - `test_per_page_100`: `per_page=100` → 30 rows.
  - `test_invalid_per_page_and_status_fall_back`: `per_page=abc&status=bogus` → 25 rows, `context["status"] == "all"`.
  - `test_status_filter_active`: 2 active and 3 pending students; `status=active` returns 2 rows.
  - `test_pagination_links_keep_filters`: `status=active&per_page=25&q=66` with 30 active students; the response contains `page=2&` followed by a querystring containing `status=active` and `per_page=25`.
  - `test_table_shows_columns`: an active student with 3 reports (1 pending) → the response contains "ส่ง 3/16", "รอตรวจ 1", and the company name.
  - `test_htmx_request_returns_partial`: with the `HX-Request` header, the template used is `teacher/partials/student_results.html`.
  - `test_query_count_independent_of_page_size`: `per_page=25` vs `per_page=100` on 30 students; the query counts are equal.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.** Replace the per-row loop in `TeacherDashboardView` with `annotate_display_job` → `filter_by_status` → `Paginator(qs, per_page)` → `build_rows(page_obj.object_list)`. Keep the existing `q` and `year` filters and the stats cards.
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): overview table with progress columns, 25/50/100 per page, status filter"`

---

### Task 8: Phone-size browser check + final verification

**Files:**
- Create: `app/scripts/ui_mobile_check.py`

**Interfaces — Produces:**
- `python scripts/ui_mobile_check.py --base http://127.0.0.1:8000 --student <user> --teacher <user> --password <pw> [--cdn-dir DIR]` exits 0 or 1. `--cdn-dir` serves the CDN files from local npm packages for offline machines.
- It opens every student page at 360×740 and 390×844, and the teacher dashboard at 1280×800, using Playwright. It fails if any of these happens:
  - `document.documentElement.scrollWidth > viewport width` on a student page
  - any `pageerror`
  - any visible `.btn` inside `main` or `#student-bottom-nav` shorter than 44px on student pages
  - `#student-bottom-nav` not visible at phone width
- It saves screenshots to `--out` (default `/tmp/ui_check`).

- [ ] **Step 1:** Seed data:
  - a student with 3 training records, one with a 120-character topic
  - 5 reports
  - an approved job at a company with a 100-character name
  - 30 students for the teacher table
- [ ] **Step 2:** Run the script. Expected: exit 0. Read the screenshots for the dashboard, training, report and teacher pages.
- [ ] **Step 3:** Fix any failure through a test where the cause is in a view; layout-only fixes are verified by rerunning the script. Then commit.
- [ ] **Step 4:** Run `python manage.py test` and `python manage.py makemigrations --check --dry-run`. Expected: all pass, and "No changes detected".
- [ ] **Step 5: Commit.** `git commit -m "chore(ui): phone-size browser check script"`
