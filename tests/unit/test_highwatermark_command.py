import os
from pathlib import Path
from unittest.mock import MagicMock
from unittest.mock import Mock
from unittest.mock import patch

import pytest

from memray._errors import MemrayCommandError
from memray._memray import FileFormat
from memray.commands.common import HighWatermarkCommand


class TestFilenameValidation:
    def test_fails_when_results_does_not_exist(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"

        # WHEN / THEN
        with pytest.raises(MemrayCommandError, match="No such file"):
            command.validate_filenames(
                output=None,
                results=os.fspath(results),
            )

    def test_generates_output_name_when_none(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()

        # WHEN
        results_file, output_file = command.validate_filenames(
            output=None,
            results=os.fspath(results),
        )

        # THEN
        assert results_file == results
        assert output_file == tmp_path / "memray-reporter-results.html"

    def test_uses_determine_output_filename_when_output_is_none(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()
        command.determine_output_filename = MagicMock(return_value="patched.html")

        # WHEN
        results_file, output_file = command.validate_filenames(
            output=None,
            results=os.fspath(results),
        )

        # THEN
        assert results_file == results
        assert output_file == Path("patched.html")
        command.determine_output_filename.assert_called_once_with(results_file)

    def test_uses_output_name_as_given(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        output = tmp_path / "output.html"
        results = tmp_path / "results.bin"
        results.touch()

        # WHEN
        results_file, output_file = command.validate_filenames(
            output=os.fspath(output),
            results=os.fspath(results),
        )

        # THEN
        assert results_file == results
        assert output_file == output

    def test_fails_when_fallback_output_exists(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()
        (tmp_path / "memray-reporter-results.html").touch()

        # WHEN / THEN
        with pytest.raises(MemrayCommandError, match="File already exists"):
            command.validate_filenames(
                output=None,
                results=os.fspath(results),
            )

    def test_succeeds_when_fallback_output_exists_but_can_overwrite(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()
        (tmp_path / "memray-reporter-results.html").touch()

        # WHEN / THEN
        results_file, output_file = command.validate_filenames(
            output=None,
            results=os.fspath(results),
            overwrite=True,
        )

        # THEN
        assert results_file == results
        assert output_file is not None

    def test_fails_when_given_output_exists(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()
        output = tmp_path / "output.html"
        output.touch()

        # WHEN / THEN
        with pytest.raises(MemrayCommandError, match="File already exists"):
            command.validate_filenames(
                output=output,
                results=os.fspath(results),
            )

    def test_succeeds_when_given_output_exists_but_can_overwrite(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()
        output = tmp_path / "output.html"
        output.touch()

        # WHEN / THEN
        results_file, output_file = command.validate_filenames(
            output=output,
            results=os.fspath(results),
            overwrite=True,
        )

        # THEN
        assert results_file == results
        assert output_file == output

    def test_fails_when_output_directory_does_not_exist(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()
        output = tmp_path / "missing" / "output.html"

        # WHEN / THEN
        with pytest.raises(MemrayCommandError, match="No such file or directory"):
            command.validate_filenames(
                output=os.fspath(output),
                results=os.fspath(results),
            )

    def test_fails_when_output_parent_is_a_file(self, tmp_path):
        # GIVEN
        command = HighWatermarkCommand(Mock(), reporter_name="reporter")
        results = tmp_path / "results.bin"
        results.touch()
        output = results / "output.html"

        # WHEN / THEN
        with pytest.raises(MemrayCommandError, match="Not a directory"):
            command.validate_filenames(
                output=os.fspath(output),
                results=os.fspath(results),
            )


class TestReportGeneration:
    @pytest.mark.parametrize("merge_threads", [True, False])
    def test_tracker_and_reporter_interactions_for_peak(self, tmp_path, merge_threads):
        # GIVEN
        reporter_factory_mock = Mock()
        command = HighWatermarkCommand(reporter_factory_mock, reporter_name="reporter")
        result_path = tmp_path / "results.bin"
        output_file = tmp_path / "output.txt"

        # WHEN
        with patch("memray.commands.common.FileReader") as reader_mock:
            command.write_report(
                result_path=result_path,
                output_file=output_file,
                show_memory_leaks=False,
                temporary_allocation_threshold=-1,
                merge_threads=merge_threads,
            )

        # THEN
        reader_mock.assert_called_once_with(
            os.fspath(result_path), report_progress=True
        )
        reader = reader_mock.return_value
        reader.get_high_watermark_allocation_records.assert_called_once_with(
            merge_threads=merge_threads
        )
        reader.get_memory_snapshots.assert_called_once_with()

        reporter_factory_mock.assert_called_once()
        reporter_factory_mock().render.assert_called_once()

    @pytest.mark.parametrize("merge_threads", [True, False])
    def test_tracker_and_reporter_interactions_for_leak(self, tmp_path, merge_threads):
        # GIVEN
        reporter_factory_mock = Mock()
        command = HighWatermarkCommand(reporter_factory_mock, reporter_name="reporter")
        result_path = tmp_path / "results.bin"
        output_file = tmp_path / "output.txt"

        # WHEN
        with patch("memray.commands.common.FileReader") as reader_mock:
            command.write_report(
                result_path=result_path,
                output_file=output_file,
                show_memory_leaks=True,
                temporary_allocation_threshold=-1,
                merge_threads=merge_threads,
            )

        # THEN
        reader_mock.assert_called_once_with(
            os.fspath(result_path), report_progress=True
        )
        reader = reader_mock.return_value
        reader.get_leaked_allocation_records.assert_called_once_with(
            merge_threads=merge_threads
        )
        reader.get_memory_snapshots.assert_called_once_with()

        reporter_factory_mock.assert_called_once()
        reporter_factory_mock().render.assert_called_once()

    @pytest.mark.parametrize("merge_threads", [True, False])
    def test_tracker_and_reporter_interactions_for_temporary_allocations(
        self, tmp_path, merge_threads
    ):
        # GIVEN
        reporter_factory_mock = Mock()
        command = HighWatermarkCommand(reporter_factory_mock, reporter_name="reporter")
        result_path = tmp_path / "results.bin"
        output_file = tmp_path / "output.txt"

        # WHEN
        with patch("memray.commands.common.FileReader") as reader_mock:
            command.write_report(
                result_path=result_path,
                output_file=output_file,
                show_memory_leaks=False,
                temporary_allocation_threshold=3,
                merge_threads=merge_threads,
            )

        # THEN
        reader_mock.assert_called_once_with(
            os.fspath(result_path), report_progress=True
        )
        reader = reader_mock.return_value
        reader.get_temporary_allocation_records.assert_called_once_with(
            threshold=3, merge_threads=merge_threads
        )
        reader.get_memory_snapshots.assert_called_once_with()

        reporter_factory_mock.assert_called_once()
        reporter_factory_mock().render.assert_called_once()

    @pytest.mark.parametrize(
        "temporal, temporary_allocation_threshold",
        [(True, -1), (False, 0), (False, 1)],
    )
    def test_rejects_aggregated_capture_for_reports_needing_all_allocations(
        self, tmp_path, temporal, temporary_allocation_threshold
    ):
        # GIVEN
        reporter_factory_mock = Mock()
        command = HighWatermarkCommand(
            reporter_factory_mock,
            reporter_name="reporter",
            temporal_reporter_factory=Mock(),
        )
        result_path = tmp_path / "results.bin"
        output_file = tmp_path / "output.txt"

        # WHEN
        with patch("memray.commands.common.FileReader") as reader_mock:
            reader_mock().metadata.file_format = FileFormat.AGGREGATED_ALLOCATIONS
            with pytest.raises(MemrayCommandError, match="aggregated capture file"):
                command.write_report(
                    result_path=result_path,
                    output_file=output_file,
                    show_memory_leaks=False,
                    temporary_allocation_threshold=temporary_allocation_threshold,
                    temporal=temporal,
                )

        # THEN
        reporter_factory_mock.assert_not_called()
        assert not output_file.exists()
