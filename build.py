"""Publish the same /static URLs locally and on the Vercel CDN."""
from shutil import copytree

copytree("static", "public/static", dirs_exist_ok=True)
