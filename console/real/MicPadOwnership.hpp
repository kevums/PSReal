#pragma once

namespace OpenMWPS3::Real
{
    struct MicPadOwnership
    {
        int device = -1, button = -1;
        bool held() const { return button >= 0; }
        bool matches(int joystick, int key) const { return held() && device == joystick && button == key; }
        void press(int joystick, int key) { device = joystick; button = key; }
        bool remove(int joystick)
        {
            if (!held() || device != joystick) return false;
            device = button = -1;
            return true;
        }
    };
}
