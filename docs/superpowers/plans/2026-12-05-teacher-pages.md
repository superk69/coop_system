# Teacher Pages Consistency Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every teacher list page — the four review pages, news, companies, evaluator accounts, and the dashboard — uses the same table, status tabs with counts, 25/50/100 per page, and filters that persist across paging and actions.

**Architecture:**
- `coopstack/listing.py` holds the shared list logic: tabs, per-page, pagination, tab counts, and the querystring and state needed to keep filters.
- Four shared partials in `templates/partials/list/` render that state: `tabs.html`, `per_page.html`, `pagination.html`, and `state.html`, a hidden `#list-state` form.
- Each page's context function feeds its own queryset and tab definitions to `listing.build_list(...)`. Its template writes only the columns and row buttons.
- Action endpoints (approve, reject, acknowledge, delete, save) re-render the list from the same state. The modals and buttons send that state along with `hx-include="#list-state"`.

**Tech Stack:**
- Django 5.2
- HTMX 1.9
- Tailwind v4 / DaisyUI 5 from CDN
- Django `TestCase` on PostgreSQL
- Playwright for the browser check

**Spec:** `docs/superpowers/specs/2026-12-05-teacher-pages-design.md`

## Global Constraints

- Thai UI text only.
- Per-page options are exactly `[25, 50, 100]`, default `25`. Any other value falls back to 25.
- The tab parameter is named `status` on every page. An unknown value falls back to the page's first tab.
- **Default tab and sort order:**
  - The first tab is the "needs action" tab and is the default.
  - The needs-action tab sorts oldest first.
  - All other tabs, and "ทั้งหมด", sort newest first.
- **Tab counts:** each count is the number of rows in that tab after search and other filters, without the tab's own filter.
- **Student name:** shown as `{{ student.firstname }} {{ student.lastname }}` plus `student_code`. Search matches `Student.firstname`, `Student.lastname` and `student_code`, never `User.first_name`/`User.last_name` only.
- **Evaluation score:** shown as `x/75`. Add the constant `EVALUATION_MAX_SCORE = 75` to `coopstack/constants.py`.
- **Existing behaviour that must keep working:**
  - acknowledging an evaluation still sets the application to COMPLETED
  - all approve, reject, acknowledge, comment, account and news actions keep working
- **No changes to:** URL names, models, the supervision app, or the student and company pages. No new dependencies.
- **Git and tests:** commits are authored by `Claude <noreply@anthropic.com>`. The test command is `python manage.py test --noinput` from `app/`.

## Review Focus

1. **Acting on the only item on the last page.** Expected: the list re-renders on the new last page with the same tab and filters. Tested in Task 3, `test_approve_last_item_on_last_page_keeps_tab_and_falls_back_a_page`.
2. **Approving from the pending tab.** Expected: the item leaves the tab, the counts update, and the response shows the pending tab, not "ทั้งหมด". Tested in Tasks 3 and 4, `test_approve_keeps_tab_and_updates_counts`.
3. **Clicking a "not started" evaluation row.** Expected: the detail modal opens without error. Tested in Task 6, `test_not_started_row_opens_modal`.
4. **Searching a Thai name when the `User` first/last name is blank.** Expected: the student is still found. Tested in Tasks 2 and 3, `test_search_matches_student_name`.
5. **Deleting an announcement or account while searching on page 2.** Expected: the search and page are kept. Tested in Task 8, `test_delete_keeps_search_and_page`.

---

### Task 1: Shared listing helper + partials

**Files:**
- Create:
  - `app/coopstack/listing.py`
  - `app/templates/partials/list/tabs.html`
  - `app/templates/partials/list/per_page.html`
  - `app/templates/partials/list/pagination.html`
  - `app/templates/partials/list/state.html`
- Modify: `app/coopstack/constants.py` (add `EVALUATION_MAX_SCORE = 75` and `PER_PAGE_OPTIONS = [25, 50, 100]`)
- Test: `app/coopstack/test_listing.py`

**Interfaces — Produces:**

`Tab` is a dataclass with these fields:

