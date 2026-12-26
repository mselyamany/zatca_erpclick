# -*- coding: utf-8 -*-
from setuptools import setup, find_packages

with open("requirements.txt") as f:           # nosemgrep: frappe-semgrep-rules.rules.security.frappe-security-file-traversal
    install_requires = f.read().strip().split("\n")

# get version from __version__ variable in zatca_erpclick/__init__.py
from zatca_erpclick import __version__ as version

setup(
    name="zatca_erpclick",
    version=version,
    description="Zatca ERPClick — Saudi E-Invoicing Phase-2 on Frappe ERPNext",
    author="Mohamed Elyamany (customized distribution)",
    maintainer="Mohamed Elyamany / Click Business Solutions",
    packages=find_packages(),
    zip_safe=False,
    include_package_data=True,
    install_requires=install_requires,
)
