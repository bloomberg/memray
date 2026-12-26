import contextlib
import csv
import json
import os
import pty
import re
import select
import signal
import subprocess
import sys
import sysconfig
import textwrap
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from memray import AllocatorType
from memray import FileFormat
from memray import FileReader
from memray import Tracker
from memray._memray import RecordWriterTestHarness
from memray._test import MemoryAllocator
from memray._test import set_thread_name
from memray.commands import main

TIMEOUT = 10


@pytest.fixture
def simple_test_file(tmp_path):
    code_file = tmp_path / "code.py"
    program = textwrap.dedent(
        """\
        from memray._test import MemoryAllocator
        print("Allocating some memory!")
        allocator = MemoryAllocator()
        allocator.valloc(1024)
        """
    )
    code_file.write_text(program)
    yield code_file


@pytest.fixture
def test_file_returns_from_fork(tmp_path):
    code_file = tmp_path / "code.py"
    program = textwrap.dedent(
        """\
        import os
        os.fork()
        """
    )
    code_file.write_text(program)
    yield code_file


@contextlib.contextmanager
def track_and_wait(output_dir, sleep_after=100):
    """Creates a test script which does some allocations, and upon leaving the context manager,
    it blocks until the allocations have completed."""

    fifo = output_dir / "snapshot_taken.event"
    os.mkfifo(fifo)

    program = textwrap.dedent(
        f"""\
        import time
        from memray._test import MemoryAllocator
        allocator = MemoryAllocator()
        allocator.valloc(1024)
        allocator.free()
        with open("{fifo}", "w") as fifo:
            fifo.write("done")
        time.sleep({sleep_after})
        """
    )
    program_file = output_dir / "file.py"
    program_file.write_text(program)
    yield program_file

    # Wait until we are tracking
    with open(fifo, "r") as f:
        assert f.read() == "done"


def _read_until(fd: int, needle: str, timeout: float) -> str:
    """Read from a pipe until `needle` appears, EOF is reached, or time is up.

    This reads from the file descriptor directly, as `Popen.communicate` does,
    so it's safe to call `communicate` afterwards to collect the rest.
    """
    deadline = time.monotonic() + timeout
    data = b""
    while needle.encode() not in data:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            break
        chunk = os.read(fd, 4096)
        if not chunk:
            break
        data += chunk
    return data.decode("ascii")


def write_sample_capture(
    results_file,
    *,
    native_traces=False,
    file_format=FileFormat.ALL_ALLOCATIONS,
):
    writer = RecordWriterTestHarness(
        str(results_file), native_traces=native_traces, file_format=file_format
    )
    assert writer.write_memory_record(int(time.time() * 1000), 1024 * 1024)
    if native_traces:
        assert writer.write_mappings(
            [
                {
                    "filename": "/nonexistent/libpython.so",
                    "addr": 0x1000,
                    "segments": [{"vaddr": 0, "memsz": 0x10000}],
                }
            ]
        )
        assert writer.write_unresolved_native_frame(0x1000, 0)

    functions = ("allocate_freed_after_peak", "allocate_leaked", "allocate_temporary")
    for code_object_id, function in enumerate(functions, start=1):
        assert writer.write_code_object(code_object_id, function, "sample.py", b"", 1)

    def allocate(code_object_id, address, size, allocator):
        native_frame_id = 1 if native_traces else 0
        assert writer.write_frame_push(1, code_object_id, 0, True)
        assert writer.write_allocation_record(
            1, address, size, allocator, native_frame_id
        )
        assert writer.write_frame_pop(1, 1)

    allocate(1, 0x10000, 8192, AllocatorType.VALLOC)
    allocate(2, 0x20000, 1024, AllocatorType.VALLOC)
    allocate(2, 0x30000, 1024, AllocatorType.VALLOC)
    # 1st allocation is freed only after 2 others are made, so it isn't
    # temporary under the default --temporary-allocation-threshold of 1.
    allocate(1, 0x10000, 0, AllocatorType.FREE)
    allocate(3, 0x40000, 512, AllocatorType.VALLOC)
    allocate(3, 0x40000, 0, AllocatorType.FREE)
    assert writer.write_trailer()
    return results_file


