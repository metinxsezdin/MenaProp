// A ball the player moves over the ground: hold the left mouse button in the Game view and it goes where the pointer is,
// or push it with the arrow keys / WASD. It can also simply be dragged in the Scene view while the game runs.
using UnityEngine;
#if ENABLE_INPUT_SYSTEM && !ENABLE_LEGACY_INPUT_MANAGER
using UnityEngine.InputSystem;
#endif

public class QuadrupedBall : MonoBehaviour
{
    public float groundY = 0f; public float keySpeed = 2.5f;
    [Tooltip("Layers of uneven ground to lie on. Nothing = flat ground at groundY.")]
    public LayerMask groundMask = 0;
    void Update()
    {
        Camera cam = Camera.main; if (!cam) return;
        bool held; Vector2 ptr; Vector2 keys;
#if ENABLE_INPUT_SYSTEM && !ENABLE_LEGACY_INPUT_MANAGER
        var m = Mouse.current; var k = Keyboard.current;
        held = m != null && m.leftButton.isPressed; ptr = m != null ? m.position.ReadValue() : Vector2.zero;
        keys = k == null ? Vector2.zero : new Vector2((k.dKey.isPressed || k.rightArrowKey.isPressed ? 1 : 0) - (k.aKey.isPressed || k.leftArrowKey.isPressed ? 1 : 0),
                                                     (k.wKey.isPressed || k.upArrowKey.isPressed ? 1 : 0) - (k.sKey.isPressed || k.downArrowKey.isPressed ? 1 : 0));
#else
        held = Input.GetMouseButton(0); ptr = Input.mousePosition; keys = new Vector2(Input.GetAxisRaw("Horizontal"), Input.GetAxisRaw("Vertical"));
#endif
        float r = transform.lossyScale.y * 0.5f; Vector3 p = transform.position;
        if (held)
        {
            Ray ray = cam.ScreenPointToRay(ptr); float t = (groundY - ray.origin.y) / (Mathf.Abs(ray.direction.y) < 1e-5f ? -1e-5f : ray.direction.y);
            if (groundMask.value != 0) { if (Physics.Raycast(ray, out RaycastHit h, 500f, groundMask)) p = h.point; }
            else if (t > 0f && t < 500f) p = ray.origin + ray.direction * t;
        }
        if (keys.sqrMagnitude > 0f)
        {
            Vector3 f = cam.transform.forward; f.y = 0; f.Normalize(); Vector3 s = cam.transform.right; s.y = 0; s.Normalize();
            p += (s * keys.x + f * keys.y) * keySpeed * Time.deltaTime;
        }
        float y = groundY; if (groundMask.value != 0 && Physics.Raycast(new Vector3(p.x, p.y + 20f, p.z), Vector3.down, out RaycastHit g, 100f, groundMask)) y = g.point.y;
        p.y = y + r; transform.position = p;
    }
}
