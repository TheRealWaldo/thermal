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

This project uses [black](https://github.com/ambv/black) to ensure the code follows a consistent style.

Install development dependencies with `python3 -m pip install -r requirements_dev.txt`,
then run `python3 -m unittest discover -s tests -v`. The test suite also runs
on pull requests.

## Report bugs using Github's issues

GitHub issues are used to track public bugs. Report a bug by [opening a new issue](../../issues/new/choose)

## Write bug reports with details

**Great Bug Reports** tend to have:

- A quick summary and/or background
- Steps to reproduce
- What you expected would happen
- What actually happens
- Notes (possibly including why you think this might be happening, or stuff you tried that didn't work)
