# -*- coding: utf-8 -*-
"""
四叶草课程助手 V3.4（长视频适配版）
=====================================
本文件由「四叶草.exe」内的 auto.pyc 反汇编还原而来（原文件 auto.py，约 620 行）。
还原依据：CPython 3.14 字节码 + 全部字符串常量 + 行号表，函数划分、行号顺序、
界面文案、常量取值与原程序一致；个别 Python 语法糖（如列表推导、多重赋值）按语义重写。

已确认与原程序有意完全一致的常量：
    MY_COURSE_URL / USER_DATA_DIR / DEFAULT_PLAYBACK_RATE / MAX_LOG_LINES
    GLOBAL_MAX_WAIT=10800 / TIMEOUT_BUFFER=1.3 / STUCK_THRESHOLD=15

两处需要你留意的地方（见函数内 NOTE 注释）：
    1. study_one_lesson 里 with expect_page(...) as page_info 块内就取了 page_info.value，
       按 Playwright 同步 API 的语义，值要在 with 退出后才可用；
    2. 打开视频页前先点了【开始学习】，再注册 expect_page，时序上比 Playwright 推荐的
       「先 with 再点击」要松，靠 15s 超时兜底。
"""
import time
import threading
import os
import shutil
from queue import Queue

from playwright.sync_api import sync_playwright
import tkinter as tk
from tkinter import scrolledtext, END, ttk, messagebox

# ============ 全局配置 ============
MY_COURSE_URL = 'https://zyjs.lngbzx.gov.cn/pc/index.html#/study_center/my_course'
USER_DATA_DIR = './browser_data/single_account'
DEFAULT_PLAYBACK_RATE = 1.0
MAX_LOG_LINES = 500          # 日志最多保留行数，超过就砍掉一半
GLOBAL_MAX_WAIT = 10800      # 单节视频最长等待 3 小时（秒）
TIMEOUT_BUFFER = 1.3         # 视频时长的 1.3 倍作为最大等待时长
STUCK_THRESHOLD = 15         # 连续 15 次（约 15 秒）进度不动 → 判为卡住


