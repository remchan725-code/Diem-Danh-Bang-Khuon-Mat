"""Per-account review of offline attendance. Only an explicit retry may send a row."""
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QPlainTextEdit,
)

import api_client


def reconcile(row, retry=False):
    """Return a safe explanation and whether the local row can be marked synced."""
    if row.get("legacy_claim"):
        return "Thiếu thời điểm mở lượt. Cần đối soát thủ công.", False
    if not row.get("ma_sv") or not str(row["ca_hoc_id"]).isdecimal():
        return "Thiếu mã sinh viên hoặc mã ca không hợp lệ.", False
    if row.get("recovered_opened") is not None:
        status = api_client.dong_bo_phuc_hoi(row, check_only=not retry)
        if status == "da_nhan":
            return "Máy chủ đã nhận đúng mã yêu cầu.", True
        if retry and status == "da_them":
            return "Đã thêm vào hàng chờ máy chủ.", True
        return "Chưa nhận được xác nhận cho mã yêu cầu này.", False

    # Older manual submissions do not carry a server-side request ID.
    session = int(row["ca_hoc_id"])
    snapshot = api_client.doi_soat_ngoai_tuyen(session)
    code = row["ma_sv"].strip().upper()
    matches = [s for s in snapshot["rows"] if s["loai_dot"] == row["loai_dot"]
               and s["ma_sv"].strip().upper() == code]
    if (snapshot["ca_hoc_id"] != session or len(matches) != 1
            or row["sinh_vien_id"] not in ("code:" + code, str(matches[0]["id"]))):
        return "Không xác minh được sinh viên trong ca đã chọn.", False
    student = matches[0]
    if student["hang_cho"] or student["lich_su"]:
        return "Đã có hàng chờ hoặc lịch sử. Không thể xác nhận cùng yêu cầu, cần đối soát thủ công.", False
    if not student["mo_luc"]:
        return "Lượt chưa mở hoặc đã đóng.", False
    if not retry:
        return "Lượt đang mở. Chưa có mã này trên máy chủ.", False
    result = api_client.gui_ma_sv(session, row["loai_dot"], code, mo_luc=student["mo_luc"])
    if result.get("da_co_trong_hang_cho") is not False:
        return "Chưa xác nhận được yêu cầu mới. Kiểm tra hàng chờ.", False
    return "Đã thêm vào hàng chờ máy chủ.", True


