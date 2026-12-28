#pragma once

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <new>
#include <vector>

namespace OpenMWPS3::Real::Voice
{
    using Wave = std::vector<std::uint8_t>;
    constexpr unsigned Rate = 16000;
    constexpr unsigned Header = 44;
    constexpr unsigned MaxInput = Rate * 16;
    constexpr unsigned MaxReply = Rate * 45;
    // v4.45: a recording is kept in half-second blocks (16 KB each), allocated as the player speaks and kept for
    // the conversation. Up to v4.44 every utterance reserved one 512,044-byte block on the microphone thread; on a
    // fragmented heap that reservation failed and the uncaught std::bad_alloc ended the game. Only the finished
    // utterance is copied into one buffer of its exact size (the upload body), and every allocation here is
    // allowed to fail: the utterance is dropped and the dialogue window says why.
    constexpr unsigned BlockSamples = Rate / 2;
    constexpr unsigned MaxBlocks = MaxInput / BlockSamples;

    inline void write32(std::uint8_t* p, std::uint32_t value)
    {
        for (unsigned i = 0; i < 4; ++i) p[i] = static_cast<std::uint8_t>(value >> (8*i));
    }

    inline std::uint32_t read32(const std::uint8_t* p)
    {
        return unsigned(p[0]) | unsigned(p[1]) << 8 | unsigned(p[2]) << 16 | unsigned(p[3]) << 24;
    }

    inline void writeHeader(Wave& wav)
    {
        static constexpr std::uint8_t header[Header] = {
            'R','I','F','F',0,0,0,0,'W','A','V','E','f','m','t',' ',16,0,0,0,
            1,0,1,0,0x80,0x3e,0,0,0,0x7d,0,0,2,0,16,0,'d','a','t','a',0,0,0,0
        };
        std::memcpy(wav.data(), header, Header);
        write32(wav.data()+4, static_cast<unsigned>(wav.size()-8));
        write32(wav.data()+40, static_cast<unsigned>(wav.size()-Header));
    }

    inline bool validReply(const Wave& wav)
    {
        if (wav.size() <= Header || wav.size() > Header + MaxReply * 2 || wav.size()%2) return false;
        const auto* p = wav.data();
        return !std::memcmp(p, "RIFF", 4) && read32(p+4) == wav.size()-8 && !std::memcmp(p+8, "WAVEfmt ", 8)
            && read32(p+16) == 16 && read32(p+20) == 0x00010001 && read32(p+24) == Rate
            && read32(p+28) == Rate*2 && read32(p+32) == 0x00100002 && !std::memcmp(p+36, "data", 4)
            && read32(p+40) == wav.size()-Header;
    }

    struct AudioState
    {
        std::mutex mutex;
        std::atomic<std::uint32_t> session{0};
        bool listening = true;
        // Downsample the 48 kHz stream in groups of three. Keep the most recent 100 ms
        // to recover the start of a word while the microphone's 25 ms gate responds.
        unsigned phase = 0;
        float sum = 0;
        std::array<std::int16_t, Rate/10> lead{};
        unsigned head = 0, count = 0, speechSamples = 0;
        bool gate = false, sealed = false;
        // The recording in progress: `recorded` samples in `blocks`.
        std::array<std::unique_ptr<std::int16_t[]>, MaxBlocks> blocks;
        unsigned recorded = 0;
        bool recording = false;
        Wave ready, reply;
        std::size_t offset = Header;
        unsigned repeat = 0;
        std::atomic<bool> playing{false};
        std::atomic<std::uint32_t> replySerial{0};
        bool playbackFailed = false;
        std::chrono::steady_clock::time_point lastAudioProgress{};
        unsigned tailFrames = 0;
        // Read by the dialogue window without the lock. The counters only grow, so a change means a new event.
        std::atomic<std::uint32_t> recordedSamples{0}; // length of the recording in progress (0: none)
        std::atomic<std::uint32_t> memoryFailures{0};  // utterances dropped for lack of memory
        std::atomic<std::uint32_t> tooShort{0};        // utterances dropped as shorter than 125 ms
        std::atomic<std::uint32_t> utterances{0};      // utterances completed
    };