class TestRunSubcommand:
    def test_run(self, tmp_path, simple_test_file):
        # GIVEN / WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                str(simple_test_file),
            ],
            check=True,
            capture_output=True,
            text=True,
            cwd=str(tmp_path),
        )

        # THEN
        assert "Allocating some memory!" in proc.stdout
        assert proc.returncode == 0
        assert "example commands" in proc.stdout

        out_file = re.search("Writing profile results into (.*)", proc.stdout).group(1)
        assert (tmp_path / out_file).exists()

    def test_run_does_not_import_reporting_libraries(self, tmp_path, monkeypatch):
        # The tracked process must not import the reporters' heavy third party
        # dependencies (rich/textual/jinja2), both to keep startup fast and to
        # avoid interfering with the copies the tracked application depends on.
        # GIVEN
        monkeypatch.setenv("PYTHONPATH", str(tmp_path), prepend=os.pathsep)
        (tmp_path / "textual.py").write_text("user_copy = True")
        code_file = tmp_path / "code.py"
        code_file.write_text(
            textwrap.dedent(
                """
                import sys

                assert "jinja2" not in sys.modules
                assert "rich" not in sys.modules
                assert "textual" not in sys.modules

                import textual
                assert textual.user_copy
                """
            )
        )

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--output",
                str(tmp_path / "result.bin"),
                str(code_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 0

    def test_run_override_output(self, tmp_path, simple_test_file):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--output",
                str(out_file),
                str(simple_test_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert "Allocating some memory!" in proc.stdout
        assert proc.returncode == 0
        assert out_file.exists()

    def test_run_overwrite_output_file(self, tmp_path, simple_test_file):
        # GIVEN
        out_file = tmp_path / "result.bin"
        out_file.write_bytes(b"oops" * 1024 * 1024)
        assert out_file.stat().st_size == 4 * 1024 * 1024
        assert out_file.read_bytes()[:4] == b"oops"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--force",
                "--output",
                str(out_file),
                str(simple_test_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert "Allocating some memory!" in proc.stdout
        assert proc.returncode == 0
        assert 0 < out_file.stat().st_size < 4 * 1024 * 1024
        assert out_file.read_bytes()[:4] != b"oops"

    @pytest.mark.parametrize("compress", [True, False])
    def test_run_buffered_file_io(self, tmp_path, simple_test_file, compress):
        # GIVEN

        out_file = tmp_path / "result.bin"
        args = [
            sys.executable,
            "-m",
            "memray",
            "run",
            "--buffered-file-io",
            "--output",
            str(out_file),
        ]
        if not compress:
            args.append("--no-compress")
        args.append(str(simple_test_file))

        # WHEN
        proc = subprocess.run(
            args,
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert "Allocating some memory!" in proc.stdout
        assert proc.returncode == 0
        assert out_file.exists()

        # The capture file written through the buffered sink (including the
        # header rewritten via seek at shutdown) must be readable.
        reader = FileReader(str(out_file))
        assert reader.metadata.file_format == FileFormat.ALL_ALLOCATIONS
        records = list(reader.get_allocation_records())
        assert any(record.size == 1024 for record in records)

    def test_run_aggregate(self, tmp_path, simple_test_file):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--aggregate",
                "--output",
                str(out_file),
                str(simple_test_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert "Allocating some memory!" in proc.stdout
        assert proc.returncode == 0

        reader = FileReader(str(out_file))
        assert reader.metadata.file_format == FileFormat.AGGREGATED_ALLOCATIONS
        leaks = list(reader.get_leaked_allocation_records(merge_threads=True))
        assert any(
            leak.allocator == AllocatorType.VALLOC and leak.size == 1024
            for leak in leaks
        )

    def test_run_file_with_args(self, tmp_path):
        """Execute a Python script and make sure the arguments in the script
        are correctly forwarded."""

        # GIVEN
        out_file = tmp_path / "result.bin"
        target_file = tmp_path / "test.py"
        target_file.write_text(
            textwrap.dedent(
                """\
        import sys
        print(f"Command: {sys.argv[0]}")
        print(f"Arg: {sys.argv[1]}")
        """
            )
        )

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--output",
                str(out_file),
                str(target_file),
                "arg1",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 0
        assert re.search(r"Command: (.*)test\.py", proc.stdout)
        assert "Arg: arg1" in proc.stdout
        assert out_file.exists()

    def test_sys_manipulations_when_running_script(self, tmp_path):
        # GIVEN
        out_file = tmp_path / "result.bin"
        target_file = tmp_path / "test.py"
        target_file.write_text("import json, sys; print(json.dumps(sys.path))")

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--quiet",
                "--output",
                str(out_file),
                str(target_file),
                "some",
                "provided args",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert out_file.exists()
        assert proc.returncode == 0
        # Running `python -m` put cwd in sys.path; ensure we replaced it.
        path = json.loads(proc.stdout)
        assert os.getcwd() not in path
        assert str(tmp_path) in path

    @pytest.mark.parametrize(
        "isolation_flag", ["-I"] + (["-P"] if sys.version_info > (3, 11) else [])
    )
    def test_suppressing_sys_manipulations_when_running_script(
        self, tmp_path, isolation_flag
    ):
        # GIVEN
        out_file = tmp_path / "result.bin"
        target_file = tmp_path / "test.py"
        target_file.write_text("import json, sys; print(json.dumps(sys.path))")

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                isolation_flag,
                "-m",
                "memray",
                "run",
                "--quiet",
                "--output",
                str(out_file),
                str(target_file),
                "some",
                "provided args",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert out_file.exists()
        assert proc.returncode == 0
        # Running `python -m` did not put cwd in sys.path; ensure it isn't
        # there, and neither is the tmp_path we would have replaced it with.
        path = json.loads(proc.stdout)
        assert os.getcwd() not in path
        assert str(tmp_path) not in path

    def test_sys_manipulations_when_running_module(self, tmp_path):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from memray.commands import main; sys.exit(main())",
                "run",
                "--quiet",
                "--output",
                str(out_file),
                "-m",
                "site",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert out_file.exists()
        assert proc.returncode == 0
        # Running `python -c` put "" in sys.path; ensure we replaced it.
        path = eval(
            " ".join(line for line in proc.stdout.splitlines() if line.startswith(" "))
        )
        assert "" not in path
        assert os.getcwd() in path

    @pytest.mark.parametrize(
        "isolation_flag", ["-I"] + (["-P"] if sys.version_info > (3, 11) else [])
    )
    def test_suppressing_sys_manipulations_when_running_module(
        self, tmp_path, isolation_flag
    ):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                isolation_flag,
                "-c",
                "import sys; from memray.commands import main; sys.exit(main())",
                "run",
                "--quiet",
                "--output",
                str(out_file),
                "-m",
                "site",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert out_file.exists()
        assert proc.returncode == 0
        # Running `python -c` did not put "" in sys.path; ensure it isn't
        # there, and neither is the os.getcwd() we would have replaced it with.
        path = eval(
            " ".join(line for line in proc.stdout.splitlines() if line.startswith(" "))
        )
        assert "" not in path
        assert os.getcwd() not in path

    def test_sys_manipulations_when_running_cmd(self, tmp_path):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--quiet",
                "--output",
                str(out_file),
                "-c",
                "import json, sys; print(json.dumps(sys.path))",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert out_file.exists()
        assert proc.returncode == 0
        # Running `python -m` put cwd in sys.path; ensure we replaced it.
        path = json.loads(proc.stdout)
        assert os.getcwd() not in path
        assert "" in path

    @pytest.mark.parametrize(
        "isolation_flag", ["-I"] + (["-P"] if sys.version_info > (3, 11) else [])
    )
    def test_suppressing_sys_manipulations_when_running_cmd(
        self, tmp_path, isolation_flag
    ):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                isolation_flag,
                "-m",
                "memray",
                "run",
                "--quiet",
                "--output",
                str(out_file),
                "-c",
                "import json, sys; print(json.dumps(sys.path))",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert out_file.exists()
        assert proc.returncode == 0
        # Running `python -m` did not put cwd in sys.path; ensure it isn't
        # there, and neither is the "" we would have replaced it with.
        path = json.loads(proc.stdout)
        assert os.getcwd() not in path
        assert "" not in path

    @pytest.mark.parametrize("option", [None, "--live", "--live-remote"])
    def test_run_file_that_is_not_python(self, capsys, option):
        """Execute a non-Python script and make sure that we raise a good error"""

        # GIVEN / WHEN
        assert main(["run", *([option] if option else ()), sys.executable]) == 1

        # THEN
        captured = capsys.readouterr()
        assert (
            captured.err.strip()
            == "Only valid Python files or commands can be executed under memray"
        )

    @patch("memray.commands.run.os.getpid")
    @pytest.mark.parametrize("flag", [None, "--buffered-file-io"])
    def test_run_file_exists(self, getpid, tmp_path, monkeypatch, capsys, flag):
        # GIVEN / WHEN
        getpid.return_value = 0
        (tmp_path / "memray-json.tool.0.bin").touch()
        monkeypatch.chdir(tmp_path)

        # THEN
        assert main(["run", *([flag] if flag else ()), "-m", "json.tool", "-h"]) == 1
        captured = capsys.readouterr()
        expected_error = (
            "Output file memray-json.tool.0.bin already exists. Memray can overwrite it"
            " with the --force CLI argument or the overwrite=True API argument."
        )
        assert captured.err.strip() == expected_error

    def test_run_output_file_directory_does_not_exist(self, capsys):
        # GIVEN / WHEN / THEN

        assert main(["run", "--output", "/doesn/t/exist", "-m", "json.tool", "-h"]) == 1
        captured = capsys.readouterr()
        assert (
            captured.err.strip()
            == "Could not create output file /doesn/t/exist: No such file or directory"
        )

    @pytest.mark.parametrize("quiet", [True, False])
    def test_quiet(self, quiet, tmp_path, simple_test_file):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                *(["-q"] if quiet else []),
                "--output",
                str(out_file),
                str(simple_test_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 0
        assert out_file.exists()
        if quiet:
            assert str(out_file) not in proc.stdout
        else:
            assert str(out_file) in proc.stdout

    def test_not_quiet_and_fork(self, tmp_path, test_file_returns_from_fork):
        # GIVEN
        out_file = tmp_path / "result.bin"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--output",
                str(out_file),
                str(test_file_returns_from_fork),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 0
        assert out_file.exists()
        assert proc.stdout.count("Some example commands to generate reports") == 1


class TestParseSubcommand:
    def test_successful_parse(self, tmp_path):
        # GIVEN
        record_types = [
            "ALLOCATION",
            "MEMORY_MAP_START",
            "SEGMENT_HEADER",
            "SEGMENT",
            "NATIVE_FRAME_ID",
            "FRAME_PUSH",
            "FRAME_POP",
            "MEMORY_RECORD",
            "CONTEXT_SWITCH",
            "CODE_OBJECT",
            "TRAILER",
        ]

        record_count_by_type = dict.fromkeys(record_types, 0)
        results_file = write_sample_capture(tmp_path / "result.bin", native_traces=True)

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "parse",
                str(results_file),
            ],
            check=True,
            capture_output=True,
            text=True,
            cwd=str(tmp_path),
        )

        # THEN
        _, *records = proc.stdout.splitlines()

        for record in records:
            record_count_by_type[record.partition(" ")[0]] += 1

        for record_type, count in record_count_by_type.items():
            assert count > 0, (
                f"no {record_type} records found in {record_count_by_type}"
            )

    def test_successful_parse_of_aggregated_capture_file(self, tmp_path):
        # GIVEN
        results_file = tmp_path / "result.bin"
        record_types = [
            "MEMORY_SNAPSHOT",
            "AGGREGATED_ALLOCATION",
            "PYTHON_TRACE_INDEX",
            "PYTHON_FRAME_INDEX",
            "NATIVE_TRACE_INDEX",
            "MEMORY_MAP_START",
            "SEGMENT_HEADER",
            "SEGMENT",
            "AGGREGATED_TRAILER",
            "CODE_OBJECT",
        ]

        with Tracker(
            results_file,
            native_traces=True,
            file_format=FileFormat.AGGREGATED_ALLOCATIONS,
        ):
            if set_thread_name("main") == 0:
                # We should get CONTEXT_SWITCH and THREAD_RECORD records only
                # if we can set the thread name. On macOS, we won't get these.
                record_types.append("CONTEXT_SWITCH")
                record_types.append("THREAD_RECORD")

            allocator = MemoryAllocator()
            allocator.valloc(1024)
            allocator.free()
            # Give it time to generate some memory records
            time.sleep(0.1)

        record_count_by_type = dict.fromkeys(record_types, 0)

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "parse",
                str(results_file),
            ],
            check=True,
            capture_output=True,
            text=True,
            cwd=str(tmp_path),
        )

        # THEN
        _, *records = proc.stdout.splitlines()
        print(records)

        for record in records:
            record_count_by_type[record.partition(" ")[0]] += 1

        for record_type, count in record_count_by_type.items():
            assert count > 0, (
                f"no {record_type} records found in {record_count_by_type}"
            )

    def test_error_when_stdout_is_a_tty(self, tmp_path):
        # GIVEN
        results_file = tmp_path / "result.bin"
        _, controlled = pty.openpty()

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "parse",
                str(results_file),
            ],
            stdout=controlled,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(tmp_path),
        )

        # THEN
        assert "You must redirect stdout" in proc.stderr
        assert proc.returncode == 1

    def test_error_when_input_file_does_not_exist(self, tmp_path):
        # GIVEN
        results_file = tmp_path / "does/not/exist"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "parse",
                results_file,
            ],
            capture_output=True,
            text=True,
            cwd=str(tmp_path),
        )

        # THEN
        assert "Reason: No such file" in proc.stderr
        assert proc.returncode == 1


