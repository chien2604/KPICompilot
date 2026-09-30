"""Nhập nhân sự Gia Viên và các nguồn KPI đã được phê duyệt."""

import re
import shutil
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from ai_layer.rag.kuzu_graph_store import KuzuGraphStore
from core.config import Settings
from core.organization import (
    NGUYEN_HUU_TUNG_FULL_NAME,
    NGUYEN_HUU_TUNG_KPI_TEMPLATE,
    OUT_OF_SCOPE_ROLE,
    SPECIALIST_ROLE,
    UBND_AUTHORITY_ROLE,
    UNIT_DEPUTY_ROLE,
    UNIT_HEAD_ROLE,
    USER_ROLE,
    resolve_position_template,
)
from db.models.departments import Department
from db.models.kpi import WorkCatalogItem
from db.models.users import User, UserWorkArea
from openpyxl import load_workbook
from docx import Document
from sqlalchemy import text
from sqlalchemy.orm import Session

from services.kpi_template_service import KPITemplateService

MISSING_INFORMATION = "Chưa cập nhật"
EXPECTED_PERSONNEL_COUNT = 73
EXPECTED_WORK_ITEM_COUNT = 371

DEPARTMENT_NAMES = {
    "LANH_DAO_UBND": "Lãnh đạo UBND phường",
    "VAN_PHONG_HDND_UBND": "Văn phòng HĐND - UBND",
    "PHONG_VAN_HOA_XA_HOI": "Phòng Văn hóa - Xã hội",
    "PHONG_XAY_DUNG_MOI_TRUONG": "Phòng Xây dựng và Môi trường",
    "PHONG_KINH_TE": "Phòng Kinh tế",
    "TRUNG_TAM_HCC": "Trung tâm Phục vụ hành chính công",
}


@dataclass(frozen=True)
class PersonnelRecord:
    """Lưu một dòng nhân sự đã chuẩn hóa từ bảng chấm công."""

    department_code: str
    full_name: str
    date_of_birth: date | None
    ethnicity: str
    position_title: str
    source_work_area: str
    degree: str
    major: str
    political_theory: str
    personnel_type: str
    organization_role: str
    primary_position_code: str
    is_kpi_eligible: bool
    work_areas: tuple[tuple[str, str], ...]
    import_notes: str = ""


@dataclass(frozen=True)
class CommonCriterionRecord:
    """Lưu một tiêu chí thành phần của mẫu KPI."""

    group_code: str
    group_name: str
    criterion_code: str
    criterion_name: str
    max_score: float
    sort_order: int
    description: str = ""


@dataclass(frozen=True)
class WorkCatalogRecord:
    """Lưu một sản phẩm công việc từ các phụ lục II, III và IV."""

    code: str
    catalog_scope: str
    department_code: str | None
    name: str
    details: str
    output: str
    complexity_group: str
    score_range: str
    conversion_score: float
    conversion_factor: float
    notes: str


