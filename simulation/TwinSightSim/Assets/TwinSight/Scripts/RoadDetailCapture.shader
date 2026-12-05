Shader "Hidden/TwinSight/RoadDetailCapture" {
 Properties { _MainTex ("Detail", 2D)="white" {} }
 SubShader {
  Tags { "Queue"="Transparent+1" "RenderType"="Transparent" }
  GrabPass { }
  Pass {
   ZWrite Off
   CGPROGRAM
   #pragma vertex vert
   #pragma fragment frag
   #include "UnityCG.cginc"
   sampler2D _MainTex, _GrabTexture;
   float4 _Extent;
   float _Kind, _Variation;
   struct input {float4 vertex:POSITION;float2 uv:TEXCOORD0;};
   struct interp {float4 pos:SV_POSITION;float2 uv:TEXCOORD0;float4 grab:TEXCOORD1;float3 local:TEXCOORD2;};
   interp vert(input v) {
    interp o;o.pos=UnityObjectToClipPos(v.vertex);o.uv=v.uv;
    o.grab=ComputeGrabScreenPos(o.pos);o.local=v.vertex.xyz;return o;
   }
   float hash21(float2 p){return frac(sin(dot(p,float2(12.9898,78.233)))*4375.5453);}
   float noise(float2 p){
    float2 f=frac(p);f=f*f*(3-2*f);float2 i=floor(p);
    return lerp(lerp(hash21(i),hash21(i+float2(1,0)),f.x),
                lerp(hash21(i+float2(0,1)),hash21(i+1),f.x),f.y);
   }
   float4 frag(interp i):SV_Target {
    float3 road=tex2Dproj(_GrabTexture,UNITY_PROJ_COORD(i.grab)).rgb;
    float lum=max(dot(road,float3(.299,.587,.114)),.018);
    float2 p=(i.uv-.5)/.4;
    float2 q=p+_Variation;
    float fleck=noise(q*39), aggregate=noise(q*13), mottle=noise(q*5);
    if (_Kind>=10){
     float alpha=tex2D(_MainTex,i.uv).a;
     float interior=saturate(1.25-length(p));
     float3 damaged;
     if(_Kind>13.5) damaged=road*float3(.55,.56,.59);
     else if(_Kind>12.5) damaged=lum*(.70+.16*aggregate+.08*fleck);
     else {
      float fractured=smoothstep(.47,.62,aggregate);
      float gain=.60+.30*mottle+.34*fractured+.28*(fleck-.5);
      if(_Kind>11.5) gain=lerp(1,gain,.64);
      float lip=noise(q*7)*.20+.68;
      gain-=.27*(1-smoothstep(.026,.12,abs(length(p)-lip)))*saturate(.6-p.y);
      gain+=.16*interior*smoothstep(.62,.83,fleck);
      damaged=lum*gain*lerp(float3(1.12,1.02,.87),float3(1.01,1.,.98),aggregate);
     }
     return float4(lerp(road,damaged,alpha),1);
    }
    // Ray from the road surface into a virtual cylindrical shaft. The near rim,
    // exposed wall area and floor intersection follow the actual CCTV pose.
    float radius=length(p);
    if(radius>.845) return float4(lum*(.72+.36*aggregate+.13*sin(radius*105))*float3(1.19,.99,.83),1);
    float3 eye=mul(unity_WorldToObject,float4(_WorldSpaceCameraPos,1)).xyz;
    float3 ray=normalize(i.local-eye);
    float2 dir=ray.xz/_Extent.xy;
    float a=max(dot(dir,dir),.0001), b=dot(p,dir);
    float wall=(-b+sqrt(max(0,b*b+a*(.845*.845-dot(p,p)))))/a;
    float floorT=_Extent.z/max(.025,-ray.y);
    float2 hit=p+dir*min(wall,floorT);
    float3 shade;
    if(wall<floorT){
     float depth=-ray.y*wall/_Extent.z;
     float2 wallUV=float2(atan2(hit.y,hit.x)*3.5,depth*6);
     float seam=smoothstep(.0,.12,abs(frac(wallUV.y+.1*noise(wallUV+_Variation))-.5));
     float detail=noise(wallUV*4+_Variation);
     shade=lerp(float3(.56,.32,.19),float3(.88,.75,.61),detail)*(.54+.46*seam)*(1-.68*depth);
    }else{
     shade=(_Kind>5.5&&_Kind<6.5?float3(.39,.28,.18):float3(.13,.14,.15))*(.60+.65*noise(hit*16+_Variation));
    }
    return float4(lum*shade,1);
   }
   ENDCG
  }
 }
}
