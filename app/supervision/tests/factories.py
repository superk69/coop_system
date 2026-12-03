import datetime

from django.utils import timezone

from coopstack.models import CompanyMaster, JobApplication, Student, User
from supervision.models import SupervisionDay, SupervisionRound


def today():
    return timezone.localdate()


def make_teacher(username="t1"):
    return User.objects.create_user(username, f"{username}@ubu.ac.th", "pass!12345", role=User.Role.TEACHER)


def make_student(code="660001", email="s@ubu.ac.th"):
    user = User.objects.create_user(f"stu{code}", email, "pass!12345", role=User.Role.STUDENT)
    return Student.objects.create(user=user, student_code=code, firstname=f"ชื่อ{code}", lastname="นามสกุล", major="DSSI")


def make_company(name="ACME"):
    return CompanyMaster.objects.create(name=name, address=f"ที่อยู่ {name}")


def make_job(student, company=None, status="APPROVED", start=None, end=None):
    return JobApplication.objects.create(
        student=student,
        company=company or make_company(f"Co-{student.student_code}"),
        position="Dev",
        start_date=start or today() - datetime.timedelta(days=30),
        end_date=end or today() + datetime.timedelta(days=60),
        supervisor_name="พี่เลี้ยง",
        status=status,
    )


def make_round(open=True, **kw):
    kw.setdefault("name", "นิเทศภาคเรียนที่ 2/2569")
    return SupervisionRound.objects.create(is_open=open, **kw)


def make_day(round, date=None, capacity=4):
    return SupervisionDay.objects.create(round=round, date=date or today() + datetime.timedelta(days=7), onsite_capacity=capacity)