class StudyGUI:
    def __init__(self, root):
        self.root = root
        self.root.title('四叶草课程助手 · 全自动刷课')
        self.root.geometry('750x700')
        self.root.resizable(False, False)

        # ---- 运行状态 ----
        self.playback_rate = DEFAULT_PLAYBACK_RATE
        self.is_running = False
        self.browser = None
        self.page = None
        self.confirm_queue = Queue()
        self.log_queue = Queue()
        self.progress_queue = Queue()

        # ---- 标题栏 ----
        title_frame = tk.Frame(root)
        title_frame.pack(pady=12, fill=tk.X, padx=20)
        tk.Label(
            title_frame,
            text='四叶草课程助手 V3.4 长视频适配版',
            font=('微软雅黑', 22, 'bold'),
            fg='#2d8cf0',
        ).grid(row=0, column=0, padx=10)
        self.guide_btn = tk.Button(
            title_frame,
            text='使用说明',
            font=('微软雅黑', 10),
            bg='#f0f2f5',
            command=self.show_guide,
        )
        self.guide_btn.grid(row=0, column=1, padx=10)

        # ---- 倍速选择 ----
        rate_frame = tk.Frame(root)
        rate_frame.pack(pady=8, fill=tk.X, padx=20)
        tk.Label(rate_frame, text='视频倍速：', font=('微软雅黑', 12)).grid(
            row=0, column=0, padx=5)
        self.rate_var = tk.StringVar(value=str(DEFAULT_PLAYBACK_RATE))
        self.rate_combobox = ttk.Combobox(
            rate_frame,
            textvariable=self.rate_var,
            values=['0.5', '1.0', '1.5', '2.0'],
            font=('微软雅黑', 12),
            width=8,
            state='readonly',
        )
        self.rate_combobox.grid(row=0, column=1, padx=5)
        self.rate_combobox.bind('<<ComboboxSelected>>', self.change_rate)
        tk.Label(
            rate_frame,
            text='倍速（最高2倍，建议1倍更稳定）',
            font=('微软雅黑', 10),
            fg='#666666',
        ).grid(row=0, column=2, padx=5)

        # ---- 进度条 ----
        progress_frame = tk.Frame(root)
        progress_frame.pack(pady=5, fill=tk.X, padx=20)
        tk.Label(progress_frame, text='当前视频进度：', font=('微软雅黑', 11)).pack(anchor='w')
        self.progress_bar = ttk.Progressbar(
            progress_frame, orient='horizontal', length=700, mode='determinate')
        self.progress_bar.pack(pady=3, fill=tk.X)
        self.progress_label = tk.Label(
            progress_frame,
            text='等待视频播放...',
            font=('微软雅黑', 10),
            fg='#666666',
        )
        self.progress_label.pack(anchor='w')

        # ---- 日志区 ----
        log_frame = tk.Frame(root)
        log_frame.pack(padx=20, pady=5, fill=tk.BOTH, expand=True)
        tk.Label(
            log_frame, text='运行日志（仅查看，不可编辑）：',
            font=('微软雅黑', 11), anchor='w',
        ).pack(anchor='w')
        self.log_text = scrolledtext.ScrolledText(
            log_frame,
            width=85,
            height=18,
            font=('微软雅黑', 10),
            state=tk.DISABLED,
        )
        self.log_text.pack(pady=5, fill=tk.BOTH, expand=True)

        # ---- 按钮区 ----
        btn_frame = tk.Frame(root)
        btn_frame.pack(pady=15, fill=tk.X, padx=20)
        self.start_btn = tk.Button(
            btn_frame,
            text='启动全自动刷课',
            font=('微软雅黑', 13, 'bold'),
            bg='#52c41a',
            fg='white',
            width=16,
            height=2,
            command=self.start_thread,
        )
        self.start_btn.grid(row=0, column=0, padx=8)
        self.restart_btn = tk.Button(
            btn_frame,
            text='重启助手',
            font=('微软雅黑', 13, 'bold'),
            bg='#ff7d00',
            fg='white',
            width=12,
            height=2,
            command=self.restart_helper,
        )
        self.restart_btn.grid(row=0, column=1, padx=8)
        self.reset_btn = tk.Button(
            btn_frame,
            text='清空日志',
            font=('微软雅黑', 13),
            bg='#f0f2f5',
            width=10,
            height=2,
            command=self.clear_log,
        )
        self.reset_btn.grid(row=0, column=2, padx=8)

        # ---- 启动界面轮询 + 欢迎信息 ----
        self.ui_update_loop()
        self.log('🎉 欢迎使用四叶草课程助手 V3.4 长视频适配版')
        self.log('📌 已修复长视频中途退出问题，自动适配任意时长课程')
        self.log('📌 点击【使用说明】查看完整操作步骤')
        self.log('📌 点击【启动全自动刷课】即可开始运行\n')

    # ==================== 界面刷新 ====================

    def ui_update_loop(self):
        while not self.log_queue.empty():
            msg = self.log_queue.get()
            self._write_log(msg)

        while not self.progress_queue.empty():
            current, total, progress = self.progress_queue.get()
            self._update_progress_ui(current, total, progress)

        self.root.after(100, self.ui_update_loop)

    def _write_log(self, msg):
        self.log_text.config(state=tk.NORMAL)
        line_count = int(self.log_text.index('end-1c').split('.')[0])
        if line_count > MAX_LOG_LINES:
            self.log_text.delete(1.0, f'{int(MAX_LOG_LINES / 2)}.0')
        self.log_text.insert(END, f'➡ {msg}\n')
        self.log_text.see(END)
        self.log_text.config(state=tk.DISABLED)

    def _update_progress_ui(self, current, total, progress):
        try:
            self.progress_bar['value'] = progress
            self.progress_label.config(
                text=f'已播放：{current:.1f}秒 / 总时长：{total:.1f}秒 | 进度：{progress:.1f}%')
        except Exception as e:
            pass

    def _reset_progress_ui(self):
        try:
            self.progress_bar['value'] = 0
            self.progress_label.config(text='等待视频播放...')
        except Exception as e:
            pass

    def _reset_start_btn(self):
        """重置启动按钮状态（确保按钮可点击）"""
        try:
            self.start_btn.config(state=tk.NORMAL, text='启动全自动刷课', bg='#52c41a')
        except Exception as e:
            pass

    # ==================== 使用说明弹窗 ====================

    def show_guide(self):
        """使用说明弹窗（确保弹窗正常）"""
        guide_win = tk.Toplevel(self.root)
        guide_win.title('使用说明')
        guide_win.geometry('600x420')
        guide_win.resizable(False, False)

        guide_text = scrolledtext.ScrolledText(
            guide_win, width=70, height=22, font=('微软雅黑', 11), state=tk.DISABLED)
        guide_text.pack(padx=15, pady=15)

        guide_content = '''
【四叶草课程助手 使用说明】
1. 倍速调节：
   - 支持0.5/1.0/1.5/2.0倍速，建议使用1.0倍（最稳定）
   - 2倍速可能触发平台风控，导致学时无效
2. 操作步骤：
   ① 点击【启动全自动刷课】按钮
   ② 等待内置浏览器打开，自动跳转到课程登录页面
   ③ 手动输入账号密码、验证码完成登录
   ④ 登录后请将页面切换到【未完成课程】列表
   ⑤ 回到本窗口，在弹窗中点击【确定】，自动开始刷课
3. 重启助手功能：
   - 点击【重启助手】可终止当前刷课
   - 自动清除登录缓存，下次启动必须重新登录
   - 适合切换账号、登录失效时使用
4. 适配说明：
   - 已修复长视频中途退出问题，自动适配10分钟~2小时任意时长
   - 新增视频自动续播、防暂停、卡顿重试机制，全程稳定不掉线
5. 注意事项：
   - 刷课过程中请勿关闭浏览器和本窗口
   - 网络异常时会自动重试，无需手动干预
   - 所有课程完成后会自动提示并停止
6. 常见问题：
   Q：检测不到视频？
   A：工具会自动跳过异常课程，继续下一节
   Q：学时不同步？
   A：工具会自动刷新页面同步学时，无需手动操作
        '''
        guide_text.config(state=tk.NORMAL)
        guide_text.insert(END, guide_content)
        guide_text.config(state=tk.DISABLED)

    # ==================== 交互回调 ====================

    def change_rate(self, event=None):
        """倍速切换交互"""
        self.playback_rate = float(self.rate_var.get())
        self.log(f'⚡ 已设置视频倍速为：{self.playback_rate}倍')

    def log(self, msg):
        """日志写入（线程安全）"""
        self.log_queue.put(msg)

    def update_progress(self, current, total, progress):
        """进度更新（线程安全）"""
        self.progress_queue.put((current, total, progress))

    def clear_log(self):
        """清空日志按钮功能"""
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete(1.0, END)
        self.log_text.config(state=tk.DISABLED)
        self._reset_progress_ui()
        self.log('🗑 日志已清空')

    def restart_helper(self):
        """重启助手按钮功能"""
        self.log('\n🔄 正在重启助手...')
        self.is_running = False

        try:
            if self.browser:
                self.browser.close()
                self.browser = None
                self.page = None
        except Exception as e:
            self.log(f'⚠️ 浏览器关闭异常：{str(e)}')

        try:
            if os.path.exists(USER_DATA_DIR):
                shutil.rmtree(USER_DATA_DIR)
                self.log('✅ 已清除登录缓存，重启后需重新登录')
        except Exception as e:
            self.log(f'⚠️ 缓存清理提示：{str(e)}')

        self._reset_start_btn()
        self._reset_progress_ui()
        self.log('🎉 助手重启完成，可重新启动刷课\n')

    def show_login_confirm(self):
        """登录确认弹窗"""
        result = messagebox.askokcancel(
            '登录完成确认',
            '您已完成账号登录，且已切换到【未完成课程】列表？\n\n'
            '点击【确定】开始自动刷课，点击【取消】终止运行',
        )
        self.confirm_queue.put(result)

    # ==================== 单节课学习 ====================

    def study_one_lesson(self, page):
        """单节课学习逻辑（保留原功能）"""
        if not self.is_running:
            return False

        # ---- 1. 点击【开始学习】，打开视频页 ----
        try:
            page.locator('text=开始学习').first.click(timeout=5000)
            self.log('✅ 已点击【开始学习】，正在打开视频页')
        except Exception as e:
            if not self.is_running:
                return False
            self.log('⚠️ 未找到【开始学习】按钮，所有课程已完成')
            return True

        video_p = None
        try:
            # NOTE: 原程序在 with 块内就取了 page_info.value；
            #       按 Playwright 同步 API 的用法，value 应在 with 退出后取。
            with page.context.expect_page(timeout=15000) as page_info:
                video_p = page_info.value

            video_p.wait_for_load_state('networkidle', timeout=20000)
            time.sleep(3)
            self.log('✅ 视频页面加载完成')
        except Exception as e:
            if not self.is_running:
                return False
            self.log(f'❌ 视频页打开失败：{str(e)[:50]}，跳过本节')
            try:
                if video_p and not video_p.is_closed():
                    video_p.close()
            except Exception:
                pass
            return False

        # ---- 2. 注入 JS：静音 + 设倍速 + 自动续播 ----
        try:
            video_p.evaluate(f'''
                () => {{
                    const v = document.querySelector('video');
                    if(v) {{
                        v.muted = true;
                        v.volume = 0;
                        v.playbackRate = {self.playback_rate};
                        v.onpause = () => v.play();
                        v.onwaiting = () => v.play();
                        v.onratechange = () => {{ v.playbackRate = {self.playback_rate}; }};
                        v.play();
                    }}
                }}
            ''')
            self.log(f'⚡ 视频已按 {self.playback_rate} 倍速启动，已开启自动续播防暂停')
        except Exception as e:
            self.log(f'⚠️ 视频初始化失败：{str(e)[:30]}，将持续重试播放')

        # ---- 3. 计时与主循环 ----
        global_start_time = time.time()
        video_total_time = None
        video_max_wait = GLOBAL_MAX_WAIT
        last_progress = 0
        stuck_count = 0
        is_finish = False

        self.update_progress(0, 1, 0)

        while self.is_running and (time.time() - global_start_time) < GLOBAL_MAX_WAIT:
            # 视频页被关掉就别等了
            if video_p.is_closed():
                self.log('⚠️ 视频页面被意外关闭，终止当前课程')
                break

            # 防暂停：一旦被暂停 / 倍速被改就拉回来
            try:
                video_p.evaluate(f'''
                    () => {{
                        const v = document.querySelector('video');
                        if(v) {{
                            if(v.paused) v.play();
                            if(v.playbackRate !== {self.playback_rate}) v.playbackRate = {self.playback_rate};
                        }}
                    }}
                ''')
            except Exception:
                time.sleep(1)
                continue

            # 读进度
            try:
                cur_time = video_p.evaluate("document.querySelector('video').currentTime")
                total_time = video_p.evaluate("document.querySelector('video').duration")
            except Exception as e:
                self.log('⌛ 正在加载视频 / 未检测到进度...')
                time.sleep(1)
                continue

            if cur_time is None or total_time is None or total_time <= 0:
                time.sleep(1)
                continue

            # 首次拿到总时长 → 算出本节最大等待时长
            if video_total_time is None:
                video_total_time = total_time
                video_max_wait = video_total_time * TIMEOUT_BUFFER
                self.log(
                    f'📹 检测到视频总时长：{video_total_time / 60:.1f}分钟，'
                    f'最大等待时长：{video_max_wait / 60:.1f}分钟')

            progress = cur_time / total_time * 100
            self.update_progress(cur_time, total_time, progress)

            # 剩余 3 秒内视为播完
            if cur_time >= total_time - 3:
                self.update_progress(total_time, total_time, 100)
                self.log('✅ 视频100%播放完成！')
                is_finish = True
                break

            # 进度不动 → 累计卡顿次数，超过阈值强制续播
            if abs(cur_time - last_progress) < 0.1:
                stuck_count += 1
                if stuck_count >= STUCK_THRESHOLD:
                    self.log('⚠️ 视频进度卡住，尝试强制续播')
                    try:
                        video_p.evaluate("document.querySelector('video').play()")
                    except Exception:
                        pass
                    stuck_count = 0
            else:
                stuck_count = 0
                last_progress = cur_time

            # 超过本节最大等待时长 → 放弃
            if time.time() - global_start_time > video_max_wait:
                self.log(f'❌ 视频超过最大等待时长，当前进度{progress:.1f}%，终止当前课程')
                break

            time.sleep(1)

        # ---- 4. 收尾 ----
        try:
            if video_p and not video_p.is_closed():
                video_p.close()
        except Exception:
            pass

        self._reset_progress_ui()
        return is_finish

    # ==================== 单账号主流程 ====================

    def run_single_account(self):
        """单账号刷课主逻辑"""
        self.log('\n======== 正在启动单账号刷课 ========')
        with sync_playwright() as p:
            os.makedirs(USER_DATA_DIR, exist_ok=True)

            # ---- 启动浏览器（持久化上下文，保留登录态）----
            try:
                self.browser = p.chromium.launch_persistent_context(
                    USER_DATA_DIR,
                    headless=False,
                    viewport={'width': 1920, 'height': 1080},
                    args=['--disable-popup-blocking'],
                )
                self.page = self.browser.pages[0]
            except Exception as e:
                self.log(f'❌ 浏览器启动失败：{str(e)}')
                messagebox.showerror(
                    '启动失败', f'浏览器启动失败，请检查Playwright环境：{str(e)}')
                self.root.after(0, self._reset_start_btn)
                return

            # ---- 打开课程页 ----
            try:
                self.log('🌐 正在打开课程登录页面...')
                self.page.goto(MY_COURSE_URL, timeout=30000)
            except Exception as e:
                self.log(f'❌ 页面打开失败：{str(e)}')
                try:
                    self.browser.close()
                except Exception:
                    pass
                self.root.after(0, self._reset_start_btn)
                return

            # ---- 等人工登录 ----
            self.log('🔔 请手动输入账号密码、验证码完成登录')
            self.log('🔔 登录后请切换到【未完成课程】列表')
            self.log('🔔 操作完成后，在弹出的确认框中点击【确定】继续...')

            self.root.after(0, self.show_login_confirm)
            confirm_result = self.confirm_queue.get()
            if not confirm_result:
                self.log('❌ 用户取消操作，终止刷课')
                try:
                    self.browser.close()
                except Exception:
                    pass
                self.root.after(0, self._reset_start_btn)
                return

            # ---- 逐节刷课 ----
            while self.is_running:
                if not self.is_running:
                    break

                try:
                    self.log('\n-------- 开始下一节课 --------')
                    self.page.reload(timeout=30000)
                    self.page.wait_for_load_state('networkidle', timeout=15000)
                    time.sleep(2)
                except Exception as e:
                    if not self.is_running:
                        break
                    self.log(f'⚠️ 页面刷新失败：{str(e)[:50]}')
                    continue

                ok = self.study_one_lesson(self.page)
                if not ok:
                    continue

                # ---- 同步学时 ----
                try:
                    self.log('🔄 正在同步学时...')
                    self.page.reload(timeout=30000)
                    self.page.wait_for_load_state('networkidle', timeout=15000)
                    time.sleep(2)
                    self.log('✅ 学时同步成功')
                except Exception as e:
                    if not self.is_running:
                        break
                    self.log(f'⚠️ 学时同步失败：{str(e)[:50]}')

                # ---- 还有没有下一节？没有就翻页 ----
                try:
                    self.page.locator('text=开始学习').first.wait_for(timeout=8000)
                except Exception:
                    self.log('ℹ️ 当前页无未完成课程，尝试翻页...')
                    try:
                        next_page_btn = self.page.locator('text=下一页').first
                        if next_page_btn.is_enabled(timeout=3000):
                            next_page_btn.click(timeout=5000)
                            self.page.wait_for_load_state('networkidle', timeout=15000)
                            time.sleep(2)
                            self.log('✅ 已跳转到下一页课程列表')
                            continue
                    except Exception:
                        pass

                    self.log('\n🎉 所有课程已全部完成！')
                    messagebox.showinfo('完成', '所有课程已全部刷完！')
                    break

            # ---- 收尾 ----
            try:
                self.browser.close()
            except Exception:
                pass
            self.browser = None
            self.page = None

    # ==================== 刷课入口 ====================

    def run_all(self):
        """刷课入口（异常捕获）"""
        self.is_running = True
        self.log('🚀 四叶草课程助手已启动')
        self.log(f'✅ 当前倍速：{self.playback_rate}倍')

        try:
            self.run_single_account()
        except Exception as e:
            if self.is_running:
                self.log(f'❌ 运行异常：{str(e)}')
                messagebox.showerror('异常', f'程序运行出错：{str(e)}')

        self.is_running = False
        self.root.after(0, self._reset_start_btn)
        self.root.after(0, self._reset_progress_ui)

    def start_thread(self):
        """启动刷课（子线程，防止UI卡死）"""
        if self.is_running:
            self.log('⚠️ 刷课正在运行中，请勿重复点击')
            return

        self.start_btn.config(state=tk.DISABLED, text='运行中...', bg='#999999')
        threading.Thread(target=self.run_all, daemon=True).start()


if __name__ == '__main__':
    window = tk.Tk()
    app = StudyGUI(window)
    window.mainloop()