class IndividualKPIDocxReader:
    """Đọc hồ sơ và tiêu chí KPI riêng của Nguyễn Hữu Tùng."""

    def read(self, document_path: Path) -> tuple[date, list[CommonCriterionRecord]]:
        """Trả về ngày sinh và 23 tiêu chí đúng theo file Word nguồn."""

        if not document_path.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp KPI cá nhân: {document_path}")
        document = Document(document_path)
        all_text = "\n".join(
            self._clean_text(cell.text)
            for table in document.tables
            for row in table.rows
            for cell in row.cells
        )
        profile_match = re.search(
            r"Họ và tên:\s*NGUYỄN HỮU TÙNG\.\s*Ngày sinh:\s*(\d{2}/\d{2}/\d{4})",
            all_text,
        )
        if profile_match is None:
            raise ValueError(
                "File KPI cá nhân không xác nhận đúng Nguyễn Hữu Tùng và ngày sinh."
            )
        if "Trưởng phòng Kinh tế" not in unicodedata.normalize("NFD", all_text):
            normalized_text = self._normalize_search_text(all_text)
            if "truong phong kinh te" not in normalized_text:
                raise ValueError(
                    "File KPI cá nhân không xác nhận chức vụ Trưởng phòng Kinh tế."
                )
        birth_date = datetime.strptime(profile_match.group(1), "%d/%m/%Y").date()
        criteria = self._read_criteria(document)
        if len(criteria) != 23:
            raise ValueError(
                f"Mẫu KPI Nguyễn Hữu Tùng phải có 23 tiêu chí, đọc được {len(criteria)}."
            )
        total_score = round(sum(item.max_score for item in criteria), 2)
        if total_score != 100:
            raise ValueError(
                f"Tổng điểm mẫu KPI Nguyễn Hữu Tùng phải bằng 100, đọc được {total_score}."
            )
        return birth_date, criteria

    def _read_criteria(self, document) -> list[CommonCriterionRecord]:
        """Tách 17 tiêu chí chung và 6 trục kết quả từ các bảng Word."""

        criteria: list[CommonCriterionRecord] = []
        for table in document.tables:
            rows = [[self._clean_text(cell.text) for cell in row.cells] for row in table.rows]
            first_column = {row[0] for row in rows if row}
            if (
                rows
                and len(rows[0]) == 7
                and "1.1" in first_column
                and "3.4" in first_column
            ):
                criteria.extend(self._read_common_criteria(rows))
            if any(len(row) > 1 and row[1].startswith("Trục (1)") for row in rows):
                criteria.extend(self._read_result_axes(rows))
        return criteria

    def _read_common_criteria(self, rows: list[list[str]]) -> list[CommonCriterionRecord]:
        """Chuyển các dòng 1.1 đến 3.4 thành tiêu chí chung 30 điểm."""

        records: list[CommonCriterionRecord] = []
        group_names: dict[str, str] = {}
        for row in rows:
            if len(row) < 6:
                continue
            if re.fullmatch(r"[1-3]", row[0]):
                group_names[row[0]] = row[1]
                continue
            if not re.fullmatch(r"[1-3]\.\d+", row[0]):
                continue
            group_code = row[0].split(".", maxsplit=1)[0]
            records.append(
                CommonCriterionRecord(
                    group_code=f"CHUNG_{group_code}",
                    group_name=group_names.get(group_code, "Nhóm tiêu chí chung"),
                    criterion_code=f"TUNG.CHUNG.{row[0]}",
                    criterion_name=row[1],
                    max_score=self._score_value(row[4]),
                    sort_order=len(records) + 1,
                    description="Tiêu chí chung trích nguyên văn từ bản tự đánh giá cá nhân.",
                )
            )
        return records

    def _read_result_axes(self, rows: list[list[str]]) -> list[CommonCriterionRecord]:
        """Chuyển sáu trục kết quả thành phần KPI 70 điểm."""

        records: list[CommonCriterionRecord] = []
        for index, row in enumerate(rows):
            if len(row) < 7 or not re.fullmatch(r"[1-6]", row[0]):
                continue
            if not row[1].startswith(f"Trục ({row[0]})"):
                continue
            details: list[str] = []
            for next_row in rows[index + 1 :]:
                if next_row and re.fullmatch(r"[1-6]", next_row[0]):
                    break
                if len(next_row) < 4 or next_row[0].startswith("Gợi ý"):
                    continue
                if next_row[1] and not next_row[1].startswith("Trục"):
                    detail = " | ".join(
                        value
                        for value in (
                            next_row[1],
                            f"Mục tiêu: {next_row[2]}" if next_row[2] else "",
                            f"Kết quả: {next_row[3]}" if next_row[3] else "",
                        )
                        if value
                    )
                    if detail:
                        details.append(detail)
            records.append(
                CommonCriterionRecord(
                    group_code="KET_QUA",
                    group_name="Kết quả thực hiện nhiệm vụ được giao",
                    criterion_code=f"TUNG.TRUC.{row[0]}",
                    criterion_name=row[1],
                    max_score=self._score_value(row[5]),
                    sort_order=17 + len(records) + 1,
                    description="\n".join(details),
                )
            )
        return records

    def _score_value(self, value: object) -> float:
        """Chuẩn hóa giá trị điểm trong Word thành số thực."""

        text_value = self._clean_text(value).replace(",", ".")
        number_match = re.search(r"\d+(?:\.\d+)?", text_value)
        if number_match is None:
            raise ValueError(f"Giá trị điểm không hợp lệ trong tệp Word: {value}")
        try:
            return float(number_match.group())
        except ValueError as error:
            raise ValueError(f"Giá trị điểm không hợp lệ trong tệp Word: {value}") from error

    def _normalize_search_text(self, value: object) -> str:
        """Chuẩn hóa tiếng Việt để đối chiếu nội dung ổn định."""

        normalized = unicodedata.normalize("NFD", self._clean_text(value).lower())
        without_accents = "".join(
            character
            for character in normalized
            if unicodedata.category(character) != "Mn"
        ).replace("đ", "d")
        return re.sub(r"[^a-z0-9]+", " ", without_accents).strip()

    def _clean_text(self, value: object) -> str:
        """Chuẩn hóa Unicode và khoảng trắng trong một ô Word."""

        if value is None:
            return ""
        return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value))).strip()


