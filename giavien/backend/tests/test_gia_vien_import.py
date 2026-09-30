import unittest
from collections import Counter
from pathlib import Path

from services.personnel_import_service import (
    IndividualKPIDocxReader,
    KPICatalogWorkbookReader,
    PersonnelWorkbookReader,
)

PROJECT_DIR = Path(__file__).resolve().parents[2]


class GiaVienImportTest(unittest.TestCase):
    """Kiểm tra các ràng buộc dữ liệu chính thức của Gia Viên."""

    @classmethod
    def setUpClass(cls):
        """Đọc một lần các nguồn dữ liệu dùng chung cho toàn bộ ca kiểm thử."""

        cls.birth_date, cls.individual_criteria = IndividualKPIDocxReader().read(
            PROJECT_DIR / "Bản đánh giá cá nhân -  Đ.c Tùng Trp KT.docx"
        )
        cls.personnel = PersonnelWorkbookReader().read(
            PROJECT_DIR / "chuẩn DS chấm công P.GV.xlsx",
            cls.birth_date,
        )

    def test_personnel_count_and_department_structure(self):
        """Bảo đảm đủ 73 người, sáu đơn vị và các vai trò ghi trong nguồn."""

        self.assertEqual(len(self.personnel), 73)
        self.assertEqual(
            Counter(record.department_code for record in self.personnel),
            {
                "LANH_DAO_UBND": 3,
                "VAN_PHONG_HDND_UBND": 17,
                "PHONG_VAN_HOA_XA_HOI": 17,
                "PHONG_XAY_DUNG_MOI_TRUONG": 19,
                "PHONG_KINH_TE": 9,
                "TRUNG_TAM_HCC": 8,
            },
        )
        self.assertEqual(
            Counter(record.organization_role for record in self.personnel),
            {
                "UBND_AUTHORITY": 3,
                "UNIT_HEAD": 3,
                "UNIT_DEPUTY": 6,
                "SPECIALIST": 61,
            },
        )

    def test_missing_profile_fields_are_not_inferred(self):
        """Không tự điền hồ sơ khi hai danh sách nhân sự không có tên trùng khớp."""

        known_birth_dates = {
            record.full_name: record.date_of_birth
            for record in self.personnel
            if record.date_of_birth is not None
        }
        self.assertEqual(
            known_birth_dates,
            {"Nguyễn Hữu Tùng": self.birth_date},
        )
        for record in self.personnel:
            self.assertEqual(record.ethnicity, "Chưa cập nhật")
            self.assertEqual(record.degree, "Chưa cập nhật")
            self.assertEqual(record.major, "Chưa cập nhật")
            self.assertEqual(record.political_theory, "Chưa cập nhật")

    def test_hcc_attendance_group_does_not_override_real_department(self):
        """Giữ đơn vị ghi trong chức vụ cho người chấm công tại HCC."""

        by_name = {record.full_name: record for record in self.personnel}
        self.assertEqual(
            by_name["Nguyễn Chiến Vương"].department_code,
            "LANH_DAO_UBND",
        )
        self.assertEqual(
            by_name["Đặng Văn Huy"].department_code,
            "PHONG_KINH_TE",
        )
        self.assertEqual(
            by_name["Nguyễn Minh Hoàng"].department_code,
            "PHONG_XAY_DUNG_MOI_TRUONG",
        )

    def test_nguyen_huu_tung_has_personal_profile_and_template_source(self):
        """Xác nhận hồ sơ và mẫu 100 điểm riêng của Nguyễn Hữu Tùng."""

        by_name = {record.full_name: record for record in self.personnel}
        record = by_name["Nguyễn Hữu Tùng"]
        self.assertEqual(record.department_code, "PHONG_KINH_TE")
        self.assertEqual(record.organization_role, "UNIT_HEAD")
        self.assertEqual(record.date_of_birth.isoformat(), "1980-01-01")
        self.assertEqual(len(self.individual_criteria), 23)
        self.assertEqual(
            sum(criterion.max_score for criterion in self.individual_criteria),
            100,
        )

    def test_old_catalog_keeps_371_codes_and_matches_new_department_split(self):
        """Giữ 371 mã và tách nhóm xây dựng, đất đai, môi trường khỏi Kinh tế."""

        _criteria, catalog = KPICatalogWorkbookReader().read(
            PROJECT_DIR / "DM công việc gửi kèm QĐ 15.6.xlsx"
        )
        self.assertEqual(len(catalog), 371)
        department_counts = Counter(
            item.department_code
            for item in catalog
            if item.catalog_scope == "DEPARTMENT"
        )
        self.assertEqual(department_counts["PHONG_KINH_TE"], 41)
        self.assertEqual(department_counts["PHONG_XAY_DUNG_MOI_TRUONG"], 95)


if __name__ == "__main__":
    unittest.main()
