#pragma once

#include "Configuration.hpp"
#include "Reconnect.hpp"
#include "VoiceGain.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <string_view>
#include <vector>

#include <sysmodule/sysmodule.h>
#include <net/net.h>
#include <netinet/in.h>

namespace OpenMWPS3::Real
{
    using Bytes = std::vector<std::uint8_t>;
    using Clock = std::chrono::steady_clock;

    // PS3 is big endian. Construct inet bytes explicitly to avoid the SDK's socket-descriptor wrapper.
    inline bool endpoint(const std::string& host, sockaddr_in& address)
    {
        unsigned octets[4], port = 4765;
        int end = 0;
        if (std::sscanf(host.c_str(), "%3u.%3u.%3u.%3u%n", &octets[0], &octets[1], &octets[2], &octets[3], &end) != 4)
            return false;
        if (host.find_first_not_of("0123456789.:") != std::string::npos) return false;
        if (size_t(end) < host.size())
        {
            int finish = 0;
            if (std::sscanf(host.c_str() + end, ":%5u%n", &port, &finish) != 1 ||
                size_t(end + finish) != host.size() || port == 0 || port > 65535) return false;
        }
        address = {};
        address.sin_len = sizeof(address);
        address.sin_family = AF_INET;
        address.sin_port = static_cast<std::uint16_t>(port);
        for (unsigned i = 0; i < 4; ++i)
        {
            if (octets[i] > 255) return false;
            reinterpret_cast<std::uint8_t*>(&address.sin_addr)[i] = static_cast<std::uint8_t>(octets[i]);
        }
        return true;
    }

    inline bool validKey(const std::string& key)
    {
        return !key.empty() && key.size() <= 32 && key.find_first_not_of("0123456789") == std::string::npos;
    }

    inline int parseDisposition(std::string_view value)
    {
        const auto first = value.find_first_not_of(" \t\r\n");
        if (first == std::string_view::npos) return -1;
        value = value.substr(first, value.find_last_not_of(" \t\r\n") - first + 1);
        if (value.size() > 3 || value.find_first_not_of("0123456789") != std::string_view::npos) return -1;
        int score = 0;
        for (const char c : value) score = score * 10 + c - '0';
        return score <= 100 ? score : -1;
    }

    class Http
    {
        int fd = -1;
        Bytes requestBody, response;
        std::string head;
        std::size_t sent = 0, maxBytes = 0;
        Clock::time_point deadline;
        bool connecting = false, parsed = false;
        // Main-thread dialogue and lifecycle requests can overlap on the same network library.
        inline static unsigned openSockets = 0;
        inline static bool initializedNetwork = false;
        int timeoutSeconds = 120;
        sockaddr_in address{};
        ReconnectDelay retry;
        unsigned busyRetries = 0;
        bool replayOnDisconnect = false;
        std::size_t contentLength = 0;
        static constexpr std::size_t HeaderLimit = 4096;

        void closeSocket()
        {
            if (fd >= 0)
            {
                netClose(fd);
                fd = -1;
                --openSockets;
            }
            // v4.46: keep libnet initialized once PSReal has used it. netInitialize allocates a 128 KB pool on
            // every call; tearing it down after each request made every companion poll ask a fragmented heap
            // for 128 KB again (console pull 20261202-223051Z: failed twice before the book crash).
        }

        void finish(int code)
        {
            closeSocket();
            retry = {};
            Bytes{}.swap(requestBody);
            if (code < 0) Bytes{}.swap(response);
            status = code;
        }

        void disconnected(int code)
        {
            if (!replayOnDisconnect) { finish(code); return; }
            closeSocket();
            Bytes{}.swap(response);
            retry.failed(Clock::now());
            status = 0;
        }