class PersonnelWorkbookReader:
    """Đọc đúng 73 nhân sự từ danh sách chấm công phường Gia Viên."""

    def read(
        self,
        workbook_path: Path,
        nguyen_huu_tung_birth_date: date,
    ) -> list[PersonnelRecord]:
        """Trả về danh sách nhân sự đã kiểm tra số lượng và trùng tên."""

        if not workbook_path.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp nhân sự: {workbook_path}")
        workbook = load_workbook(workbook_path, data_only=True)
        if len(workbook.sheetnames) != 1:
            raise ValueError("Tệp nhân sự Gia Viên phải có đúng một trang tính.")
        records = self._read_sheet(
            workbook[workbook.sheetnames[0]], nguyen_huu_tung_birth_date
        )
        if len(records) != EXPECTED_PERSONNEL_COUNT:
            raise ValueError(
                f"Danh sách phải có {EXPECTED_PERSONNEL_COUNT} người, đọc được {len(records)}."
            )
        names = [record.full_name for record in records]
        duplicate_names = sorted({name for name in names if names.count(name) > 1})
        if duplicate_names:
            raise ValueError(f"Họ tên bị trùng: {', '.join(duplicate_names)}")
        return records

    def _read_sheet(self, worksheet, birth_date: date) -> list[PersonnelRecord]:
        """Đọc từng người và ưu tiên đơn vị ghi trực tiếp trong chức vụ."""

        records: list[PersonnelRecord] = []
        default_department: str | None = None
        attendance_group = ""
        for row in worksheet.iter_rows(values_only=True):
            sequence = self._clean_text(row[0] if len(row) > 0 else None)
            full_name = self._clean_text(row[1] if len(row) > 1 else None)
            position_title = self._clean_text(row[2] if len(row) > 2 else None)
            is_person_row = (
                full_name
                and position_title
                and self._normalize_search_text(full_name) != "ho va ten"
            )
            if is_person_row:
                if default_department is None:
                    raise ValueError(f"Chưa xác định đơn vị cho {full_name}.")
                department_code = self._resolve_department_code(
                    position_title, default_department
                )
                organization_role = self._organization_role(
                    department_code, position_title
                )
                work_areas = self._work_areas(department_code)
                is_nguyen_huu_tung = full_name == NGUYEN_HUU_TUNG_FULL_NAME
                records.append(
                    PersonnelRecord(
                        department_code=department_code,
                        full_name=full_name,
                        date_of_birth=birth_date if is_nguyen_huu_tung else None,
                        ethnicity=MISSING_INFORMATION,
                        position_title=position_title,
                        source_work_area=DEPARTMENT_NAMES[department_code],
                        degree=MISSING_INFORMATION,
                        major=MISSING_INFORMATION,
                        political_theory=MISSING_INFORMATION,
                        personnel_type=(
                            "CAN_BO"
                            if department_code == "LANH_DAO_UBND"
                            else "CHUA_XAC_DINH"
                        ),
                        organization_role=organization_role,
                        primary_position_code=self._primary_position_code(
                            department_code, organization_role
                        ),
                        is_kpi_eligible=department_code != "LANH_DAO_UBND",
                        work_areas=work_areas,
                        import_notes=(
                            f"Nhóm/địa điểm chấm công: {attendance_group}."
                            if attendance_group
                            else ""
                        ),
                    )
                )
                continue
            header = sequence or full_name
            resolved_header = self._department_from_header(header)
            if resolved_header is not None:
                default_department, attendance_group = resolved_header, header
        return records

    def _department_from_header(self, header: str) -> str | None:
        """Ánh xạ tiêu đề nhóm chấm công sang đơn vị mặc định."""

        normalized = self._normalize_search_text(header)
        mapping = (
            ("trung tam phuc vu hcc", "TRUNG_TAM_HCC"),
            ("phong xay dung va moi truong", "PHONG_XAY_DUNG_MOI_TRUONG"),
            ("phong van hoa xa hoi", "PHONG_VAN_HOA_XA_HOI"),
            ("van phong hdnd va ubnd", "VAN_PHONG_HDND_UBND"),
            ("phong kinh te", "PHONG_KINH_TE"),
            ("uy ban nhan dan", "LANH_DAO_UBND"),
        )
        for phrase, department_code in mapping:
            if phrase in normalized:
                return department_code
        return None

    def _resolve_department_code(
        self, position_title: str, default_department: str
    ) -> str:
        """Xác định đơn vị chính từ chức vụ, không từ địa điểm chấm công."""

        normalized = self._normalize_search_text(position_title)
        explicit_mapping = (
            ("chu tich ubnd", "LANH_DAO_UBND"),
            ("van phong hdnd va ubnd", "VAN_PHONG_HDND_UBND"),
            ("phong xay dung va moi truong", "PHONG_XAY_DUNG_MOI_TRUONG"),
            ("phong kinh te", "PHONG_KINH_TE"),
            ("phong van hoa xa hoi", "PHONG_VAN_HOA_XA_HOI"),
        )
        for phrase, department_code in explicit_mapping:
            if phrase in normalized:
                return department_code
        return default_department

    def _organization_role(self, department_code: str, position_title: str) -> str:
        """Suy ra vai trò phân quyền chỉ từ chức vụ được ghi trong nguồn."""

        if department_code == "LANH_DAO_UBND":
            return UBND_AUTHORITY_ROLE
        normalized = self._normalize_search_text(position_title)
        if re.search(r"\bpho (truong phong|chanh van phong|giam doc)\b", normalized):
            return UNIT_DEPUTY_ROLE
        if re.search(r"\btruong phong\b", normalized):
            return UNIT_HEAD_ROLE
        return SPECIALIST_ROLE

    def _primary_position_code(
        self, department_code: str, organization_role: str
    ) -> str:
        """Tạo mã vị trí ổn định mà không mã hóa tên cá nhân."""

        role_codes = {
            UBND_AUTHORITY_ROLE: "THAM_QUYEN_UBND",
            UNIT_HEAD_ROLE: "LDQL_TRUONG",
            UNIT_DEPUTY_ROLE: "LDQL_PHO",
            SPECIALIST_ROLE: "CMNV",
            OUT_OF_SCOPE_ROLE: "NGOAI_PHAM_VI",
        }
        area_code = self._work_areas(department_code)[0][0]
        return f"{role_codes[organization_role]}_{area_code}"

    def _work_areas(self, department_code: str) -> tuple[tuple[str, str], ...]:
        """Gán một lĩnh vực chính theo đúng đơn vị được xác nhận."""

        mapping = {
            "LANH_DAO_UBND": ("QL", "Lãnh đạo, quản lý"),
            "VAN_PHONG_HDND_UBND": ("TOAN_DON_VI", "Văn phòng HĐND - UBND"),
            "PHONG_VAN_HOA_XA_HOI": ("TOAN_DON_VI", "Phòng Văn hóa - Xã hội"),
            "PHONG_XAY_DUNG_MOI_TRUONG": ("TOAN_DON_VI", "Phòng Xây dựng và Môi trường"),
            "PHONG_KINH_TE": ("TOAN_DON_VI", "Phòng Kinh tế"),
            "TRUNG_TAM_HCC": ("TOAN_DON_VI", "Trung tâm Phục vụ hành chính công"),
        }
        return (mapping[department_code],)

    def _normalize_search_text(self, value: object) -> str:
        """Chuẩn hóa tiếng Việt để so khớp tiêu đề và chức vụ."""

        normalized = unicodedata.normalize("NFD", self._clean_text(value).lower())
        without_accents = "".join(
            character
            for character in normalized
            if unicodedata.category(character) != "Mn"
        ).replace("đ", "d")
        return re.sub(r"[^a-z0-9]+", " ", without_accents).strip()

    def _clean_text(self, value: object) -> str:
        """Chuẩn hóa Unicode và khoảng trắng trong một ô Excel."""

        if value is None:
            return ""
        return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value))).strip()