| Field | Type | Meaning |
|---|---|---|
| `key` | `str` | |
| `label` | `str` | |
| `apply` | `Callable[[QuerySet], QuerySet]` | applies the tab's filter |
| `order` | `tuple[str, ...]` | sort order for this tab |

Functions in `coopstack/listing.py`:

- `list_params(request) -> QueryDict`
  - Starts from `request.GET`.
  - On POST, keys from `LIST_STATE_KEYS = ("q", "status", "per_page", "page", "year", "week")` present in `request.POST` override GET.
- `build_list(params: QueryDict, qs, tabs: list[Tab] | None, list_url: str, target: str) -> dict`. It returns a dict with these keys:

  | Key | Content |
  |---|---|
  | `tabs` | `[{"key", "label", "count", "active"}]`, or `[]` when `tabs` is None |
  | `status` | the active key, or `""` |
  | `page_obj` | out-of-range pages are clamped to the last page |
  | `rows` | `page_obj.object_list` |
  | `per_page` | |
  | `per_page_options` | |
  | `querystring` | URL-encoded params without `page` |
  | `tab_querystring` | without `page` and `status` |
  | `state` | dict of the effective `q`, `status`, `per_page`, `page`, `year`, `week` |
  | `list_url` | |
  | `target` | |

**Partials** (all read the dict above):

- `tabs.html`: DaisyUI `tabs tabs-box`. One `<a>` per tab:
  - `hx-get="{{ list_url }}?status=KEY&{{ tab_querystring }}" hx-target="{{ target }}"`
  - label plus a count badge
  - `aria-selected="true"` on the active tab
- `per_page.html`: `<select name="per_page">` for use inside a page's filter form.
- `pagination.html`: same look as the current dashboard footer ("แสดง a–b จาก n รายการ" plus join buttons), with links `{{ list_url }}?page=N&{{ querystring }}`.
- `state.html`: `<form id="list-state" class="hidden">` with hidden inputs for every `state` key. It must be rendered inside the swapped list partial, so it always reflects the current list.

- [ ] **Step 1: Write the failing tests.** In `test_listing.py`, use `TrainingRecord` rows built with the supervision factories plus `RequestFactory`.
  - `test_default_tab_and_per_page`: three tabs (pending/approved/all), 30 pending records → `status == "pending"`, `per_page == 25`, 25 rows.
  - `test_invalid_values_fall_back`: `status=bogus&per_page=7&page=abc` → first tab, 25, page 1.
  - `test_tab_counts_ignore_own_filter_but_respect_search`: 3 pending and 2 approved. With `q` matching 2 pending and 1 approved, the counts are pending 2, approved 1, all 3.
  - `test_order_per_tab`: the pending tab is oldest first, the all tab newest first.
  - `test_page_out_of_range_clamps_to_last`: `page=99` → the last page.
  - `test_querystrings`: `querystring` keeps `q`, `status`, `per_page` and drops `page`; `tab_querystring` also drops `status`.
  - `test_list_params_post_overrides_get`: a POST with `status=approved&page=2` and an empty GET → those values.
  - `test_partials_render`: render each partial with the dict → `#list-state` contains `name="status" value="pending"`, and tabs contain `aria-selected="true"` once.
- [ ] **Step 2: Run and see them fail.** Run `python manage.py test coopstack.test_listing --noinput`. Expected: ImportError.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): shared list helper and partials"`

---

### Task 2: Dashboard uses the shared listing

**Files:**
- Modify:
  - `app/coopstack/views.py` (`TeacherDashboardView`)
  - `app/templates/teacher/teacher_dashboard.html`
  - `app/templates/teacher/partials/student_results.html`
- Test: `app/coopstack/test_teacher_overview.py`

**Interfaces:**
- **Consumes:** `listing.build_list`, `listing.list_params`, `listing.Tab`, `overview.*`.
- **Produces:**
  - Dashboard tabs come from `overview.STATUS_FILTERS`, in that order. The first tab is "ทั้งหมด", kept as the dashboard default because the dashboard is an overview, not a queue.
  - `Tab.apply` uses `overview.filter_by_status`, and each tab's order is `("student_code",)`.
  - Rows are `overview.build_rows(page_obj.object_list)` and stay in context as `rows`.
  - The status `<select>` is replaced by `tabs.html`.
  - Search matches Student names (see Global Constraints).

