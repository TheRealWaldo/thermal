# Contribution guidelines

Contributing to this project should be as easy and transparent as possible, whether it's:

- Reporting a bug
- Discussing the current state of the code
- Submitting a fix
- Proposing new features

## Contributing Code

Github is used to host code, to track issues and feature requests, as well as accept pull requests.

Pull requests are the best way to propose changes to the codebase.

1. Fork the repo and create your branch from `main`.
2. If you've changed something, update the documentation.
3. Issue a pull request

By contributing, you agree that your contributions will be licensed under the same [Apache License 2.0](https://choosealicense.com/licenses/apache-2.0/) that covers the project.
Feel free to contact the maintainers if that's a concern.

## Coding Style

This project uses [Ruff](https://docs.astral.sh/ruff/) for linting and formatting.
Run `.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` before
submitting changes.

Run `bash scripts/setup` to create the project virtual environment and install
development dependencies with uv. VS Code should select `.venv`. If it does
not, use **Python: Select Interpreter** and choose `.venv/bin/python`.

Run `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`,
`.venv/bin/python -m pytest tests -v --cov=custom_components.thermal_vision
--cov-report=term-missing --cov-fail-under=95`, and
`.venv/bin/python -m mypy custom_components/thermal_vision`.
These checks also run on pull requests. Coverage must remain at or above 95%,
and mypy runs with strict settings to keep the integration fully typed.

## Report bugs using Github's issues

GitHub issues are used to track public bugs. Report a bug by [opening a new issue](../../issues/new/choose)

## Write bug reports with details

**Great Bug Reports** tend to have:

- A quick summary and/or background
- Steps to reproduce
- What you expected would happen
- What actually happens
- Notes (possibly including why you think this might be happening, or stuff you tried that didn't work)