    inline AudioState state;

    inline void releaseBlocks()
    {
        for (auto& block : state.blocks) block.reset();
    }

    inline void resetCapture()
    {
        state.recorded = 0;
        state.recording = false;
        state.recordedSamples.store(0, std::memory_order_relaxed);
        Wave().swap(state.ready);
        state.head = state.count = state.speechSamples = state.phase = 0;
        state.sum = 0;
        state.gate = state.sealed = false;
    }

    inline void setSession(std::uint32_t generation)
    {
        std::lock_guard<std::mutex> guard(state.mutex);
        if (state.session == generation) return;
        state.session.store(generation);
        resetCapture();
        state.listening = true;
        Wave().swap(state.reply);
        state.playing.store(false);
        state.playbackFailed = false;
        state.tailFrames = 0;
        if (!generation) releaseBlocks();
    }

    inline void setListening(bool enabled)
    {
        std::lock_guard<std::mutex> guard(state.mutex);
        if (state.listening == enabled) return;
        state.listening = enabled;
        resetCapture();
    }

    inline void appendSample(Wave& wav, std::int16_t value)
    {
        const auto bits = static_cast<std::uint16_t>(value);
        wav.push_back(static_cast<std::uint8_t>(bits));
        wav.push_back(static_cast<std::uint8_t>(bits >> 8));
    }

    // Lock held. False when there is no room or no memory for another block.
    inline bool storeSample(std::int16_t value)
    {
        const unsigned index = state.recorded / BlockSamples;
        if (index >= MaxBlocks) return false;
        auto& block = state.blocks[index];
        if (!block)
        {
            block.reset(new (std::nothrow) std::int16_t[BlockSamples]);
            if (!block) return false;
        }
        block[state.recorded % BlockSamples] = value;
        ++state.recorded;
        return true;
    }

    // Lock held. Drop the recording; no new one starts until the talk gate closes.
    inline void dropRecording()
    {
        state.recorded = 0;
        state.recording = false;
        state.sealed = true;
        state.recordedSamples.store(0, std::memory_order_relaxed);
    }

    // Lock held. Publish the recording as one WAV of its exact size. True when an utterance is ready.
    inline bool sealRecording()
    {
        bool published = false;
        if (state.speechSamples < Rate/8)
            state.tooShort.fetch_add(1, std::memory_order_relaxed);
        else
        {
            try
            {
                Wave wav(Header + std::size_t(state.recorded) * 2);
                auto* out = wav.data() + Header;
                for (unsigned i = 0; i < state.recorded; ++i)
                {
                    const auto bits = static_cast<std::uint16_t>(state.blocks[i / BlockSamples][i % BlockSamples]);
                    out[2*i] = static_cast<std::uint8_t>(bits);
                    out[2*i+1] = static_cast<std::uint8_t>(bits >> 8);
                }
                writeHeader(wav);
                state.ready.swap(wav);
                state.utterances.fetch_add(1, std::memory_order_relaxed);
                published = true;
            }
            catch (const std::bad_alloc&)
            {
                state.memoryFailures.fetch_add(1, std::memory_order_relaxed);
            }
        }
        state.recorded = 0;
        state.recording = false;
        state.recordedSamples.store(0, std::memory_order_relaxed);
        return published;
    }

    // One lock per libmic buffer. Only the microphone service constructs this object.
    class CaptureBlock
    {
        std::unique_lock<std::mutex> mLock{state.mutex, std::defer_lock};
        bool mActive = false;
    public:
        CaptureBlock()
        {
            if (!state.session.load()) return;
            mLock.lock();
            mActive = state.session.load() && state.listening && !state.playing.load() && state.ready.empty();
        }