        void openSocket()
        {
            sent = 0;
            parsed = false;
            disposition = -1;
            action.clear();
            clientTag.clear();
            httpStatus = 0;
            // Do not tear down networking initialized by TES3MP.
            if (sysModuleIsLoaded(SYSMODULE_NET) == 0) fd = netSocket(AF_INET, SOCK_STREAM, 0);
            if (fd < 0)
            {
                if (openSockets || netInitialize() != 0) { disconnected(-1); return; }
                initializedNetwork = true;
                fd = netSocket(AF_INET, SOCK_STREAM, 0);
                if (fd < 0) { disconnected(-1); return; }
            }
            ++openSockets;
            const int yes = 1;
            if (netSetSockOpt(fd, SOL_SOCKET, SO_NBIO, &yes, sizeof(yes)) < 0) { disconnected(-1); return; }
            deadline = Clock::now() + std::chrono::seconds(5);
            const int result = netConnect(fd, reinterpret_cast<sockaddr*>(&address), sizeof(address));
            if (result < 0 && net_errno != NET_EINPROGRESS && net_errno != NET_EWOULDBLOCK) { disconnected(-1); return; }
            connecting = true;
        }

        bool parseHead()
        {
            constexpr char marker[] = "\r\n\r\n";
            auto boundary = std::search(response.begin(), response.end(), marker, marker + 4);
            if (boundary == response.end()) return response.size() <= HeaderLimit;
            if (size_t(boundary - response.begin()) > HeaderLimit) return false;
            std::string headers(response.begin(), boundary);
            if (std::sscanf(headers.c_str(), "HTTP/1.%*d %d", &httpStatus) != 1) return false;
            for (auto& ch : headers) if (ch >= 'A' && ch <= 'Z') ch += 'a' - 'A';
            constexpr std::string_view clientKey = "\r\nx-psreal-client:";
            if (const auto pos = headers.find(clientKey); pos != std::string::npos)
            {
                const auto start = headers.find_first_not_of(" \t", pos + clientKey.size());
                if (start != std::string::npos)
                {
                    const auto tag = std::string_view(headers).substr(start, headers.find('\r', start) - start);
                    if (validClientTag(tag)) clientTag.assign(tag);
                }
            }
            // Only an explicitly temporary service error is eligible for transport replay.
            if (httpStatus == 503 && replayOnDisconnect && headers.find("\r\nretry-after:") != std::string::npos)
            { disconnected(-1); return true; }
            if (httpStatus == 429 && replayOnDisconnect && busyRetries < 6)
            { ++busyRetries; disconnected(-1); return true; }
            // A JSON error can be larger than the 16-byte score limit. Keep its actual HTTP status.
            if (httpStatus >= 400) { finish(httpStatus); return true; }
            const std::string_view scoreKey = "\r\nx-psreal-disposition:";
            if (const auto at = headers.find(scoreKey); at != std::string::npos)
            {
                const auto offset = at + scoreKey.size();
                disposition = parseDisposition(std::string_view(headers).substr(offset, headers.find('\r', offset) - offset));
            }
            constexpr std::string_view actionKey = "\r\nx-psreal-action:";
            if (const auto at = headers.find(actionKey); at != std::string::npos)
            {
                const auto offset = at + actionKey.size();
                const auto value = std::string_view(headers).substr(offset, headers.find('\r', offset) - offset);
                const auto first = value.find_first_not_of(" \t");
                if (first != std::string_view::npos && value.size() <= 324) action.assign(value.substr(first));
            }
            const auto key = headers.find("\r\ncontent-length:");
            if (key == std::string::npos) return false;
            const auto start = headers.find_first_not_of(" \t", key + 17);
            if (start == std::string::npos || headers[start] < '0' || headers[start] > '9') return false;
            char* stop = nullptr;
            auto length = std::strtoul(headers.c_str() + start, &stop, 10);
            if ((*stop != 0 && *stop != '\r') || length > maxBytes) return false;
            contentLength = length;
            response.erase(response.begin(), boundary + 4);
            response.reserve(contentLength);
            parsed = true;
            return true;
        }

    public:
        // v4.45: an allocation that fails while building a request or receiving a reply ends that request with
        // this status instead of an exception on the main thread. It is not a connection failure.
        static constexpr int OutOfMemory = -3;
        std::string action;
        std::string clientTag;
        int status = -1, httpStatus = 0, disposition = -1;
        void cancel() { finish(-1); Bytes{}.swap(response); }
        bool reconnecting() const { return retry.seconds != 0; }
        bool waitingForSlot() const { return reconnecting() && busyRetries != 0; }
        Bytes take() { return std::move(response); }

