#pragma once
// All coordinates here are glTF metres (+X left, +Y up, +Z forward).
namespace clock01 {
struct V {
    double x, y, z;
    V operator+(V b) const { return {x+b.x,y+b.y,z+b.z}; }
    V operator-(V b) const { return {x-b.x,y-b.y,z-b.z}; }
    V operator*(double k) const { return {x*k,y*k,z*k}; }
    double sq() const { return x*x+y*y+z*z; }
};

struct Locator {
    V last{};
    V update(V eye, const V (&pivots)[3], double dt) {
        // Invalid or out of aircraft: leave the sound at the initial origin.
        if (!(eye.sq() < 31*31 && eye.sq() > 0.0001)) {
            last = {};
            return {};
        }
        V sum{};
        double total = 0;
        for (V p : pivots) {
            V offset = p - eye;
            double a = 1.0 / (0.03 + offset.sq());
            double w = a*a*a*a*a*a;
            sum = sum + offset*w;
            total += w;
        }
        V aim = sum*(1.0/total);
        // Keep the last direction at a pivot or a symmetric cancellation.
        if (aim.sq() > 0.0001) {
            V unit = aim*(1.0/__builtin_sqrt(aim.sq()));
            if (last.sq() > 0 && dt > 0 && dt < 0.25) {
                // Slew only direction, then renormalize, even across seat changes.
                double k = dt / (0.07 + dt);
                V blend = last*(1-k) + unit*k;
                if ((last+unit).sq() > 0.001)
                    unit = blend*(1.0/__builtin_sqrt(blend.sq()));
            }
            last = unit;
        }
        if (last.sq() == 0) return {};
        // Preserve the distance to the original emitter. Never set audio gain.
        return eye + last*__builtin_sqrt(eye.sq());
    }
};
}