class KPICatalogWorkbookReader:
    """Đọc tiêu chí chung và 371 sản phẩm công việc cũ."""

    def read(
        self, workbook_path: Path
    ) -> tuple[list[CommonCriterionRecord], list[WorkCatalogRecord]]:
        """Đọc, chuẩn hóa và kiểm tra dữ liệu từ nguồn đầu vào."""

        if not workbook_path.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp tiêu chí: {workbook_path}")
        workbook = load_workbook(workbook_path, data_only=True)
        criteria = self._read_common_criteria(workbook["PL I - Tieu chi chung"])
        catalog: list[WorkCatalogRecord] = []
        catalog.extend(
            self._read_catalog_sheet(workbook["PL II - Lanh dao QL"], "LEADERSHIP")
        )
        catalog.extend(
            self._read_catalog_sheet(workbook["PL III - Dung chung"], "COMMON")
        )
        catalog.extend(
            self._read_catalog_sheet(workbook["PL IV - Rieng phong"], "DEPARTMENT")
        )
        if round(sum(item.max_score for item in criteria), 2) != 30:
            raise ValueError("Tổng điểm tiêu chí chung phải bằng 30.")
        if len(catalog) != EXPECTED_WORK_ITEM_COUNT:
            raise ValueError(
                f"Danh mục phải có {EXPECTED_WORK_ITEM_COUNT} mã, đọc được {len(catalog)}."
            )
        codes = [item.code for item in catalog]
        duplicate_codes = sorted({code for code in codes if codes.count(code) > 1})
        if duplicate_codes:
            raise ValueError(f"Mã công việc bị trùng: {', '.join(duplicate_codes)}")
        for item in catalog:
            if abs(item.conversion_factor - item.conversion_score / 5) > 0.0001:
                raise ValueError(f"Hệ số quy đổi không khớp tại mã {item.code}.")
        return criteria, catalog

    def _read_common_criteria(self, worksheet) -> list[CommonCriterionRecord]:
        """Đọc các tiêu chí chung 30 điểm từ phụ lục I của danh mục cũ."""

        records: list[CommonCriterionRecord] = []
        group_code = ""
        group_name = ""
        for row in worksheet.iter_rows(min_row=4, values_only=True):
            sequence, name, score = row[:3]
            if isinstance(sequence, str) and re.fullmatch(r"[IVX]+", sequence):
                group_code = sequence
                group_name = str(name).strip()
                continue
            if isinstance(sequence, int) and name and score is not None:
                records.append(
                    CommonCriterionRecord(
                        group_code=group_code,
                        group_name=group_name,
                        criterion_code=f"TC.{group_code}.{sequence}",
                        criterion_name=str(name).strip(),
                        max_score=float(score),
                        sort_order=len(records) + 1,
                    )
                )
        return records

    def _read_catalog_sheet(
        self, worksheet, catalog_scope: str
    ) -> list[WorkCatalogRecord]:
        """Đọc một phụ lục danh mục và chuẩn hóa từng mã công việc."""

        records: list[WorkCatalogRecord] = []
        for row in worksheet.iter_rows(values_only=True):
            code = str(row[1]).strip() if len(row) > 1 and row[1] else ""
            if not re.fullmatch(r"[A-Z]+(?:\.[A-Z]+)*\.\d+|[A-Z]+\.\d+", code):
                continue
            offset = 1 if catalog_scope == "DEPARTMENT" else 0
            source_department = str(row[2]).strip() if offset else ""
            name = str(row[2 + offset]).strip()
            details = str(row[3 + offset]).strip()
            output = str(row[4 + offset]).strip()
            complexity_group = str(row[5 + offset]).strip()
            score_range = str(row[6 + offset]).strip()
            conversion_score = float(row[7 + offset])
            conversion_factor = float(row[8 + offset])
            notes = str(row[9 + offset]).strip() if row[9 + offset] else ""
            records.append(
                WorkCatalogRecord(
                    code=code,
                    catalog_scope=catalog_scope,
                    department_code=self._catalog_department_code(
                        source_department,
                        code,
                    ),
                    name=name,
                    details=details,
                    output=output,
                    complexity_group=complexity_group,
                    score_range=score_range,
                    conversion_score=conversion_score,
                    conversion_factor=conversion_factor,
                    notes=notes,
                )
            )
        return records

    def _catalog_department_code(
        self,
        source_department: str,
        catalog_code: str,
    ) -> str | None:
        """Ánh xạ 371 mã cũ sang cơ cấu phòng của Gia Viên mà không đổi mã."""

        mapping = {
            "Văn phòng HĐND-UBND": "VAN_PHONG_HDND_UBND",
            "Phòng Kinh tế": "PHONG_KINH_TE",
            "Phòng Văn hóa - Xã hội": "PHONG_VAN_HOA_XA_HOI",
            "Trung tâm Phục vụ hành chính công": "TRUNG_TAM_HCC",
        }
        if not source_department:
            return None
        if source_department not in mapping:
            raise ValueError(f"Phòng trong danh mục chưa được ánh xạ: {source_department}")
        if source_department == "Phòng Kinh tế" and catalog_code.split(".")[0] in {
            "KTXD",
            "KTMT",
            "KTDC",
            "GPMB",
        }:
            return "PHONG_XAY_DUNG_MOI_TRUONG"
        return mapping[source_department]


