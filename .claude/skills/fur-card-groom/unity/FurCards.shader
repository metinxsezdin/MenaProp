// Opaque fur cards: normals come from the mesh (transferred from the smooth body), never flipped on back faces.
// Vertex colour: RGB = sRGB fur colour, A = root (0) to tip (1), used as thinness for the back light.
Shader "Realm/FurCards"
{
    Properties
    {
        _Tint ("Tint", Color) = (1,1,1,1)
        _Wrap ("Diffuse Wrap", Range(0,1)) = 0.5
        [HDR] _SubsurfaceColor ("Subsurface Color", Color) = (0.62,0.8,1,1)
        _SubsurfaceStrength ("Subsurface Strength", Range(0,8)) = 1.8
        _RimBase ("Rim Without Back Light", Range(0,1)) = 0.12
        _RimPower ("Rim Power", Range(1,8)) = 4
        _RootThin ("Thinness at the Root", Range(0,1)) = 0.25
        _BackPower ("Back Light Power", Range(1,8)) = 2
        [Toggle(_TIPFADE)] _TipFade ("Tips Fade Out (dithered)", Float) = 1
        _FadeStart ("Fade From (root 0, tip 1)", Range(0,1)) = 0.55
    }
    SubShader      // URP
    {
        PackageRequirements { "com.unity.render-pipelines.universal" }
        Tags { "RenderPipeline"="UniversalPipeline" "RenderType"="Opaque" "Queue"="Geometry" }
        Cull Off
        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"
        CBUFFER_START(UnityPerMaterial)
            half4 _Tint, _SubsurfaceColor;
            half _Wrap, _SubsurfaceStrength, _RimBase, _RimPower, _BackPower, _RootThin, _FadeStart;
        CBUFFER_END
        // Tips that thin out instead of ending in a hard point: past _FadeStart (vertex alpha: root 0, tip 1) more and more
        // pixels are dropped in a fixed screen pattern. Only with the _TIPFADE keyword (dropping pixels costs on phones).
        half FurNoise(float2 px) { return frac(52.9829189 * frac(dot(px, float2(0.06711056, 0.00583715)))); }
        void FurFade(half a, float2 px)
        {
            #ifdef _TIPFADE
            clip(FurNoise(px) - saturate((a - _FadeStart) / max(1 - _FadeStart, 1e-3)) * 0.98);
            #endif
        }
        ENDHLSL

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode"="UniversalForward" }
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE
            #pragma multi_compile_fragment _ _SHADOWS_SOFT
            #pragma multi_compile_fog
            #pragma multi_compile_instancing
            #pragma shader_feature_local _TIPFADE
            struct A { float4 p:POSITION; float3 n:NORMAL; half4 c:COLOR; UNITY_VERTEX_INPUT_INSTANCE_ID };
            struct V { float4 p:SV_POSITION; float3 w:TEXCOORD0; half3 n:TEXCOORD1; half4 c:COLOR; half fog:TEXCOORD2; UNITY_VERTEX_OUTPUT_STEREO };
            V vert(A i)
            {
                V o; UNITY_SETUP_INSTANCE_ID(i); UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                o.w = TransformObjectToWorld(i.p.xyz);
                o.p = TransformWorldToHClip(o.w);
                o.n = TransformObjectToWorldNormal(i.n);
                #ifdef UNITY_COLORSPACE_GAMMA
                o.c = half4(i.c.rgb * _Tint.rgb, i.c.a);              // a Gamma project: the sRGB colour as it is
                #else
                o.c = half4(SRGBToLinear(i.c.rgb) * _Tint.rgb, i.c.a);
                #endif
                o.fog = ComputeFogFactor(o.p.z);
                return o;
            }
            half4 frag(V i) : SV_Target
            {
                FurFade(i.c.a, i.p.xy);
                half3 n = normalize(i.n);
                half3 v = GetWorldSpaceNormalizeViewDir(i.w);
                Light l = GetMainLight(TransformWorldToShadowCoord(i.w));
                half diff = saturate((dot(n, l.direction) + _Wrap) / (1 + _Wrap));
                half3 col = i.c.rgb * (SampleSH(n) + l.color * (diff * l.shadowAttenuation));
                half rim = pow(saturate(1 - abs(dot(n, v))), _RimPower);
                half back = pow(saturate(-dot(v, l.direction)), _BackPower);
                // The back light skips the shadow map: the body would otherwise shadow its own lit edge.
                col += _SubsurfaceColor.rgb * l.color * (rim * max(i.c.a, _RootThin) * (back * _SubsurfaceStrength + _RimBase));
                return half4(MixFog(col, i.fog), 1);
            }
            ENDHLSL
        }
        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode"="ShadowCaster" }
            ColorMask 0
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Shadows.hlsl"
            float3 _LightDirection;
            float4 vert(float4 p:POSITION, float3 n:NORMAL) : SV_POSITION
            {
                float4 c = TransformWorldToHClip(ApplyShadowBias(TransformObjectToWorld(p.xyz), TransformObjectToWorldNormal(n), _LightDirection));
                #if UNITY_REVERSED_Z
                c.z = min(c.z, UNITY_NEAR_CLIP_VALUE);
                #else
                c.z = max(c.z, UNITY_NEAR_CLIP_VALUE);
                #endif
                return c;
            }
            half4 frag() : SV_Target { return 0; }
            ENDHLSL
        }
        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode"="DepthOnly" }
            ColorMask R
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma shader_feature_local _TIPFADE
            struct DV { float4 p:SV_POSITION; half a:TEXCOORD0; };
            DV vert(float4 p:POSITION, half4 c:COLOR) { DV o; o.p = TransformObjectToHClip(p.xyz); o.a = c.a; return o; }
            half4 frag(DV i) : SV_Target { FurFade(i.a, i.p.xy); return 0; }
            ENDHLSL
        }
    }
    SubShader      // Built-in render pipeline (2026-12-09: the same maths, for projects without URP)
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry" }
        Cull Off
        Pass
        {
            Tags { "LightMode"="ForwardBase" }
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_fwdbase
            #pragma multi_compile_fog
            #pragma shader_feature_local _TIPFADE
            #include "UnityCG.cginc"
            #include "Lighting.cginc"
            #include "AutoLight.cginc"
            half4 _Tint, _SubsurfaceColor;
            half _Wrap, _SubsurfaceStrength, _RimBase, _RimPower, _BackPower, _RootThin, _FadeStart;
            struct A { float4 vertex:POSITION; float3 normal:NORMAL; half4 color:COLOR; };
            struct V { float4 pos:SV_POSITION; float3 w:TEXCOORD0; half3 n:TEXCOORD1; half4 c:COLOR; SHADOW_COORDS(2) UNITY_FOG_COORDS(3) };
            V vert(A i)
            {
                V o; o.pos = UnityObjectToClipPos(i.vertex); o.w = mul(unity_ObjectToWorld, i.vertex).xyz; o.n = UnityObjectToWorldNormal(i.normal);
                o.c = half4(GammaToLinearSpace(i.color.rgb) * _Tint.rgb, i.color.a);
                #ifdef UNITY_COLORSPACE_GAMMA
                o.c.rgb = i.color.rgb * _Tint.rgb;
                #endif
                TRANSFER_SHADOW(o); UNITY_TRANSFER_FOG(o, o.pos); return o;
            }
            half4 frag(V i) : SV_Target
            {
                #ifdef _TIPFADE
                clip(frac(52.9829189 * frac(dot(i.pos.xy, float2(0.06711056, 0.00583715)))) - saturate((i.c.a - _FadeStart) / max(1 - _FadeStart, 1e-3)) * 0.98);
                #endif
                half3 n = normalize(i.n); half3 v = normalize(_WorldSpaceCameraPos - i.w); half3 l = normalize(_WorldSpaceLightPos0.xyz);
                half diff = saturate((dot(n, l) + _Wrap) / (1 + _Wrap));
                half3 col = i.c.rgb * (ShadeSH9(half4(n, 1)) + _LightColor0.rgb * diff * SHADOW_ATTENUATION(i));
                half rim = pow(saturate(1 - abs(dot(n, v))), _RimPower);
                half back = pow(saturate(-dot(v, l)), _BackPower);
                col += _SubsurfaceColor.rgb * _LightColor0.rgb * (rim * max(i.c.a, _RootThin) * (back * _SubsurfaceStrength + _RimBase));
                UNITY_APPLY_FOG(i.fogCoord, col); return half4(col, 1);
            }
            ENDCG
        }
        Pass
        {
            Tags { "LightMode"="ShadowCaster" }
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_shadowcaster
            #include "UnityCG.cginc"
            struct V { V2F_SHADOW_CASTER; };
            V vert(appdata_base v) { V o; TRANSFER_SHADOW_CASTER_NORMALOFFSET(o) return o; }
            float4 frag(V i) : SV_Target { SHADOW_CASTER_FRAGMENT(i) }
            ENDCG
        }
    }
}
