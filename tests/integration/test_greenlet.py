import importlib.util
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from memray import AllocatorType
from memray import FileReader
from tests.utils import filter_relevant_allocations

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("greenlet") is None, reason="greenlet is not installed"
)


def test_integration_with_greenlet(tmpdir):
    """Verify that we can track Python stacks when greenlet is in use."""
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    subprocess_code = textwrap.dedent(
        f"""
        import greenlet

        from memray import Tracker
        from memray._test import MemoryAllocator


        def apple():
            banana()


        def banana():
            allocator.valloc(1024 * 10)
            animal.switch()
            allocator.valloc(1024 * 30)


        def ant():
            allocator.valloc(1024 * 20)
            fruit.switch()
            allocator.valloc(1024 * 40)
            bat()
            allocator.valloc(1024 * 60)


        def bat():
            allocator.valloc(1024 * 50)


        def test():
            fruit.switch()
            assert fruit.dead
            animal.switch()
            assert animal.dead
            allocator.valloc(1024 * 70)


        allocator = MemoryAllocator()
        output = "{output}"

        with Tracker(output):
            fruit = greenlet.greenlet(apple)
            animal = greenlet.greenlet(ant)
            test()
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-Xdev", "-c", subprocess_code], timeout=5)

    # THEN
    reader = FileReader(output)
    records = list(reader.get_allocation_records())
    vallocs = [
        record
        for record in filter_relevant_allocations(records)
        if record.allocator == AllocatorType.VALLOC
    ]

    def stack(alloc):
        return [frame[0] for frame in alloc.stack_trace()]

    assert stack(vallocs[0]) == ["valloc", "banana", "apple"]
    assert vallocs[0].size == 10 * 1024

    assert stack(vallocs[1]) == ["valloc", "ant"]
    assert vallocs[1].size == 20 * 1024

    assert stack(vallocs[2]) == ["valloc", "banana", "apple"]
    assert vallocs[2].size == 30 * 1024

    assert stack(vallocs[3]) == ["valloc", "ant"]
    assert vallocs[3].size == 40 * 1024

    assert stack(vallocs[4]) == ["valloc", "bat", "ant"]
    assert vallocs[4].size == 50 * 1024

    assert stack(vallocs[5]) == ["valloc", "ant"]
    assert vallocs[5].size == 60 * 1024

    assert stack(vallocs[6]) == ["valloc", "test", "<module>"]
    assert vallocs[6].size == 70 * 1024


def test_importing_greenlet_after_tracking_starts(tmpdir):
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    subprocess_code = textwrap.dedent(
        f"""
        from memray import Tracker
        from memray._test import MemoryAllocator


        def apple():
            banana()


        def banana():
            allocator.valloc(1024 * 10)
            animal.switch()
            allocator.valloc(1024 * 30)


        def ant():
            allocator.valloc(1024 * 20)
            fruit.switch()
            allocator.valloc(1024 * 40)
            bat()
            allocator.valloc(1024 * 60)


        def bat():
            allocator.valloc(1024 * 50)


        def test():
            fruit.switch()
            assert fruit.dead
            animal.switch()
            assert animal.dead
            allocator.valloc(1024 * 70)


        allocator = MemoryAllocator()
        output = "{output}"

        with Tracker(output):
            import greenlet

            fruit = greenlet.greenlet(apple)
            animal = greenlet.greenlet(ant)
            test()
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-Xdev", "-c", subprocess_code], timeout=5)

    # THEN
    reader = FileReader(output)
    records = list(reader.get_allocation_records())
    vallocs = [
        record
        for record in filter_relevant_allocations(records)
        if record.allocator == AllocatorType.VALLOC
    ]

    def stack(alloc):
        return [frame[0] for frame in alloc.stack_trace()]

    assert stack(vallocs[0]) == ["valloc", "banana", "apple"]
    assert vallocs[0].size == 10 * 1024

    assert stack(vallocs[1]) == ["valloc", "ant"]
    assert vallocs[1].size == 20 * 1024

    assert stack(vallocs[2]) == ["valloc", "banana", "apple"]
    assert vallocs[2].size == 30 * 1024

    assert stack(vallocs[3]) == ["valloc", "ant"]
    assert vallocs[3].size == 40 * 1024

    assert stack(vallocs[4]) == ["valloc", "bat", "ant"]
    assert vallocs[4].size == 50 * 1024

    assert stack(vallocs[5]) == ["valloc", "ant"]
    assert vallocs[5].size == 60 * 1024

    assert stack(vallocs[6]) == ["valloc", "test", "<module>"]
    assert vallocs[6].size == 70 * 1024

    # 0 and 2 are fruit, 1 and 3 and 4 and 5 are animal, 6 is main.
    assert vallocs[0].tid != vallocs[1].tid != vallocs[6].tid
    assert vallocs[0].tid == vallocs[2].tid
    assert vallocs[1].tid == vallocs[3].tid == vallocs[4].tid == vallocs[5].tid


def test_greenlets_in_thread_started_during_tracking(tmpdir):
    """Verify that greenlets get their own thread IDs in new threads."""
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    subprocess_code = textwrap.dedent(
        f"""
        import threading

        import greenlet

        from memray import Tracker
        from memray._test import MemoryAllocator


        def apple():
            allocator.valloc(1024 * 10)
            animal.switch()
            allocator.valloc(1024 * 30)


        def ant():
            allocator.valloc(1024 * 20)
            fruit.switch()


        def worker():
            global fruit, animal
            fruit = greenlet.greenlet(apple)
            animal = greenlet.greenlet(ant)
            fruit.switch()
            assert fruit.dead
            allocator.valloc(1024 * 40)
            animal.switch()
            assert animal.dead


        allocator = MemoryAllocator()
        output = "{output}"

        with Tracker(output):
            thread = threading.Thread(target=worker)
            thread.start()
            thread.join()
            allocator.valloc(1024 * 50)
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-Xdev", "-c", subprocess_code], timeout=5)

    # THEN
    reader = FileReader(output)
    records = list(reader.get_allocation_records())
    vallocs = [
        record
        for record in filter_relevant_allocations(records)
        if record.allocator == AllocatorType.VALLOC
    ]

    def stack(alloc):
        return [frame[0] for frame in alloc.stack_trace()]

    assert [valloc.size // 1024 for valloc in vallocs] == [10, 20, 30, 40, 50]
    assert stack(vallocs[0]) == ["valloc", "apple"]
    assert stack(vallocs[1]) == ["valloc", "ant"]
    assert stack(vallocs[2]) == ["valloc", "apple"]
    assert stack(vallocs[3])[:2] == ["valloc", "worker"]
    assert stack(vallocs[4]) == ["valloc", "<module>"]

    # 0 and 2 are fruit, 1 is animal, 3 is the worker thread's main greenlet,
    # and 4 is the main thread.
    assert vallocs[0].tid == vallocs[2].tid
    tids = {vallocs[0].tid, vallocs[1].tid, vallocs[3].tid, vallocs[4].tid}
    assert len(tids) == 4


@pytest.mark.parametrize("import_before_tracking", [True, False])
def test_greenlets_in_thread_started_before_tracking(tmpdir, import_before_tracking):
    """Verify that greenlets get their own thread IDs in existing threads."""
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    early_import = "import greenlet" if import_before_tracking else ""
    subprocess_code = textwrap.dedent(
        f"""
        import threading

        {early_import}

        from memray import Tracker
        from memray._test import MemoryAllocator


        def apple():
            allocator.valloc(1024 * 10)


        def worker():
            start.wait()
            import greenlet

            fruit = greenlet.greenlet(apple)
            fruit.switch()
            assert fruit.dead
            allocator.valloc(1024 * 20)


        allocator = MemoryAllocator()
        output = "{output}"
        start = threading.Event()
        thread = threading.Thread(target=worker)
        thread.start()

        with Tracker(output):
            import greenlet

            start.set()
            thread.join()
            allocator.valloc(1024 * 30)
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-Xdev", "-c", subprocess_code], timeout=5)

    # THEN
    reader = FileReader(output)
    records = list(reader.get_allocation_records())
    vallocs = [
        record
        for record in filter_relevant_allocations(records)
        if record.allocator == AllocatorType.VALLOC
    ]

    def stack(alloc):
        return [frame[0] for frame in alloc.stack_trace()]

    assert [valloc.size // 1024 for valloc in vallocs] == [10, 20, 30]
    assert stack(vallocs[0]) == ["valloc", "apple"]
    assert stack(vallocs[1])[:2] == ["valloc", "worker"]
    assert stack(vallocs[2]) == ["valloc", "<module>"]

    # 0 is fruit, 1 is the worker thread's main greenlet, 2 is the main thread.
    assert len({valloc.tid for valloc in vallocs}) == 3


def test_stacks_with_unobserved_greenlet_switches(tmpdir):
    """Verify that stacks stay correct when our trace function is removed."""
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    subprocess_code = textwrap.dedent(
        f"""
        import greenlet

        from memray import Tracker
        from memray._test import MemoryAllocator


        def apple():
            banana()


        def banana():
            allocator.valloc(1024 * 10)
            animal.switch()
            allocator.valloc(1024 * 30)


        def ant():
            allocator.valloc(1024 * 20)
            fruit.switch()
            allocator.valloc(1024 * 40)


        def test():
            fruit.switch()
            assert fruit.dead
            animal.switch()
            assert animal.dead
            allocator.valloc(1024 * 50)


        allocator = MemoryAllocator()
        output = "{output}"

        with Tracker(output):
            greenlet.settrace(None)
            fruit = greenlet.greenlet(apple)
            animal = greenlet.greenlet(ant)
            test()
        """
    )

    # WHEN
    subprocess.run([sys.executable, "-Xdev", "-c", subprocess_code], timeout=5)

    # THEN
    reader = FileReader(output)
    records = list(reader.get_allocation_records())
    vallocs = [
        record
        for record in filter_relevant_allocations(records)
        if record.allocator == AllocatorType.VALLOC
    ]

    def stack(alloc):
        return [frame[0] for frame in alloc.stack_trace()]

    assert [valloc.size // 1024 for valloc in vallocs] == [10, 20, 30, 40, 50]
    assert stack(vallocs[0]) == ["valloc", "banana", "apple"]
    assert stack(vallocs[1]) == ["valloc", "ant"]
    assert stack(vallocs[2]) == ["valloc", "banana", "apple"]
    assert stack(vallocs[3]) == ["valloc", "ant"]
    assert stack(vallocs[4]) == ["valloc", "test", "<module>"]

    # Without our trace function, every greenlet shares the thread's TID.
    assert len({valloc.tid for valloc in vallocs}) == 1


def test_uninstall_profile_in_greenlet(tmpdir):
    """Verify that memray handles profile function changes in greenlets correctly."""
    # GIVEN
    output = Path(tmpdir) / "test.bin"
    subprocess_code = textwrap.dedent(
        f"""
        import greenlet
        import sys

        from memray import Tracker
        from memray._test import MemoryAllocator

        def foo():
            bar()
            allocator.valloc(1024 * 10)

        def bar():
            baz()

        def baz():
            sys.setprofile(None)
            other.switch()

        def test():
            allocator.valloc(1024 * 70)
            main_greenlet.switch()


        allocator = MemoryAllocator()
        output = "{output}"

        with Tracker(output):
            main_greenlet = greenlet.getcurrent()
            other = greenlet.greenlet(test)
            foo()

        """
    )

    # WHEN
    subprocess.run([sys.executable, "-Xdev", "-c", subprocess_code], timeout=5)

    # THEN
    reader = FileReader(output)
    records = list(reader.get_allocation_records())
    vallocs = [
        record
        for record in filter_relevant_allocations(records)
        if record.allocator == AllocatorType.VALLOC
    ]

    def stack(alloc):
        return [frame[0] for frame in alloc.stack_trace()]

    # Removing the user profile function does not disable stack capture.
    assert len(vallocs) == 2

    assert stack(vallocs[0]) == ["valloc", "test"]
    assert vallocs[0].size == 70 * 1024

    assert stack(vallocs[1]) == ["valloc", "foo", "<module>"]
    assert vallocs[1].size == 10 * 1024

    # Verify thread IDs
    child_tid = vallocs[0].tid
    main_tid = vallocs[1].tid
    assert child_tid != main_tid
