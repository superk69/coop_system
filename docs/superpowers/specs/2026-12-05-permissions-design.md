# ตรวจสิทธิ์ปุ่มทำงานฝั่งอาจารย์/บริษัท/นักศึกษา + ลบอย่างปลอดภัย — Design (short)

วันที่: 2026-12-05 · สถานะ: รออนุมัติ · ต่อจาก `feature/ui-usability`

## เจตนา
ปุ่มที่เปลี่ยนข้อมูลและหน้าต่างรายละเอียดต้องใช้ได้เฉพาะผู้ใช้ที่ล็อกอินและมีบทบาทถูกต้อง และการลบต้องไม่ทำได้ผ่านการเปิดลิงก์ (GET) — ผู้ใช้ขอแก้ทั้งฝั่งอาจารย์ บริษัท และนักศึกษาในรอบนี้

## สภาพปัจจุบัน
- ฝั่งอาจารย์ 22 ฟังก์ชันไม่มีการตรวจสิทธิ์: `get_student_detail_modal, get_company_comment_modal, save_company_comment, get_approve_modal, approve_training, get_reject_modal, reject_training, get_job_approve_modal, approve_job, get_job_reject_modal, reject_job, get_job_detail_modal, get_report_detail_modal, acknowledge_report, get_evaluation_detail_modal, acknowledge_evaluation, create_announcement, delete_announcement, get_account_modal, save_account, delete_account, auto_generate_accounts`
- `delete_account`, `delete_announcement` รับทุก method รวม GET (ข้าม CSRF)
- ฝั่งบริษัท: `get_evaluation_modal`, `save_evaluation` ไม่ตรวจล็อกอิน/บทบาท และไม่ตรวจว่างานเป็นของบริษัทที่ล็อกอิน → แก้คะแนนประเมินของใครก็ได้
- ฝั่งนักศึกษา: `ReportDetailView` ดึงรายงานด้วย pk โดยไม่ตรวจเจ้าของ → ดูรายงานของคนอื่นได้

## แนวทาง (ผู้ใช้เลือก A)
| แนวทาง | สรุป | ข้อแลก |
|---|---|---|
| **A. decorator ตรวจบทบาท + จำกัด method** (เลือก) | `teacher_required` / `company_required` ติดทุกฟังก์ชัน + `require_POST` / DELETE-or-POST + ตรวจเจ้าของข้อมูล | ไม่รื้อโค้ด; ฟังก์ชันใหม่อาจลืมติด → กันด้วยเทสต์ไล่ทุก URL |
| B. แปลงเป็น class สืบทอด `TeacherBaseView` | | เขียนใหม่ 20+ ฟังก์ชัน เสี่ยงพัง ได้ผลเท่ากัน |
| C. middleware ตาม URL | | URL `htmx/` ปนหลายบทบาท แยกไม่ได้ — ตัดทิ้ง |

## การออกแบบ
- `coopstack/permissions.py`: `role_required(*roles)` และ `teacher_required = role_required(User.Role.TEACHER)`, `company_required = role_required(User.Role.COMPANY)`
  - ไม่ล็อกอิน → ไปหน้า login (คำขอ HTMX: ตอบ `HX-Redirect` ไป login เพื่อเปลี่ยนทั้งหน้า ไม่ยัด login ลงในตาราง)
  - ล็อกอินแต่บทบาทผิด → 403 (ไม่เปิดเผยข้อมูล; สอดคล้องกับที่บทบาทผิดไม่ควรเห็นอะไร)
- จำกัด method: ปุ่มที่เปลี่ยนข้อมูล (approve/reject/acknowledge/save/create/auto-generate/save_evaluation) รับเฉพาะ POST; `delete_account`, `delete_announcement` รับเฉพาะ DELETE หรือ POST; method อื่น → 405. CSRF ของ Django ตรวจ POST และ DELETE อยู่แล้ว (template ส่ง token ผ่าน `htmx:configRequest`)
- ฝั่งบริษัท: งานต้องอยู่ในบริษัทของ `request.user.company_profile.company` และสถานะ APPROVED/COMPLETED มิฉะนั้น 404
- ฝั่งนักศึกษา: `ReportDetailView` ดึงเฉพาะรายงานของ `request.user.student_profile` มิฉะนั้น 404
- เทสต์กันลืม: ไล่ทุก URL ฝั่งอาจารย์ใน `coopstack/urls.py` (ยกเว้นรายการที่ระบุว่าสาธารณะ/ของนักศึกษา/ของบริษัท) → ผู้ไม่ล็อกอินต้องไม่ได้ 200, นักศึกษาต้องได้ 403/redirect

## การตัดสินใจของผู้ออกแบบ (ผู้ใช้ตรวจได้)
- บทบาทผิดได้ 403 แทนการ redirect ไปหน้าแรกแบบ `TeacherBaseView` เดิม (เพราะคำขอ HTMX ที่ redirect จะยัดหน้าแรกลงในกล่อง) — หน้าเต็มที่สืบทอด `TeacherBaseView` คงพฤติกรรมเดิม
- ไม่แก้ปุ่มสร้างประกาศ (`AnnouncementCreateView` ที่ `announcements/create/`) เพราะตรวจบทบาทอยู่แล้ว
- ไม่เพิ่มการบันทึก log การเข้าถึงในรอบนี้

## ปล่อยให้ผู้สร้างตัดสินใจ
- รายละเอียดการตอบ 403 (ข้อความ), โครงเทสต์
