import os
import sys
from textwrap import dedent

import pytest
from IPython.core.displaypub import CapturingDisplayPublisher
from IPython.core.interactiveshell import InteractiveShell
from traitlets.config import Config


def run_in_ipython_shell(tmpdir, cells):
    """Run the given cells in an IPython shell and return the HTML output."""
    InteractiveShell.clear_instance()

    config = Config()
    config.HistoryAccessor.enabled = False  # Disable sqlite history
    shell = InteractiveShell.instance(
        display_pub_class=CapturingDisplayPublisher,
        config=config,
    )
    prev_running_dir = os.getcwd()
    try:
        os.chdir(tmpdir)
        for cell in cells:
            shell.run_cell(cell)
    finally:
        os.chdir(prev_running_dir)

    InteractiveShell.clear_instance()
    try:
        html = shell.display_pub.outputs[-1]["data"]["text/html"]
        return html
    except IndexError:
        return None


@pytest.mark.filterwarnings("ignore")
class TestIPython:
    def test_ipython_profiling(self, tmpdir):
        """Test that the IPython extension works."""
        # GIVEN
        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph
            x = "a" * 10000
            """,
        ]

        # WHEN

        html = run_in_ipython_shell(tmpdir, code)

        # THEN

        assert html is not None
        assert "<iframe" in html
        assert "flamegraph.html" in html

    def test_exception_while_ipython_profiling(self, tmpdir):
        """Test that the IPython extension works even if an exception
        is raised."""
        # GIVEN

        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph
            x = "a" * 10000
            1/0
            """,
        ]

        # WHEN

        html = run_in_ipython_shell(tmpdir, code)

        # THEN

        assert html is not None
        assert "<iframe" in html
        assert "flamegraph.html" in html

    def test_passing_help_argument(self, tmpdir, capsys):
        # GIVEN

        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph -h
            """,
        ]

        # WHEN

        html = run_in_ipython_shell(tmpdir, code)

        # THEN

        assert html is None
        stdout, stderr = capsys.readouterr()
        assert "show this help message" in stdout
        assert "" == stderr

    def test_passing_invalid_argument(self, tmpdir, capsys):
        # GIVEN

        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph --oopsie
            """,
        ]

        # WHEN

        html = run_in_ipython_shell(tmpdir, code)

        # THEN

        assert html is None
        stdout, stderr = capsys.readouterr()
        assert "" == stdout
        assert "usage:" in stderr

    def test_passing_valid_arguments(self, tmpdir, capsys):
        # GIVEN

        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph --leaks --max-memory-records 5
            x = "a" * 10000
            """,
        ]

        # WHEN

        html = run_in_ipython_shell(tmpdir, code)

        # THEN

        assert html is not None
        stdout, _ = capsys.readouterr()
        assert "<iframe" in html
        assert "flamegraph.html" in html
        assert "Results saved to" in stdout

    @pytest.mark.parametrize(
        "args,title",
        [
            ("--temporary-allocation-threshold=2", "flamegraph report"),
            ("--leaks", "flamegraph report (memory leaks)"),
            ("--temporal", "temporal flamegraph report"),
            ("--leaks --temporal", "temporal flamegraph report (memory leaks)"),
        ],
    )
    def test_report_title_by_report_type(self, tmpdir, capsys, args, title):
        # GIVEN
        code = [
            "%load_ext memray",
            f"""
            %%memray_flamegraph {args}
            x = "a" * 10000
            """,
        ]

        # WHEN
        html = run_in_ipython_shell(tmpdir, code)

        # THEN
        assert html is not None
        stdout, _ = capsys.readouterr()
        assert "<iframe" in html
        assert "flamegraph.html" in html
        assert "Results saved to" in stdout

        title_tag = f"<title>memray - {title}</title>"
        assert title_tag in next(tmpdir.visit("**/flamegraph.html")).read()

    def test_passing_temporal_and_temporary_allocations(self, tmpdir, capsys):
        # GIVEN
        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph --temporal --temporary-allocation-threshold=2
            """,
        ]

        # WHEN
        html = run_in_ipython_shell(tmpdir, code)

        # THEN
        assert html is None
        stdout, stderr = capsys.readouterr()
        assert "" == stdout
        assert "Can't create a temporal flame graph of temporary allocations" in stderr

    def test_cell_code_is_not_modified(self, tmpdir, capsys):
        """Test that profiling a cell doesn't change the values of its
        multi-line strings."""
        # GIVEN
        code = [
            "%load_ext memray",
            dedent(
                r"""
                %%memray_flamegraph
                s1 = '''a
                b'''
                s2 = f'''{s1}
                c'''
                s3 = 'd\
                 e'
                """
            ),
            "print(repr(s1), repr(s2), repr(s3))",
        ]

        # WHEN
        run_in_ipython_shell(tmpdir, code)

        # THEN
        stdout, _ = capsys.readouterr()
        assert "'a\\nb' 'a\\nb\\nc' 'd e'" in stdout

    def test_ipython_syntax_in_profiled_cell(self, tmpdir, capsys):
        # GIVEN
        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph
            import os
            cwd = %pwd
            print("cwd matches:", cwd == os.getcwd())
            """,
        ]

        # WHEN
        html = run_in_ipython_shell(tmpdir, code)

        # THEN
        assert html is not None
        assert "flamegraph.html" in html
        stdout, _ = capsys.readouterr()
        assert "cwd matches: True" in stdout

    def test_top_level_await_in_profiled_cell(self, tmpdir, capsys):
        # GIVEN
        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph
            import asyncio
            x = await asyncio.sleep(0, result="successfully")
            print("awaited", x)
            """,
        ]

        # WHEN
        html = run_in_ipython_shell(tmpdir, code)

        # THEN
        assert html is not None
        assert "flamegraph.html" in html
        stdout, _ = capsys.readouterr()
        assert "awaited successfully" in stdout

    def test_syntax_error_in_profiled_cell(self, tmpdir, capsys):
        # GIVEN
        code = [
            "%load_ext memray",
            """
            %%memray_flamegraph
            x = )
            """,
        ]

        # WHEN
        html = run_in_ipython_shell(tmpdir, code)

        # THEN
        assert html is None
        stdout, stderr = capsys.readouterr()
        assert "SyntaxError" in stdout
        assert "Results saved to" not in stdout + stderr
        assert "Traceback" not in stdout + stderr

    def test_line_numbers_in_profiled_cell(self, tmpdir):
        # GIVEN
        code = [
            "%load_ext memray",
            dedent(
                """\
                %%memray_flamegraph
                x = 1
                1/0
                """
            ),
        ]

        # WHEN
        run_in_ipython_shell(tmpdir, code)

        # THEN
        tb = sys.last_traceback
        assert tb is not None
        while tb.tb_next is not None:
            tb = tb.tb_next
        assert tb.tb_lineno == 2

    @pytest.mark.parametrize(
        "header",
        [
            pytest.param("", id="no docstring"),
            pytest.param('# A comment\n"A docstring."', id="docstring"),
        ],
    )
    def test_future_import_in_profiled_cell(self, tmpdir, capsys, header):
        # GIVEN
        code = [
            "%load_ext memray",
            dedent(
                """\
                %%memray_flamegraph
                {header}
                from __future__ import print_function
                x = "a" * 10000
                """
            ).format(header=header),
        ]

        # WHEN
        html = run_in_ipython_shell(tmpdir, code)

        # THEN
        assert html is not None
        stdout, stderr = capsys.readouterr()
        assert "Error" not in stdout + stderr

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param('"Just a docstring."', id="docstring only"),
            pytest.param("from __future__ import absolute_import", id="future only"),
            pytest.param(
                '"A docstring."\nfrom __future__ import absolute_import',
                id="docstring and future",
            ),
        ],
    )
    def test_cell_with_no_statements_to_wrap(self, tmpdir, capsys, body):
        # GIVEN
        code = [
            "%load_ext memray",
            "%%memray_flamegraph\n" + body,
        ]

        # WHEN
        html = run_in_ipython_shell(tmpdir, code)

        # THEN
        assert html is not None
        stdout, stderr = capsys.readouterr()
        assert "Error" not in stdout + stderr

    def test_profiling_does_not_add_names_to_namespace(self, tmpdir, capsys):
        # GIVEN
        code = [
            "%load_ext memray",
            "names_before = set(dir())",
            """
            %%memray_flamegraph
            x = "a" * 10000
            """,
            "print('new names:', sorted(set(dir()) - names_before))",
        ]

        # WHEN
        run_in_ipython_shell(tmpdir, code)

        # THEN
        stdout, _ = capsys.readouterr()
        assert "new names: ['names_before', 'x']" in stdout