- [ ] **Step 1: Write the failing tests.** Existing tests keep passing. Add:
  - `test_dashboard_renders_tabs_with_counts`: 2 active and 3 pending students → the tabs contain counts 5 (ทั้งหมด), 2 (กำลังฝึก) and 3 (รออนุมัติ).
  - `test_search_matches_student_name`: a student whose `User` has empty `first_name`/`last_name` and `Student.firstname="ณัฐวรรณ"`; `q=ณัฐ` → 1 row.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `coopstack.test_teacher_overview` and then the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "refactor(teacher): dashboard on shared listing; tabs; search by student name"`

---

### Task 3: Training review page

**Files:**
- Modify:
  - `app/coopstack/views.py` (`get_training_context`, `approve_training`, `reject_training`)
  - `app/templates/teacher/verify_train.html`
  - `app/templates/teacher/partials/training_list.html`
  - `app/templates/teacher/partials/verify_train_modal.html` and `verify_train_reject_modal.html` (add `hx-include="#list-state"` to their forms)
- Test: `app/coopstack/test_teacher_pages.py` (shared by Tasks 3–8)

**Interfaces:**
- **Consumes:** Task 1.
- **Produces:**
  - `get_training_context(request) -> dict`, which is `build_list(list_params(request), qs, TRAINING_TABS, reverse("teacher-verify-train"), "#training-list")` plus `search_query`.
  - `TRAINING_TABS`:

    | Key | Label | Statuses |
    |---|---|---|
    | `pending` | รอตรวจ | PENDING |
    | `approved` | ผ่าน | APPROVED |
    | `rejected` | ไม่ผ่าน | REJECTED |
    | `all` | ทั้งหมด | all |

  - Columns: วันที่อบรม · นักศึกษา (name + code) · หัวข้อ · ชม.ขอ/ได้ · หลักฐาน · สถานะ · ปุ่ม.
  - Pending rows have buttons "อนุมัติ" and "ปฏิเสธ" that open the existing modals, with `hx-trigger="click consume"`.
  - Clicking the row opens the approve modal for pending rows; other rows open nothing.

- [ ] **Step 1: Write the failing tests:**
  - `test_training_default_tab_pending_with_counts`
  - `test_search_matches_student_name`
  - `test_approve_keeps_tab_and_updates_counts`: POST `approve-training` with `status=pending&per_page=25&page=1` and `get_hours`. The response context has `status == "pending"`, and the pending count dropped by 1.
  - `test_approve_last_item_on_last_page_keeps_tab_and_falls_back_a_page`: 26 pending; POST approve on the 26th item with `page=2` → `page_obj.number == 1` and `status == "pending"`.
  - `test_reject_keeps_tab`
  - `test_training_list_query_count_constant`: 5 vs 30 rows with `CaptureQueriesContext` → equal counts.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): training review page on shared listing"`

---

### Task 4: Job application review page

**Files:**
- Modify:
  - `app/coopstack/views.py` (`get_job_verification_context`, `approve_job`, `reject_job`)
  - `app/templates/teacher/verify_job.html`
  - `app/templates/teacher/partials/job_list.html`
  - the approve and reject modal forms (`hx-include="#list-state"`)
- Test: `app/coopstack/test_teacher_pages.py`

**Interfaces — Produces:**
- `JOB_TABS`:

  | Key | Label | Statuses |
  |---|---|---|
  | `pending` | รออนุมัติ | PENDING |
  | `approved` | อนุมัติแล้ว | APPROVED, COMPLETED |
  | `rejected` | ไม่อนุมัติ/ยกเลิก | REJECTED, CANCELLED |
  | `all` | ทั้งหมด | all |

- The year filter is kept, using `year` as an exact match on `academic_year` when it is numeric.
- Columns: วันที่ยื่น · นักศึกษา · บริษัท/ตำแหน่ง · ช่วงฝึก · สถานะ · ปุ่ม.
- Buttons: "อนุมัติ" and "ปฏิเสธ" on pending rows. A row click opens `get-job-detail-modal`.

