"""Contract and security regression checks for Mục 14 (NhatKyXacThuc viewer)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTH_LOGS_SQL = ROOT / "FaceID-Database" / "auth_logs.sql"
MIGRATION_PSQL = ROOT / "FaceID-Database" / "migration_admin_from_8.psql"
CONTRACT_SQL = ROOT / "FaceID-Database" / "check_web_contract.sql"
AUTH_LOGS_JS = ROOT / "FaceID-Administration" / "auth_logs.js"
AUDIT_JS = ROOT / "FaceID-Administration" / "audit.js"


class AuthLogsContractTests(unittest.TestCase):
    def test_sql_enforces_immutability_role_scope_and_no_biometrics(self):
        sql = AUTH_LOGS_SQL.read_text(encoding="utf-8")
        self.assertRegex(
            sql,
            r"REVOKE\s+INSERT,\s*UPDATE,\s*DELETE,\s*TRUNCATE\s+ON\s+public\.nhatkyxacthuc\s+FROM\s+PUBLIC,\s*anon,\s*authenticated",
        )
        self.assertIn("SECURITY DEFINER SET search_path = ''", sql)
        self.assertIn("WHERE user_id = auth.uid() AND is_active", sql)
        self.assertIn("role_name NOT IN ('dev_admin', 'giang_vien')", sql)
        self.assertIn("public.phanconggiangvien", sql)
        self.assertIn("FROM PUBLIC, anon", sql)
        self.assertIn("TO authenticated", sql)
        self.assertNotIn("vector_tho", sql)
        self.assertNotIn("vector_khuon_mat", sql)
        self.assertNotIn("anh_xem_truoc", sql)

    def test_migration_and_contract_check_include_rpc_signature(self):
        migration = MIGRATION_PSQL.read_text(encoding="utf-8")
        self.assertIn(r"\ir auth_logs.sql", migration)
        contract = CONTRACT_SQL.read_text(encoding="utf-8")
        self.assertIn(
            "rpc_nhat_ky_xac_thuc(integer,integer,text,text,date,date,text,integer,boolean)",
            contract,
        )
        self.assertIn(
            "p_class,p_session,p_result,p_reason,p_from,p_to,p_query,p_page,p_export",
            contract,
        )

    def test_frontend_uses_scoped_rpc_and_csv_formula_guard(self):
        js = AUTH_LOGS_JS.read_text(encoding="utf-8")
        self.assertIn("rpc_nhat_ky_xac_thuc", js)
        self.assertNotIn(".from('nhatkyxacthuc')", js)
        self.assertIn("=+-@", js.replace("[=+@-]", "=+-@"))
        self.assertTrue(re.search(r"^\s*const safe=/", js, re.MULTILINE))
        audit_js = AUDIT_JS.read_text(encoding="utf-8")
        self.assertIn("renderAuthLogs", audit_js)
        self.assertIn("auditTabAdmin", audit_js)
        self.assertIn("auditTabAuth", audit_js)