class TestFlamegraphSubCommand:
    def test_reads_from_correct_file(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "flamegraph",
                str(results_file),
            ],
            cwd=str(tmp_path),
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / "memray-flamegraph-result.html"
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_freed_after_peak" in output
        assert "allocate_temporary" not in output

    def test_no_web_embeds_d3_assets(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "flamegraph",
                "--no-web",
                str(results_file),
            ],
            cwd=str(tmp_path),
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / "memray-flamegraph-result.html"
        html = output_file.read_text()
        assert '<script src="https://' not in html
        assert '<link rel="stylesheet" href="https://' not in html
        assert "createPopper" not in html
        assert "d3.schemePastel1" in html

    def test_can_generate_reports_with_native_traces(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin", native_traces=True)

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "flamegraph",
                str(results_file),
            ],
            cwd=str(tmp_path),
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / "memray-flamegraph-result.html"
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_freed_after_peak" in output
        assert "allocate_temporary" not in output

    def test_writes_to_correct_file(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        output_file = tmp_path / "output.html"

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "flamegraph",
                str(results_file),
                "--output",
                str(output_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_freed_after_peak" in output
        assert "allocate_temporary" not in output

    def test_output_file_already_exists(self, tmp_path, monkeypatch, capsys):
        """Check that when the output file is derived form the input name, we
        fail when there is already a file with the same name as the output."""

        # GIVEN
        monkeypatch.chdir(tmp_path)
        # The output file check happens before the results file is read, so
        # this test needs it to exist but doesn't need it to be valid.
        results_file = tmp_path / "result.bin"
        results_file.touch()
        output_file = tmp_path / "memray-flamegraph-result.html"
        output_file.touch()

        # WHEN
        ret = main(["flamegraph", str(results_file)])

        # THEN
        assert ret != 0
        # Reading the empty results file would also fail, so make sure we
        # failed for the right reason.
        assert "File already exists" in capsys.readouterr().err

    def test_split_threads_subcommand(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        output_file = tmp_path / "output.html"

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "flamegraph",
                "--split-threads",
                str(results_file),
                "--output",
                str(output_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_freed_after_peak" in output
        assert "allocate_temporary" not in output

    @pytest.mark.parametrize("trace_python_allocators", [True, False])
    @pytest.mark.parametrize("disable_pymalloc", [True, False])
    def test_leaks_with_pymalloc_warning(
        self,
        tmp_path,
        trace_python_allocators,
        disable_pymalloc,
    ):
        if disable_pymalloc and sysconfig.get_config_var("Py_GIL_DISABLED"):
            pytest.skip("PYTHONMALLOC=malloc is not supported in free-threading builds")

        # GIVEN
        # RecordWriterTestHarness doesn't let you specify the Python allocator,
        # so write the capture from a subprocess using our desired allocator.
        results_file = tmp_path / "result.bin"
        program = textwrap.dedent(
            f"""
            from memray import AllocatorType
            from memray._memray import RecordWriterTestHarness

            writer = RecordWriterTestHarness(
                {str(results_file)!r},
                trace_python_allocators={trace_python_allocators!r},
            )
            assert writer.write_code_object(1, "allocate_leaked", "sample.py", b"", 1)
            assert writer.write_frame_push(1, 1, 0, True)
            assert writer.write_allocation_record(
                1, 0x1000, 1024, AllocatorType.VALLOC
            )
            assert writer.write_trailer()
            """
        )
        env = os.environ.copy()
        env["PYTHONMALLOC"] = "malloc" if disable_pymalloc else "default"
        subprocess.run([sys.executable, "-c", program], check=True, env=env)
        output_file = tmp_path / "output.html"
        warning_expected = not trace_python_allocators and not disable_pymalloc

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "flamegraph",
                "--leaks",
                str(results_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / "memray-flamegraph-result.html"
        assert output_file.exists()
        assert warning_expected == (
            "Report generated using <code>--leaks</code> with an arena allocator"
            in output_file.read_text()
        )


class TestSummarySubCommand:
    def test_summary_generated(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")

        # WHEN
        output = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "summary",
                str(results_file),
            ],
            cwd=str(tmp_path),
            text=True,
        )

        # THEN
        assert output

    def test_temporary_allocations_summary(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")

        # WHEN
        output = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "summary",
                "--temporary-allocations",
                str(results_file),
            ],
            cwd=str(tmp_path),
            text=True,
        )

        # THEN
        assert output


@pytest.mark.parametrize("command", ["tree", "live"])
def test_tui_uses_bundled_textual(tmp_path, monkeypatch, command):
    monkeypatch.setenv("PYTHONPATH", str(tmp_path), prepend=os.pathsep)
    # A different Textual may already be installed for the user's application.
    (tmp_path / "textual.py").write_text(
        "raise AssertionError('imported user Textual')"
    )
    code = textwrap.dedent(
        f"""
        from importlib import metadata
        from pathlib import Path

        import memray.commands.{command}
        import memray
        import textual

        vendor = Path(memray.__file__).parent / "_vendor"
        assert Path(textual.__file__).parent == vendor / "textual"
        dist = next(metadata.distributions(path=[str(vendor)]))
        assert textual.__version__ == dist.version
        """
    )
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, check=True)


@pytest.mark.parametrize("args", [["tree", "unused.bin"], ["live", "1234"]])
def test_tui_rejects_preloaded_textual(tmp_path, monkeypatch, args):
    # Python startup hooks can import a different Textual before Memray runs.
    monkeypatch.setenv("PYTHONPATH", str(tmp_path), prepend=os.pathsep)
    (tmp_path / "sitecustomize.py").write_text("import textual")
    textual = tmp_path / "textual.py"
    textual.touch()

    proc = subprocess.run(
        [sys.executable, "-m", "memray", *args],
        capture_output=True,
        text=True,
    )

    assert proc.returncode == 1
    assert f"Textual was already imported from {textual}" in proc.stderr
    assert "Traceback" not in proc.stderr


class TestTreeSubCommand:
    def test_tree_generated(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        env = os.environ.copy()
        env["TEXTUAL_PRESS"] = "q"

        # WHEN
        output = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "tree",
                str(results_file),
            ],
            cwd=str(tmp_path),
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )

        # THEN
        assert output

    def test_temporary_allocations_tree(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        env = os.environ.copy()
        env["TEXTUAL_PRESS"] = "q"

        # WHEN
        output = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "tree",
                "--temporary-allocations",
                str(results_file),
            ],
            cwd=str(tmp_path),
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )

        # THEN
        assert output


