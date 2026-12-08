using UnityEngine;

/// Test scenes: one button that switches the dynamic tail, ears and soft spots on and off.
public class SoftMotionToggle : MonoBehaviour
{
    bool on = true;
    void OnGUI()
    {
        if (!GUI.Button(new Rect(15, 12, 260, 32), on ? "dynamic tail, ears, soft: ON" : "dynamic tail, ears, soft: OFF")) return;
        on = !on; foreach (var c in GetComponents<SpringChain>()) c.enabled = on; foreach (var s in GetComponents<SoftSpots>()) s.enabled = on;
    }
}
