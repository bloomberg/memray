#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <sstream>

#include <arpa/inet.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#include <utility>

#include "exceptions.h"
#include "logging.h"
#include "lz4_stream.h"
#include "sink.h"

namespace memray::io {

using namespace memray::exception;

namespace {  // unnamed

#ifdef __APPLE__
static int
posix_fallocate(int fd, off_t offset, off_t len)
{
    fstore_t store = {F_ALLOCATEALL, F_PEOFPOSMODE, 0, len, 0};
    int res = ::fcntl(fd, F_PREALLOCATE, &store);
    if (res != 0) {
        return errno;
    }
    do {
        res = ::ftruncate(fd, offset + len);
    } while (res != 0 && errno == EINTR);
    if (res != 0) {
        return errno;
    }
    return 0;
}
#endif

std::string
removeSuffix(const std::string& s, const std::string& suffix)
{
    if (s.size() < suffix.size()) {
        return s;  // Too short to end with suffix.
    }

    if (0 != s.compare(s.size() - suffix.size(), std::string::npos, suffix)) {
        return s;  // Long enough, but doesn't end with suffix.
    }

    return s.substr(0, s.size() - suffix.size());
}

bool
setNonBlocking(int fd, bool nonblocking)
{
    int flags = ::fcntl(fd, F_GETFL);
    if (flags == -1) {
        return false;
    }
    flags = nonblocking ? (flags | O_NONBLOCK) : (flags & ~O_NONBLOCK);
    return ::fcntl(fd, F_SETFL, flags) != -1;
}

std::string
parentDirectory(const std::string& path)
{
    size_t pos = path.find_last_of('/');
    if (pos == std::string::npos) {
        return ".";
    }
    if (pos == 0) {
        return "/";
    }
    return path.substr(0, pos);
}

void
compressFile(const std::string& filename) noexcept
{
    std::string tmp_dir = parentDirectory(filename) + "/memray-XXXXXX";
    if (nullptr == ::mkdtemp(tmp_dir.data())) {
        std::perror("Failed to create a temporary directory to compress into");
        return;
    }

    std::string tmp_filename = tmp_dir + "/out.lz4";
    std::ifstream in_file(filename);
    std::ofstream out_file(tmp_filename);
    bool success = true;
    constexpr size_t bufsize = 4 * 1024;

    // lz4_stream is using exceptions rather than failbit/badbit
    try {
        lz4_stream::ostream lz4_stream(out_file);
        std::vector<char> buf(bufsize);
        while (in_file) {
            in_file.read(&buf[0], buf.size());
            lz4_stream.write(&buf[0], in_file.gcount());
        }
    } catch (...) {
        success = false;
    }

    out_file.close();
    if (!in_file.eof() || !out_file) {
        success = false;
    }

    if (!success) {
        std::cerr << "Failed to compress input file" << std::endl;
    } else {
        mode_t mode = 0644;
        struct stat statbuf;
        if (0 == ::stat(filename.c_str(), &statbuf)) {
            mode = statbuf.st_mode & 0777;
        }

        if (0 != ::chmod(tmp_filename.c_str(), mode)) {
            std::perror("Failed to set the compressed file's permissions");
        } else if (0 != std::rename(tmp_filename.c_str(), filename.c_str())) {
            std::perror("Failed to rename the compressed file to the orignal filename");
        }
    }

    ::unlink(tmp_filename.c_str());
    ::rmdir(tmp_dir.c_str());
}

}  // unnamed namespace

bool
FileSink::writeAll(const char* data, size_t length)
{
    // If the file isn't big enough for all this data, grow it.
    size_t maxWritableWithoutGrowing = bytesBeyondBufferNeedle();
    if (maxWritableWithoutGrowing < length) {
        if (!grow(length - maxWritableWithoutGrowing)) {
            return false;
        }
        assert(bytesBeyondBufferNeedle() >= length);
    }

    while (length) {
        if (d_bufferNeedle == d_bufferEnd) {
            // We've reached the end of our window. Slide it forward.
            if (!seek(d_bufferOffset + (d_bufferEnd - d_buffer), SEEK_SET)) {
                return false;
            }
        }

        size_t available = d_bufferEnd - d_bufferNeedle;
        size_t toCopy = std::min(available, length);
        memcpy(d_bufferNeedle, data, toCopy);
        d_bufferNeedle += toCopy;
        data += toCopy;
        length -= toCopy;
        d_maxWrittenPos = std::max(d_maxWrittenPos, d_bufferOffset + (d_bufferNeedle - d_buffer));
    }
    return true;
}

FileSink::FileSink(const std::string& file_name, bool overwrite, bool compress)
: d_filename(file_name)
, d_fileNameStem(removeSuffix(file_name, "." + std::to_string(::getpid())))
, d_compress(compress)
{
    int flags = O_CREAT | O_RDWR | O_TRUNC | O_CLOEXEC;
    if (!overwrite) {
        flags |= O_EXCL;
    }
    do {
        d_fd = ::open(file_name.c_str(), flags, 0644);
    } while (d_fd < 0 && errno == EINTR);
    if (d_fd < 0) {
        if (errno == EEXIST) {
            throw IoError{
                    "Output file " + file_name
                    + " already exists. Memray can overwrite it with the"
                      " --force CLI argument or the overwrite=True API argument."};
        }
        throw IoError{"Could not create output file " + file_name + ": " + std::string(strerror(errno))};
    }
}

bool
FileSink::seek(off_t offset, int whence)
{
    // Don't allow seeking relative to the current offset. We move the offset
    // when we grow the file, and don't move it when we write, so users can't
    // possibly know what the offset is.
    if (whence != SEEK_SET && whence != SEEK_END) {
        errno = EINVAL;
        return false;
    }

    // Convert offset to an absolute position, if it isn't already
    if (whence != SEEK_SET) {
        offset = lseek(d_fd, offset, whence);
    }

    if (offset < 0) {
        errno = EINVAL;
        return false;
    }

    // Free our existing buffer, if any
    if (d_buffer && 0 != munmap(d_buffer, BUFFER_SIZE)) {
        return false;
    }

    // Note: It is OK to map beyond the end of the file,
    //       though not to write beyond the end.
    d_buffer = static_cast<char*>(mmap(d_buffer, BUFFER_SIZE, PROT_WRITE, MAP_SHARED, d_fd, offset));
    if (d_buffer == MAP_FAILED) {
        std::ostringstream msg;
        msg << "Failed to mmap " << BUFFER_SIZE << " bytes of output file " << d_filename
            << " at offset " << offset << ": " << strerror(errno);
        if (offset == 0) {
            msg << ". The destination filesystem may not support shared writable mmap;"
                   " try writing the capture file to a different location (e.g. /tmp)"
                   " or run memray with the --buffered-file-io argument if you can't.";
        }
        LOG(ERROR) << msg.str();
        d_buffer = nullptr;
        return false;
    }
    d_bufferNeedle = d_buffer;
    d_bufferOffset = offset;

    size_t bytesRemaining = d_fileSize - offset;
    d_bufferEnd = d_buffer + std::min(bytesRemaining, BUFFER_SIZE);

    return true;
}

bool
FileSink::grow(size_t needed)
{
    // Grow to some multiple of maxSurplus, overallocating by up to maxSurplus.
    // The maximum surplus is 4KiB until we reach 4MiB, then 4MiB afterwards.
    const size_t fourKiB = 4 * 1024;
    const size_t fourMiB = 4 * 1024 * 1024;
    size_t newSize = d_fileSize + needed;
    const size_t maxSurplus = (newSize < fourMiB) ? fourKiB : fourMiB;
    newSize = (newSize / maxSurplus + 1) * maxSurplus;

    // Ensure we're ending on a page boundary.
    static size_t pageSize = sysconf(_SC_PAGESIZE);
    newSize = (newSize + pageSize - 1) / pageSize * pageSize;

    if (newSize < d_fileSize) {
        LOG(ERROR) << "Integer overflow while growing output file.";
        return false;
    }

    off_t delta = newSize - d_fileSize;
    int rc;
    do {
        // posix_fallocate returns an error number instead of setting errno
        rc = posix_fallocate(d_fd, d_fileSize, delta);
    } while (rc == EINTR);

    if (rc != 0) {
        std::ostringstream msg;
        msg << "Failed to grow output file " << d_filename << " by " << delta
            << " bytes: " << strerror(rc);
#ifdef __APPLE__
        const char what[] = "F_PREALLOCATE";
#else
        const char what[] = "posix_fallocate";
#endif
        if (d_fileSize == 0) {
            msg << ". The destination filesystem may not support " << what
                << "; try writing the capture file to a different location (e.g. /tmp)"
                   " or run memray with the --buffered-file-io argument if you can't.";
        }
        LOG(ERROR) << msg.str();
        errno = rc;
        return false;
    }

    d_fileSize = newSize;
    assert(static_cast<off_t>(d_fileSize) == lseek(d_fd, 0, SEEK_END));

    return true;
}

size_t
FileSink::bytesBeyondBufferNeedle()
{
    size_t bytesBeyondBuffer = d_fileSize - d_bufferOffset;
    size_t positionWithinBuffer = d_bufferNeedle - d_buffer;
    return bytesBeyondBuffer - positionWithinBuffer;
}

std::unique_ptr<Sink>
FileSink::cloneInChildProcess()
{
    std::string file_name = d_fileNameStem + "." + std::to_string(::getpid());
    return std::make_unique<FileSink>(file_name, true, d_compress);
}

void
FileSink::compress() noexcept
{
    compressFile(d_filename);
}

FileSink::~FileSink()
{
    if (d_buffer) {
        if (0 != munmap(d_buffer, BUFFER_SIZE)) {
            LOG(ERROR) << "Failed to unmap output file: " << strerror(errno);
        }

        int rc;
        do {
            rc = ::ftruncate(d_fd, d_maxWrittenPos);
        } while (rc < 0 && errno == EINTR);
        if (rc < 0) {
            LOG(WARNING) << "Failed to truncate output file (reading it will be slower): "
                         << strerror(errno);
        }

        d_buffer = d_bufferNeedle = d_bufferEnd = nullptr;
    }
    if (d_fd != -1) {
        ::close(d_fd);
    }

    if (d_compress) {
        compress();
    }
}

BufferedSink::BufferedSink(size_t bufferSize)
: BUFFER_SIZE(bufferSize)
, d_buffer(new char[BUFFER_SIZE])
, d_bufferNeedle(d_buffer.get())
{
}

size_t
BufferedSink::freeSpaceInBuffer()
{
    return BUFFER_SIZE - (d_bufferNeedle - d_buffer.get());
}

bool
BufferedSink::writeAll(const char* data, size_t length)
{
    while (freeSpaceInBuffer() < length) {
        size_t toWrite = freeSpaceInBuffer();
        memcpy(d_bufferNeedle, data, toWrite);
        d_bufferNeedle += toWrite;
        data += toWrite;
        length -= toWrite;
        if (!flush()) {
            return false;
        }
    }

    memcpy(d_bufferNeedle, data, length);
    d_bufferNeedle += length;
    return true;
}

bool
BufferedSink::flush()
{
    const char* data = d_buffer.get();
    size_t length = d_bufferNeedle - data;

    d_bufferNeedle = d_buffer.get();

    return writeBufferedData(data, length);
}

SocketSink::SocketSink(std::string host, uint16_t port)
: BufferedSink(PIPE_BUF)
, d_host(std::move(host))
, d_port(port)
{
    open();
}

bool
SocketSink::writeBufferedData(const char* data, size_t length)
{
    while (length) {
        ssize_t ret = ::send(d_socket_fd, data, length, 0);
        if (ret < 0 && errno != EINTR) {
            return false;
        } else if (ret >= 0) {
            data += ret;
            length -= ret;
        }
    }
    return true;
}

bool
SocketSink::seek(__attribute__((unused)) off_t offset, __attribute__((unused)) int whence)
{
    return false;
}

std::unique_ptr<Sink>
SocketSink::cloneInChildProcess()
{
    // We can't clone ourselves. We can't start a new TCP stream and block
    // waiting for a client, and we can't create a new sink that shares the
    // same socket because the client would see writes from all processes
    // interleaved.
    return {};
}

SocketSink::~SocketSink()
{
    if (d_socket_open) {
        flush();
        ::close(d_socket_fd);
        d_socket_open = false;
    }
}

void
SocketSink::open()
{
    int sockfd;
    struct sockaddr_storage their_addr;
    socklen_t sin_size;
    int yes = 1;

    sockaddr_in si;
    si.sin_family = AF_INET;
    si.sin_addr.s_addr = ::inet_addr(d_host.c_str());
    si.sin_port = htons(d_port);

    if ((sockfd = socket(PF_INET, SOCK_STREAM, 0)) == -1) {
        LOG(ERROR) << "Encountered error in 'socket' call: " << strerror(errno);
        throw IoError{"Failed to open socket"};
    }

    if (setsockopt(sockfd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(int)) == -1) {
        ::close(sockfd);
        LOG(ERROR) << "Encountered error in 'setsockopt' call: " << strerror(errno);
        throw IoError{"Failed to set socket options"};
    }

    if (bind(sockfd, (sockaddr*)&si, sizeof si) == -1) {
        ::close(sockfd);
        LOG(WARNING) << "Encountered error in 'bind' call: " << strerror(errno);
        throw IoError{"Failed to bind to host and port"};
    }

    if (listen(sockfd, 1) == -1) {
        std::string reason = strerror(errno);
        ::close(sockfd);
        LOG(ERROR) << "Encountered error in 'listen' call: " << reason;
        throw IoError{"Failed to listen on socket: " + reason};
    }

    // Close a TOCTOU: if a client disconnects after poll() sees it but before
    // we call accept(), a blocking accept() would hang awaiting a new client.
    if (!setNonBlocking(sockfd, true)) {
        std::string reason = strerror(errno);
        ::close(sockfd);
        LOG(ERROR) << "Encountered error in 'fcntl' call: " << reason;
        throw IoError{"Failed to configure socket: " + reason};
    }

    // Note: tests use this message as a sentinel for synchronization.
    LOG(DEBUG) << "Waiting for connections";

    // Note: looping with a timeout prevents us from missing delivered signals.
    constexpr int signal_check_interval_ms = 100;
    while (true) {
        struct pollfd pfd = {sockfd, POLLIN, 0};
        int ready;
        int poll_errno;
        Py_BEGIN_ALLOW_THREADS;
        ready = ::poll(&pfd, 1, signal_check_interval_ms);
        poll_errno = errno;
        Py_END_ALLOW_THREADS;

        if (ready == -1 && poll_errno != EINTR && poll_errno != EAGAIN) {
            ::close(sockfd);
            LOG(ERROR) << "Encountered error in 'poll' call: " << strerror(poll_errno);
            throw IoError{strerror(poll_errno)};
        }

        if (PyErr_CheckSignals() < 0) {
            // Leave the exception set for our caller to raise.
            ::close(sockfd);
            return;
        }

        if (ready <= 0) {
            continue;
        }

        sin_size = sizeof their_addr;
        d_socket_fd = ::accept(sockfd, (struct sockaddr*)&their_addr, &sin_size);
        if (d_socket_fd != -1) {
            break;
        }
        if (errno != EINTR && errno != EAGAIN && errno != EWOULDBLOCK && errno != ECONNABORTED) {
            std::string reason = strerror(errno);
            ::close(sockfd);
            LOG(ERROR) << "Encountered error in 'accept' call: " << reason;
            throw IoError{reason};
        }
    }
    ::close(sockfd);

    // On macOS the accepted socket inherits O_NONBLOCK, on Linux it doesn't.
    if (!setNonBlocking(d_socket_fd, false)) {
        std::string reason = strerror(errno);
        ::close(d_socket_fd);
        d_socket_fd = -1;
        LOG(ERROR) << "Encountered error in 'fcntl' call: " << reason;
        throw IoError{"Failed to configure socket: " + reason};
    }

    d_socket_open = true;
}

BufferedFileSink::BufferedFileSink(const std::string& file_name, bool overwrite, bool compress)
: BufferedSink(FILE_BUFFER_SIZE)
, d_filename(file_name)
, d_fileNameStem(removeSuffix(file_name, "." + std::to_string(::getpid())))
, d_compress(compress)
{
    int flags = O_CREAT | O_RDWR | O_TRUNC | O_CLOEXEC;
    if (!overwrite) {
        flags |= O_EXCL;
    }
    do {
        d_fd = ::open(file_name.c_str(), flags, 0644);
    } while (d_fd < 0 && errno == EINTR);
    if (d_fd < 0) {
        if (errno == EEXIST) {
            throw IoError{
                    "Output file " + file_name
                    + " already exists. Memray can overwrite it with the"
                      " --force CLI argument or the overwrite=True API argument."};
        }
        throw IoError{"Could not create output file " + file_name + ": " + std::string(strerror(errno))};
    }
}

bool
BufferedFileSink::writeBufferedData(const char* data, size_t length)
{
    while (length) {
        ssize_t ret = ::write(d_fd, data, length);
        if (ret < 0 && errno != EINTR) {
            return false;
        } else if (ret >= 0) {
            data += ret;
            length -= ret;
        }
    }
    return true;
}

bool
BufferedFileSink::seek(off_t offset, int whence)
{
    if (whence != SEEK_SET && whence != SEEK_END) {
        errno = EINVAL;
        return false;
    }

    // Any buffered data belongs at the current file offset; drain it before we
    // move the offset out from under it.
    if (!flush()) {
        return false;
    }

    return ::lseek(d_fd, offset, whence) >= 0;
}

std::unique_ptr<Sink>
BufferedFileSink::cloneInChildProcess()
{
    std::string file_name = d_fileNameStem + "." + std::to_string(::getpid());
    return std::make_unique<BufferedFileSink>(file_name, true, d_compress);
}

BufferedFileSink::~BufferedFileSink()
{
    if (d_fd != -1) {
        flush();
        ::close(d_fd);
    }

    if (d_compress) {
        compressFile(d_filename);
    }
}

NullSink::~NullSink()
{
}

bool
NullSink::writeAll(const char*, size_t)
{
    return true;
}

bool
NullSink::seek(off_t, int)
{
    return true;
}

std::unique_ptr<Sink>
NullSink::cloneInChildProcess()
{
    return std::make_unique<NullSink>();
}

}  // namespace memray::io
