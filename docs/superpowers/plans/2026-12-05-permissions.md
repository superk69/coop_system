# Permissions Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every teacher HTMX endpoint requires a logged-in teacher, state-changing endpoints accept only POST (deletes: DELETE or POST), company evaluation endpoints only touch the company's own students, and students only see their own weekly reports.

**Architecture:** One small module `coopstack/permissions.py` with a `role_required` decorator; it is stacked on the existing function views together with Django's `require_POST` / `require_http_methods`. Ownership checks are queryset filters (`get_object_or_404` on a filtered queryset) so foreign objects return 404. A guard test walks `coopstack/urls.py` so a future teacher URL without the decorator fails CI.

**Tech Stack:** Django 5.2, HTMX 1.9.10, Django TestCase.

**Spec:** `docs/superpowers/specs/2026-12-05-permissions-design.md`

## Global Constraints

- Not logged in → normal request: redirect to `settings.LOGIN_URL` with `?next=`; HTMX request (`HX-Request` header): status 401 with header `HX-Redirect: <login url>?next=<path>` (htmx 1.9 follows HX-Redirect before looking at the status).
- Logged in with the wrong role → 403 (`HttpResponseForbidden("ไม่มีสิทธิ์ใช้งานส่วนนี้")`).
- State-changing teacher endpoints and `save_evaluation`: POST only; `delete_account`, `delete_announcement`: DELETE or POST only; other methods → 405.
- Full pages based on `TeacherBaseView` / `StudentBaseView` / `CompanyBaseView` keep their current redirect behaviour; `AnnouncementCreateView` is not changed; no access logging.
- Tests use `supervision.tests.base.SupervisionTestCase` and factories in `supervision/tests/factories.py`; run with `python manage.py test --noinput`.
- New commits authored `Claude <noreply@anthropic.com>`; never rewrite old commits; never commit the user's `.gitignore` change.

## Review Focus

1. A teacher whose session expired clicks "อนุมัติ" inside an open modal → the whole page goes to login, not a login form inside the table (Task 1 test `test_htmx_anonymous_gets_hx_redirect`).
2. A company user with no `company_profile` opens an evaluation → 404, not a 500 (Task 3 `test_company_without_profile_gets_404`).
3. Opening another company's evaluation modal must not create an `Evaluation` row (today `get_or_create` runs first) (Task 3 `test_other_company_modal_creates_nothing`).
4. Deleting with list state in the DELETE body still returns the same page/search after the decorators wrap the view (existing `test_delete_with_state_in_body_like_htmx` must stay green; Task 2 step 4).
5. A link/GET to a delete URL (e.g. pasted in chat, prefetched by a browser) deletes nothing (Task 2 `test_get_cannot_delete`).

---

### Task 1: `role_required` decorator

**Files:**
- Create: `app/coopstack/permissions.py`
- Test: `app/coopstack/test_permissions.py`

**Interfaces:**
- Produces: `role_required(*roles: str) -> Callable[[view], view]`; `teacher_required = role_required(User.Role.TEACHER)`; `company_required = role_required(User.Role.COMPANY)`. Wrapped view keeps `functools.wraps` metadata.

- [ ] **Step 1: Write failing tests** (`RoleRequiredTests(SupervisionTestCase)`, using `RequestFactory` on a dummy `@teacher_required def view(request): return HttpResponse("ok")`, `request.user` set to `AnonymousUser()` / teacher / student):
  - `test_anonymous_redirects_to_login`: status 302, `Location` starts with `reverse("login")` and contains `next=`.
  - `test_htmx_anonymous_gets_hx_redirect`: request with `HTTP_HX_REQUEST="true"` → status 401, `r["HX-Redirect"]` starts with `reverse("login")` and contains `next=`.
  - `test_wrong_role_forbidden`: student → 403.
  - `test_right_role_passes`: teacher → 200, content `b"ok"`.
  - `test_multiple_roles`: `role_required(User.Role.TEACHER, User.Role.COMPANY)` lets a company user through.
- [ ] **Step 2: Run** `python manage.py test coopstack.test_permissions --noinput` → FAIL (ImportError).
- [ ] **Step 3: Implement** `coopstack/permissions.py`; login URL from `django.contrib.auth.views.redirect_to_login(request.get_full_path())` for the normal case, and the same URL (`redirect_to_login(...)["Location"]`) in `HX-Redirect` for HTMX.
- [ ] **Step 4: Run** the same command → 5 tests OK.
- [ ] **Step 5: Commit** `feat(auth): role_required / teacher_required / company_required decorators`.

### Task 2: Protect the 22 teacher endpoints and limit methods

**Files:**
- Modify: `app/coopstack/views.py` (functions listed below; remove the stray `print(request.method)` in `approve_training`)
- Test: `app/coopstack/test_permissions.py`

**Interfaces:**
- Consumes: `teacher_required` (Task 1).
- Decorator order (outermost first): `@teacher_required`, then the method decorator, then the existing `@transaction.atomic`.

| Decorators | Functions |
|---|---|
| `@teacher_required` only | `get_student_detail_modal, get_company_comment_modal, get_approve_modal, get_reject_modal, get_job_approve_modal, get_job_reject_modal, get_job_detail_modal, get_report_detail_modal, get_evaluation_detail_modal, get_account_modal` |
| `@teacher_required` + `@require_POST` | `save_company_comment, approve_training, reject_training, approve_job, reject_job, acknowledge_report, acknowledge_evaluation, create_announcement, save_account, auto_generate_accounts` |
| `@teacher_required` + `@require_http_methods(["DELETE", "POST"])` | `delete_account, delete_announcement` |

