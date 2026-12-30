import multiprocessing
import subprocess
import sys
import textwrap
from multiprocessing import Pool
from pathlib import Path

import pytest

from memray import AllocatorType
from memray import FileReader
from memray import Tracker
from memray._test import MemoryAllocator
from memray._test import PymallocDomain
from memray._test import PymallocMemoryAllocator
from tests.utils import filter_relevant_allocations
from tests.utils import filter_relevant_pymalloc_allocations


@pytest.fixture(scope="module", autouse=True)
def set_multiprocessing_to_fork():
    current_method = multiprocessing.get_start_method()
    multiprocessing.set_start_method("fork", force=True)
    yield
    multiprocessing.set_start_method(current_method, force=True)


def multiproc_func(repetitions):  # pragma: no cover
    allocator = MemoryAllocator()
    for _ in range(repetitions):
        allocator.valloc(1234)
        allocator.free()


def pymalloc_multiproc_func():  # pragma: no cover
    allocator = PymallocMemoryAllocator(PymallocDomain.PYMALLOC_RAW)
    allocator.calloc(1234)
    allocator.free()


@pytest.mark.no_cover
def test_allocations_with_multiprocessing(tmpdir):
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    allocator = MemoryAllocator()

    # WHEN
    with Tracker(output):
        with Pool(3) as p:
            p.map(multiproc_func, [1, 10, 100, 1000, 2000, 3000, 4000, 5000])

        allocator.valloc(1234)
        allocator.free()

    relevant_records = list(
        filter_relevant_allocations(FileReader(output).get_allocation_records())
    )
    assert len(relevant_records) == 2

    vallocs = [
        record
        for record in relevant_records
        if record.allocator == AllocatorType.VALLOC
    ]
    assert len(vallocs) == 1
    (valloc,) = vallocs
    assert valloc.size == 1234

    frees = [
        record for record in relevant_records if record.allocator == AllocatorType.FREE
    ]
    assert len(frees) == 1

    # No files created by child processes
    child_files = Path(tmpdir).glob("test.bin.*")
    assert list(child_files) == []


@pytest.mark.no_cover
def test_allocations_with_multiprocessing_following_fork(tmpdir):
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    allocator = MemoryAllocator()

    # WHEN
    with Tracker(output, follow_fork=True):
        with Pool(3) as p:
            p.map(multiproc_func, [1, 10, 100, 1000, 2000, 3000, 4000, 5000])

        allocator.valloc(1234)
        allocator.free()

    # THEN
    relevant_records = list(
        filter_relevant_allocations(FileReader(output).get_allocation_records())
    )
    assert len(relevant_records) == 2

    vallocs = [
        record
        for record in relevant_records
        if record.allocator == AllocatorType.VALLOC
    ]
    assert len(vallocs) == 1
    (valloc,) = vallocs
    assert valloc.size == 1234

    frees = [
        record for record in relevant_records if record.allocator == AllocatorType.FREE
    ]
    assert len(frees) == 1

    child_files = Path(tmpdir).glob("test.bin.*")
    child_records = []
    for child_file in child_files:
        child_records.extend(
            filter_relevant_allocations(FileReader(child_file).get_allocation_records())
        )

    child_vallocs = [
        record for record in child_records if record.allocator == AllocatorType.VALLOC
    ]

    child_frees = [
        record for record in child_records if record.allocator == AllocatorType.FREE
    ]

    num_expected = 5000 + 4000 + 3000 + 2000 + 1000 + 100 + 10 + 1
    assert len(child_vallocs) == num_expected

    # We may be missing up to 1 free per process in the pool due to our
    # heuristic for recovering from truncated files (see the comment
    # where d_readable_size is set in source.cpp)
    assert 0 <= len(child_vallocs) - len(child_frees) <= 3
    for valloc in child_vallocs:
        assert valloc.size == 1234


@pytest.mark.no_cover
def test_pymalloc_allocations_after_fork(tmpdir):
    # GIVEN
    output = Path(tmpdir) / "test.bin"

    # WHEN
    with Tracker(output, follow_fork=True, trace_python_allocators=True):
        with Pool(3) as p:
            p.starmap(pymalloc_multiproc_func, [()] * 10)

    # THEN
    child_files = Path(tmpdir).glob("test.bin.*")
    child_records = []
    for child_file in child_files:
        child_records.extend(
            filter_relevant_pymalloc_allocations(
                FileReader(child_file).get_allocation_records(), size=1234
            )
        )

    print(child_records)
    child_callocs = [
        record
        for record in child_records
        if record.allocator == AllocatorType.PYMALLOC_CALLOC and record.size == 1234
    ]

    num_expected = 10
    assert len(child_callocs) == num_expected


