
import sys
import os
import cv2
import threading
import json
import re
from PyQt5.QtWidgets import *
from PyQt5.QtGui import QPixmap, QIcon
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PIL import Image
import google.generativeai as genai

CONFIG_FILE = "config.json"


class VideoProcessor(QThread):
    progress = pyqtSignal(int)
    finished = pyqtSignal(list)
    def __init__(self, video_path): super().__init__(); self.video_path = video_path
    def run(self):
        cap = cv2.VideoCapture(self.video_path)
        frames, times = [], []
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        step = max(1, int(fps // 2))
        frame_idx = 0
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret: break
            if frame_idx % step == 0:
                frames.append(frame.copy())
                times.append(frame_idx / fps)
            self.progress.emit(int(100 * frame_idx / total))
            frame_idx += 1
        cap.release()
        self.finished.emit(list(zip(frames, times)))


class FolderProcessor(QThread):
    progress = pyqtSignal(int)
    finished = pyqtSignal(list)
    def __init__(self, folder_path): super().__init__(); self.folder_path = folder_path
    def run(self):
        exts = ('.png', '.jpg', '.jpeg', '.bmp', '.tiff')
        files = [f for f in os.listdir(self.folder_path) if f.lower().endswith(exts)]
        image_paths = []
        total = len(files)
        for i, f in enumerate(files):
            path = os.path.join(self.folder_path, f)
            try: Image.open(path).verify(); image_paths.append(path)
            except: pass
            self.progress.emit(int(100 * (i + 1) / total))
        self.finished.emit(image_paths)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("    Image search agent && by >>REMO_OX<<  ")
        self.setGeometry(100, 100, 900, 700)
        self.video_path = self.image_path = self.folder_path = None
        self.frames = self.folder_images = []
        self.video_matches = []  
        self.folder_matches = [] 
        self.api_key = ""; self.model_name = "gemini-1.5-flash"; self.model = None
        self.ref_pil = None  
        self.folder_pils = []  
        self.load_config(); self.init_ui(); self.configure_gemini()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                self.api_key = d.get("api_key", "")
                self.model_name = d.get("model_name", "gemini-1.5-flash")

    def save_config(self):
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"api_key": self.api_key, "model_name": self.model_name}, f)
        QMessageBox.information(self, "تم", "تم حفظ الإعدادات")

    def configure_gemini(self):
        if self.api_key:
            try:
                genai.configure(api_key=self.api_key)
                self.model = genai.GenerativeModel(self.model_name)
                self.statusBar().showMessage(f"جاهز: {self.model_name}")
            except Exception as e:
                QMessageBox.warning(self, "خطأ", str(e)); self.model = None
        else:
            self.statusBar().showMessage("أدخل API")

    def init_ui(self):
        central = QWidget(); self.setCentralWidget(central)
        layout = QVBoxLayout(central); tabs = QTabWidget(); layout.addWidget(tabs)

        
        settings_tab = QWidget(); s_layout = QVBoxLayout(settings_tab)
        api_l = QHBoxLayout(); api_l.addWidget(QLabel("مفتاح API:")); 
        self.api_input = QLineEdit(self.api_key); self.api_input.setEchoMode(QLineEdit.Password); 
        api_l.addWidget(self.api_input); s_layout.addLayout(api_l)
        model_l = QHBoxLayout(); model_l.addWidget(QLabel("النموذج:")); 
        self.model_input = QLineEdit(self.model_name); self.model_input.setPlaceholderText("gemini-1.5-flash"); 
        model_l.addWidget(self.model_input); s_layout.addLayout(model_l)
        save_btn = QPushButton("حفظ"); save_btn.clicked.connect(self.update_settings); s_layout.addWidget(save_btn)
        tabs.addTab(settings_tab, "إعدادات")

        
        video_tab = QWidget(); v_layout = QVBoxLayout(video_tab)
        btn_video = QPushButton("تحميل فيديو"); btn_video.clicked.connect(self.load_video); v_layout.addWidget(btn_video)
        self.lbl_video = QLabel("لا فيديو"); self.lbl_video.setFixedHeight(200); self.lbl_video.setStyleSheet("border:1px solid #ccc"); v_layout.addWidget(self.lbl_video)
        btn_img = QPushButton("صورة مرجعية"); btn_img.clicked.connect(self.load_image); v_layout.addWidget(btn_img)
        self.lbl_image = QLabel("لا صورة"); self.lbl_image.setFixedHeight(150); self.lbl_image.setStyleSheet("border:1px solid #ccc"); v_layout.addWidget(self.lbl_image)
        self.btn_search_video = QPushButton("ابحث (تشابه)"); self.btn_search_video.clicked.connect(self.start_video_search); self.btn_search_video.setEnabled(False); v_layout.addWidget(self.btn_search_video)
        self.progress_video = QProgressBar(); self.progress_video.setVisible(False); v_layout.addWidget(self.progress_video)
        self.results_video = QListWidget(); v_layout.addWidget(self.results_video)
        self.btn_export_video = QPushButton("تصدير الإطارات"); self.btn_export_video.clicked.connect(self.export_video_matches); self.btn_export_video.setEnabled(False); v_layout.addWidget(self.btn_export_video)
        tabs.addTab(video_tab, "فيديو")

        
        folder_tab = QWidget(); f_layout = QVBoxLayout(folder_tab)
        btn_folder = QPushButton("مجلد صور"); btn_folder.clicked.connect(self.load_folder); f_layout.addWidget(btn_folder)
        self.lbl_folder = QLabel("لا مجلد"); self.lbl_folder.setFixedHeight(80); self.lbl_folder.setStyleSheet("border:1px solid #ccc"); f_layout.addWidget(self.lbl_folder)
        btn_ref = QPushButton("صورة مرجعية"); btn_ref.clicked.connect(self.load_image); f_layout.addWidget(btn_ref)
        self.lbl_ref_image = QLabel("لا صورة"); self.lbl_ref_image.setFixedHeight(150); self.lbl_ref_image.setStyleSheet("border:1px solid #ccc"); f_layout.addWidget(self.lbl_ref_image)
        self.btn_search_folder = QPushButton("ابحث (تشابه)"); self.btn_search_folder.clicked.connect(self.start_folder_search); self.btn_search_folder.setEnabled(False); f_layout.addWidget(self.btn_search_folder)
        self.progress_folder = QProgressBar(); self.progress_folder.setVisible(False); f_layout.addWidget(self.progress_folder)
        self.results_folder = QListWidget(); self.results_folder.itemClicked.connect(self.show_full_image); f_layout.addWidget(self.results_folder)
        self.btn_export_folder = QPushButton("تصدير الصور"); self.btn_export_folder.clicked.connect(self.export_folder_matches); self.btn_export_folder.setEnabled(False); f_layout.addWidget(self.btn_export_folder)
        tabs.addTab(folder_tab, "مجلد")

        
        chat_tab = QWidget(); c_layout = QVBoxLayout(chat_tab)
        self.chat_display = QTextEdit(); self.chat_display.setReadOnly(True); c_layout.addWidget(self.chat_display)
        input_l = QHBoxLayout(); self.chat_input = QLineEdit(); self.chat_input.setPlaceholderText("اسأل..."); input_l.addWidget(self.chat_input)
        send_btn = QPushButton("إرسال"); send_btn.clicked.connect(self.send_chat); input_l.addWidget(send_btn)
        c_layout.addLayout(input_l)
        tabs.addTab(chat_tab, "شات")

        
        clear_layout = QHBoxLayout()
        self.btn_clear_all = QPushButton("🗑️ مسح الكل")
        self.btn_clear_all.clicked.connect(self.clear_all)
        self.btn_clear_all.setStyleSheet("background-color: #ff4444; color: white; font-weight: bold;")
        clear_layout.addWidget(self.btn_clear_all)
        clear_layout.addStretch()
        layout.addLayout(clear_layout)

    def update_settings(self):
        self.api_key = self.api_input.text().strip()
        self.model_name = self.model_input.text().strip() or "gemini-1.5-flash"
        self.save_config(); self.configure_gemini(); self.update_search_buttons()

    def update_search_buttons(self):
        has_model = bool(self.model)
        self.btn_search_video.setEnabled(bool(self.video_path and self.image_path and has_model))
        self.btn_search_folder.setEnabled(bool(self.folder_path and self.image_path and has_model))

    def clear_all(self):
        self.video_path = None; self.lbl_video.setText("لا فيديو"); self.frames = []; self.video_matches = []; self.results_video.clear(); self.btn_export_video.setEnabled(False)
        self.image_path = None; self.ref_pil = None; self.lbl_image.clear(); self.lbl_ref_image.clear()
        self.folder_path = None; self.lbl_folder.setText("لا مجلد"); self.folder_images = []; self.folder_pils = []; self.folder_matches = []; self.results_folder.clear(); self.btn_export_folder.setEnabled(False)
        self.update_search_buttons()
        QMessageBox.information(self, "تم المسح", "تم مسح جميع البيانات بنجاح!")

    def load_video(self):
        path, _ = QFileDialog.getOpenFileName(self, "فيديو", "", "Video (*.mp4 *.avi *.mov *.mkv)")
        if path:
            self.video_path = path
            self.lbl_video.setText(f"تم: {os.path.basename(path)}")
            self.progress_video.setVisible(True)
            self.thread = VideoProcessor(path)
            self.thread.progress.connect(self.progress_video.setValue)
            self.thread.finished.connect(self.on_video_loaded)
            self.thread.start()

    def on_video_loaded(self, frames):
        self.frames = frames
        self.progress_video.setVisible(False)
        self.update_search_buttons()
        self.lbl_video.setText(f"{len(frames)} إطار")

    def load_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "صورة", "", "Images (*.png *.jpg *.jpeg)")
        if path:
            self.image_path = path
            self.ref_pil = Image.open(path).resize((384, 384))
            pix = QPixmap(path).scaled(300, 150, Qt.KeepAspectRatio)
            self.lbl_image.setPixmap(pix)
            self.lbl_ref_image.setPixmap(pix)
            self.update_search_buttons()

    def load_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "مجلد")
        if folder:
            self.folder_path = folder
            self.lbl_folder.setText(f"تم: {os.path.basename(folder)}")
            self.progress_folder.setVisible(True)
            self.folder_thread = FolderProcessor(folder)
            self.folder_thread.progress.connect(self.progress_folder.setValue)
            self.folder_thread.finished.connect(self.on_folder_loaded)
            self.folder_thread.start()

    def on_folder_loaded(self, images):
        self.folder_images = images
        self.folder_pils = [Image.open(p).resize((384, 384)) for p in images[:10]]  
        self.progress_folder.setVisible(False)
        self.update_search_buttons()
        self.lbl_folder.setText(f"{len(images)} صورة")

    
    def start_folder_search(self):
        if not self.model or not self.ref_pil or not self.folder_pils: return
        self.results_folder.clear()
        self.results_folder.addItem("جاري تحليل Gemini...")
        self.folder_matches = []
        batch_size = 2
        for i in range(0, len(self.folder_pils), batch_size):
            batch_pil = self.folder_pils[i:i+batch_size]
            prompt = (
                "أنت خبير صور. قارن الصورة المرجعية (الأولى) مع كل صورة تالية. "
                "أجب بدرجة التشابه من 0 إلى 100 لكل صورة بالترتيب، مثل: 92, 78. "
                "لا تكتب أي شيء آخر. ركز على الوجه والعيون والملابس."
            )
            try:
                resp = self.model.generate_content([prompt, self.ref_pil, *batch_pil])
                numbers = re.findall(r'\d+', resp.text)
                scores = [float(n) for n in numbers[:len(batch_pil)]]
                for j, score in enumerate(scores):
                    if score >= 50:
                        path = self.folder_images[i + j]
                        self.folder_matches.append((path, score))
                        item = QListWidgetItem(f"{os.path.basename(path)} → {score}%")
                        item.setIcon(QIcon(path))
                        self.results_folder.addItem(item)
            except Exception as e:
                self.results_folder.addItem(f"خطأ: {str(e)[:30]}")
        
        self.btn_export_folder.setEnabled(bool(self.folder_matches))
        if not self.folder_matches:
            self.results_folder.addItem("لا تشابه كافي")
        else:
            self.folder_matches.sort(key=lambda x: x[1], reverse=True)
            self.chat_display.append("<b style='color:purple'>تم العثور على تطابقات في المجلد!</b>")

  
    def start_video_search(self):
        if not self.model or not self.ref_pil: return
        self.results_video.clear()
        self.results_video.addItem("جاري التحليل...")
        self.video_matches = []
        for i, (frame, t) in enumerate(self.frames[:20]):  
            frame_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).resize((384, 384))
            prompt = "قارن الصورة المرجعية مع هذا الإطار. أجب برقم من 0 إلى 100 فقط."
            try:
                resp = self.model.generate_content([prompt, self.ref_pil, frame_pil])
                match = re.search(r'\d+', resp.text)
                score = float(match.group()) if match else 0
                if score >= 50:
                    self.video_matches.append((t, frame, score))
                    self.results_video.addItem(f"إطار {t:.1f}s → {score}%")
            except: pass
        self.btn_export_video.setEnabled(bool(self.video_matches))
        if not self.video_matches:
            self.results_video.addItem("لا تشابه")
        else:
            self.chat_display.append("<b style='color:purple'>تم العثور على تطابقات في الفيديو!</b>")

    def export_video_matches(self):
        if not self.video_matches: return QMessageBox.warning(self, "تحذير", "لا إطارات!")
        folder = QFileDialog.getExistingDirectory(self, "مجلد التصدير")
        if not folder: return
        for t, frame, score in self.video_matches:
            cv2.imwrite(os.path.join(folder, f"match_{t:.2f}s_{score:.1f}%.jpg"), frame)
        QMessageBox.information(self, "تم", f"تم تصدير {len(self.video_matches)} إطار")

    def export_folder_matches(self):
        if not self.folder_matches: return QMessageBox.warning(self, "تحذير", "لا صور!")
        folder = QFileDialog.getExistingDirectory(self, "مجلد التصدير")
        if not folder: return
        count = 0
        for src, score in self.folder_matches:
            try:
                Image.open(src).save(os.path.join(folder, f"{os.path.basename(src)}_{score:.1f}%.jpg"), quality=95)
                count += 1
            except: pass
        QMessageBox.information(self, "تم", f"تم تصدير {count} صورة")

    def show_full_image(self, item):
        text = item.text()
        filename = text.split(" → ")[0]
        path = os.path.join(self.folder_path, filename)
        if os.path.exists(path):
            img = QPixmap(path).scaled(800, 800, Qt.KeepAspectRatio)
            lbl = QLabel(); lbl.setPixmap(img); lbl.setWindowTitle(f"{filename}"); lbl.show()

    
    def send_chat(self):
        if not self.model: return
        q = self.chat_input.text().strip()
        if not q: return
        self.chat_display.append(f"<b style='color:blue'>أنت:</b> {q}")
        self.chat_input.clear()

        content = [q]
        if self.ref_pil:
            content.append(self.ref_pil)
        if self.folder_pils:
            content.extend(self.folder_pils)  

        def run():
            try:
                r = self.model.generate_content(content)
                self.chat_display.append(f"<b style='color:green'>Gemini:</b> {r.text}")
            except Exception as e:
                self.chat_display.append(f"<b style='color:red'>خطأ:</b> {e}")
        threading.Thread(target=run, daemon=True).start()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())