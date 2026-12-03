"""ทดสอบขั้นตอนรีเซ็ตรหัสผ่านทั้งหมด: python manage.py test coopstack.test_password_reset"""
import re
from django.core import mail
from django.test import TestCase, override_settings
from coopstack.models import User


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', SECURE_SSL_REDIRECT=False)
class PasswordResetFlowTests(TestCase):
    def test_full_flow(self):
        user = User.objects.create_user('s1', 's1@ubu.ac.th', 'OldPass!234')
        self.assertEqual(self.client.get('/password_reset/').status_code, 200)

        r = self.client.post('/password_reset/', {'email': 's1@ubu.ac.th'})
        self.assertRedirects(r, '/password_reset/done/')
        self.assertEqual(len(mail.outbox), 1)

        link = re.search(r'https?://[^/\s]+(/reset/\S+)', mail.outbox[0].body).group(1)
        r = self.client.get(link, follow=True)
        self.assertTrue(r.context['validlink'])

        r = self.client.post(r.redirect_chain[-1][0],
                             {'new_password1': 'NewPass!5678', 'new_password2': 'NewPass!5678'})
        self.assertRedirects(r, '/reset/done/')
        user.refresh_from_db()
        self.assertTrue(user.check_password('NewPass!5678'))

        # ลิงก์ใช้ซ้ำไม่ได้
        r = self.client.get(link, follow=True)
        self.assertFalse(r.context['validlink'])

    def test_unknown_email_sends_nothing(self):
        r = self.client.post('/password_reset/', {'email': 'nobody@ubu.ac.th'})
        self.assertRedirects(r, '/password_reset/done/')
        self.assertEqual(len(mail.outbox), 0)
