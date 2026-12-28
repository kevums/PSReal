#pragma once

#include <osg/Vec3f>

namespace MWWorld { class Ptr; }
namespace MWMechanics { class AiPackage; }

namespace OpenMWPS3::Real
{
    // Applied inside the current package, after its own time and cell checks.
    // A steering point is never a scripted completion or a replacement package.
    struct MissionSteering
    {
        osg::Vec3f point;
        int pace = -1;
        bool steer = false, wait = false, followPlayer = false;
    };
    MissionSteering missionSteering(const MWWorld::Ptr&,const MWMechanics::AiPackage*);
}
