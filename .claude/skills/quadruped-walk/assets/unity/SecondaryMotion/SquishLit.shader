Shader "SecondaryMotion/SquishLit"
{
    Properties
    {
        _BaseColor ("Base Color", Color) = (0.72, 0.42, 0.22, 1)
        [HideInInspector] _GroundPlane ("Ground Plane", Vector) = (0, 1, 0, 0)
        [HideInInspector] _Squish ("Squish", Vector) = (0, 0.02, 0, 0.1)
    }
    SubShader      // URP
    {
        PackageRequirements { "com.unity.render-pipelines.universal" }
        Tags { "RenderPipeline" = "UniversalPipeline" "RenderType" = "Opaque" "Queue" = "Geometry" }
        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"
        CBUFFER_START(UnityPerMaterial)
            half4 _BaseColor;
            float4 _GroundPlane;
            float4 _Squish;
        CBUFFER_END
        #include "GroundSquish.hlsl"
        struct A { float4 pos : POSITION; float3 n : NORMAL; half4 col : COLOR; float4 soft : TEXCOORD1; UNITY_VERTEX_INPUT_INSTANCE_ID };
        struct V { float4 cs : SV_POSITION; float3 ws : TEXCOORD0; float3 n : TEXCOORD1; half3 w : TEXCOORD2; };
        float4 _SoftOffset[4];       // throat, two cheeks, belly: world offset from SoftSpots
        void Deform(A i, out float3 ws, out float3 n)
        {
            UNITY_SETUP_INSTANCE_ID(i);
            ws = TransformObjectToWorld(i.pos.xyz); n = TransformObjectToWorldNormal(i.n);
            ws += i.soft.x * _SoftOffset[0].xyz + i.soft.y * _SoftOffset[1].xyz + i.soft.z * _SoftOffset[2].xyz + i.soft.w * _SoftOffset[3].xyz;
            GroundSquish(ws, n, i.col.r, i.col.a);
        }
        V Vert(A i) { V o; o.w = half3(i.col.rg, max(i.soft.x, max(i.soft.y, max(i.soft.z, i.soft.w)))); Deform(i, o.ws, o.n); o.cs = TransformWorldToHClip(o.ws); return o; }
        ENDHLSL

        Pass
        {
            Name "ForwardLit" Tags { "LightMode" = "UniversalForward" }
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE
            #pragma multi_compile_fragment _ _SHADOWS_SOFT
            #pragma shader_feature _SHOW_WEIGHTS
            half _WeightView;       // 1 ear, 2 tail, 3 soft spots (editor only)
            half3 Heat(half x) { return x < 0.01 ? half3(0.25, 0.25, 0.28) : saturate(half3(2.0 * x - 0.8, 1.2 - abs(2.6 * x - 1.3), 1.0 - 2.2 * x)); }
            half4 Frag(V i) : SV_Target
            {
                half3 n = normalize(i.n);
                Light l = GetMainLight(TransformWorldToShadowCoord(i.ws));
                half3 lit = l.color * (saturate(dot(n, l.direction)) * l.shadowAttenuation) + SampleSH(n);
                half3 base = _BaseColor.rgb;
                #if defined(_SHOW_WEIGHTS)
                base = Heat(_WeightView < 1.5 ? i.w.g : _WeightView < 2.5 ? i.w.r : i.w.b);
                lit = 0.6 + 0.4 * saturate(lit);
                #endif
                return half4(base * lit, 1);
            }
            ENDHLSL
        }
        Pass
        {
            Name "ShadowCaster" Tags { "LightMode" = "ShadowCaster" }
            ColorMask 0
            HLSLPROGRAM
            #pragma vertex ShadowVert
            #pragma fragment Frag
            float3 _LightDirection;
            float4 ShadowVert(A i) : SV_POSITION
            {
                float3 ws, n; Deform(i, ws, n);
                float4 cs = TransformWorldToHClip(ApplyShadowBias(ws, n, _LightDirection));
                #if UNITY_REVERSED_Z
                cs.z = min(cs.z, UNITY_NEAR_CLIP_VALUE);
                #else
                cs.z = max(cs.z, UNITY_NEAR_CLIP_VALUE);
                #endif
                return cs;
            }
            half4 Frag() : SV_Target { return 0; }
            ENDHLSL
        }
        Pass
        {
            Name "DepthOnly" Tags { "LightMode" = "DepthOnly" }
            ColorMask R
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            half Frag(V i) : SV_Target { return i.cs.z; }
            ENDHLSL
        }
        Pass
        {
            Name "DepthNormals" Tags { "LightMode" = "DepthNormals" }
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            half4 Frag(V i) : SV_Target { return half4(normalize(i.n), 0); }
            ENDHLSL
        }
    }
    SubShader      // Built-in render pipeline: the same deformation in a surface shader
    {
        Tags { "RenderType" = "Opaque" "Queue" = "Geometry" }
        CGPROGRAM
        #pragma surface surf Standard fullforwardshadows addshadow nolightmap vertex:vert
        #pragma target 3.0
        fixed4 _BaseColor;
        float4 _GroundPlane, _Squish, _SoftOffset[4];
        #include "GroundSquish.hlsl"
        struct Input { float3 worldPos; };
        void vert(inout appdata_full v)
        {
            float3 ws = mul(unity_ObjectToWorld, float4(v.vertex.xyz, 1)).xyz, n = UnityObjectToWorldNormal(v.normal);
            float4 s = v.texcoord1;
            ws += s.x * _SoftOffset[0].xyz + s.y * _SoftOffset[1].xyz + s.z * _SoftOffset[2].xyz + s.w * _SoftOffset[3].xyz;
            GroundSquish(ws, n, v.color.r, v.color.a);
            v.vertex.xyz = mul(unity_WorldToObject, float4(ws, 1)).xyz; v.normal = normalize(mul(n, (float3x3)unity_ObjectToWorld));
        }
        void surf(Input i, inout SurfaceOutputStandard o) { o.Albedo = _BaseColor.rgb; o.Smoothness = 0.15; }
        ENDCG
    }
}