class TestStatsSubCommand:
    def test_report_generated(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")

        # WHEN
        output = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "stats",
                str(results_file),
            ],
            cwd=str(tmp_path),
            text=True,
        )

        # THEN
        assert "VALLOC" in output

    def test_json_generated(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        json_file = tmp_path / "memray-stats-result.bin.json"

        # WHEN
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "stats",
                "--json",
                str(results_file),
            ],
            cwd=str(tmp_path),
            text=True,
        )

        # THEN
        assert json_file.exists()
        assert isinstance(json.loads(json_file.read_text()), dict)

    def test_json_generated_to_pretty_file_name(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "memray-foobar.bin")
        json_file = tmp_path / "memray-stats-foobar.bin.json"

        # WHEN
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "stats",
                "--json",
                str(results_file),
            ],
            cwd=str(tmp_path),
            text=True,
        )

        # THEN
        assert json_file.exists()
        assert isinstance(json.loads(json_file.read_text()), dict)

    def test_json_generated_to_known_file(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        json_file = tmp_path / "output.json"

        # WHEN
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "stats",
                "--json",
                "-o",
                str(json_file),
                str(results_file),
            ],
            cwd=str(tmp_path),
            text=True,
        )

        # THEN
        assert json_file.exists()
        assert isinstance(json.loads(json_file.read_text()), dict)

    def test_json_generated_to_existing_known_file(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        json_file = tmp_path / "output.json"
        json_file.write_text("oops")

        # WHEN
        try:
            exc = None
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "memray",
                    "stats",
                    "--json",
                    "-o",
                    str(json_file),
                    str(results_file),
                ],
                cwd=str(tmp_path),
                stderr=subprocess.PIPE,
                text=True,
            )
        except subprocess.CalledProcessError as e:
            exc = e

        # THEN
        assert exc is not None
        assert "File already exists, will not overwrite" in exc.stderr

    def test_json_overwrites_existing_known_file(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")
        json_file = tmp_path / "output.json"
        json_file.write_text("oops")

        # WHEN
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "memray",
                "stats",
                "--json",
                "--force",
                "--output",
                str(json_file),
                str(results_file),
            ],
            cwd=str(tmp_path),
            stderr=subprocess.PIPE,
            text=True,
        )

        # THEN
        assert json_file.exists()
        assert isinstance(json.loads(json_file.read_text()), dict)

    def test_report_detects_corrupt_input(self, tmp_path):
        # GIVEN
        bad_file = Path(tmp_path) / "badfile.bin"
        bad_file.write_text("This is some garbage")

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "stats",
                str(bad_file),
            ],
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 1
        assert re.match(r"Failed to compute statistics for .*badfile\.bin", proc.stderr)