        void start(const Configuration& cfg, const std::string& path, const char* type, Bytes body, std::size_t limit, int timeout = 120)
        {
            cancel();
            busyRetries = 0;
            disposition = -1;
            action.clear();
            timeoutSeconds = timeout;
            if (!endpoint(cfg.host, address) || !validKey(cfg.key)) return;
            replayOnDisconnect = canReplayRequest(path);
            try
            {
                head = std::string(type ? "POST " : "GET ") + path + " HTTP/1.0\r\nHost: " + cfg.host
                     + "\r\nX-PSReal-Key: " + cfg.key + "\r\nConnection: close\r\nAccept: "
                     + (path.rfind("/v1/audio/", 0) == 0 ? "audio/wav" : "text/plain") + "\r\n";
                if (path != "/v1/status" && path != "/v1/lifecycle" && validClientTag(cfg.clientTag))
                    head += "X-PSReal-For-Client: " + cfg.clientTag + "\r\n";
                if (VoiceGain::has(VoiceGain::Even) && path.rfind("/v1/audio/", 0) == 0) head += "X-PSReal-Level: 1\r\n"; // v4.94
                if (type) head += "Content-Type: " + std::string(type) + "\r\nContent-Length: " + std::to_string(body.size()) + "\r\n";
                head += "\r\n";
            }
            catch (const std::bad_alloc&)
            {
                std::string().swap(head);
                finish(OutOfMemory);
                return;
            }
            requestBody = std::move(body);
            maxBytes = limit;
            status = 0;
            openSocket();
        }

        // One bounded write and read per visible UI frame. No worker can outlive a dialogue or target.
        void poll()
        {
            if (fd < 0)
            {
                if (status == 0 && reconnecting() && Clock::now() >= retry.next) openSocket();
                return;
            }
            if (Clock::now() >= deadline) { disconnected(-2); return; }
            if (connecting)
            {
                pollfd p{fd, POLLOUT, 0};
                const int ready = netPoll(&p, 1, 0);
                if (!ready) return;
                int error = 0; socklen_t size = sizeof(error);
                if (ready < 0 || !(p.revents & POLLOUT) || netGetSockOpt(fd, SOL_SOCKET, SO_ERROR, &error, &size) < 0 || error)
                { disconnected(-1); return; }
                connecting = false;
                deadline = Clock::now() + std::chrono::seconds(timeoutSeconds);
            }
            if (sent < head.size() + requestBody.size())
            {
                const bool header = sent < head.size();
                const auto* ptr = header ? reinterpret_cast<const std::uint8_t*>(head.data()) + sent
                                         : requestBody.data() + (sent - head.size());
                const auto left = (header ? head.size() : head.size() + requestBody.size()) - sent;
                const auto n = netSend(fd, ptr, std::min<std::size_t>(32768, left), MSG_DONTWAIT);
                if (n < 0 && net_errno == NET_EWOULDBLOCK) return;
                if (n <= 0) { disconnected(-1); return; }
                sent += n;
                return;
            }
            std::uint8_t block[8192];
            // Up to 32 KiB/frame keeps both the main thread and longer voice clips responsive.
            for (unsigned i = 0; i < 4; ++i)
            {
                const auto n = netRecv(fd, block, sizeof(block), MSG_DONTWAIT);
                if (n < 0 && net_errno == NET_EWOULDBLOCK) return;
                if (n <= 0) { disconnected(-1); return; }
                try
                {
                    response.insert(response.end(), block, block + n);
                    if (!parsed && !parseHead()) { finish(-1); return; }
                }
                catch (const std::bad_alloc&)
                {
                    finish(OutOfMemory);
                    return;
                }
                if (fd < 0) return;
                if (parsed && response.size() >= contentLength)
                {
                    finish(response.size() == contentLength ? httpStatus : -1);
                    return;
                }
            }
        }
    };
}
