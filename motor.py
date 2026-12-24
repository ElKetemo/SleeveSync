"""Punto de entrada de motor.exe: ejecuta luces.py."""
import runpy

runpy.run_module("luces", run_name="__main__", alter_sys=True)
