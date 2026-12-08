// A camera that keeps its offset to a target and glides after it (it does not turn).
using UnityEngine;

[DefaultExecutionOrder(20000)]
public class QuadrupedFollowCam : MonoBehaviour
{
    public Transform target; public Vector3 offset = new Vector3(0f, 1.2f, -4f); public float lag = 0.25f;
    Vector3 vel;
    void LateUpdate()
    {
        if (target) transform.position = Vector3.SmoothDamp(transform.position, target.position + offset, ref vel, lag);
    }
}
