"""Packaging. Kept in setup.py (not only pyproject.toml) so that editable installs
also work with the older setuptools shipped by Debian/Ubuntu (before PEP 660 and PEP 621)."""
from setuptools import setup

setup(
    name="greenprint",
    version="0.10.2",
    description="Layered, plain-language guides to Lean blueprints, for readers who are new to the field",
    long_description=open("README.md", encoding="utf-8").read(),
    long_description_content_type="text/markdown",
    license="Apache-2.0",
    python_requires=">=3.9",
    packages=["greenprint"],
    package_data={"greenprint": ["template.html"]},
    include_package_data=True,
    install_requires=['tomli>=1.1; python_version < "3.11"'],
    extras_require={
        "claude": ["anthropic>=0.40"],
        "openai": ["openai>=1.60"],
        "llm": ["anthropic>=0.40", "openai>=1.60"],
        "test": ["pytest"],
    },
    entry_points={"console_scripts": ["greenprint = greenprint.cli:main"]},
)