- [ ] **Step 1: Write failing tests** (`TeacherEndpointGuardTests`):
  - `NON_TEACHER_URL_NAMES = {"home", "login", "logout", "register", "password_reset", "password_reset_done", "password_reset_confirm", "password_reset_complete", "get-register-modal", "get-forgot-modal", "announcement-list", "announcement-create", "download-coop-form", "student-dashboard", "student-news", "student-training", "get-training-modal", "student-job", "cancel-job-application", "get-cancel-job-modal", "search-company", "student-report", "report-detail-modal", "company-evaluation-list", "get-evaluation-modal", "save-evaluation"}`; every other named pattern in `coopstack.urls.urlpatterns` is a teacher URL, reversed with `1` for each converter argument.
  - `test_teacher_urls_reject_anonymous`: for each teacher URL, GET and POST (with and without `HTTP_HX_REQUEST`) → status ≠ 200 (subTest per name/method).
  - `test_teacher_urls_reject_student`: logged-in student, GET and POST → status in `(302, 403)`.
  - `test_guard_covers_known_endpoints`: the computed teacher-name set ⊇ the 22 names' URL names (`get-student-detail-modal, approve-training, delete-account, delete-announcement, auto-gen-accounts, …`) — fails if someone adds them to the allow-list by mistake.
  - `test_get_cannot_delete`: teacher GET `delete-account` and `delete-announcement` → 405 and the `CompanyProfile` / `Announcement` still exist.
  - `test_get_cannot_approve`: teacher GET `approve-training` → 405, record stays `PENDING`.
  - `test_teacher_can_still_delete_and_approve`: teacher DELETE `delete-announcement` → 200 and gone; POST `approve-training` → 200 and `APPROVED`.
- [ ] **Step 2: Run** `python manage.py test coopstack.test_permissions --noinput` → guard tests FAIL (200 for anonymous/student, GET deletes).
- [ ] **Step 3: Apply decorators** per the table; inner `if request.method == "POST":` branches may stay.
- [ ] **Step 4: Run** `python manage.py test coopstack --noinput` → all OK, including `test_delete_with_state_in_body_like_htmx` and the existing teacher-page tests (they log in as teacher; fix any test that called a state-changing URL with GET by switching it to POST).
- [ ] **Step 5: Commit** `fix(security): teacher-only HTMX endpoints; POST/DELETE only for changes`.

### Task 3: Company evaluation ownership

**Files:**
- Modify: `app/coopstack/views.py` (`get_evaluation_modal`, `save_evaluation`)
- Test: `app/coopstack/test_permissions.py`

**Interfaces:**
- Consumes: `company_required` (Task 1).
- Produces: `company_job_or_404(request, job_id) -> JobApplication` in `views.py`: `get_object_or_404(JobApplication, pk=job_id, company_id=<profile.company_id>, status__in=["APPROVED", "COMPLETED"])`; raises `Http404` when the user has no `company_profile`.
- `get_evaluation_modal`: `@company_required`; call the helper **before** `Evaluation.objects.get_or_create`. `save_evaluation`: `@company_required` + `@require_POST`; helper replaces the bare `get_object_or_404`.

- [ ] **Step 1: Write failing tests** (`CompanyEvaluationOwnershipTests`; company user = `User(role=COMPANY)` + `CompanyProfile(company=A)`; job_a at A, job_b at B, both APPROVED):
  - `test_own_job_modal_ok`: GET modal for job_a → 200.
  - `test_other_company_modal_404` and `test_other_company_modal_creates_nothing`: job_b → 404, `Evaluation.objects.count()` unchanged.
  - `test_other_company_save_404`: POST valid scores for job_b (an `Evaluation` already exists for job_b) → 404, its scores/status unchanged.
  - `test_pending_job_404`: job at A with status `PENDING` → 404.
  - `test_company_without_profile_gets_404`: company-role user with no profile → 404.
  - `test_teacher_and_anonymous_blocked`: teacher → 403; anonymous → not 200.
  - `test_get_save_405`: company GET `save-evaluation` for job_a → 405.
- [ ] **Step 2: Run** `python manage.py test coopstack.test_permissions --noinput` → these FAIL.
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run** → OK.
- [ ] **Step 5: Commit** `fix(security): companies can only evaluate their own students`.

### Task 4: Student report ownership

**Files:**
- Modify: `app/coopstack/views.py` (`ReportDetailView.get`)
- Test: `app/coopstack/test_permissions.py`

- [ ] **Step 1: Write failing tests** (`StudentReportOwnershipTests`): student A's report → 200 for A; A requesting student B's report → 404.
- [ ] **Step 2: Run** → the 404 test FAILS (200 today).
- [ ] **Step 3: Implement**: `get_object_or_404(WeeklyReport, pk=pk, job_application__student__user=request.user)`.
- [ ] **Step 4: Run** → OK.
- [ ] **Step 5: Commit** `fix(security): students can only open their own weekly reports`.

### Task 5: Whole-suite and browser verification

- [ ] **Step 1:** `python manage.py test --noinput` (timeout 300 s) → all tests OK (161 before + new).
- [ ] **Step 2:** run the dev server with seeded users and `python scripts/ui_mobile_check.py --base http://127.0.0.1:8765 --student <stu> --teacher <t> --password <p> --cdn-dir /tmp/cdn` → `OK`.
- [ ] **Step 3:** In the browser as teacher, open a training approve modal and approve, delete one announcement and one company account → lists refresh with toast, no 403/405 in the console.
- [ ] **Step 4:** Commit any test fixes; hand off to final review.
