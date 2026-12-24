"""Punto de entrada de engine.exe: ejecuta engine.py."""
import runpy

runpy.run_module("engine", run_name="__main__", alter_sys=True)