        void put(float sample, bool gate)
        {
            if (!mActive) return;
            state.sum += sample;
            if (++state.phase != 3) return;
            const auto value = static_cast<std::int16_t>(std::clamp(state.sum / 3.f, -1.f, 1.f) * 32767.f);
            state.phase = 0;
            state.sum = 0;
            if (gate && !state.gate && !state.sealed)
            {
                state.recorded = 0;
                state.recording = true;
                state.speechSamples = 0;
                for (unsigned i=0; i<state.count && state.recording; ++i)
                    if (!storeSample(state.lead[(state.head + state.lead.size() - state.count + i) % state.lead.size()]))
                    {
                        state.memoryFailures.fetch_add(1, std::memory_order_relaxed);
                        dropRecording();
                    }
            }
            if (gate && state.recording)
            {
                if (storeSample(value))
                {
                    ++state.speechSamples;
                    state.recordedSamples.store(state.recorded, std::memory_order_relaxed);
                }
                else
                {
                    state.memoryFailures.fetch_add(1, std::memory_order_relaxed);
                    dropRecording();
                }
            }
            const bool full = state.recorded >= MaxInput;
            if (state.recording && ((state.gate && !gate) || full))
            {
                if (sealRecording()) mActive = false;
                state.sealed = full;
            }
            if (!gate) state.sealed = false;
            state.gate = gate;
            state.lead[state.head] = value;
            state.head = (state.head+1) % state.lead.size();
            state.count = std::min<unsigned>(state.count+1, state.lead.size());
        }
    };

    inline bool takeUtterance(std::uint32_t generation, Wave& wav)
    {
        std::lock_guard<std::mutex> guard(state.mutex);
        if (!generation || state.session != generation || state.ready.empty()) return false;
        wav = std::move(state.ready);
        Wave().swap(state.ready);
        return true;
    }

    inline bool isPlaying() { return state.playing.load(); }

    inline bool playReply(std::uint32_t generation, Wave wav)
    {
        if (!validReply(wav)) return false;
        std::lock_guard<std::mutex> guard(state.mutex);
        if (!generation || state.session != generation) return false;
        resetCapture();
        state.reply = std::move(wav);
        state.offset = Header;
        state.repeat = 0;
        // The mic's voice-activation gate stays open for 400 ms after sound stops.
        // Let that gate and the hardware port drain before accepting another utterance.
        state.tailFrames = 48000 / 2;
        ++state.replySerial;
        state.playbackFailed = false;
        state.lastAudioProgress = std::chrono::steady_clock::now();
        state.playing.store(true);
        return true;
    }

    inline void failPlaybackLocked()
    {
        Wave().swap(state.reply);
        state.playing.store(false);
        state.playbackFailed = true;
    }

    inline void failPlayback(std::uint32_t serial)
    {
        std::lock_guard<std::mutex> guard(state.mutex);
        if (isPlaying() && state.replySerial == serial) failPlaybackLocked();
    }

    // The dialogue polls this even before the port worker starts. Detect a missing
    // worker, a blocked port open, or a mixer that stops advancing its read index.
    inline bool takePlaybackFailure(std::uint32_t generation)
    {
        std::lock_guard<std::mutex> guard(state.mutex);
        if (!generation || state.session != generation) return false;
        if (isPlaying() && std::chrono::steady_clock::now() - state.lastAudioProgress > std::chrono::seconds(4))
            failPlaybackLocked();
        const bool failed = state.playbackFailed;
        state.playbackFailed = false;
        return failed;
    }

    inline void renderStereo(std::uint32_t serial, float* out, unsigned frames)
    {
        std::lock_guard<std::mutex> guard(state.mutex);
        if (!isPlaying() || state.replySerial != serial)
        {
            std::fill(out, out + frames * 2, 0.f);
            return;
        }
        state.lastAudioProgress = std::chrono::steady_clock::now();
        for (unsigned i = 0; i < frames; ++i)
        {
            float sample = 0;
            if (state.offset + 1 < state.reply.size())
            {
                const auto* p = &state.reply[state.offset];
                sample = static_cast<std::int16_t>(unsigned(p[0]) | unsigned(p[1]) << 8) / 32768.f;
                if (++state.repeat == 3) { state.offset += 2; state.repeat = 0; }
            }
            else if (state.tailFrames) --state.tailFrames;
            else if (state.playing.load()) { Wave().swap(state.reply); state.playing.store(false); }
            out[i*2] = out[i*2+1] = sample;
        }
    }
}
