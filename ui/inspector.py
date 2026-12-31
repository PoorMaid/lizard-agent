import tkinter as tk

from . import theme


class Inspector(tk.Frame):
    def __init__(self, master):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.pages = []
        self.buttons = {}
        self.current = None
        nav = theme.frame(self, bg=theme.PANEL)
        nav.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        self.nav = nav
        for i in range(5):
            nav.grid_columnconfigure(i, weight=1, uniform="nav")
        self.body = theme.frame(self, bg=theme.PANEL)
        self.body.pack(fill="both", expand=True, padx=theme.px(4), pady=(0, theme.px(6)))

    def add(self, widget, text="", icon=None):
        name = text or getattr(widget, "page_name", "") or widget.__class__.__name__
        widget.page_name = name
        widget.pack_forget()
        self.pages.append((name, widget))
        btn = tk.Button(self.nav, text=name, command=lambda w=widget: self.show(w), bg=theme.CARD, fg=theme.SUB, activebackground=theme.PANEL2, activeforeground=theme.TEXT, relief="flat", bd=0, highlightthickness=0, cursor="hand2", font=theme.FONTS["tiny"], padx=theme.px(2), pady=theme.px(3))
        if icon:
            try:
                from . import icons
                ph = icons.photo(icon, 13, self.nav)
                if ph is not None:
                    btn.configure(image=ph, compound="left")
                    btn._icon = ph
            except Exception:
                pass
        btn.grid(row=len(self.pages) // 5, column=len(self.pages) % 5, sticky="ew", padx=theme.px(1), pady=theme.px(1))
        btn.bind("<Enter>", lambda e, b=btn: b.configure(bg=theme.PANEL2) if self.current is not widget else None)
        btn.bind("<Leave>", lambda e, b=btn: b.configure(bg=theme.CARD) if self.current is not widget else None)
        self.buttons[name] = btn
        if self.current is None:
            self.show(widget)
        return widget

    def _paint(self):
        for name, widget in self.pages:
            btn = self.buttons.get(name)
            if btn is None:
                continue
            if widget is self.current:
                btn.configure(bg=theme.ACCENT, fg="#07130c")
            else:
                btn.configure(bg=theme.CARD, fg=theme.SUB)

    def show(self, page):
        if isinstance(page, str):
            page = next((w for n, w in self.pages if n == page), None)
        if page is None or page is self.current:
            return
        for _, w in self.pages:
            if w is not page:
                try:
                    w.pack_forget()
                except Exception:
                    pass
        if not page.winfo_ismapped():
            page.pack(fill="both", expand=True)
        self.current = page
        self._paint()

    def select(self, page):
        self.show(page)
