import os, sys, subprocess, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ui.app import App

app = App()
app.update()
app.update_idletasks()
time.sleep(1.2)
app.update()
w = app.winfo_width(); h = app.winfo_height()
print("size", w, h)
subprocess.run(["import", "-window", "root", "/tmp/headless1.png"])
app.after(600, app.destroy)
app.mainloop()
print("done")
