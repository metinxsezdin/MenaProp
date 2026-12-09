// How the P2 monkey turns while running (QuadRun / QuadRunR, the bound): from turning studies of galloping quadrupeds and
// primates (Demes et al. 2006 JEB 209:927; Maeta et al. 2025 Front. Neurorobot.; quadruped turning strategies 2026):
//  - at speed the body cannot pivot: the turn is a curve, the yaw rate is limited to ground speed / minRadius;
//  - the trunk rolls into the curve (lean) and the chest turns ahead of the hips (bend);
//  - the inside forelimb leads: QuadRun has the LEFT hand leading (left turns), QuadRunR the RIGHT one. The lead is
//    changed only in the bound's flight (both clips have no paw down at 0.62-0.70 of the cycle), so nothing slides;
//  - the tail swings out of the curve by itself (QuadrupedRig.tailLag).
using UnityEngine;

[System.Serializable]
public class MonkeyRunTurn
{
    public float groundSpeed = 6.39f;      // m/s of the run clips (planted toe speed)
    public float minRadius = 2.6f;         // m: tightest curve at full speed
    public float leanShare = 0.6f, maxLean = 18f;      // roll: this share of the bank a curve needs, atan(v * yaw rate / g)
    public float bendPerDegS = 0.12f, maxBend = 12f;
    public float leadSwitchAbove = 20f;    // deg/s held for leadHold seconds before the lead changes
    public float leadHold = 0.15f, flightFrom = 0.62f, flightTo = 0.70f, leadFade = 0.06f;
    [HideInInspector] public float rate;   // smoothed turn rate, deg/s, + = right (clockwise from above)
    float want, held;

    public float MaxRate(float pace) { return Mathf.Rad2Deg * groundSpeed * Mathf.Max(pace, 0.05f) / minRadius; }

    /// asked: the turn the driver would like this frame (deg, + = right). Returns the turn to apply, and sets lean / bend.
    public float Step(QuadrupedRig rig, float asked, float pace, float dt, bool running)
    {
        float lim = running ? MaxRate(pace) * dt : Mathf.Abs(asked);
        float turn = Mathf.Clamp(asked, -lim, lim);
        rate = Mathf.Lerp(rate, dt > 0f ? turn / dt : 0f, 1f - Mathf.Exp(-dt / 0.12f));
        float k = running ? 1f : 0f;
        float bank = Mathf.Atan(groundSpeed * pace * rate * Mathf.Deg2Rad / 9.81f) * Mathf.Rad2Deg * leanShare;
        rig.lean = Mathf.Lerp(rig.lean, k * Mathf.Clamp(bank, -maxLean, maxLean), 1f - Mathf.Exp(-dt / 0.15f));
        rig.bend = Mathf.Lerp(rig.bend, k * Mathf.Clamp(rate * bendPerDegS, -maxBend, maxBend), 1f - Mathf.Exp(-dt / 0.15f));
        return turn;
    }

    /// Which run clip to be in: changes lead (left <-> right) only in the flight. Returns the state name, or null to keep.
    public string Lead(Animator anim, string current, float dt)
    {
        string w = rate > leadSwitchAbove ? "QuadRunR" : rate < -leadSwitchAbove ? "QuadRun" : current;
        if (w == current) { held = 0f; return null; }
        held += dt; if (held < leadHold) return null;
        var st = anim.GetCurrentAnimatorStateInfo(0); float ph = st.normalizedTime % 1f;
        if (anim.IsInTransition(0) || ph < flightFrom || ph > flightTo) return null;
        anim.CrossFade(w, leadFade, 0, ph); held = 0f; return w;
    }
}
