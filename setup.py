from cx_Freeze import setup, Executable

setup(
    name="GUI Application",
    version="1.0",
    description="GUI for Geocat Harvesting",
    options={"build_exe": {"build_exe": r"C:\Users\U80877505\output_folder"}},
    executables=[Executable("gui.py", base="Win32GUI")]
)