class PersonnelImportService:
    """Thay dữ liệu nghiệp vụ bằng các nguồn đã duyệt của Gia Viên."""

    def __init__(self, database_session: Session, settings: Settings) -> None:
        """Lưu phiên cơ sở dữ liệu, cấu hình và các bộ đọc nguồn."""

        self.database_session = database_session
        self.settings = settings
        self.personnel_reader = PersonnelWorkbookReader()
        self.catalog_reader = KPICatalogWorkbookReader()
        self.individual_kpi_reader = IndividualKPIDocxReader()

    def reset_and_import(self) -> dict:
        """Kiểm tra ba nguồn, thay dữ liệu và đồng bộ đồ thị tổ chức."""

        nguyen_huu_tung_birth_date, individual_criteria = (
            self.individual_kpi_reader.read(self.settings.individual_kpi_import_path)
        )
        personnel_records = self.personnel_reader.read(
            self.settings.personnel_import_path,
            nguyen_huu_tung_birth_date,
        )
        criteria, catalog = self.catalog_reader.read(
            self.settings.work_catalog_import_path
        )
        self._truncate_business_tables()
        KPITemplateService(self.database_session).replace_templates(
            criteria,
            individual_criteria,
        )
        organization = self._create_organization()
        departments = self._create_departments(organization)
        self._create_work_catalog(catalog)
        users = self._create_users(departments, personnel_records)
        self._configure_reporting_lines(users)
        self.database_session.commit()
        self._clear_local_storage()
        self._synchronize_graph(organization, departments, users)
        return {
            "organization": organization.name,
            "department_count": len(departments),
            "personnel_count": len(users),
            "kpi_eligible_count": sum(user.is_kpi_eligible for user in users),
            "common_criterion_count": len(criteria),
            "work_catalog_count": len(catalog),
            "active_account_count": 0,
        }

    def _truncate_business_tables(self) -> None:
        """Xóa dữ liệu nghiệp vụ cũ trong cùng giao dịch trước khi nhập lại."""

        self.database_session.execute(
            text(
                """
                TRUNCATE TABLE
                    conversation_summary, messages, conversations, chat_logs,
                    reports, kpi_scores, kpi_assessment_inputs, kpi_criteria,
                    document_type_rules, kpi_templates, document_chunks,
                    task_evidences, task_assignments, tasks, work_catalog_items,
                    user_work_areas, users, departments
                RESTART IDENTITY CASCADE
                """
            )
        )

    def _create_organization(self) -> Department:
        """Tạo nút tổ chức gốc UBND phường Gia Viên."""

        organization = Department(
            name=self.settings.organization_name,
            code=self.settings.organization_code,
            unit_type="ORGANIZATION",
            parent_id=None,
        )
        self.database_session.add(organization)
        self.database_session.flush()
        return organization

    def _create_departments(self, organization: Department) -> dict[str, Department]:
        """Tạo sáu đơn vị Gia Viên dưới nút tổ chức gốc."""

        departments: dict[str, Department] = {}
        for code, name in DEPARTMENT_NAMES.items():
            department = Department(
                name=name,
                code=code,
                unit_type=(
                    "AUTHORITY" if code == "LANH_DAO_UBND"
                    else "UNIT"
                ),
                parent_id=organization.id,
            )
            self.database_session.add(department)
            self.database_session.flush()
            departments[code] = department
        return departments

    def _create_work_catalog(self, catalog: list[WorkCatalogRecord]) -> None:
        """Ghi đủ 371 mã công việc đã kiểm tra vào cơ sở dữ liệu."""

        for item in catalog:
            self.database_session.add(WorkCatalogItem(**item.__dict__))
        self.database_session.flush()

    def _create_users(
        self,
        departments: dict[str, Department],
        records: list[PersonnelRecord],
    ) -> list[User]:
        """Tạo 73 hồ sơ người dùng cùng vai trò, mẫu KPI và lĩnh vực công tác."""

        users: list[User] = []
        for record in records:
            template = resolve_position_template(
                record.organization_role,
                record.full_name,
            )
            user = User(
                full_name=record.full_name,
                email=None,
                hashed_password=None,
                role=USER_ROLE,
                kpi_role_template=template.code,
                permission_level=template.permission_level,
                organization_role=record.organization_role,
                organization_domain="UBND",
                primary_position_code=record.primary_position_code,
                personnel_type=record.personnel_type,
                is_kpi_eligible=record.is_kpi_eligible,
                department_id=departments[record.department_code].id,
                position_title=record.position_title,
                phone_number=None,
                birth_year=record.date_of_birth.year if record.date_of_birth else None,
                date_of_birth=record.date_of_birth,
                ethnicity=record.ethnicity,
                party_joined_date=MISSING_INFORMATION,
                general_education=MISSING_INFORMATION,
                professional_qualification=MISSING_INFORMATION,
                political_theory=record.political_theory,
                source_work_area=record.source_work_area,
                import_notes=record.import_notes,
                avatar_url=None,
                is_active=False,
            )
            self.database_session.add(user)
            self.database_session.flush()
            for area_index, (area_code, area_name) in enumerate(record.work_areas):
                self.database_session.add(
                    UserWorkArea(
                        user_id=user.id,
                        area_code=area_code,
                        area_name=area_name,
                        is_primary=area_index == 0,
                    )
                )
            users.append(user)
        self.database_session.flush()
        return users

    def _configure_reporting_lines(self, users: list[User]) -> None:
        """Nối tuyến quản lý; đơn vị chưa có trưởng được nối thẳng lãnh đạo UBND."""

        authority = next(
            (
                user
                for user in users
                if user.organization_role == UBND_AUTHORITY_ROLE
                and "phó" not in user.position_title.lower()
            ),
            None,
        )
        heads = {
            user.department_id: user
            for user in users
            if user.organization_role == UNIT_HEAD_ROLE
        }
        for user in users:
            if user.organization_role == UNIT_HEAD_ROLE:
                user.manager_id = authority.id if authority else None
                user.management_scope_json = {"all_department": True}
            elif user.organization_role in {UNIT_DEPUTY_ROLE, SPECIALIST_ROLE}:
                head = heads.get(user.department_id)
                user.manager_id = head.id if head else (authority.id if authority else None)
            if user.organization_role == UNIT_DEPUTY_ROLE:
                user.management_scope_json = {
                    "all_department": "phụ trách chung" in user.position_title.lower(),
                    "work_area_codes": [area.area_code for area in user.work_areas],
                }
        self.database_session.flush()

    def _clear_local_storage(self) -> None:
        """Dọn tệp nghiệp vụ và cơ sở đồ thị cũ sau khi nhập thành công."""

        for upload_path in self.settings.upload_dir.iterdir():
            if upload_path.name == ".gitkeep":
                continue
            if upload_path.is_dir():
                shutil.rmtree(upload_path)
            else:
                upload_path.unlink()
        if self.settings.kuzu_db_path.exists():
            shutil.rmtree(self.settings.kuzu_db_path)
        self.settings.kuzu_db_path.mkdir(parents=True, exist_ok=True)

    def _synchronize_graph(
        self,
        organization: Department,
        departments: dict[str, Department],
        users: list[User],
    ) -> None:
        """Đồng bộ nút tổ chức, đơn vị và nhân sự sang cơ sở đồ thị KùzuDB."""

        graph_store = KuzuGraphStore(str(self.settings.kuzu_db_path))
        graph_store.init_schema()
        graph_store.upsert_department(organization)
        for department in departments.values():
            graph_store.upsert_department(department)
        for user in users:
            graph_store.upsert_user(user)
            graph_store.link_user_department(user.id, user.department_id)
