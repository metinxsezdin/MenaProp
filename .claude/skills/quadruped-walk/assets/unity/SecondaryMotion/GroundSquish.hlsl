#ifndef GROUND_SQUISH_INCLUDED
#define GROUND_SQUISH_INCLUDED
// _GroundPlane: world plane (normal, d). _Squish: x contact 0..1, y contact softness (m), z swelling (m), w swelling height (m).
// mask: vertex colour red, 1 on the soft part. along: vertex colour alpha, 0 at the first joint, 1 at the tip.
// Heights go through a smooth max, so nothing masked ends below the plane; the width grows by what the height lost (volume).
#define CHAIN_POINTS 6
float4 _ChainTop[CHAIN_POINTS];          // x = how far the top swells up, y = height of the top before that, z = hover of the rounding
float4 _ChainPoints[CHAIN_POINTS];       // joints and tip: world position, w = width factor
void GroundSquish(inout float3 posWS, inout float3 nWS, float mask, float along)
{
    float m = mask * _Squish.x;
    if (m <= 0.0) return;                // not touching: the bones alone move the mesh
    float3 up = _GroundPlane.xyz;

    float f = saturate(along) * (CHAIN_POINTS - 1); int i = min((int)f, CHAIN_POINTS - 2);
    float4 a = _ChainPoints[i], b = _ChainPoints[i + 1], c = lerp(a, b, f - i);
    float3 side = normalize(cross(up, b.xyz - a.xyz) + float3(1e-5, 0, 0));
    float wide = 1.0 + (c.w - 1.0) * m;
    posWS += side * (dot(posWS - c.xyz, side) * (wide - 1.0));
    nWS += side * (dot(nWS, side) * (1.0 / wide - 1.0));

    float h = dot(up, posWS) + _GroundPlane.w;
    float k = max(_Squish.y, 1e-4);
    float s = sqrt(h * h + k * k);
    float lifted = 0.5 * (h + s);
    float slope = max(0.5 * (1.0 + h / s), 0.15);
    float3 t = lerp(_ChainTop[i].xyz, _ChainTop[i + 1].xyz, f - i);
    lifted = max(lifted - t.z * saturate(1.0 - h / (2.0 * k)), 0.0);          // pressed skin lies on the ground, the edge stays round
    float q = saturate(lifted / t.y);
    lifted += t.x * q * q * (3.0 - 2.0 * q);          // zero at the ground, full at the top: firm, not a puddle
    float nu = dot(nWS, up);
    float3 flat = nWS - up * nu;
    posWS += (up * (lifted - h) + flat * (_Squish.z * exp(-lifted / max(_Squish.w, 1e-3)))) * m;
    nWS = normalize(flat + up * (nu / lerp(1.0, slope, m)));
}
#endif