class ExceptionDialog(QDialog):
    def __init__(self, parent, store, start_task, current):
        super().__init__(parent)
        self.store = store
        self.start_task = start_task
        self.current = current
        self.setWindowTitle("Ngoại lệ điểm danh · Kho cá nhân")
        self.resize(850, 540)
        layout = QVBoxLayout(self)
        self.filters = QComboBox()
        self.filters.addItems(["Cần xử lý", "Tất cả bản ghi chờ", "Nhật ký xử lý"])
        layout.addWidget(self.filters)
        self.table = QTableWidget(0, 5)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 2)
        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        layout.addWidget(self.history, 1)
        self.reason = QLineEdit()
        self.reason.setMaxLength(500)
        self.reason.setPlaceholderText("Lý do xử lý (bắt buộc khi tạm giữ, bỏ giữ hoặc gửi lại)")
        layout.addWidget(self.reason)
        buttons = QHBoxLayout()
        self.check = QPushButton("Kiểm tra lại")
        self.hold = QPushButton("Tạm giữ")
        self.retry = QPushButton("Gửi lại dòng này")
        close = QPushButton("Đóng")
        for button in (self.check, self.hold, self.retry, close):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.filters.currentIndexChanged.connect(self.reload)
        self.table.itemSelectionChanged.connect(self.select)
        self.hold.clicked.connect(lambda: self.act("hold"))
        self.check.clicked.connect(lambda: self.act("check"))
        self.retry.clicked.connect(lambda: self.act("retry"))
        close.clicked.connect(self.reject)
        self.reload()

    def reload(self):
        mode = self.filters.currentIndex()
        self.rows = []
        self.table.setRowCount(0)
        self.table.setHorizontalHeaderLabels(["Ca", "Lượt", "Mã SV", "Trạng thái", "Kết quả gần nhất"])
        self.reason.clear()
        try:
            data = self.store.sync_history() if mode == 2 else self.store.get_pending_attendance()
            for row in data:
                if mode == 2:
                    state = row["action"]
                elif row.get("legacy_claim"):
                    state = "Thiếu phiên bản lượt"
                elif row["held"]:
                    state = "Tạm giữ"
                elif row["event_id"] or not row["ma_sv"]:
                    state = "Cần kiểm tra"
                elif mode == 0:
                    continue
                else:
                    state = "Chờ gửi"
                i = len(self.rows)
                self.rows.append(row)
                self.table.insertRow(i)
                values = (row["ca_hoc_id"], "Đầu giờ" if row["loai_dot"] == "dau_gio" else "Cuối giờ",
                          row["ma_sv"] or "—", state, row["detail"] or "Chưa có kết quả")
                for col, value in enumerate(values):
                    self.table.setItem(i, col, QTableWidgetItem(str(value)))
            self.table.resizeColumnsToContents()
            self.message.setText(f"{len(self.rows)} dòng. Kiểm tra lại không gửi điểm danh. "
                                 "Dòng tạm giữ được bỏ qua khi đồng bộ.")
        except Exception:
            self.message.setText("Không đọc được kho cá nhân. Hãy mở lại cửa sổ.")
        self.select()

    def select(self):
        i = self.table.currentRow()
        row = self.rows[i] if self.table.selectedItems() and 0 <= i < len(self.rows) else None
        self.selected = row
        editable = row is not None and self.filters.currentIndex() != 2
        self.check.setEnabled(editable)
        self.hold.setEnabled(editable)
        self.hold.setText("Bỏ tạm giữ" if editable and row["held"] else "Tạm giữ")
        self.retry.setEnabled(editable and not row["held"] and not row.get("legacy_claim"))
        self.reason.setEnabled(editable)
        self.reason.clear()
        self.history.clear()
        if row:
            try:
                events = self.store.sync_history(row["request_id"])
            except Exception:
                self.history.setPlainText("Không đọc được nhật ký. Hãy kiểm tra kho cá nhân.")
                return
            self.history.setPlainText("\n".join(
                f"{event['created_at']} UTC · {event['action']} · {event['detail']} · {event['reason']}"
                for event in events) or "Chưa có nhật ký xử lý.")

    def act(self, action):
        if not self.current():
            self.reject()
            return
        row = self.selected
        reason = self.reason.text().strip()
        if action != "check" and not reason:
            self.message.setText("Hãy nhập lý do xử lý trước khi tiếp tục.")
            return
        if action == "hold":
            self.finish(row, "Bỏ tạm giữ" if row["held"] else "Tạm giữ",
                        "Đã đổi trạng thái đồng bộ.", reason, held=not row["held"])
            return
        if action == "retry":
            # Save intent before the network call. A crash or logout leaves the row on hold.
            try:
                version = self.store.record_sync_event(row, "Yêu cầu gửi lại",
                    "Chưa xác nhận kết quả. Nếu gián đoạn, kiểm tra lại trước khi bỏ giữ.", reason, held=True)
            except Exception:
                self.reload()
                self.message.setText("Dữ liệu đã thay đổi hoặc không thể lưu lý do. Chưa gửi.")
                return
            row = dict(row, event_id=version, held=True)
        self.setEnabled(False)
        self.message.setText("Đang đối chiếu với máy chủ…")
        self.start_task(self, row, action == "retry", reason)

    def finish(self, row, action, detail, reason, *, synced=False, held=None):
        if not self.current():
            self.reject()
            return
        self.setEnabled(True)
        try:
            self.store.record_sync_event(row, action, detail, reason, synced=synced, held=False if synced else held)
        except Exception:
            detail = "Không lưu được kết quả hoặc dòng đã thay đổi. Hãy kiểm tra lại trước khi gửi."
        self.reload()
        self.message.setText(detail)