class TestTableSubCommand:
    def test_reads_from_correct_file(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "table",
                str(results_file),
            ],
            cwd=str(tmp_path),
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / "memray-table-result.html"
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_freed_after_peak" in output
        assert "allocate_temporary" not in output

    def test_split_threads(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(tmp_path / "result.bin")

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "table",
                "--split-threads",
                str(results_file),
            ],
            cwd=str(tmp_path),
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / "memray-table-result.html"
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_freed_after_peak" in output
        assert "allocate_temporary" not in output


class TestReporterSubCommands:
    @pytest.mark.parametrize(
        "report", ["flamegraph", "table", "summary", "tree", "stats"]
    )
    def test_report_detects_missing_input(self, report):
        # GIVEN / WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                report,
                "nosuchfile",
            ],
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 1
        assert "No such file: nosuchfile" in proc.stderr

    @pytest.mark.parametrize("report", ["flamegraph", "table", "summary", "tree"])
    def test_report_detects_corrupt_input(self, tmp_path, report):
        # GIVEN
        bad_file = Path(tmp_path) / "badfile.bin"
        bad_file.write_text("This is some garbage")

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                report,
                str(bad_file),
            ],
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 1
        assert re.match(
            r"Failed to parse allocation records in .*badfile\.bin", proc.stderr
        )

    @pytest.mark.parametrize(
        "args",
        [
            ["stats"],
            ["flamegraph", "--temporal"],
            ["flamegraph", "--temporal", "--leaks"],
            ["flamegraph", "--temporary-allocations"],
            ["table", "--temporary-allocations"],
            ["summary", "--temporary-allocations"],
            ["tree", "--temporary-allocations"],
            ["transform", "csv", "--temporary-allocations"],
            ["transform", "gprof2dot", "--temporary-allocations"],
            ["transform", "speedscope", "--temporary-allocations"],
        ],
    )
    def test_report_rejects_aggregated_capture_cleanly(self, tmp_path, args):
        # GIVEN
        results_file = write_sample_capture(
            tmp_path / "result.bin", file_format=FileFormat.AGGREGATED_ALLOCATIONS
        )
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        output_args = (
            []
            if args[0] in ("summary", "tree", "stats")
            else ["--output", str(output_dir / "report")]
        )

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                *args,
                *output_args,
                str(results_file),
            ],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )

        # THEN
        assert proc.returncode == 1
        assert "Traceback" not in proc.stderr
        assert "aggregated capture file" in proc.stderr
        assert list(output_dir.iterdir()) == []

    def test_failed_report_keeps_existing_output_file(self, tmp_path):
        # GIVEN
        results_file = write_sample_capture(
            tmp_path / "result.bin", file_format=FileFormat.AGGREGATED_ALLOCATIONS
        )
        output_file = tmp_path / "output.json"
        output_file.write_text("previous report")

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "transform",
                "speedscope",
                "--temporary-allocations",
                "--force",
                "--output",
                str(output_file),
                str(results_file),
            ],
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 1
        assert output_file.read_text() == "previous report"

    @pytest.mark.parametrize(
        "args",
        [
            ["flamegraph"],
            ["flamegraph", "--leaks"],
            ["table"],
            ["transform", "csv"],
        ],
    )
    def test_supported_reports_accept_aggregated_capture(self, tmp_path, args):
        # GIVEN
        results_file = write_sample_capture(
            tmp_path / "result.bin", file_format=FileFormat.AGGREGATED_ALLOCATIONS
        )
        output_file = tmp_path / "output"

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                *args,
                "--output",
                str(output_file),
                str(results_file),
            ],
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 0, proc.stderr
        assert output_file.stat().st_size > 0

    @pytest.mark.parametrize("report", ["flamegraph", "table"])
    def test_report_leaks_argument(self, tmp_path, report):
        results_file = write_sample_capture(tmp_path / "result.bin")
        output_file = tmp_path / "output.html"

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                report,
                "--leaks",
                str(results_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / f"memray-{report}-result.html"
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_leaked" in output
        assert "allocate_freed_after_peak" not in output

    @pytest.mark.parametrize("report", ["flamegraph", "table"])
    def test_report_temporary_allocations_argument(self, tmp_path, report):
        results_file = write_sample_capture(tmp_path / "result.bin")
        output_file = tmp_path / "output.html"

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                report,
                str(results_file),
                "--temporary-allocations",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / f"memray-{report}-result.html"
        assert output_file.exists()
        output = output_file.read_text()
        assert "allocate_temporary" in output
        assert "allocate_leaked" not in output

    @pytest.mark.parametrize("report", ["flamegraph", "table"])
    def test_report_incompatible_arguments(self, tmp_path, capsys, report):
        # GIVEN
        results_file = tmp_path / "result.bin"

        # WHEN
        with pytest.raises(SystemExit) as exc_info:
            main([report, "--temporary-allocations", "--leaks", str(results_file)])

        # THEN
        assert exc_info.value.code != 0
        assert (
            "--leaks: not allowed with argument --temporary-allocations"
            in capsys.readouterr().err
        )

    @pytest.mark.parametrize("report", ["flamegraph", "table", "summary", "tree"])
    def test_report_both_temporary_allocation_arguments(self, tmp_path, capsys, report):
        # GIVEN
        results_file = tmp_path / "result.bin"

        # WHEN
        with pytest.raises(SystemExit) as exc_info:
            main(
                [
                    report,
                    "--temporary-allocations",
                    "--temporary-allocation-threshold=1",
                    str(results_file),
                ]
            )

        # THEN
        assert exc_info.value.code != 0
        assert (
            "--temporary-allocation-threshold: not allowed with"
            " argument --temporary-allocations" in capsys.readouterr().err
        )


class TestLiveRemoteSubcommand:
    def test_live_tracking(self, tmp_path, simple_test_file, free_port):
        # GIVEN
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--live-remote",
                "--live-port",
                str(free_port),
                str(simple_test_file),
            ],
            stderr=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

        client = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "live",
                str(free_port),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.PIPE,
        )

        # WHEN

        try:
            server.communicate(timeout=TIMEOUT)
            client.communicate(b"q", timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            server.terminate()
            client.terminate()
            server.wait(timeout=TIMEOUT)
            client.wait(timeout=TIMEOUT)
            raise

        server.communicate()

        # THEN
        assert server.returncode == 0
        assert client.returncode == 0

    def test_live_tracking_waits_for_client(self, simple_test_file):
        # GIVEN
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        # WHEN
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--live-remote",
                str(simple_test_file),
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # THEN
        assert b"another shell to see live results\n" in server.stdout.readline()
        server.terminate()
        server.wait(timeout=TIMEOUT)

    @pytest.mark.parametrize("port", [0, 2**16, 1000000])
    def test_run_live_tracking_invalid_port(self, simple_test_file, port):
        # GIVEN
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        # WHEN
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--live-remote",
                "--live-port",
                str(port),
                str(simple_test_file),
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # THEN
        assert "Invalid port" in server.stderr.readline()
        server.terminate()
        server.wait(timeout=TIMEOUT)

    @pytest.mark.parametrize("port", [0, 2**16, 1000000])
    def test_live_tracking_invalid_port(self, port):
        # GIVEN
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        # WHEN
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "live",
                str(port),
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # THEN
        assert "Invalid port" in server.stderr.readline()
        server.terminate()
        server.wait(timeout=TIMEOUT)

    def test_live_tracking_server_when_client_disconnects(self, free_port, tmp_path):
        # GIVEN
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        # `memray run` runs the script in-process, so the script keeps running
        # (and being tracked) until we close the server's stdin.
        test_file = tmp_path / "test.py"
        test_file.write_text("import sys; sys.stdin.read()")

        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "run",
                "--live-port",
                str(free_port),
                "--live-remote",
                str(test_file),
            ],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        client = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "live",
                str(free_port),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

        # WHEN
        try:
            client.communicate(b"q", timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            client.terminate()
            client.wait(timeout=TIMEOUT)
            server.stdin.close()
            server.terminate()
            server.wait(timeout=TIMEOUT)
            raise

        # While tracking, a background thread writes a memory record and sends
        # it to the client every 10 ms. Wait until the server reports that one
        # of those writes failed ("Failed to write output, deactivating
        # tracking") so we know it noticed the disconnect mid-run, and only
        # then let the script finish.
        write_failed = "Failed to write"
        early_stderr = _read_until(server.stderr.fileno(), write_failed, TIMEOUT)

        try:
            # This closes the server's stdin, which lets the script finish.
            _, stderr = server.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            server.terminate()
            server.wait(timeout=TIMEOUT)
            raise
        stderr = early_stderr + stderr

        # THEN
        assert write_failed in early_stderr
        assert "Encountered error in 'send' call:" not in stderr
        assert "Traceback" not in stderr

    def test_live_tracking_server_exits_properly_on_sigint(self, simple_test_file):
        # GIVEN
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "-vv",
                "run",
                "--live-remote",
                str(simple_test_file),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            # Explicitly reset the signal handler for SIGINT to work around any signal
            # masking that might happen on Jenkins.
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler),
        )

        # Wait for the server to enter the C++ code that accepts connections.
        sentinel = "Waiting for connections"
        early_stderr = _read_until(server.stderr.fileno(), sentinel, TIMEOUT)
        if sentinel not in early_stderr:
            server.kill()
            server.wait(timeout=TIMEOUT)
            pytest.fail(f"Server never started listening:\n{early_stderr}")

        # WHEN
        server.send_signal(signal.SIGINT)
        try:
            _, stderr = server.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=TIMEOUT)
            raise
        stderr = early_stderr.encode() + stderr

        # THEN
        assert server.returncode == 0
        assert b"Exception ignored" not in stderr
        assert b"Traceback (most recent call last):" not in stderr
        assert b"Interrupted system call" not in stderr

    def test_live_client_exits_properly_on_sigint_before_connecting(self, free_port):
        # GIVEN
        client = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "memray",
                "-vv",
                "live",
                str(free_port),
            ],
            stderr=subprocess.PIPE,
            stdout=subprocess.PIPE,
            # Explicitly reset the signal handler for SIGINT to work around any signal
            # masking that might happen on Jenkins.
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler),
        )

        # Wait for the client to enter the C++ code that makes connections.
        sentinel = "No connection"
        early_stderr = _read_until(client.stderr.fileno(), sentinel, TIMEOUT)
        if sentinel not in early_stderr:
            client.kill()
            client.wait(timeout=TIMEOUT)
            pytest.fail(f"Client never tried connecting:\n{early_stderr}")

        # WHEN
        client.send_signal(signal.SIGINT)
        try:
            client.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            client.terminate()

        # THEN
        assert client.returncode == 0