- [ ] **Step 1: Write the failing tests:**
  - `test_job_default_tab_and_tabs`
  - `test_job_year_filter_with_tab`
  - `test_approve_keeps_tab_and_updates_counts`, for jobs
  - `test_job_list_query_count_constant`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): job review page on shared listing"`

---

### Task 5: Weekly report review page

**Files:**
- Modify:
  - `app/coopstack/views.py` (`get_report_verification_context`, `acknowledge_report`)
  - `app/templates/teacher/verify_report.html`
  - `app/templates/teacher/partials/report_list.html`
  - `app/templates/teacher/partials/report_detail_modal.html` (`hx-include="#list-state"` on acknowledge)
- Test: `app/coopstack/test_teacher_pages.py`

**Interfaces — Produces:**
- `REPORT_TABS`:

  | Key | Label | Statuses |
  |---|---|---|
  | `pending` | รอตรวจ | PENDING |
  | `acknowledged` | ตรวจแล้ว | ACKNOWLEDGED |
  | `all` | ทั้งหมด | all |

- The `year` and `week` filters are kept.
- Columns: ส่งเมื่อ · นักศึกษา · บริษัท · สัปดาห์ · สรุปงาน (`work_summary|truncatechars:70`) · สถานะ · ปุ่ม "ตรวจ", which opens `get-report-detail-modal` and is also the row click.

- [ ] **Step 1: Write the failing tests:**
  - `test_report_default_tab_pending_oldest_first`
  - `test_report_summary_shows_text`: the response contains the start of `work_summary` and no `>~<`.
  - `test_acknowledge_keeps_tab_week_and_year`
  - `test_report_list_query_count_constant`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): report review page on shared listing"`

---

### Task 6: Evaluation review page (includes not-started)

**Files:**
- Modify:
  - `app/coopstack/views.py` (`get_evaluation_list_context`, `acknowledge_evaluation`)
  - `app/templates/teacher/verify_evaluation.html`
  - `app/templates/teacher/partials/evaluation_list.html`
  - `app/templates/teacher/partials/verify_evaluation_modal.html` (`hx-include="#list-state"`)
- Test: `app/coopstack/test_teacher_pages.py`

**Interfaces — Produces:**
- The base queryset is `JobApplication` with status APPROVED or COMPLETED, using `select_related("student", "company", "evaluation")`. It is no longer evaluations only.
- `EVAL_TABS`:

  | Key | Label | Matches |
  |---|---|---|
  | `submitted` | รอรับรอง | `evaluation__status="SUBMITTED"` |
  | `approved` | รับรองแล้ว | `evaluation__status="APPROVED"` |
  | `incomplete` | บริษัทยังประเมินไม่เสร็จ | `Q(evaluation__isnull=True) \| Q(evaluation__status="DRAFT")` |
  | `all` | ทั้งหมด | all |

- The year filter is kept.
- Columns: นักศึกษา · บริษัท/ตำแหน่ง · คะแนน · สถานะ · ปุ่ม.
  - Score: `x/75` for SUBMITTED and APPROVED; "ยังไม่เริ่มประเมิน" when there is no evaluation; "กำลังประเมิน" for DRAFT.
  - Button "รับรอง" on SUBMITTED rows opens `get-eval-detail-modal`, which is also the row click.
- `acknowledge_evaluation` still sets the job to COMPLETED.

- [ ] **Step 1: Write the failing tests:**
  - `test_eval_lists_not_started_in_incomplete_tab`
  - `test_eval_score_out_of_75`: the response contains "60/75".
  - `test_not_started_row_opens_modal`: GET `get-eval-detail-modal` for a job without an evaluation → 200.
  - `test_acknowledge_sets_completed_and_keeps_tab`
  - `test_eval_list_query_count_constant`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): evaluation review page incl. not-started evaluations"`

---

### Task 7: Company summary page

