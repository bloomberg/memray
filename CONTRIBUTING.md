# Contributing

Before contributing to this repository, first please discuss the change you wish to make via an
issue, or any other method of communication with the maintainers of this repository.

You can also search this project for issues with the following labels:

| Label                                                                                                                                     | Search Term                               | Description                                                                                                                                                        |
| ----------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [good-first-issue](https://github.com/bloomberg/memray/search?q=is%3Aissue+is%3Aopen+label%3Agood-first-issue&type=Issues&utf8=%E2%9C%93) | `is:issue is:open label:good-first-issue` | Recommended for first-time contributors! These are well-defined, and allow a user to get familiar with the project's workflow before tackling more complex issues. |
| [help wanted](https://github.com/bloomberg/memray/search?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22+&type=Issues&utf8=%E2%9C%93)    | `is:issue is:open label:"help wanted"`    | General issues where contributors help is wanted.                                                                                                                  |
| [question](https://github.com/bloomberg/memray/search?q=is%3Aissue+is%3Aopen+label%3Aquestion&type=Issues&utf8=%E2%9C%93)                 | `is:issue is:open label:question`         | Open discussions to resolve everything from implementation details to desired functionality.                                                                       |

## Environment setup with GitHub Codespaces

To create a new [Codespace](https://docs.github.com/en/codespaces), use the [Code dropdown on the repository main page](https://docs.github.com/en/codespaces/developing-in-a-codespace/creating-a-codespace-for-a-repository#creating-a-codespace-for-a-repository) or click the button below. Follow the prompts and select "Memray development" for Dev container configuration if it isn't already selected. It should take approximately 1-2 minutes to setup.

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/bloomberg/memray?devcontainer_path=.devcontainer%2Fdevcontainer.json)

## Contribution Licensing

Since this project is distributed under the terms of an [open source license](LICENSE), contributions that
you make are licensed under the same terms. In order for us to be able to accept your contributions,
we will need explicit confirmation from you that you are able and willing to provide them under
these terms, and the mechanism we use to do this is called a Developer's Certificate of Origin
[(DCO)](https://github.com/bloomberg/.github/blob/main/DCO.md). This is very similar to the process
used by the Linux kernel, Samba, and many other major open source projects.

To participate under these terms, all that you must do is include a line like the following as the
last line of the commit message for each commit in your contribution:

    Signed-Off-By: Random J. Developer <random@developer.example.org>

The simplest way to accomplish this is to add `-s` or `--signoff` to your `git commit` command.

You must use your real name (sorry, no pseudonyms, and no anonymous contributions).

## Documentation

**Public** modules, functions, classes, and methods must be documented using [Python
docstrings][pep 257]. **Non-public** functions and methods must also be documented for defining the
API contract. In addition to being useful for generating documentation, docstrings add clarity when
looking through the source code or using the [built-in help][builtin-help] system, and can be
leveraged in autocompletion by IDEs.

Please see [PEP 257][] for details on semantics and conventions associated with Python docstrings.

### Docstring style

Docstrings must follow [Google style docstrings][google-style]. This docstring style is more
pleasant to read when browsing the source.

## Type hints

All functions and methods should be type annotated. This allows for static analysis and more
intelligent code completion from tools & IDEs.

## Tests

Changes should always include tests. If this is a bug fix it is a good idea to add the tests as the
first commit of the pull request and the changes to fix the issue in subsequent commits to make it
easier to validate it.

### Running tests

To run the test suite, first install the project and the test requirements:

```shell
python3 -m pip install -e . --group test
```

Note that you may need to use `python3 -m pip install --upgrade pip` before installing the test
requirements to ensure you have a recent version of pip that supports the `--group` option.

Once the test dependencies are installed, you can run the full test suite by running:

```shell
make check
```

To run only the Python tests, you can instead run:

```shell
make check-python
```

Or to run only the JavaScript tests, you can run:

```shell
make check-js
```

### Updating Textual

The live and tree reporters use a private copy of Textual. To update it, set
`WHEEL` and `SHA256` in `tools/vendor_textual.py` to the wheel URL and SHA-256
published on PyPI. Run `python3 tools/vendor_textual.py` and commit the regenerated
`src/memray/_vendor/` directory. No download is needed to build Memray.

Check the new wheel's `Requires-Dist` entries in `textual.egg-info/PKG-INFO`
against the runtime dependencies in `pyproject.toml`. Run the tree and live
reporter tests and review any snapshot changes. Pytest puts the bundled wheel
first on its import path so the snapshot plugin uses the same Textual as Memray.

## Pull requests

### Linting your code

Before commiting anything, install the prek (pre-commit) hooks:

```shell
python3 -m pip install --upgrade pip
python3 -m pip install --group extra
prek install
```

This will ensure that your contribution passes our linting checks.

### PRs should be linked to a GitHub issue

Before opening a pull request to this repository, first please make sure there is a GitHub issue
where your change has been discussed with the maintainers. Mention the issue number in your pull
request description using one of the
[supported keywords](https://help.github.com/articles/closing-issues-using-keywords/). For example,
adding `Closes: #100` in the pull request description will link the PR with the issue and GitHub
will automatically close the issue upon merging it.

Do not include the issue reference in your commit messages however, add it only in the description
of the PR.

### Adding a news entry

User-facing changes need a news entry in the `news/` directory, named `<number>.<type>.rst`.
Use the issue number, or the PR number if there is no issue. The type is one of `feature`, `removal`,
`bugfix`, `doc` or `misc`. For example, `news/100.bugfix.rst` for a fix of issue #100.

<!-- LINKS -->

[pep 257]: https://www.python.org/dev/peps/pep-0257/ "Docstring Conventions"
[pep 484]: https://www.python.org/dev/peps/pep-0484/ "Type Hints"
[google-style]: https://sphinxcontrib-napoleon.readthedocs.io/en/latest/example_google.html "Example Google Style Python Docstrings"
[builtin-help]: https://docs.python.org/3/library/functions.html#help

<!--
vim: tw=99:spell
-->
