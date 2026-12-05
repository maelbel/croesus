"""Shared building blocks that let per-app modules work together without importing each other:
app manifests and per-user visibility (apps), cross-app references (links), and an in-process
event dispatcher (events). Modules may import from here; this package never imports a module.
"""
