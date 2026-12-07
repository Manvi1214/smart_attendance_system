import base64
import os
import unittest
import mongomock
import database.db_init as db_init
from database.models import StudentModel
from app import app


class TestDeploymentReadiness(unittest.TestCase):
    def setUp(self):
        self.mock_client = mongomock.MongoClient()
        self.mock_db = self.mock_client.smart_attendance_deploy_test
        self.original_db = db_init.db
        db_init.db = self.mock_db
        db_init.init_indexes(self.mock_db)

        app.config['TESTING'] = True
        self.client = app.test_client()

    def tearDown(self):
        db_init.db = self.original_db

    def test_health_endpoint(self):
        res = self.client.get('/health')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok"})

    def test_login_page_renders_behind_proxy(self):
        res = self.client.get('/login', headers={'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': 'smart-attendance.onrender.com'})
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Sign In', res.data)

    def test_default_profile_image_exists(self):
        res = self.client.get('/static/images/default_profile.png')
        self.assertEqual(res.status_code, 200)
        res.close()

    def test_profile_photo_db_fallback(self):
        filename = '9999_Render Test.jpg'
        rel_path = f'static/uploads/profile_photos/{filename}'
        abs_path = os.path.join(app.config['BASE_DIR'], rel_path)
        if os.path.exists(abs_path):
            os.remove(abs_path)

        fake_jpeg = b'\xff\xd8\xff\xe0TESTJPEGDATA'
        b64_data = base64.b64encode(fake_jpeg).decode('ascii')

        StudentModel.create_student(
            name='Render Test',
            roll_no='9999',
            branch='CSE',
            section='A',
            semester='5',
            photo_path=rel_path,
            embedding=[0.1] * 512,
            photo_data=b64_data
        )

        try:
            res = self.client.get(f'/static/uploads/profile_photos/{filename}')
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.data, fake_jpeg)
            res.close()
        finally:
            if os.path.exists(abs_path):
                os.remove(abs_path)


if __name__ == '__main__':
    unittest.main()