class TestLiveSubcommand:
    def test_live_tracking(self, tmp_path):
        # GIVEN
        with track_and_wait(tmp_path) as program_file:
            server = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "memray",
                    "run",
                    "--live",
                    str(program_file),
                ],
                stdin=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )

        # WHEN
        try:
            server.communicate(b"q", timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            server.kill()
            raise

        # THEN
        assert server.returncode == 0

    def test_live_tracking_with_lots_of_stderr_output(self, tmp_path):
        # GIVEN
        # The tracked program holds the write end of this FIFO open until it
        # exits, so EOF on the read end tells us that it has fully exited and
        # that its exit code is available to `memray run` once we quit the TUI.
        fifo = tmp_path / "fifo"
        os.mkfifo(fifo)
        program_file = tmp_path / "file.py"
        program_file.write_text(
            textwrap.dedent(
                f"""\
                import sys
                fifo = open({str(fifo)!r}, "w")
                for i in range(5000):
                    print(f"line {{i}} " + "x" * 40, file=sys.stderr)
                fifo.write("done")
                fifo.flush()
                sys.exit(1)
                """
            )
        )
        server = subprocess.Popen(
            [sys.executable, "-m", "memray", "run", "--live", str(program_file)],
            stdin=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)

        # WHEN
        try:
            output = b""
            deadline = time.monotonic() + TIMEOUT
            while time.monotonic() < deadline:
                time.sleep(0.1)
                try:
                    data = os.read(reader, 1024)
                except BlockingIOError:
                    continue  # the program has the FIFO open but hasn't written yet
                output += data
                if output and not data:
                    break  # the program wrote to the FIFO, then closed it
            _, stderr = server.communicate(b"q", timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            server.kill()
            raise
        finally:
            os.close(reader)

        # THEN
        assert output == b"done"
        assert server.returncode != 0
        assert b"line 4999 " in stderr


class TestTransformSubCommands:
    def test_report_detects_missing_input(self):
        # GIVEN / WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "transform",
                "gprof2dot",
                "nosuchfile",
            ],
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 1
        assert "No such file: nosuchfile" in proc.stderr

    def test_report_detects_corrupt_input(self, tmp_path):
        # GIVEN
        bad_file = Path(tmp_path) / "badfile.bin"
        bad_file.write_text("This is some garbage")

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "transform",
                "gprof2dot",
                str(bad_file),
            ],
            capture_output=True,
            text=True,
        )

        # THEN
        assert proc.returncode == 1
        assert re.match(
            r"Failed to parse allocation records in .*badfile\.bin", proc.stderr
        )

    def test_report_leaks_argument(self, tmp_path):
        results_file = write_sample_capture(tmp_path / "result.bin")
        output_file = tmp_path / "output.html"

        # WHEN
        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "transform",
                "gprof2dot",
                "--leaks",
                str(results_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # THEN
        output_file = tmp_path / "memray-gprof2dot-result.json"
        assert output_file.exists()
        output_text = output_file.read_text()
        assert "allocate_leaked" in output_text
        assert "allocate_freed_after_peak" not in output_text

    def test_report_speedscope_argument(self, tmp_path):
        results_file = write_sample_capture(tmp_path / "result.bin")

        subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "transform",
                "speedscope",
                str(results_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        output_file = tmp_path / "memray-speedscope-result.speedscope.json"
        assert output_file.exists()

        output_text = output_file.read_text()
        output_data = json.loads(output_text)
        assert output_data["$schema"] == (
            "https://www.speedscope.app/file-format-schema.json"
        )
        assert [profile["type"] for profile in output_data["profiles"]] == [
            "sampled",
            "sampled",
        ]
        assert output_data["shared"]["frames"]

    def test_csv_does_not_merge_worker_threads(self, tmp_path):
        # GIVEN
        capture_file = tmp_path / "result.bin"
        writer = RecordWriterTestHarness(str(capture_file))
        assert writer.write_code_object(1, "worker", "worker.py", b"", 1)
        for tid in (1, 2, 3):
            assert writer.write_thread_record(tid, f"worker-{tid}")
            assert writer.write_frame_push(tid, 1, 0, True)
            assert writer.write_allocation_record(
                tid, 0x1000 * tid, 1024 * tid, AllocatorType.VALLOC
            )
        assert writer.write_trailer()

        # WHEN
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "memray",
                "transform",
                "csv",
                "-f",
                str(capture_file),
            ],
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stderr
        output_file = tmp_path / "memray-csv-result.csv"
        assert output_file.exists()
        rows = list(csv.reader(output_file.read_text().splitlines()))

        # THEN
        header, *other_rows = rows

        expected_header = "allocator,num_allocations,size,tid,thread_name,stack_trace"
        assert ",".join(header) == expected_header

        assert other_rows == [
            ["VALLOC", "1", "1024", "1", "0x1 (worker-1)", "worker;worker.py;0"],
            ["VALLOC", "1", "2048", "2", "0x2 (worker-2)", "worker;worker.py;0"],
            ["VALLOC", "1", "3072", "3", "0x3 (worker-3)", "worker;worker.py;0"],
        ]
