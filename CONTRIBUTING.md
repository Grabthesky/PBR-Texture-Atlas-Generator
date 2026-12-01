# Contributing to PBR Texture Atlas Generator

First of all, thank you for your interest in contributing to PBR Texture Atlas Generator!

Contributions of all kinds are welcome, including bug reports, feature suggestions, documentation improvements, code contributions, and feedback.

## Getting Started

### 1. Fork the repository

Create a fork of the repository on GitHub and clone it to your local machine.

```bash
git clone https://github.com/YOUR_USERNAME/PBR-Texture-Atlas-Generator.git
cd PBR-Texture-Atlas-Generator
```

### 2. Set up the development environment

Create and activate a virtual environment:

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Linux / macOS:**

```bash
python -m venv .venv
source .venv/bin/activate
```

Install the development dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

### 3. Run the tests

Before submitting changes, make sure the test suite passes:

```bash
python -m pytest -q
```

Please add or update tests when introducing new features or fixing bugs.

## Reporting Bugs

If you find a bug, please open an issue using the **Bug Report** template.

Include as much relevant information as possible:
- Steps to reproduce the problem.
- Expected and actual behavior.
- Application version and operating system.
- Screenshots or error logs, if applicable.

## Suggesting Features

Feature suggestions are welcome!

Please open an issue using the **Feature Request** template. Explain the problem your suggestion addresses and how the proposed feature would benefit users.

For major changes, it is best to discuss the idea in an issue before starting implementation.

## Submitting Changes

1. Create a branch for your changes.
2. Keep changes focused and avoid unrelated modifications.
3. Follow the existing code style and project structure.
4. Add or update tests when appropriate.
5. Run the test suite and make sure it passes.
6. Commit your changes with a clear and descriptive message.
7. Push your branch to your fork.
8. Open a Pull Request against the `main` branch.

## Pull Request Guidelines

When opening a Pull Request:

- Clearly describe what your changes do and why.
- Link any related issues.
- Include screenshots for relevant UI changes.
- Mention any known limitations or potential side effects.
- Make sure tests pass before requesting a review.

## Code of Conduct

Please be respectful and constructive when interacting with other contributors.

Everyone should feel welcome to participate, regardless of their experience level.

## License

By contributing to this project, you agree that your contributions will be licensed under the [MIT License](LICENSE).