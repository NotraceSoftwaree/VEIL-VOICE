"""VEIL VOICE: background voice changer for Windows audio applications.
Run: python main.py
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import math
import threading
import time
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, QTimer, QUrl, QRectF, QEvent
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QAction, QIcon, QPainter, QColor, QPixmap, QPen, QRadialGradient, QBrush, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QFileDialog, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QSlider, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from dsp import PRESETS, VoiceParams
from audio_engine import (AudioEngine, is_default_device_alias, is_multichannel_cable,
                          is_standard_cable_input, looks_virtual, query_audio_devices)
from audio_defaults import DefaultCaptureSession
from driver_setup import launch_driver_setup
from updater import check_for_update, download_installer

APP_NAME = "VEIL VOICE"
APP_VERSION = "0.5.0"
INSTANCE_NAME = "VEIL_VOICE_GUI_INSTANCE"

STYLE = r"""
QWidget { background: transparent; color: #e4ebf5; font-family: 'Segoe UI'; font-size: 13px; }
QMainWindow, QScrollArea, QWidget#root { background: #020617; }
QFrame#panel, QFrame#footerPanel { background: #0e1223; border: 1px solid #334155; border-radius: 14px; }
QFrame#hero { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #0f172a,stop:0.55 #101e2c,stop:1 #102a2d); border: 1px solid #335b56; border-radius: 16px; }
QFrame#miniPanel { background: #111e2b; border: 1px solid #263c4a; border-radius: 12px; }
QFrame#driverPanel { background: #242018; border: 1px solid #8d7442; border-radius: 10px; }
QLabel#eyebrow { font-family: 'Cascadia Code', 'Consolas'; font-size: 11px; font-weight: 750; color: #86f5d0; }
QLabel#mainTitle { font-size: 32px; font-weight: 780; color: #f4f9fc; }
QLabel#subtitle { font-size: 12px; color: #9eb0c2; }
QLabel#section { font-family: 'Cascadia Code', 'Consolas'; font-size: 16px; font-weight: 740; color: #f1f6fd; }
QLabel#fieldLabel { font-size: 12px; color: #c6d7e1; font-weight: 650; }
QLabel#fieldValue { font-size: 12px; color: #8ff6d4; font-weight: 700; }
QLabel#muted { font-size: 11px; color: #95a8b7; }
QLabel#status { font-size: 12px; font-weight: 700; color: #a8e9d9; }
QLabel#pill { background: #12332e; border: 1px solid #315a53; border-radius: 6px; padding: 8px 12px; color: #98eacb; font-family: 'Cascadia Code', 'Consolas'; font-size: 10px; font-weight: 750; }
QComboBox, QLineEdit { background: #172333; border: 1px solid #41566b; border-radius: 8px; color: #f0f7fb; padding: 11px 12px; min-height: 20px; selection-background-color: #276c62; }
QComboBox:hover, QLineEdit:focus { border-color: #7ee2c6; }
QComboBox::drop-down { border: 0; width: 28px; }
QComboBox QAbstractItemView { background: #1b2937; color: #f0f7fb; selection-background-color: #276c62; }
QPushButton { border: 1px solid #41566b; border-radius: 8px; padding: 11px 15px; background: #203040; color: #d7e6f0; font-weight: 650; }
QPushButton:hover { background: #293f51; border-color: #527e85; }
QPushButton:pressed { background: #1a5651; }
QPushButton#startButton { background: #8bf0cc; border: none; color: #10232a; font-size: 14px; font-weight: 800; padding: 14px 18px; border-radius: 8px; }
QPushButton#startButton:hover { background: #bcffe4; }
QPushButton#startButton[active="true"] { background: #2c564f; color: #d2fff2; border: 1px solid #4d8b7c; }
QPushButton[preset="true"] { background: #172333; border: 1px solid #304556; text-align: left; padding: 15px 18px; border-radius: 8px; }
QPushButton[preset="true"]:checked { background: #204b47; border: 1px solid #83efd0; color: #fafffd; }
QPushButton[preset="true"]:hover { border: 1px solid #83d8c5; }
QSlider::groove:horizontal { border: none; height: 5px; background: #344657; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #74dcbe; border-radius: 2px; }
QSlider::handle:horizontal { background: #e7fff8; border: 2px solid #6ccdb4; width: 16px; height: 16px; margin: -7px 0; border-radius: 10px; }
QProgressBar { background: #243747; border: none; border-radius: 5px; height: 10px; }
QProgressBar::chunk { background: #81e6c9; border-radius: 5px; }
QCheckBox { color: #cbd9e7; spacing: 9px; }
QCheckBox::indicator { width: 17px; height: 17px; border: 1px solid #657c88; border-radius: 5px; background: #213242; }
QCheckBox::indicator:checked { background: #7be6c4; border: 1px solid #8beccb; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: #121d2c; width: 8px; border: none; }
QScrollBar::handle:vertical { background: #3f5a64; border-radius: 4px; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QCheckBox:focus { border: 2px solid #a7ffdd; }
"""


class SignalOrb(QWidget):
    """Soft neon signal viewport, animated from RMS levels (no recording)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = 0.0
        self.phase = 0.0
        self.setMinimumSize(168, 168)
        self.setMaximumSize(190, 190)

    def update_level(self, level):
        self.level = self.level * .77 + min(1.0, max(0.0, float(level) * 5.0)) * .23
        self.phase += .075
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        r = min(w, h) * .40
        glow = QRadialGradient(cx, cy, r * 1.28)
        glow.setColorAt(0, QColor(62, 205, 159, int(42 + self.level * 65)))
        glow.setColorAt(.55, QColor(73, 152, 170, 28))
        glow.setColorAt(1, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(QRectF(cx-r*1.35, cy-r*1.35, r*2.7, r*2.7))
        for i in range(3):
            rr = r * (.58 + i * .22)
            pen = QPen(QColor(118, 235, 202, 38 + i * 26))
            pen.setWidthF(1.0 if i != 1 else 1.5)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(cx-rr, cy-rr, rr*2, rr*2))
        n = 58
        for i in range(n):
            angle = 2 * math.pi * i / n - math.pi / 2
            wave = math.sin(i * .43 + self.phase * 2.1)**2
            amp = 4 + (self.level * 28) * (.20 + wave * .8)
            x1 = cx + (r * .62) * math.cos(angle)
            y1 = cy + (r * .62) * math.sin(angle)
            x2 = cx + (r * .62 + amp) * math.cos(angle)
            y2 = cy + (r * .62 + amp) * math.sin(angle)
            pen = QPen(QColor(122, 244, 203, int(95 + wave * 135)))
            pen.setWidthF(2.3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))
        painter.setPen(QColor('#d7fff2'))
        font = painter.font()
        font.setFamily('Segoe UI')
        font.setPixelSize(17)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(cx-r, cy-17, r*2, 26), Qt.AlignmentFlag.AlignCenter, 'VEIL')
        font.setPixelSize(8)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor('#9dc6bb'))
        painter.drawText(QRectF(cx-r, cy+9, r*2, 18), Qt.AlignmentFlag.AlignCenter, 'SIGNAL / LIVE')
        painter.end()


def make_icon():
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#84eccb"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(5, 5, 54, 54, 17, 17)
    painter.setPen(QColor("#10252b"))
    font = painter.font()
    font.setFamily("Segoe UI")
    font.setPixelSize(33)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "V")
    painter.end()
    return QIcon(pix)


def label(text, style=None):
    result = QLabel(text)
    if style:
        result.setObjectName(style)
    result.setWordWrap(True)
    return result


def card(name="panel"):
    frame = QFrame()
    frame.setObjectName(name)
    return frame


def get_autostart():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            value, _ = winreg.QueryValueEx(key, "VeilVoice")
            return bool(value)
    except OSError:
        return False


def set_autostart(enable):
    if sys.platform != "win32":
        raise RuntimeError("Автозапуск поддерживается только на Windows")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as key:
        if enable:
            if getattr(sys, 'frozen', False):
                command = f'"{Path(sys.executable).resolve()}" --minimized'
            else:
                exe = Path(sys.executable).resolve()
                quiet = exe.with_name("pythonw.exe")
                if quiet.exists():
                    exe = quiet
                command = f'"{exe}" "{Path(__file__).resolve()}" --minimized'
            winreg.SetValueEx(key, "VeilVoice", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "VeilVoice")
            except FileNotFoundError:
                pass


class VeilWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_icon())
        self.resize(1040, 820)
        self.setMinimumSize(720, 640)
        self.setStyleSheet(STYLE)
        self.config = QSettings("LocalVeil", "VeilVoice")
        self.default_capture = DefaultCaptureSession(self.config)
        # Recover a route left behind by a crash, if Windows still uses VEIL's cable.
        self.default_capture.restore()
        self.engine = AudioEngine()
        self.exiting = False
        self.loading = False
        self.preset_buttons = {}
        self.controls = {}
        self.devices = []
        self.current_preset = str(self.config.value("preset", "Тень"))
        if self.current_preset not in PRESETS:
            self.current_preset = "Тень"
        self.params = self._load_params()
        self._build_ui()
        self._setup_tray()
        self.shortcut_mute = QShortcut(QKeySequence("Ctrl+M"), self)
        self.shortcut_mute.activated.connect(lambda: self.mute.setChecked(not self.mute.isChecked()))
        self._refresh_devices()
        self._use_params(self.params, self.current_preset)
        self._refresh_start_button()
        # Optional automatic activation after Windows logon or a normal relaunch.
        if self.auto_process.isChecked():
            QTimer.singleShot(650, self._start_if_ready)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_audio)
        self.timer.start(80)
        self.device_timer = QTimer(self)
        self.device_timer.timeout.connect(self._refresh_devices_if_missing)
        self.device_timer.start(5000)
        self._update_queue = queue.SimpleQueue()
        self._update_busy = False
        self._update_last_check = 0.0
        self._available_update = None
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self._poll_updates)
        self.update_timer.start(250)
        self.update_interval = QTimer(self)
        self.update_interval.timeout.connect(self._check_updates)
        self.update_interval.start(10 * 60 * 1000)
        QTimer.singleShot(3000, self._check_updates)

    def _load_params(self):
        if self.current_preset != "Свой":
            return PRESETS[self.current_preset]
        try:
            data = json.loads(str(self.config.value("custom", "{}")))
            return VoiceParams(**{key: data.get(key, val) for key, val in asdict(PRESETS["Свой"]).items()})
        except (ValueError, TypeError):
            return PRESETS["Свой"]

    def _build_ui(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.setCentralWidget(scroll)
        content = QWidget()
        content.setObjectName("root")
        scroll.setWidget(content)
        outer = QVBoxLayout(content)
        outer.setSpacing(16)
        outer.setContentsMargins(28, 26, 28, 25)

        topbar = QHBoxLayout()
        topbar.setContentsMargins(4, 0, 4, 0)
        topbar.addWidget(label("VEIL / VOICE    [ LOCAL AUDIO CONSOLE ]", "eyebrow"))
        topbar.addStretch()
        topbar.addWidget(label("LOCAL AUDIO  •  LIVE / RECORD", "pill"))
        outer.addLayout(topbar)

        hero = card("hero")
        hero_l = QHBoxLayout(hero)
        hero_l.setContentsMargins(25, 19, 25, 19)
        hero_l.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(label("SESSION 01  /  VOICE TRANSFORMATION", "eyebrow"))
        left.addWidget(label("Твой голос.\nТвои настройки.", "mainTitle"))
        left.addWidget(label("Локальные эффекты · фоновая работа · виртуальный микрофон\n"
                             "Проверь маршрут микрофона перед разговором.", "subtitle"))
        left.addStretch()
        self.status_chip = label("●  ДВИЖОК ВЫКЛЮЧЕН", "pill")
        left.addWidget(self.status_chip, alignment=Qt.AlignmentFlag.AlignLeft)
        hero_l.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(2)
        self.orb = SignalOrb()
        right.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.start_button = QPushButton("АКТИВИРОВАТЬ")
        self.start_button.setObjectName("startButton")
        self.start_button.setMinimumWidth(180)
        self.start_button.clicked.connect(self._toggle_audio)
        right.addWidget(self.start_button)
        hero_l.addLayout(right)
        outer.addWidget(hero)

        routing = card()
        rl = QVBoxLayout(routing)
        rl.setContentsMargins(19, 18, 19, 18)
        rl.setSpacing(11)
        titlebar = QHBoxLayout()
        titlebar.addWidget(label("01 / Маршрут звука", "section"))
        titlebar.addStretch()
        refresh = QPushButton("Обновить устройства")
        refresh.clicked.connect(lambda: self._refresh_devices(fresh=True))
        titlebar.addWidget(refresh)
        rl.addLayout(titlebar)
        rcom = QHBoxLayout()
        rcom.setSpacing(13)
        mic_col = QVBoxLayout()
        mic_col.addWidget(label("НАСТОЯЩИЙ МИКРОФОН", "fieldLabel"))
        self.mic = QComboBox()
        self.mic.setMinimumWidth(230)
        self.mic.currentIndexChanged.connect(self._mic_selected)
        mic_col.addWidget(self.mic)
        rcom.addLayout(mic_col, 1)
        cable_col = QVBoxLayout()
        cable_col.addWidget(label("ВИРТУАЛЬНЫЙ ВЫХОД (CABLE INPUT)", "fieldLabel"))
        self.cable = QComboBox()
        self.cable.setMinimumWidth(230)
        self.cable.currentIndexChanged.connect(self._save_route)
        cable_col.addWidget(self.cable)
        rcom.addLayout(cable_col, 1)
        rl.addLayout(rcom)
        self.driver_notice = card("driverPanel")
        driver_layout = QVBoxLayout(self.driver_notice)
        driver_layout.setContentsMargins(16, 14, 16, 14)
        driver_layout.setSpacing(8)
        driver_layout.addWidget(label("НУЖНА ПЕРВАЯ НАСТРОЙКА / VIRTUAL MICROPHONE", "eyebrow"))
        self.driver_message = label(
            "Виртуальный микрофон ещё не установлен. Нажми кнопку ниже, чтобы открыть "
            "официальную страницу VB-Audio. Скачай VB-CABLE, распакуй архив, запусти "
            "VBCABLE_Setup_x64.exe от имени администратора и перезагрузи компьютер. "
            "После перезагрузки VEIL найдёт CABLE Input.", "fieldLabel"
        )
        driver_layout.addWidget(self.driver_message)
        driver_layout.addWidget(label(
            "VB-CABLE — donationware. Если программа полезна, ты можешь поддержать разработчика "
            "на vb-cable.com. Установка драйвера требует прав администратора.", "muted"
        ))
        driver_actions = QHBoxLayout()
        install_driver = QPushButton("Скачать VB-CABLE")
        install_driver.clicked.connect(self._install_driver)
        driver_actions.addWidget(install_driver)
        check_driver = QPushButton("Проверить снова")
        check_driver.clicked.connect(lambda: self._refresh_devices(fresh=True))
        driver_actions.addWidget(check_driver)
        driver_actions.addStretch()
        driver_layout.addLayout(driver_actions)
        rl.addWidget(self.driver_notice)
        self.driver_notice.hide()
        rl.addWidget(label("В Discord и других программах выбирай для микрофона CABLE Output. "
                           "В этой программе на выходе должен стоять CABLE Input.", "muted"))
        service_row = QHBoxLayout()
        service_row.addWidget(label("ПОДКЛЮЧЕНИЕ ЗВОНКОВ", "fieldLabel"))
        self.service = QComboBox()
        self.service.addItems(["Discord", "Zoom", "Telegram", "Microsoft Teams", "Google Meet", "Другое приложение"])
        self.service.currentTextChanged.connect(self._service_changed)
        service_row.addWidget(self.service, 1)
        rl.addLayout(service_row)
        self.service_hint = label("", "muted")
        rl.addWidget(self.service_hint)
        self._service_changed(self.service.currentText())
        outer.addWidget(routing)

        capture = card()
        cl = QVBoxLayout(capture)
        cl.setContentsMargins(19, 17, 19, 18)
        cl.setSpacing(10)
        cl.addWidget(label("02 / Прослушивание и запись", "section"))
        cl.addWidget(label("Запись включается только вручную и сохраняет обработанный голос в WAV. "
                           "Для прослушивания используй наушники, чтобы избежать эха.", "muted"))
        monitor_row = QHBoxLayout()
        monitor_row.addWidget(label("НАУШНИКИ / ВЫХОД", "fieldLabel"))
        self.monitor_device = QComboBox()
        monitor_row.addWidget(self.monitor_device, 1)
        self.monitor_button = QPushButton("Слушать голос")
        self.monitor_button.clicked.connect(self._toggle_monitor)
        monitor_row.addWidget(self.monitor_button)
        cl.addLayout(monitor_row)
        record_row = QHBoxLayout()
        record_row.addWidget(label("ПАПКА ЗАПИСЕЙ", "fieldLabel"))
        self.record_folder = QLineEdit(str(self.config.value("record_folder", str(Path.home()))))
        self.record_folder.editingFinished.connect(lambda: self.config.setValue("record_folder", self.record_folder.text()))
        record_row.addWidget(self.record_folder, 1)
        choose_folder = QPushButton("Выбрать")
        choose_folder.clicked.connect(self._choose_record_folder)
        record_row.addWidget(choose_folder)
        cl.addLayout(record_row)
        self.record_button = QPushButton("Начать запись")
        self.record_button.clicked.connect(self._toggle_recording)
        cl.addWidget(self.record_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.record_status = label("Запись выключена", "muted")
        cl.addWidget(self.record_status)
        outer.addWidget(capture)

        presets = card()
        pl = QVBoxLayout(presets)
        pl.setContentsMargins(19, 17, 19, 18)
        pl.addWidget(label("03 / Голосовые режимы", "section"))
        pl.addWidget(label("Быстрые режимы. Выбери характер, затем доведи оттенок вручную.", "muted"))
        pg = QGridLayout()
        pg.setSpacing(9)
        descriptions = {
            "Тень": "Глуше и глубже", "Бас": "Низкий тон", "Высокий": "Лёгкий, высокий",
            "Радио": "Узкий спектр", "Синтетик": "Электронная окраска",
            "Робот": "Металлический", "Фантом": "Призрачный",
            "Аноним": "Сильная окраска", "Маска": "Модуляция и сдвиг", "Космос": "Дальний сигнал",
            "Винтаж": "Плёночный канал", "Диктор": "Ровный голос", "Кибер": "Цифровая окраска",
            "Эфир": "Яркий голос", "Свой": "Точная настройка",
        }
        for i, name in enumerate(PRESETS):
            button = QPushButton(f"{name}\n{descriptions[name]}")
            button.setProperty("preset", True)
            button.setCheckable(True)
            button.setMinimumHeight(59)
            button.clicked.connect(lambda checked=False, name=name: self._select_preset(name))
            self.preset_buttons[name] = button
            pg.addWidget(button, i // 4, i % 4)
        pl.addLayout(pg)
        outer.addWidget(presets)

        profiles = card()
        pfl = QVBoxLayout(profiles)
        pfl.setContentsMargins(19, 18, 19, 19)
        pfl.setSpacing(11)
        pfl.addWidget(label("04 / Мои профили", "section"))
        pfl.addWidget(label("Сохраняй собственные голоса и переключай их за пару нажатий.", "muted"))
        pfr = QHBoxLayout()
        self.profile_name = QLineEdit()
        self.profile_name.setPlaceholderText("Название нового профиля")
        self.profile_name.setMaxLength(48)
        pfr.addWidget(self.profile_name, 2)
        save = QPushButton("Сохранить голос")
        save.clicked.connect(self._save_profile)
        pfr.addWidget(save, 1)
        pfl.addLayout(pfr)
        pfr2 = QHBoxLayout()
        self.profile_picker = QComboBox()
        pfr2.addWidget(self.profile_picker, 2)
        use = QPushButton("Загрузить")
        use.clicked.connect(self._load_profile)
        pfr2.addWidget(use)
        remove = QPushButton("Удалить")
        remove.clicked.connect(self._delete_profile)
        pfr2.addWidget(remove)
        pfl.addLayout(pfr2)
        pfr3 = QHBoxLayout()
        export_button = QPushButton("Экспорт .json")
        export_button.clicked.connect(self._export_profiles)
        pfr3.addWidget(export_button)
        import_button = QPushButton("Импорт .json")
        import_button.clicked.connect(self._import_profiles)
        pfr3.addWidget(import_button)
        pfr3.addStretch()
        pfl.addLayout(pfr3)
        outer.addWidget(profiles)
        self._refresh_profiles()

        tweaks = card()
        tl = QVBoxLayout(tweaks)
        tl.setContentsMargins(19, 19, 19, 15)
        tl.setSpacing(11)
        tl.addWidget(label("05 / Тонкая настройка", "section"))
        self._add_slider(tl, "pitch", "Высота голоса", -120, 120, 10.0, "полутона")
        self._add_slider(tl, "low_cut", "Срез низких частот", 60, 600, 1.0, "Гц")
        self._add_slider(tl, "high_cut", "Срез высоких частот", 1500, 8000, 1.0, "Гц")
        self._add_slider(tl, "drive", "Насыщение", 0, 100, 100.0, "%")
        self._add_slider(tl, "robot", "Металлический эффект", 0, 100, 100.0, "%")
        self._add_slider(tl, "gain_db", "Громкость", -12, 12, 1.0, "дБ")
        self._add_slider(tl, "gate_db", "Шумовой порог", -80, -30, 1.0, "дБ")
        self._add_slider(tl, "grain_ms", "Окно сдвига тона", 35, 100, 1.0, "мс")
        self._add_slider(tl, "robot_hz", "Частота модулятора", 40, 160, 1.0, "Гц")
        self._add_slider(tl, "tremolo", "Пульсация голоса", 0, 100, 100.0, "%")
        self._add_slider(tl, "tremolo_hz", "Частота пульсации", 10, 120, 10.0, "Гц")
        self._add_slider(tl, "crush_bits", "Разрядность эффекта", 4, 16, 1.0, "бит")
        self._add_slider(tl, "warmth_db", "Теплота голоса", -9, 9, 1.0, "дБ")
        self._add_slider(tl, "presence_db", "Чёткость речи", -9, 9, 1.0, "дБ")
        self._add_slider(tl, "compression", "Выравнивание громкости", 0, 100, 100.0, "%")
        outer.addWidget(tweaks)

        bottom = card("footerPanel")
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(19, 16, 19, 15)
        self.status_label = label("●  Не запущено", "status")
        bl.addWidget(self.status_label)
        meters = QHBoxLayout()
        meter_in = QVBoxLayout()
        meter_in.addWidget(label("Микрофон", "muted"))
        self.in_meter = QProgressBar()
        self.in_meter.setTextVisible(False)
        self.in_meter.setMaximum(100)
        meter_in.addWidget(self.in_meter)
        meters.addLayout(meter_in, 1)
        meter_out = QVBoxLayout()
        meter_out.addWidget(label("Изменённый голос", "muted"))
        self.out_meter = QProgressBar()
        self.out_meter.setTextVisible(False)
        self.out_meter.setMaximum(100)
        meter_out.addWidget(self.out_meter)
        meters.addLayout(meter_out, 1)
        bl.addLayout(meters)

        toggles = QHBoxLayout()
        self.mute = QCheckBox("Отключить звук")
        self.mute.toggled.connect(lambda v: setattr(self.engine, "muted", v))
        toggles.addWidget(self.mute)
        self.auto = QCheckBox("Запускать вместе с Windows")
        self.auto.setChecked(get_autostart())
        self.auto.toggled.connect(self._toggle_autostart)
        toggles.addWidget(self.auto)
        toggles.addStretch()
        bl.addLayout(toggles)
        self.auto_process = QCheckBox("Автоматически включать изменение голоса при запуске")
        self.auto_process.setChecked(self.config.value("auto_process", False, type=bool))
        self.auto_process.toggled.connect(lambda v: self.config.setValue("auto_process", v))
        bl.addWidget(self.auto_process)
        tools = QHBoxLayout()
        open_sound = QPushButton("Настройки микрофона Windows")
        open_sound.clicked.connect(self._open_sound_settings)
        tools.addWidget(open_sound)
        open_cable = QPushButton("Драйвер VB-CABLE")
        open_cable.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://vb-audio.com/Cable/")))
        tools.addWidget(open_cable)
        tools.addStretch()
        bl.addLayout(tools)
        bl.addWidget(label("Обработка голоса локальная; WAV создаётся только после нажатия записи. Сеть используется для проверки обновлений. "
                           "Крестик сворачивает VEIL в трей; полное закрытие — через меню значка. "
                           "Нельзя гарантировать анонимность: другое приложение может выбрать физический микрофон напрямую.", "muted"))
        outer.addWidget(bottom)

        updates = card()
        ul = QVBoxLayout(updates)
        ul.setContentsMargins(19, 16, 19, 17)
        ul.addWidget(label(f"06 / Обновления · версия {APP_VERSION}", "section"))
        self.update_status = label("Проверка релизов GitHub при запуске и во время работы.", "muted")
        self.update_status.setTextFormat(Qt.TextFormat.PlainText)
        ul.addWidget(self.update_status)
        actions = QHBoxLayout()
        self.update_check_button = QPushButton("Проверить обновления")
        self.update_check_button.clicked.connect(lambda: self._check_updates(manual=True))
        actions.addWidget(self.update_check_button)
        self.update_install_button = QPushButton("Скачать и установить")
        self.update_install_button.clicked.connect(self._install_update)
        self.update_install_button.hide()
        actions.addWidget(self.update_install_button)
        self.update_later_button = QPushButton("Позже")
        self.update_later_button.clicked.connect(self._dismiss_update)
        self.update_later_button.hide()
        actions.addWidget(self.update_later_button)
        actions.addStretch()
        ul.addLayout(actions)
        outer.addWidget(updates)
        outer.addStretch()

    def event(self, event):
        if event.type() == QEvent.Type.WindowActivate and hasattr(self, "_update_queue"):
            QTimer.singleShot(0, self._check_updates)
        return super().event(event)

    def _check_updates(self, manual=False):
        if not getattr(sys, "frozen", False):
            if manual:
                self.update_status.setText("Автообновление работает в установленной Windows-версии.")
            return
        if self._update_busy or (not manual and time.monotonic() - self._update_last_check < 60):
            return
        self._update_busy = True
        self._update_last_check = time.monotonic()
        self.update_check_button.setEnabled(False)
        if manual:
            self.update_status.setText("Проверяем релизы GitHub…")

        def worker():
            try:
                self._update_queue.put(("checked", check_for_update(APP_VERSION), manual))
            except Exception as exc:
                self._update_queue.put(("error", str(exc), manual))

        threading.Thread(target=worker, name="veil-update-check", daemon=True).start()

    def _poll_updates(self):
        while True:
            try:
                kind, value, manual = self._update_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                done, total = value
                self.update_status.setText(f"Загрузка обновления: {done * 100 // total}%")
                continue
            self._update_busy = False
            self.update_check_button.setEnabled(True)
            self.update_install_button.setEnabled(True)
            if kind == "error":
                if manual:
                    self.update_status.setText(f"Не удалось проверить или скачать обновление: {value}")
                continue
            if kind == "checked":
                self._available_update = value
                dismissed = str(self.config.value("updates/dismissed_version", ""))
                if value and (manual or value.version != dismissed):
                    self.update_status.setText(f"Доступна версия {value.version}. {value.notes[:500]}")
                    self.update_install_button.show()
                    self.update_later_button.show()
                elif not value:
                    self.update_status.setText("Установлена актуальная версия.")
                    self.update_install_button.hide()
                    self.update_later_button.hide()
            elif kind == "downloaded":
                self._launch_update(value)

    def _dismiss_update(self):
        if self._available_update:
            self.config.setValue("updates/dismissed_version", self._available_update.version)
        self.update_install_button.hide()
        self.update_later_button.hide()
        self.update_status.setText("Напомним при выходе следующей версии. Проверить вручную можно здесь.")

    def _install_update(self):
        release = self._available_update
        if self._update_busy or release is None:
            return
        self._update_busy = True
        self.update_install_button.setEnabled(False)
        self.update_status.setText(f"Загружаем и проверяем версию {release.version}…")

        def worker():
            try:
                path = download_installer(
                    release, lambda done, total: self._update_queue.put(("progress", (done, total), True)))
                self._update_queue.put(("downloaded", path, True))
            except Exception as exc:
                self._update_queue.put(("error", str(exc), True))

        threading.Thread(target=worker, name="veil-update-download", daemon=True).start()

    def _launch_update(self, path):
        try:
            if not self._stop_audio():
                raise RuntimeError("Не удалось вернуть прежний микрофон Windows")
            subprocess.Popen([str(path)], cwd=str(path.parent))
        except Exception as exc:
            self.update_status.setText(f"Не удалось запустить установщик: {exc}")
            return
        self._quit()

    def _profiles(self) -> dict:
        try:
            loaded = json.loads(str(self.config.value("profiles", "{}")))
            return loaded if isinstance(loaded, dict) else {}
        except (ValueError, TypeError):
            return {}

    def _refresh_profiles(self):
        chosen = self.profile_picker.currentText()
        self.profile_picker.clear()
        for name in sorted(self._profiles(), key=str.casefold):
            self.profile_picker.addItem(name)
        if chosen:
            i = self.profile_picker.findText(chosen)
            if i >= 0:
                self.profile_picker.setCurrentIndex(i)

    def _save_profile(self):
        name = self.profile_name.text().strip()
        if not name:
            QMessageBox.information(self, "Профили", "Введи имя профиля.")
            return
        if name.startswith(".") or len(name) > 48:
            QMessageBox.warning(self, "Профили", "Название должно быть от 1 до 48 символов.")
            return
        profiles = self._profiles()
        if name in profiles and QMessageBox.question(
            self, "Перезаписать профиль?", f"Профиль «{name}» уже существует. Заменить?"
        ) != QMessageBox.StandardButton.Yes:
            return
        profiles[name] = asdict(self.params)
        self.config.setValue("profiles", json.dumps(profiles, ensure_ascii=False))
        self._refresh_profiles()
        self.profile_picker.setCurrentText(name)
        self.status_label.setText(f"●  Профиль «{name}» сохранён")

    def _load_profile(self):
        name = self.profile_picker.currentText()
        data = self._profiles().get(name)
        if not isinstance(data, dict):
            return
        try:
            defaults = asdict(PRESETS["Свой"])
            values = {key: data.get(key, val) for key, val in defaults.items()}
            self._use_params(VoiceParams(**values), "Свой")
            self.config.setValue("custom", json.dumps(values, ensure_ascii=False))
            self.status_label.setText(f"●  Загружен профиль «{name}»")
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Профили", f"Некорректный профиль: {exc}")

    def _delete_profile(self):
        name = self.profile_picker.currentText()
        if not name:
            return
        if QMessageBox.question(self, "Удалить профиль?", f"Удалить «{name}»?") != QMessageBox.StandardButton.Yes:
            return
        profiles = self._profiles()
        profiles.pop(name, None)
        self.config.setValue("profiles", json.dumps(profiles, ensure_ascii=False))
        self._refresh_profiles()

    def _export_profiles(self):
        target, _ = QFileDialog.getSaveFileName(self, "Экспорт голосов", "veil-profiles.json", "JSON (*.json)")
        if target:
            try:
                Path(target).write_text(json.dumps(self._profiles(), indent=2, ensure_ascii=False), encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, "Экспорт", str(exc))

    def _import_profiles(self):
        target, _ = QFileDialog.getOpenFileName(self, "Импорт голосов", "", "JSON (*.json)")
        if not target:
            return
        try:
            if Path(target).stat().st_size > 100_000:
                raise ValueError("Файл профилей слишком большой")
            data = json.loads(Path(target).read_text(encoding="utf-8"))
            if not isinstance(data, dict) or len(data) > 100:
                raise ValueError("Неверный формат файла")
            defaults = asdict(PRESETS["Свой"])
            cleaned = {}
            for name, params in data.items():
                if not isinstance(name, str) or not 1 <= len(name) <= 48 or not isinstance(params, dict):
                    raise ValueError("Неверное имя профиля или параметры")
                vals = {key: params.get(key, val) for key, val in defaults.items()}
                cleaned[name] = asdict(VoiceParams(**vals))
            profiles = self._profiles()
            profiles.update(cleaned)
            self.config.setValue("profiles", json.dumps(profiles, ensure_ascii=False))
            self._refresh_profiles()
            QMessageBox.information(self, "Импорт", f"Импортировано профилей: {len(cleaned)}")
        except (ValueError, OSError, TypeError) as exc:
            QMessageBox.warning(self, "Импорт", f"Не удалось прочитать файл: {exc}")

    def _open_sound_settings(self):
        if sys.platform != "win32":
            QMessageBox.information(self, "Windows", "Настройки устройств доступны в Windows 10/11.")
            return
        try:
            os.startfile("ms-settings:sound")
        except OSError as exc:
            QMessageBox.warning(self, "Настройки Windows", str(exc))

    def _add_slider(self, parent, key, title, minimum, maximum, scale, suffix):
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(0, 3, 0, 3)
        root.setSpacing(5)
        head = QHBoxLayout()
        head.addWidget(label(title, "fieldLabel"))
        head.addStretch()
        value = label("", "fieldValue")
        head.addWidget(value)
        root.addLayout(head)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.valueChanged.connect(lambda unused, key=key: self._slider_changed(key))
        root.addWidget(slider)
        self.controls[key] = (slider, value, scale, suffix)
        parent.addWidget(w)

    def _format_value(self, value, scale, suffix):
        real = value / scale
        if suffix == "полутона":
            return f"{real:+.1f} {suffix}"
        if suffix == "%":
            return f"{real:.0%}" if scale == 100 else f"{real:.0f}%"
        return f"{real:+g} {suffix}" if suffix == "дБ" else f"{real:g} {suffix}"

    def _slider_changed(self, key):
        slider, value, scale, suffix = self.controls[key]
        value.setText(self._format_value(slider.value(), scale, suffix))
        if self.loading:
            return
        vals = {k: ctrl[0].value() / ctrl[2] for k, ctrl in self.controls.items()}
        self.params = VoiceParams(**{name: int(value) if name in ("low_cut", "high_cut", "crush_bits") else value
                                     for name, value in vals.items()})
        self.current_preset = "Свой"
        self._mark_preset()
        self.config.setValue("preset", self.current_preset)
        self.config.setValue("custom", json.dumps(asdict(self.params), ensure_ascii=False))
        self.engine.configure(self.params)

    def _mark_preset(self):
        for key, button in self.preset_buttons.items():
            button.setChecked(key == self.current_preset)

    def _use_params(self, params: VoiceParams, preset: str):
        self.loading = True
        self.params = params
        self.current_preset = preset
        for key, (slider, _value, scale, _suffix) in self.controls.items():
            slider.setValue(round(getattr(params, key) * scale))
            _, value, scale, suffix = self.controls[key]
            value.setText(self._format_value(slider.value(), scale, suffix))
        self._mark_preset()
        self.loading = False
        self.engine.configure(params)
        self.config.setValue("preset", preset)

    def _select_preset(self, name):
        if name == "Свой":
            try:
                data = json.loads(str(self.config.value("custom", "{}")))
                p = VoiceParams(**{key: data.get(key, val) for key, val in asdict(PRESETS[name]).items()})
            except (ValueError, TypeError):
                p = PRESETS[name]
        else:
            p = PRESETS[name]
        self._use_params(p, name)

    def _refresh_devices(self, fresh=False):
        old_mic = str(self.mic.currentData() or self.config.value("mic", ""))
        old_cable = str(self.cable.currentData() or self.config.value("cable", ""))
        old_monitor = str(self.monitor_device.currentData() or self.config.value("monitor", ""))
        self.mic.blockSignals(True)
        self.cable.blockSignals(True)
        self.monitor_device.blockSignals(True)
        self.mic.clear()
        self.cable.clear()
        self.monitor_device.clear()
        try:
            self.devices = query_audio_devices(reinitialize=fresh and self.engine.stream is None)
        except Exception as exc:
            self.devices = []
            self.status_label.setText(f"Ошибка аудио: {exc}")
        preferred = sorted(self.devices, key=lambda d: ("wasapi" not in d["api"].lower(), d["name"].lower()))
        for dev in preferred:
            text = f'{dev["name"]}  [{dev["api"]}]'
            if dev["inputs"] and not looks_virtual(dev) and not is_default_device_alias(dev):
                self.mic.addItem(text, dev["signature"])
            if dev["outputs"] and looks_virtual(dev) and not is_multichannel_cable(dev):
                self.cable.addItem(text, dev["signature"])
            if dev["outputs"] and not looks_virtual(dev) and not is_default_device_alias(dev):
                self.monitor_device.addItem(text, dev["signature"])
        self._set_current_data(self.mic, old_mic)
        if old_cable and "cable in 16ch" not in old_cable.casefold():
            self._set_current_data(self.cable, old_cable)
        else:
            self._select_standard_cable()
        self._auto_match_cable()
        self._set_current_data(self.monitor_device, old_monitor)
        self.mic.blockSignals(False)
        self.cable.blockSignals(False)
        self.monitor_device.blockSignals(False)
        self._save_route()
        self.driver_notice.setVisible(self.cable.count() == 0)
        self._refresh_start_button()

    def _refresh_devices_if_missing(self):
        if self.cable.count() == 0:
            self._refresh_devices(fresh=self.engine.stream is None)

    def _install_driver(self):
        try:
            installed_locally = launch_driver_setup()
            if installed_locally:
                self.driver_message.setText("В установщике VB-Audio нажми Install Driver и перезагрузи Windows.")
                self.status_label.setText("●  Открыт установщик VB-CABLE")
            else:
                self.driver_message.setText("Скачай VB-CABLE с сайта VB-Audio, распакуй и установи драйвер. Затем перезагрузи Windows.")
                self.status_label.setText("●  Открыта официальная страница VB-CABLE")
        except Exception as exc:
            QMessageBox.warning(self, "Установка VB-CABLE", str(exc))

    def _auto_match_cable(self):
        if self.cable.count() == 0 or self.mic.count() == 0:
            return
        chosen_mic = self._device_for_combo(self.mic)
        chosen_cable = self._device_for_combo(self.cable)
        if chosen_mic and chosen_cable and chosen_mic["hostapi"] == chosen_cable["hostapi"]:
            return
        for i in range(self.cable.count()):
            sig = self.cable.itemData(i)
            match = next((d for d in self.devices if d["signature"] == sig), None)
            if match and chosen_mic and match["hostapi"] == chosen_mic["hostapi"]:
                self.cable.setCurrentIndex(i)
                break

    def _select_standard_cable(self):
        chosen_mic = self._device_for_combo(self.mic)
        for i in range(self.cable.count()):
            sig = self.cable.itemData(i)
            device = next((d for d in self.devices if d["signature"] == sig), None)
            if (device and is_standard_cable_input(device)
                    and (not chosen_mic or device["hostapi"] == chosen_mic["hostapi"])):
                self.cable.setCurrentIndex(i)
                return

    @staticmethod
    def _set_current_data(combo, desired):
        for i in range(combo.count()):
            if combo.itemData(i) == desired:
                combo.setCurrentIndex(i)
                return

    def _mic_selected(self):
        self._auto_match_cable()
        self._save_route()

    def _save_route(self):
        if self.mic.currentData():
            self.config.setValue("mic", self.mic.currentData())
        if self.cable.currentData():
            self.config.setValue("cable", self.cable.currentData())

    def _service_changed(self, name):
        hints = {
            "Discord": "Настройки пользователя → Голос и видео → Устройство ввода: CABLE Output. Проверь индикатор входа Discord.",
            "Zoom": "Настройки → Звук → Микрофон: CABLE Output. Проверь звук до входа в конференцию.",
            "Telegram": "Настройки Telegram Desktop → Звонки → Микрофон: CABLE Output. Проверь тестовым звонком.",
            "Microsoft Teams": "Настройки → Устройства → Микрофон: CABLE Output. Сделай тестовый звонок.",
            "Google Meet": "Перед входом в встречу открой настройки звука → Микрофон: CABLE Output.",
            "Другое приложение": "В настройках звука приложения выбери CABLE Output как микрофон и проверь уровень входа.",
        }
        self.service_hint.setText(hints.get(name, hints["Другое приложение"]))

    def _choose_record_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Папка для записей WAV", self.record_folder.text())
        if folder:
            self.record_folder.setText(folder)
            self.config.setValue("record_folder", folder)

    def _toggle_recording(self):
        try:
            if self.engine.recorder is not None:
                if self.engine.mode == "record":
                    path = self.engine.recorder.path
                    self.engine.stop()
                else:
                    path = self.engine.stop_recording()
                self.record_status.setText(f"Сохранено: {path}")
            else:
                folder = self.record_folder.text().strip()
                if self.engine.running:
                    path = self.engine.start_recording(folder)
                else:
                    mic = self._device_for_combo(self.mic)
                    if mic is None:
                        raise ValueError("Выбери физический микрофон")
                    path = self.engine.start_record_only(mic["id"], self.params, folder, devices=self.devices)
                self.config.setValue("record_folder", folder)
                self.record_status.setText(f"● Запись: {path}")
        except Exception as exc:
            QMessageBox.warning(self, "Запись голоса", str(exc))
        self._refresh_record_controls()
        self._refresh_start_button()

    def _toggle_monitor(self):
        try:
            if self.engine.monitor is not None:
                self.engine.stop_monitor()
            else:
                device = self._device_for_combo(self.monitor_device)
                if device is None:
                    raise ValueError("Выбери физические наушники или выход")
                self.engine.start_monitor(device["id"], devices=self.devices)
                self.config.setValue("monitor", device["signature"])
        except Exception as exc:
            QMessageBox.warning(self, "Прослушивание", str(exc))
        self._refresh_record_controls()

    def _refresh_record_controls(self):
        self.monitor_button.setText("Выключить прослушивание" if self.engine.monitor is not None else "Слушать голос")
        self.record_button.setText("Остановить запись" if self.engine.recorder is not None else "Начать запись")
        if self.engine.recorder is not None:
            self.record_button.setStyleSheet("background:#593b43; color:#fff;")
        else:
            self.record_button.setStyleSheet("")

    def _device_for_combo(self, combo):
        sig = combo.currentData()
        return next((d for d in self.devices if d["signature"] == sig), None)

    def _start_if_ready(self):
        if self.engine.running:
            return
        if self._device_for_combo(self.mic) and self._device_for_combo(self.cable):
            self._toggle_audio()
        else:
            self.status_label.setText("●  Автостарт: нужен микрофон и CABLE Input")

    def _toggle_audio(self):
        if self.engine.running:
            was_record_only = self.engine.mode == "record"
            recording_path = self.engine.recorder.path if self.engine.recorder is not None else None
            restored = self._stop_audio()
            if recording_path:
                self.record_status.setText(f"Сохранено: {recording_path}")
            self.status_label.setText("●  Запись остановлена" if was_record_only else
                                      "●  Остановлено. Обычный микрофон Windows восстановлен" if restored else
                                      "●  Остановлено. Не удалось вернуть микрофон Windows")
        else:
            inp = self._device_for_combo(self.mic)
            out = self._device_for_combo(self.cable)
            if not out and self.cable.count() == 0:
                self._install_driver()
                return
            if not inp or not out:
                QMessageBox.warning(self, "Маршрут звука", "Выбери микрофон и выход CABLE Input.")
                return
            try:
                self.engine.start(inp["id"], out["id"], self.params, devices=self.devices)
                if self.default_capture.activate(inp["name"]):
                    self.status_label.setText(f"●  Работает · {self.engine.samplerate} Гц · "
                                              f"{self.current_preset}")
                else:
                    self.status_label.setText("●  Работает · выбери CABLE Output в нужной программе")
            except Exception as exc:
                self._stop_audio()
                QMessageBox.critical(self, "Аудио не запустилось", str(exc))
                self.status_label.setText("●  Ошибка подключения. Звук отключён")
        self._refresh_start_button()
        self._refresh_record_controls()

    def _refresh_start_button(self):
        is_on = self.engine.running
        self.start_button.setText("ОСТАНОВИТЬ ЗАПИСЬ" if is_on and self.engine.mode == "record" else
                                  "ОСТАНОВИТЬ" if is_on else
                                  "НАСТРОИТЬ МИКРОФОН" if self.cable.count() == 0 else "АКТИВИРОВАТЬ")
        self.status_chip.setText("●  LIVE / ОБРАБОТКА АКТИВНА" if is_on else "●  ДВИЖОК ВЫКЛЮЧЕН")
        self.start_button.setProperty("active", "true" if is_on else "false")
        self.start_button.style().unpolish(self.start_button)
        self.start_button.style().polish(self.start_button)
        if hasattr(self, "tray") and self.tray:
            self.tray.setToolTip(APP_NAME + (" · активен" if is_on else " · неактивен"))

    def _poll_audio(self):
        self.orb.update_level(self.engine.output_level if self.engine.running else 0.0)
        self.in_meter.setValue(max(0, min(100, round(self.engine.input_level * 220))))
        self.out_meter.setValue(max(0, min(100, round(self.engine.output_level * 220))))
        if self.engine.error:
            self.status_label.setText("●  " + self.engine.error)
            self.engine.error = ""
        elif self.engine.running and self.engine.status:
            self.status_label.setText("●  Аудиопредупреждение: " + self.engine.status)
            self.engine.status = ""
        if self.engine.running and self.mute.isChecked():
            self.status_label.setText("●  Микрофон выключен")
        if self.engine.recorder is not None:
            if self.engine.recorder.error:
                error = self.engine.recorder.error
                try:
                    if self.engine.mode == "record":
                        self.engine.stop()
                    else:
                        self.engine.stop_recording()
                except OSError:
                    pass
                self.record_status.setText(error)
                self._refresh_record_controls()
                self._refresh_start_button()
            elif self.engine.recorder.dropped_blocks:
                self.record_status.setText(f"● Запись: пропущено блоков {self.engine.recorder.dropped_blocks}; выбери более быстрый диск")

    def _toggle_autostart(self, enabled):
        try:
            set_autostart(enabled)
        except Exception as exc:
            QMessageBox.warning(self, "Автозапуск", str(exc))
            self.auto.blockSignals(True)
            self.auto.setChecked(get_autostart())
            self.auto.blockSignals(False)

    def _setup_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self.windowIcon(), self)
        menu = QMenu(self)
        show_action = QAction("Открыть VEIL VOICE", self)
        show_action.triggered.connect(self._restore)
        menu.addAction(show_action)
        hide_action = QAction("Свернуть в трей", self)
        hide_action.triggered.connect(self.hide)
        menu.addAction(hide_action)
        stop_action = QAction("Остановить обработку", self)
        stop_action.triggered.connect(self._stop_from_tray)
        menu.addAction(stop_action)
        mute_action = QAction("Вкл/выкл микрофон (mute)", self)
        mute_action.triggered.connect(lambda: self.mute.setChecked(not self.mute.isChecked()))
        menu.addAction(mute_action)
        menu.addSeparator()
        quit_action = QAction("Закрыть полностью", self)
        quit_action.triggered.connect(self._quit)
        menu.addAction(quit_action)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self._restore() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)
        tray.show()
        self.tray = tray

    def _stop_from_tray(self):
        restored = self._stop_audio()
        self._refresh_start_button()
        self.status_label.setText("●  Обработка остановлена; обычный микрофон восстановлен" if restored else
                                  "●  Обработка остановлена; проверь микрофон Windows")

    def _restore(self):
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _quit(self):
        self.exiting = True
        self._stop_audio()
        if self.tray:
            self.tray.hide()
        QApplication.instance().quit()

    def _stop_audio(self):
        try:
            self.engine.stop()
        except Exception:
            self.default_capture.restore()
            raise
        self._refresh_record_controls()
        return self.default_capture.restore()

    def closeEvent(self, event):
        if not self.exiting and self.tray:
            self.hide()
            event.ignore()
            if not self.config.value("tray_hint_shown", False, type=bool):
                self.tray.showMessage(APP_NAME, "VEIL работает в фоне. Полное закрытие — через меню значка.",
                                      QSystemTrayIcon.MessageIcon.Information, 3500)
                self.config.setValue("tray_hint_shown", True)
            return
        self.exiting = True
        self._stop_audio()
        if self.tray:
            self.tray.hide()
        event.accept()


def main():
    if "--self-test" in sys.argv:
        try:
            app = QApplication(sys.argv)
            window = VeilWindow()
            window.show()
            app.processEvents()
            window.engine.stop()
            if window.tray:
                window.tray.hide()
            return
        except Exception:
            raise SystemExit(1)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(not QSystemTrayIcon.isSystemTrayAvailable())
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(make_icon())

    def notify_existing():
        client = QLocalSocket(app)
        client.connectToServer(INSTANCE_NAME)
        if not client.waitForConnected(400):
            return False
        client.write(b"NOOP" if "--minimized" in sys.argv else b"SHOW")
        client.flush()
        client.waitForBytesWritten(1000)
        client.disconnectFromServer()
        return True

    if notify_existing():
        return
    mutex_handle = None
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        ctypes.set_last_error(0)
        mutex_handle = kernel32.CreateMutexW(None, False, "Local\\VeilVoiceInstance")
        if ctypes.get_last_error() == 183:
            # The first copy may still be opening its local server.
            for _ in range(5):
                if notify_existing():
                    return
                time.sleep(0.2)
            QMessageBox.information(
                None, APP_NAME,
                "Старая версия VEIL VOICE всё ещё работает. Закрой её полностью через значок в трее, затем открой новую версию."
            )
            return
    server = QLocalServer(app)
    if not server.listen(INSTANCE_NAME):
        if notify_existing():
            return
        QMessageBox.warning(None, APP_NAME, "VEIL VOICE уже запущен. Открой его через значок в трее.")
        return

    window = VeilWindow()
    app.aboutToQuit.connect(window._stop_audio)

    def receive_launch():
        while server.hasPendingConnections():
            client = server.nextPendingConnection()
            client.waitForReadyRead(300)
            command = bytes(client.readAll())
            client.disconnectFromServer()
            client.deleteLater()
            if command == b"SHOW":
                window._restore()

    server.newConnection.connect(receive_launch)
    if "--minimized" in sys.argv and window.tray:
        window.hide()
    else:
        window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
