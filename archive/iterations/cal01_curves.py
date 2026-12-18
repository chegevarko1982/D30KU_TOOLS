"""Shared distance laws. Metres, non-positive dB, linear interpolation in Wwise."""
import numpy as np


def outlet_gain(distance):
    return 1 / np.maximum(1.,np.asarray(distance)+.7)


def jet_level(distance):
    r = np.maximum(1.,distance)
    return 162-10*np.log10(r*r+4)-.14*np.minimum(r,100)


def attenuation(law,r):
    if law=="moderate":
        # Quarter slope to the listening reference, full slope beyond it.
        return attenuation("jet",r)-.75*attenuation("jet",np.minimum(r,27.5))
    if law=="jet":
        return jet_level(r)-jet_level(1.)
    if law=="outlet":
        return 20*np.log10(outlet_gain(r))
    if law.startswith("duct"):
        reach = float(law[4:])
        return 20*np.log10(reach/np.maximum(reach,r))
    raise ValueError(law)


# Last two distances are end of approximation and silent cutoff.
KNOTS = {
    "jet":[0,1,2,3,5,10,25,27.5,30,50,100,200,600,2200,3000],
    "outlet":[0,.3,1,2,5,10,20,40,80,100],
    "duct2.4":[0,2.4,5,10,20,35,45],
    "duct8":[0,8,10,20,35,45],
    "duct2":[0,2,5,10,20,35,45],
    "duct1.5":[0,1.5,5,10,20,35,45],
}
KNOTS["moderate"] = KNOTS["jet"]

# Each entry retains its own spatial spread even when sharing a radial law.
PRESETS = {
    "ATT_HYDRAULIC_EXT":("outlet",18),
    "ATT_BLEED_EXT_TX":("outlet",28),
    "ATT_BLEED_EXT_DUMP":("outlet",44),
    "ATT_CABIN_AIR_JET":("duct2.4",38),
    "ATT_CABIN_AIR_MAIN":("duct8",71),
    "ATT_CABIN_AIR_DECK":("duct2",71),
    "ATT_CABIN_AIR_GLASS":("duct1.5",22),
    "ATT_CABIN_AIR_FEET":("duct1.5",41),
}
EXHAUST = tuple(f"motor_attenuation_{n}" for n in range(7,12))


def knots(law):
    # Linear interpolation error <= max|f''| * span² / 8. For the jet the
    # absolute curvature away from 1,100 has extrema at ends and sqrt(12).
    fixed = KNOTS[law]
    points = []
    def divide(a,b):
        if law in ("jet","moderate"):
            x = np.array([a,b,np.clip(np.sqrt(12),a,b)])
            curvature = np.max(abs(x*x-4)/(x*x+4)**2)
        else:
            curvature = 1/(a+(.7 if law=="outlet" else 0))**2
        if curvature*20/np.log(10)*(b-a)**2/8 > .049:
            divide(a,(a+b)/2)
            divide((a+b)/2,b)
        else:
            points.append(a)
    points.append(0.)
    for a,b in zip(fixed[1:-2],fixed[2:-1]):
        divide(a,b)
    points.append(fixed[-2])
    return [*zip(points,attenuation(law,np.array(points))), (fixed[-1],-200.)]