**Files:**
- Modify:
  - `app/coopstack/views.py` (`get_company_summary_context`, `save_company_comment`)
  - `app/templates/teacher/company_summary.html`
  - `app/templates/teacher/partials/company_summary_list.html`
  - `app/templates/teacher/partials/company_comment_modal.html` (`hx-include="#list-state"`)
- Test: `app/coopstack/test_teacher_pages.py`

**Interfaces — Produces:**
- The queryset is every `CompanyMaster` (including those with no students), ordered by name, with no tabs.
- Counts, years and positions come from `JobApplication.company`, statuses APPROVED/COMPLETED. Use one aggregate query for counts plus one `values` query for years and positions grouped in Python. There is no per-company query.
- Columns: บริษัท (name + `address|truncatechars:40`) · ปีที่รับ · ตำแหน่ง · นักศึกษา · ความเห็นอาจารย์ (`truncatechars:60`) · ปุ่ม "ความเห็น" (existing modal).

- [ ] **Step 1: Write the failing tests:**
  - `test_company_counts_use_fk_not_name_match`: companies "ABC" and "ABC Thailand", each with 1 approved job → each shows 1.
  - `test_company_without_students_listed`
  - `test_save_comment_keeps_search_and_page`
  - `test_company_list_query_count_constant`
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): company summary on shared listing; count by FK"`

---

### Task 8: Evaluator accounts + news pages

**Files:**
- Modify:
  - `app/coopstack/views.py`: `get_account_context`, `TeacherCompanyAccountView`, `save_account`, `delete_account`, `auto_generate_accounts`, `TeacherNewsView`, `delete_announcement`
  - `app/templates/teacher/company_account.html`
  - `app/templates/teacher/partials/company_account_list.html`
  - `app/templates/teacher/news.html`
  - `app/templates/partials/news_list.html`, but only through a teacher-only wrapper. Create `app/templates/teacher/partials/news_table.html` so the student news page stays unchanged.
- Test: `app/coopstack/test_teacher_pages.py`

**Interfaces — Produces:**
- **Accounts:**
  - The HTMX search renders `teacher/partials/company_account_list.html`, fixing the wrong path.
  - It uses `build_list` with no tabs and search over company name and username.
  - Every action re-renders from `list_params(request)`.
- **News:**
  - `TeacherNewsView` serves the HTMX partial `teacher/partials/news_table.html` built with `build_list`, with no tabs, search over title and content, ordered `-is_pinned, -created_at`.
  - Columns: หัวข้อ · ปักหมุด · วันที่ · ไฟล์แนบ · ปุ่ม "ลบ".
  - `delete_announcement` renders the teacher table with state preserved.
  - The create form is unchanged.

- [ ] **Step 1: Write the failing tests:**
  - `test_account_search_renders_partial`: an HTMX GET with `q` → 200, using template `teacher/partials/company_account_list.html`.
  - `test_delete_keeps_search_and_page`: for both the account and the announcement delete.
  - `test_news_table_paginates_25`
  - `test_student_news_page_unchanged`: the student news page still uses `partials/news_list.html`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests and the full suite. Expected: pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(teacher): accounts and news pages on shared listing; fix account search"`

---

### Task 9: Browser check + final verification

**Files:**
- Modify: `app/scripts/ui_mobile_check.py`

**Interfaces — Produces:**
- The script's `TEACHER_PAGES` covers all 8 teacher list pages.
- For each teacher page it fails when:
  - there is a `pageerror`, or
  - a page that defines tabs has no `[aria-selected="true"]` tab.
- On the training page it also clicks the second tab and checks the list swapped, i.e. the active tab changed.

- [ ] **Step 1:** Extend the script, then run it against seeded data: 30+ items per page type, and companies "ABC" and "ABC Thailand". Expected: OK.
- [ ] **Step 2:** In the browser, open and confirm the approve modal on the training page while on page 2 of the pending tab. Expected: still on the pending tab with the same filters.
- [ ] **Step 3:** Run `python manage.py test --noinput` and `python manage.py makemigrations --check --dry-run`. Expected: all pass, "No changes detected".
- [ ] **Step 4: Commit.** `git commit -m "chore(ui): browser check covers teacher list pages"`
