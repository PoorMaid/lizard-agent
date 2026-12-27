import tkinter as tk
from tkinter import messagebox

from core import checkpoints, git as gitlib, plan as planlib, taskrun

from . import theme


class PlanPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.items = []
        self.task = None
        top = theme.frame(self)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        self.head = theme.label(top, "计划板还是空的", "small", fg=theme.SUB)
        self.head.pack(side="left")
        theme.button(top, "清空", self.clear, small=True).pack(side="right")
        theme.button(top, "历史", self.show_history, small=True).pack(side="right", padx=theme.px(4))
        theme.button(top, "继续", self.resume_task, small=True).pack(side="right", padx=theme.px(4))
        theme.button(top, "暂停", self.pause_task, small=True).pack(side="right")
        self.canvas = tk.Canvas(self, bg=theme.PANEL, highlightthickness=0)
        self.bar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = theme.frame(self.canvas, bg=theme.PANEL)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True, padx=(theme.px(8), 0))
        self.bar.pack(side="right", fill="y", padx=(0, theme.px(4)))
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        theme.label(self, "plan_set 写步骤与验收；任务状态和证据会一起留在这里。", "tiny", fg=theme.DIM).pack(anchor="w", padx=theme.px(8), pady=(0, theme.px(8)))
        self.session_id = ""
        self._selected_id = ""
        self.load_for("")

    def load_for(self, sid):
        self.session_id = sid or ""
        self.task = taskrun.current(session_id=self.session_id)
        self._selected_id = (self.task or {}).get("id") or ""
        self.update_items(planlib.load(self.session_id))

    def load_task(self, task=None):
        if isinstance(task, dict) and task.get("id"):
            if task.get("id") != self._selected_id:
                taskrun.select(task)
                self._selected_id = task.get("id") or ""
            self.task = task
        else:
            self.task = taskrun.current(session_id=self.session_id)
            self._selected_id = (self.task or {}).get("id") or ""
        self.render()

    def show_history(self):
        rows = taskrun.Store().list(self.session_id, 16)
        if not rows:
            self._system("这个会话还没有任务记录。")
            return
        top = tk.Toplevel(self)
        top.title("任务历史")
        top.configure(bg=theme.PANEL)
        top.transient(self)
        top.geometry("%dx%d" % (theme.px(620), theme.px(420)))
        theme.label(top, "这个会话最近的任务；点开会把选中任务设为当前任务。", "tiny", fg=theme.DIM).pack(anchor="w", padx=theme.px(10), pady=(theme.px(10), theme.px(4)))
        body = theme.frame(top)
        body.pack(fill="both", expand=True, padx=theme.px(10), pady=theme.px(4))
        box = tk.Listbox(body, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        bar = tk.Scrollbar(body, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=bar.set)
        box.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        for item in rows:
            st = taskrun.stats(item)
            box.insert("end", "%s｜%d/%d 步｜%s" % (item.get("title") or "未命名", st["steps_done"], st["steps"], item.get("status") or "active"))
        row = theme.frame(top)
        row.pack(fill="x", padx=theme.px(10), pady=(theme.px(4), theme.px(10)))

        def open_selected(_e=None):
            sel = box.curselection()
            if not sel:
                return
            task = rows[sel[0]]
            taskrun.select(task)
            self._selected_id = task.get("id") or ""
            self.load_task(task)
            top.destroy()
            self._system("已切到任务：%s" % (task.get("title") or "未命名"))

        box.bind("<Double-Button-1>", open_selected)
        theme.button(row, "打开", open_selected, kind="primary", small=True).pack(side="right")
        theme.button(row, "关闭", top.destroy, small=True).pack(side="right", padx=theme.px(8))

    def update_items(self, items):
        self.items = planlib.normalize({"items": items})
        self.persist()
        self.render()

    def _system(self, text):
        try:
            self.app.chat.append_system(text)
        except Exception:
            pass

    def pause_task(self):
        if not self.task:
            return
        if self.task.get("status") in ("done", "failed"):
            self._system("任务已经结束，不需要暂停。")
            return
        if self.task.get("status") == "paused":
            self._system("任务已经是暂停状态。")
            return
        taskrun.pause(self.task, "用户手动暂停")
        self.render()
        self._system("任务已暂停。点「继续」恢复。")

    def resume_task(self):
        if not self.task:
            return
        if self.task.get("status") in ("done", "failed"):
            self._system("任务已经结束，不能继续。")
            return
        if getattr(self.app, "busy", False):
            self._system("当前步骤还在跑，等这一轮停下再继续任务。")
            return
        if self.task.get("status") != "active":
            taskrun.resume(self.task)
        self.render()
        prompt = self._resume_prompt()
        try:
            self.app.send(prompt)
        except Exception as e:
            self._system("任务已恢复，但没能自动续跑：%s" % str(e)[:200])

    def _resume_prompt(self):
        title = self.task.get("title") or "未命名任务"
        goal = self.task.get("goal") or ""
        left = [x.get("text") for x in (self.task.get("steps") or []) if x.get("status") not in ("done", "skipped")]
        point = taskrun.resume_point(self.task) or {}
        lines = ["继续未完成任务：%s" % title]
        if goal:
            lines.append("目标：%s" % goal[:500])
        if left:
            lines.append("未完成步骤：" + "；".join(str(x) for x in left[:6]))
        if point:
            lines.append("最近恢复点：%s %s%s" % (point.get("id") or "", point.get("title") or "", (" · #" + point.get("checkpoint")) if point.get("checkpoint") else ""))
        lines.append("先看计划板和最近校验，从恢复点接着做；已完成的步骤不要重做。")
        return "\n".join(lines)

    def show_git_status(self):
        res = gitlib.status()
        self._show_text("Git 状态", res.get("text") or "没有结果")

    def show_git_diff(self):
        res = gitlib.diff(max_chars=40000)
        self._show_text("Git 差异", res.get("text") or "没有结果")

    def show_git_log(self):
        res = gitlib.log(20)
        self._show_text("最近提交", res.get("text") or "没有结果")

    def _show_text(self, title, text):
        top = tk.Toplevel(self)
        top.title(title)
        top.configure(bg=theme.PANEL)
        top.transient(self)
        top.geometry("%dx%d" % (theme.px(780), theme.px(560)))
        box = tk.Text(top, bg=theme.PANEL2, fg=theme.TEXT, insertbackground=theme.ACCENT, relief="flat", bd=0, highlightthickness=0, wrap="word", font=theme.FONTS["mono"], padx=theme.px(10), pady=theme.px(8))
        bar = tk.Scrollbar(top, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=bar.set)
        box.pack(side="left", fill="both", expand=True, padx=(theme.px(10), 0), pady=theme.px(10))
        bar.pack(side="right", fill="y", padx=(0, theme.px(6)), pady=theme.px(10))
        box.insert("1.0", text or "（没有内容）")
        box.configure(state="disabled")
        theme.button(top, "关闭", top.destroy, small=True).place(relx=1.0, rely=1.0, x=-theme.px(12), y=-theme.px(10), anchor="se")

    def diff_all_points(self):
        if not self.task:
            return
        seen = set()
        blocks = []
        for item in taskrun.recovery_list(self.task, 8):
            cid = str((item or {}).get("checkpoint") or "")
            if not cid or cid in seen:
                continue
            seen.add(cid)
            res = checkpoints.diff_checkpoint(self.app.cfg, cid)
            if res.get("ok"):
                blocks.append("恢复点 %s「%s」\n%s" % (item.get("id") or "", item.get("title") or "", res.get("text") or ""))
            else:
                blocks.append("恢复点 %s「%s」\n%s" % (item.get("id") or "", item.get("title") or "", res.get("text") or "对比失败"))
        if not blocks:
            self._system("没有可对比的恢复点。")
            return
        self._show_text("恢复点批量对比", "\n\n".join(blocks)[:60000])

    def diff_point(self, item):
        cid = str((item or {}).get("checkpoint") or "")
        if not cid:
            self._system("这个恢复点没有文件检查点，不能对比。")
            return
        res = checkpoints.diff_checkpoint(self.app.cfg, cid)
        if not res.get("ok"):
            self._system(res.get("text") or "对比失败")
            return
        self._show_text("恢复点差异 #" + cid, res.get("text") or "")

    def rollback_point(self, item):
        if getattr(self.app, "busy", False):
            self._system("当前步骤还在跑，等停下再回滚。")
            return
        cid = str((item or {}).get("checkpoint") or "")
        if not cid:
            self._system("这个恢复点没有文件检查点，不能回滚。")
            return
        title = (item or {}).get("title") or "恢复点"
        if not messagebox.askyesno("回滚恢复点", "把检查点 #%s 记录的文件恢复到「%s」之前？\n当前内容会被覆盖，之后的手工修改也会丢。" % (cid, title), parent=self):
            return
        res = checkpoints.restore(self.app.cfg, cid)
        if res.get("ok"):
            taskrun.rollback_recovery(self.task, (item or {}).get("id") or "", res.get("text") or "")
            self.render()
            try:
                self.app.cp_panel.refresh()
            except Exception:
                pass
        self.app.chat.append_system(("✓ " if res.get("ok") else "✗ ") + (res.get("text") or ""))

    def _section(self, text):
        row = theme.frame(self.inner, bg=theme.PANEL)
        row.pack(fill="x", padx=theme.px(2), pady=(theme.px(8), theme.px(2)))
        theme.label(row, text, "tiny", fg=theme.DIM).pack(side="left")

    def _line(self, text, color, bg=theme.PANEL2, wrap=300):
        row = theme.frame(self.inner, bg=bg)
        row.pack(fill="x", padx=theme.px(2), pady=theme.px(2))
        tk.Label(row, text=text, bg=bg, fg=color, font=theme.FONTS["small"], anchor="w", justify="left", wraplength=theme.px(wrap)).pack(side="left", fill="x", expand=True, padx=theme.px(6), pady=theme.px(4))

    def render(self):
        for w in self.inner.winfo_children():
            w.destroy()
        s = planlib.stats(self.items)
        if self.items:
            self.head.configure(text="%d/%d 完成%s" % (s["done"], s["total"], ("　进行中 %d" % s["doing"]) if s["doing"] else ""), fg=theme.ACCENT if s["done"] == s["total"] else theme.SUB)
        elif self.task:
            self.head.configure(text="任务进行中", fg=theme.WARN)
        else:
            self.head.configure(text="计划板还是空的", fg=theme.SUB)
        if self.task:
            ts = taskrun.stats(self.task)
            self._line("任务：%s" % (self.task.get("title") or "未命名"), theme.TEXT, theme.CARD)
            self._line("%s · 步骤 %d/%d · 验收 %d/%d · 证据 %d" % (self.task.get("status") or "active", ts["steps_done"], ts["steps"], ts["acceptance_passed"], ts["acceptance"], ts["evidence"]), theme.SUB, theme.CARD)
            if self.task.get("goal"):
                self._line(self.task["goal"], theme.SUB, theme.PANEL2)
            gitrow = theme.frame(self.inner, bg=theme.PANEL)
            gitrow.pack(fill="x", padx=theme.px(2), pady=(theme.px(2), theme.px(3)))
            theme.button(gitrow, "Git 状态", self.show_git_status, small=True).pack(side="left")
            theme.button(gitrow, "Git 差异", self.show_git_diff, small=True).pack(side="left", padx=theme.px(4))
            theme.button(gitrow, "提交记录", self.show_git_log, small=True).pack(side="left")
        if not self.items and not self.task:
            return
        if self.items:
            self._section("步骤")
        for i, it in enumerate(self.items, 1):
            row = theme.frame(self.inner, bg=theme.CARD if it["status"] != "done" else theme.PANEL2)
            row.pack(fill="x", padx=theme.px(2), pady=theme.px(2))
            color = {"done": theme.ACCENT, "doing": theme.WARN, "blocked": theme.ERR}.get(it["status"], theme.SUB)
            tk.Label(row, text=planlib.ICON.get(it["status"], "○"), bg=row["bg"], fg=color, font=theme.FONTS["body"]).pack(side="left", padx=(theme.px(6), theme.px(4)), pady=theme.px(4))
            tk.Label(row, text="%d. %s" % (i, it["text"]), bg=row["bg"], fg=theme.TEXT if it["status"] != "done" else theme.SUB, font=theme.FONTS["small"], anchor="w", justify="left", wraplength=theme.px(300)).pack(side="left", fill="x", expand=True)
        if self.task and self.task.get("acceptance"):
            self._section("验收")
            for i, item in enumerate(self.task["acceptance"], 1):
                color = {"passed": theme.ACCENT, "failed": theme.ERR}.get(item.get("status"), theme.SUB)
                mark = {"passed": "✓", "failed": "✗"}.get(item.get("status"), "○")
                req = "必过" if item.get("required", True) else "参考"
                self._line("%s %d. [%s] %s" % (mark, i, req, item.get("text") or ""), color, theme.PANEL2)
        if self.task and self.task.get("last_rollback"):
            rb = self.task.get("last_rollback") or {}
            self._section("最近回滚")
            self._line("%s %s%s" % (rb.get("recovery") or "", rb.get("title") or "", (" · #" + rb.get("checkpoint")) if rb.get("checkpoint") else ""), theme.WARN, theme.PANEL2)
        if self.task and self.task.get("recovery"):
            rows = taskrun.recovery_list(self.task, 4)
            self._section("恢复点 · %d 个" % len(self.task.get("recovery") or []))
            if len([x for x in rows if x.get("checkpoint")]) >= 2:
                row = theme.frame(self.inner, bg=theme.PANEL)
                row.pack(fill="x", padx=theme.px(2), pady=theme.px(2))
                theme.button(row, "对比全部", self.diff_all_points, small=True).pack(side="right")
            for item in rows:
                ref = (" · #" + item.get("checkpoint")) if item.get("checkpoint") else ""
                row = theme.frame(self.inner, bg=theme.PANEL2)
                row.pack(fill="x", padx=theme.px(2), pady=theme.px(2))
                tk.Label(row, text="%s %s%s" % (item.get("id") or "", item.get("title") or "", ref), bg=theme.PANEL2, fg=theme.ACCENT if item.get("restored") else theme.SUB, font=theme.FONTS["small"], anchor="w", justify="left", wraplength=theme.px(230)).pack(side="left", fill="x", expand=True, padx=theme.px(6), pady=theme.px(4))
                if item.get("checkpoint"):
                    theme.button(row, "回滚", lambda it=item: self.rollback_point(it), small=True, kind="danger").pack(side="right", padx=theme.px(4), pady=theme.px(2))
                    theme.button(row, "差异", lambda it=item: self.diff_point(it), small=True).pack(side="right", padx=theme.px(4), pady=theme.px(2))
        if self.task:
            retry_rows = [x for x in (self.task.get("steps") or []) if int(x.get("attempts") or 0)]
            if retry_rows:
                self._section("重试")
                for step in retry_rows[-3:]:
                    detail = " · " + str(step.get("last_error") or "")[:240] if step.get("last_error") else ""
                    self._line("%s ×%d%s" % (step.get("text") or "", int(step.get("attempts") or 0), detail), theme.WARN, theme.PANEL2)
        if self.task and self.task.get("verification"):
            self._section("最近校验")
            ver = self.task.get("verification") or {}
            if ver.get("stale"):
                color, mark, word = theme.WARN, "!", "文件改过，需要重跑 project_check"
            elif ver.get("ok"):
                color, mark, word = theme.ACCENT, "✓", "通过"
            else:
                color, mark, word = theme.ERR, "✗", "未通过"
            self._line("%s %s" % (mark, word), color, theme.CARD)
            if ver.get("detail"):
                self._line(str(ver.get("detail"))[:900], theme.SUB, theme.PANEL2)
        if self.task and self.task.get("evidence"):
            gitrows = [x for x in self.task["evidence"] if (x.get("kind") or "") == "git"][-3:]
            if gitrows:
                self._section("Git 证据")
                for item in gitrows:
                    color = theme.ACCENT if item.get("ok", True) else theme.ERR
                    self._line("- %s%s" % (item.get("title") or "", (" · " + item.get("ref")) if item.get("ref") else ""), color, theme.PANEL2)
            rows = self.task["evidence"][-3:]
            self._section("最近证据 · %d 条" % len(self.task["evidence"]))
            for item in rows:
                color = theme.ACCENT if item.get("ok", True) else theme.ERR
                self._line("- [%s] %s%s" % (item.get("kind") or "note", item.get("title") or "", (" · " + item.get("ref")) if item.get("ref") else ""), color, theme.PANEL2)

    def persist(self):
        try:
            planlib.save(self.items, self.session_id)
        except Exception:
            pass

    def clear(self, keep_file=True):
        self.items = []
        if keep_file:
            self.update_items([])
        else:
            self.task = None
            for w in self.inner.winfo_children():
                w.destroy()
            self.head.configure(text="计划板还是空的", fg=theme.SUB)