@pytest.mark.no_cover
def test_stack_cleanup_after_fork(tmpdir):
    """Test that we don't crash miserably when we try to write pending Python
    frames when the profile function is deactivated if the tracker has been
    destroyed after a fork without `follow_fork=True`"""

    # GIVEN
    output = Path(tmpdir) / "test.bin"

    def foo():
        with Pool() as pool:
            result = pool.map_async(sys.setprofile, [None])
            return result.get(timeout=1)

    # WHEN

    with Tracker(output, follow_fork=False):
        result = foo()

    # THEN

    assert result == [None]


@pytest.mark.no_cover
@pytest.mark.parametrize("follow_fork", [False, True])
def test_thread_started_by_earlier_at_fork_callback(tmpdir, follow_fork):
    """Test that a thread started in the child by an `os.register_at_fork`
    callback that runs before ours doesn't write to the parent's output file."""

    # GIVEN
    output = Path(tmpdir) / "test.bin"
    code = textwrap.dedent(
        f"""
        import os
        import threading

        def allocate(size, count):
            for _ in range(count):
                allocator.valloc(size)
                allocator.free()

        def start_thread():
            thread = threading.Thread(target=allocate, args=(4321, 5000))
            thread.start()
            thread.join()

        os.register_at_fork(after_in_child=start_thread)

        # This registers Memray's callback, so it must come after ours.
        from memray import Tracker
        from memray._test import MemoryAllocator

        allocator = MemoryAllocator()

        with Tracker({str(output)!r}, follow_fork={follow_fork}):
            pid = os.fork()
            if pid == 0:
                allocate(2345, 10)
                os._exit(0)
            _, status = os.waitpid(pid, 0)
            allocate(1234, 100)

        assert status == 0
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)

    # THEN
    vallocs = [
        record.size
        for record in FileReader(output).get_allocation_records()
        if record.allocator == AllocatorType.VALLOC
    ]
    assert vallocs == [1234] * 100

    child_vallocs = [
        record.size
        for child_file in Path(tmpdir).glob("test.bin.*")
        for record in FileReader(child_file).get_allocation_records()
        if record.allocator == AllocatorType.VALLOC
    ]
    assert child_vallocs == ([2345] * 10 if follow_fork else [])


@pytest.mark.no_cover
def test_tracker_created_by_earlier_at_fork_callback(tmpdir):
    """Test that an `os.register_at_fork` callback that runs before ours can't
    replace the tracker that the child is about to inherit."""

    # GIVEN
    output = Path(tmpdir) / "test.bin"
    code = textwrap.dedent(
        f"""
        import os

        errors = []

        def create_tracker():
            try:
                with Tracker({str(output)!r} + "-other"):
                    pass
            except RuntimeError as exc:
                errors.append(str(exc))

        os.register_at_fork(after_in_child=create_tracker)

        # This registers Memray's callback, so it must come after ours.
        from memray import Tracker
        from memray._test import MemoryAllocator

        allocator = MemoryAllocator()

        with Tracker({str(output)!r}, follow_fork=True):
            pid = os.fork()
            if pid == 0:
                allocator.valloc(2345)
                allocator.free()
                os._exit(0 if "No more than one Tracker" in errors[0] else 1)
            _, status = os.waitpid(pid, 0)

        assert status == 0
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)

    # THEN
    (child_file,) = Path(tmpdir).glob("test.bin.*")
    vallocs = [
        record.size
        for record in FileReader(child_file).get_allocation_records()
        if record.allocator == AllocatorType.VALLOC
    ]
    assert vallocs == [2345]


@pytest.mark.no_cover
def test_exit_of_child_forked_without_python_callbacks(tmpdir):
    """Test that a child created by calling `fork` from C, so that no
    `os.register_at_fork` callbacks run, doesn't hang when it exits."""

    # GIVEN
    output = Path(tmpdir) / "test.bin"
    code = textwrap.dedent(
        f"""
        import ctypes
        import os

        from memray import Tracker
        from memray._test import MemoryAllocator

        allocator = MemoryAllocator()
        libc = ctypes.PyDLL(None)

        with Tracker({str(output)!r}):
            pid = libc.fork()
            if pid == 0:
                libc.exit(0)
            _, status = os.waitpid(pid, 0)
            for _ in range(100):
                allocator.valloc(1234)
                allocator.free()

        assert status == 0
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)

    # THEN
    vallocs = [
        record.size
        for record in FileReader(output).get_allocation_records()
        if record.allocator == AllocatorType.VALLOC
    ]
    assert vallocs == [1234] * 100
