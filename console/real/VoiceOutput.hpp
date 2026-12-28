#pragma once

#include "Voice.hpp"
#include <audio/audio.h>
#include <sys/systime.h>
#include <thread>
#include <cstdio>

namespace OpenMWPS3::Real::Voice
{
    // libaudio mixes this short-lived stereo port with the game's existing audio.
    // Playback also works with libmic disabled or with no input device attached.
    inline void pumpReply(std::uint32_t serial)
    {
        audioPortParam params{};
        params.numChannels = AUDIO_PORT_2CH;
        params.numBlocks = AUDIO_BLOCK_8;
        params.attrib = AUDIO_PORT_INITLEVEL;
        params.level = 1.f;
        std::uint32_t port = 0;
        if (audioPortOpen(&params, &port) != 0)
        {
            std::printf("PSReal could not open the reply audio port\n");
            failPlayback(serial);
            return;
        }
        audioPortConfig config{};
        if (audioGetPortConfig(port, &config) || !config.audioDataStart || !config.readIndex
                || config.channelCount != 2 || config.numBlocks != 8)
        {
            audioPortClose(port);
            failPlayback(serial);
            return;
        }
        float* data = reinterpret_cast<float*>(static_cast<std::uintptr_t>(config.audioDataStart));
        auto* index = reinterpret_cast<volatile const std::uint64_t*>(static_cast<std::uintptr_t>(config.readIndex));
        const unsigned blocks = static_cast<unsigned>(config.numBlocks);
        std::memset(data, 0, sizeof(float)*2*AUDIO_BLOCK_SAMPLES*blocks);
        if (audioPortStart(port) != 0)
        {
            audioPortClose(port);
            failPlayback(serial);
            return;
        }
        unsigned next = (*index+1) % blocks;
        while (isPlaying() && state.replySerial == serial)
        {
            const unsigned current = *index % blocks;
            unsigned ahead = (next + blocks - current) % blocks;
            if (ahead == 0 || ahead > 4) { next = (current+1) % blocks; ahead = 1; }
            while (ahead <= 3)
            {
                renderStereo(serial, data + next*2*AUDIO_BLOCK_SAMPLES, AUDIO_BLOCK_SAMPLES);
                next = (next+1) % blocks;
                ++ahead;
            }
            sysUsleep(4000);
        }
        audioPortStop(port);
        audioPortClose(port);
    }

    inline void serviceReply()
    {
        static std::atomic<bool> started{false};
        if (!isPlaying() || started.exchange(true)) return;
        const auto serial = state.replySerial.load();
        try
        {
            std::thread([serial] {
                pumpReply(serial);
                started.store(false);
            }).detach();
        }
        catch (...)
        {
            failPlayback(serial);
            started.store(false);
        }
    }
}
