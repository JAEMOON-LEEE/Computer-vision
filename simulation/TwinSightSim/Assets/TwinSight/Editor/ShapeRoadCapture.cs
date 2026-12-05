using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using TwinSight.Simulation;
using Object = UnityEngine.Object;
using Random = System.Random;

// Offline edit-mode renderer. Opens the city in a dedicated batch Editor and never saves the scene.
public static class ShapeRoadCapture
{
    const int W = 1200, H = 800;
    static readonly string[] Variants = {
        "rail_dent", "rail_twist", "rail_buckled_post", "rail_joint_normal", "rail_curved_normal",
        "shaft_rust", "shaft_soil", "cover_partly_open", "cover_worn_closed", "cover_dirty_closed",
        "asphalt_spall", "asphalt_crumble", "asphalt_shallow", "asphalt_patch_normal", "asphalt_stain_normal",
        "debris_rubber", "debris_sheet", "debris_sack", "debris_carton",
        "pole_torn_tip", "pole_split_side", "pole_fallen_bent", "pole_normal_short", "pole_normal_lean", "pole_normal_occluded"
    };
    static readonly int[] Classes = {8,8,8,7,7,6,6,6,5,5,0,0,0,-1,-1,1,1,1,1,3,3,4,2,2,2};
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    static readonly List<Object> Owned = new List<Object>();
    static Transform root;
    static Random rng;
    static float R(float a,float b) => Mathf.Lerp(a,b,(float)rng.NextDouble());
    static Color Grey(float v) => new Color(v,v,v);
    static Color Rust => new Color(.32f,.17f,.08f);
    static Material Mat(Color color, float metal=0) {
        var m=new Material(Shader.Find("Standard")); Owned.Add(m);
        m.color=color; m.SetFloat("_Metallic",metal); m.SetFloat("_Glossiness",R(.12f,.35f)); return m;
    }
    static GameObject Part(string name, PrimitiveType type,Vector3 pos,Vector3 scale,Material m) {
        var go=GameObject.CreatePrimitive(type); go.name=name; go.transform.SetParent(root,false);
        go.transform.localPosition=pos; go.transform.localScale=scale; go.GetComponent<Renderer>().sharedMaterial=m;
        return go;
    }
    static void MeshPart(string name,List<Vector3> v,List<int> tris,Material m,Vector2[] uv=null) {
        var mesh=new Mesh(); Owned.Add(mesh); mesh.SetVertices(v); mesh.SetTriangles(tris,0);
        if(uv!=null) mesh.uv=uv; mesh.RecalculateNormals(); mesh.RecalculateBounds();
        var go=new GameObject(name); go.transform.SetParent(root,false);
        go.AddComponent<MeshFilter>().sharedMesh=mesh; go.AddComponent<MeshRenderer>().sharedMaterial=m;
    }
    static void Quad(List<int> t,int a,int b,int c,int d) {
        t.AddRange(new[]{a,b,c,a,c,d});
    }
    static void Rail(int kind) {
        float length=R(2.9f,4.5f), center=R(-.17f,.17f), amplitude=R(.19f,.48f), side=R(0,1)>.5f?1:-1;
        float shade=R(.48f,.74f); var steel=Mat(new Color(shade*.95f,shade,shade*1.02f),.42f);
        var old=Mat(Color.Lerp(steel.color,Rust,R(.15f,.65f)),.25f);
        float[] heights={-.16f,-.105f,-.04f,.04f,.105f,.16f};
        float[] folds={0,.055f,.01f,.01f,.055f,0};
        for(int face=0;face<2;face++){
            var v=new List<Vector3>(); var t=new List<int>();
            for(int i=0;i<=28;i++){
                float u=i/28f-.5f, x=u*length;
                float local=Mathf.Exp(-Mathf.Pow((u-center)/.14f,2));
                float bend=kind==0?local*amplitude*side:kind==4?.17f*Mathf.Sin(u*3):0;
                float roll=kind==1?local*side*65:0;
                for(int j=0;j<heights.Length;j++){
                    var p=Quaternion.AngleAxis(roll,Vector3.right)*new Vector3(0,heights[j],folds[j]+face*.025f);
                    v.Add(p+new Vector3(x,.63f-(kind==2?local*.34f:0),bend));
                    if(i>0 && j>0){int a=i*6+j; if(face==0) Quad(t,a-7,a-1,a,a-6); else Quad(t,a-7,a-6,a,a-1);}
                }
            }
            MeshPart("Corrugated beam",v,t,steel);
        }
        for(int i=-1;i<=1;i++) {
            var post=Part("Galvanized post",PrimitiveType.Cube,new Vector3(i*length*.39f,.31f,.07f),new Vector3(.105f,.62f,.12f),old);
            if(kind==2 && i==0)post.transform.localRotation=Quaternion.Euler(0,0,side*R(26,45));
        }
        if(kind==3)Part("Overlap joint",PrimitiveType.Cube,new Vector3(center*length,.63f,-.025f),new Vector3(.11f,.30f,.035f),old);
    }

    // Surface wear inherits the underlying road lighting. Open shafts use the camera ray
    // to shade the interior without changing the city's collision mesh.
    static void Surface(int kind) {
        bool shaft=kind<10, closed=kind==8||kind==9, patch=kind==13, stain=kind==14;
        float sx=shaft?R(.7f,1.22f):R(.68f,1.6f), sz=shaft?sx:R(.45f,1.05f);
        float phase=R(0,6.28f), seed=R(2,200), rough=shaft?.008f:patch?.065f:R(.13f,.27f);
        const int n=64, texSize=192;
        var verts=new List<Vector3>{new Vector3(0,.012f,0)}; var uv=new List<Vector2>{Vector2.one*.5f}; var tri=new List<int>();
        for(int i=0;i<n;i++) {
            float a=i*2*Mathf.PI/n;
            float r=1+rough*(.55f*Mathf.Sin(3*a+phase)+.35f*Mathf.Cos(5*a+phase)+.32f*Mathf.Sin(11*a-phase));
            if(patch)r/=Mathf.Pow(Mathf.Pow(Mathf.Cos(a),4)+Mathf.Pow(Mathf.Sin(a),4),.25f);
            float x=r*Mathf.Cos(a), z=r*Mathf.Sin(a);
            verts.Add(new Vector3(x*sx*.5f,.012f,z*sz*.5f));
            uv.Add(new Vector2(x*.4f+.5f,z*.4f+.5f)); tri.AddRange(new[]{0,1+(i+1)%n,1+i});
        }
        var texture=new Texture2D(texSize,texSize,TextureFormat.RGBA32,true);
        Owned.Add(texture); var pixels=new Color32[texSize*texSize];
        for(int j=0;j<texSize;j++)for(int i=0;i<texSize;i++){
            float x=((i+.5f)/texSize-.5f)/.4f,z=((j+.5f)/texSize-.5f)/.4f;
            float a=Mathf.Atan2(z,x),rad=Mathf.Sqrt(x*x+z*z);
            float grain=(Mathf.PerlinNoise(x*29+seed,z*29+seed)-.5f)*.18f+R(-.032f,.032f);
            Color c; float alpha=1;
            if(shaft){
                bool lip=rad>.84f;
                float inner=Mathf.Sqrt(x*x+(z+.27f)*(z+.27f));
                if(closed) {
                    float ribs=Mathf.Abs(Mathf.Sin((x+z)*24)*Mathf.Sin((x-z)*24));
                    c=Color.Lerp(Grey(.24f+ribs*.16f),Rust,kind==9?.50f:.16f);
                    if(rad>.85f&&rad<.91f)c=Grey(.09f);
                }else if(lip)c=Color.Lerp(Grey(.38f),Rust,kind==6?.55f:.28f);
                else if(inner<.67f)c=kind==6?new Color(.18f,.12f,.075f):Grey(.065f);
                else { float ring=.5f+.5f*Mathf.Sin(inner*59); c=Color.Lerp(Rust,Grey(.43f),ring*.55f)*(.66f+.26f*z); }
                c+=Grey(grain*(closed||lip?1f:.55f));
            }else{
                float contour=1+rough*(.55f*Mathf.Sin(3*a+phase)+.35f*Mathf.Cos(5*a+phase)+.32f*Mathf.Sin(11*a-phase));
                if(patch)contour/=Mathf.Pow(Mathf.Pow(Mathf.Cos(a),4)+Mathf.Pow(Mathf.Sin(a),4),.25f);
                float d=rad/contour, mottled=Mathf.PerlinNoise(x*7+seed,z*7);
                float baseTone=patch?.25f:stain?.11f:kind==12?.34f:kind==10?.39f:.26f;
                c=Grey(baseTone+grain+(mottled-.5f)*.20f);
                if(!patch&&!stain && d>.67f && d<.88f) c*=.79f+.22f*mottled;
                if(!patch&&!stain)c=Color.Lerp(c,new Color(.48f,.42f,.34f),mottled*(kind==10?.43f:.16f));
                alpha=Mathf.Clamp01((1-d)/(stain?.52f:patch?.13f:.24f))*(stain?.43f:kind==12?.72f:.95f);
            }
            c.a=alpha; pixels[j*texSize+i]=c;
        }
        texture.SetPixels32(pixels); texture.Apply();
        var mat=Mat(Color.white); mat.mainTexture=texture;
        if(!closed) {
            var shader=Shader.Find("Hidden/TwinSight/RoadDetailCapture");
            if(!shader||!shader.isSupported)throw new InvalidOperationException("Missing road detail shader");
            mat.shader=shader;mat.mainTexture=texture;mat.SetFloat("_Kind",kind);mat.SetFloat("_Variation",phase*5);
            mat.SetVector("_Extent",new Vector4(sx*.5f,sz*.5f,R(.17f,.32f)*sx,0));
        }
        MeshPart("Surface detail",verts,tri,mat,uv.ToArray());
        if(kind==7) {
            var cover=Part("Dislodged cover",PrimitiveType.Cylinder,new Vector3(.24f*sx,.043f,.18f*sx),new Vector3(.90f*sx,.024f,.90f*sx),Mat(Grey(.30f),.45f));
            cover.transform.localRotation=Quaternion.Euler(5,0,R(-8,8));
            var tread=Mat(Grey(.23f),.35f);
            for(int j=-2;j<=2;j++){
                var ridge=Part("Lid grip",PrimitiveType.Cube,Vector3.zero,Vector3.one,tread);
                ridge.transform.SetParent(cover.transform,false);
                ridge.transform.localPosition=new Vector3(0,1.06f,j*.125f);
                ridge.transform.localScale=new Vector3(.56f-Mathf.Abs(j)*.05f,.12f,.018f);
            }
        }
    }

    static void Debris(int kind) {
        var rubber=Mat(Grey(R(.08f,.18f)));
        if(kind==18) {
            var board=Mat(new Color(R(.48f,.72f),R(.29f,.43f),.17f));
            Part("Carton",PrimitiveType.Cube,new Vector3(0,.14f,0),new Vector3(.53f,.28f,.38f),board);
            for(int i=-1;i<=1;i+=2){
                var flap=Part("Torn flap",PrimitiveType.Cube,new Vector3(i*.29f,.30f,0),new Vector3(.22f,.018f,.37f),board);
                flap.transform.localRotation=Quaternion.Euler(0,0,i*R(15,52));}
        }else if(kind==17){
            var sack=Mat(Color.Lerp(new Color(.34f,.29f,.19f),new Color(.69f,.68f,.54f),R(0,1)));
            var body=Part("Sagging bag",PrimitiveType.Sphere,new Vector3(0,.13f,0),new Vector3(.65f,.28f,.39f),sack);
            body.transform.localRotation=Quaternion.Euler(0,0,R(-10,10));
            Part("Gathered end",PrimitiveType.Sphere,new Vector3(.28f,.21f,.04f),new Vector3(.18f,.15f,.14f),sack);
        }else{
            var verts=new List<Vector3>();var tris=new List<int>(); float phase=R(0,6),len=R(.70f,1.02f);
            for(int i=0;i<=12;i++)for(int j=0;j<=3;j++){
                float t=i/12f, s=j/3f;
                float z=kind==15?.24f*Mathf.Sin(t*3.5f+phase):.05f*Mathf.Sin(t*5+phase);
                verts.Add(new Vector3((t-.5f)*len,.018f+Mathf.Abs(Mathf.Sin((kind==15?t:s)*4+phase))*.085f+R(0,.018f),
                    z+(s-.5f)*(kind==15?.15f:.46f)+R(-.02f,.02f)));
                if(i>0&&j>0){int a=i*4+j;Quad(tris,a-5,a-4,a,a-1);}
            }
            int upper=verts.Count,topTris=tris.Count;
            for(int i=0;i<upper;i++)verts.Add(verts[i]-Vector3.up*.016f);
            for(int i=0;i<topTris;i+=3)tris.AddRange(new[]{upper+tris[i+2],upper+tris[i+1],upper+tris[i]});
            for(int i=0;i<12;i++){int a=i*4;Quad(tris,a,a+4,a+4+upper,a+upper);Quad(tris,a+3,a+3+upper,a+7+upper,a+7);}
            for(int j=0;j<3;j++){Quad(tris,j,j+upper,j+1+upper,j+1);Quad(tris,48+j,49+j,49+j+upper,48+j+upper);}
            MeshPart("Irregular strip",verts,tris,kind==15?rubber:Mat(Color.Lerp(Grey(.67f),Rust,R(0,.55f)),.38f));
        }
    }

    static void Pole(int kind) {
        var orange=Mat(Color.Lerp(new Color(.91f,.22f,.028f),new Color(.60f,.30f,.09f),R(0,1)));
        var white=Mat(Grey(R(.60f,.86f))); var baseMat=Mat(Grey(.18f));
        float h=kind==22?R(.40f,.61f):R(.65f,1.0f), radius=R(.065f,.09f);
        Part("Base",PrimitiveType.Cylinder,new Vector3(0,.03f,0),new Vector3(radius*3.6f,.032f,radius*3.6f),baseMat);
        bool fallen=kind==21; float lean=fallen?R(69,87):kind==23?R(8,18):R(-4,5);
        var axis=Quaternion.Euler(0,0,lean);
        const int n=16;
        var heights=new[]{.01f,.37f,.42f,.67f,.73f,1f};
        var chips=Enumerable.Range(0,n).Select(i=>kind==19?R(.61f,1f):1f).ToArray();
        for(int k=0;k<heights.Length-1;k++){
            var v=new List<Vector3>();var tris=new List<int>();
            for(int end=0;end<2;end++)for(int j=0;j<n;j++){
                float f=heights[k+end],a=j*2*Mathf.PI/n, top=f>.99f?chips[j]:1f;
                float g=Mathf.Min(f,top), rad=radius*(1-.23f*g);
                var p=new Vector3(Mathf.Cos(a)*rad+(fallen?.16f*g*g:0),h*g,Mathf.Sin(a)*rad);
                v.Add(new Vector3(0,fallen?.095f:.055f,0)+axis*p);
            }
            for(int j=0;j<n;j++){
                if(kind==20 && k>=2 && j>=5&&j<=9)continue;
                int q=(j+1)%n;Quad(tris,j,j+n,q+n,q);
            }
            MeshPart("Flexible bollard",v,tris,k==1||k==3?white:orange);
        }
        if(kind>=21){
            var top=new Vector3(0,fallen?.095f:.055f,0)+axis*new Vector3(fallen?.16f:0,h,0);
            var cap=Part("Intact top",PrimitiveType.Sphere,top,new Vector3(radius*1.54f,.035f,radius*1.54f),orange);
            cap.transform.localRotation=axis;
        }
    }

    [Serializable] class Sample {
        public string split,variant,image,label;
        public int seed,class_id,visible_pixels;
        public int[] pixel_box;
        public float[] position;
    }
    public static void Run() {
        string output=Environment.GetEnvironmentVariable("TWIN_SHAPE_OUTPUT");
        if(string.IsNullOrEmpty(output)||Directory.Exists(output))throw new IOException("A new capture directory is required");
        bool pilot=Environment.GetEnvironmentVariable("TWIN_SHAPE_PILOT")=="1";
        Directory.CreateDirectory(output);
        EditorSceneManager.OpenScene("Assets/TwinSight/CityLab/CityTrafficLab.unity");
        var cam=GameObject.Find("VirtualCCTV").GetComponent<Camera>();
        var city=GameObject.Find("SeoulCity");
        if(city!=null)foreach(var r in city.GetComponentsInChildren<Renderer>())if(r.name=="Plane.002_Chrome_0")r.enabled=false;
        cam.allowHDR=false; cam.allowMSAA=false;
        var rt=new RenderTexture(W,H,24,RenderTextureFormat.ARGB32); cam.targetTexture=rt;
        var tex=new Texture2D(W,H,TextureFormat.RGB24,false); var pose=cam.transform.position;
        var mask=new Material(Shader.Find("Unlit/Color"));mask.color=Color.magenta;
        int[] repeats=pilot?new[]{1,0,0}:new[]{20,5,5};
        using(var ledger=new StreamWriter(Path.Combine(output,"samples.jsonl"))){
            for(int s=0;s<3;s++)for(int r=0;r<repeats[s];r++)for(int k=0;k<Variants.Length;k++){
                int seed=741000000+s*1000000+r*100+k; rng=new Random(seed);
                string split=new[]{"train","val","test"}[s], name=$"shape_{seed}_{Variants[k]}";
                string image=$"images/{split}/{name}.jpg", label=$"labels/{split}/{name}.txt";
                Directory.CreateDirectory(Path.Combine(output,"images",split));Directory.CreateDirectory(Path.Combine(output,"labels",split));
                float x=k>=19?R(-6,-4):k<5?R(-6.65f,-3.85f):R(-7.6f,-4.0f),z=k<5||k>=19?-.41f:(rng.Next(2)==0?-1.06f:.24f);
                Physics.SyncTransforms();
                float y=RoadSurface.TryGetSurfacePoint(new Vector3(x,0,z),out var surface)?surface.y:.507f;
                var group=new GameObject(name);root=group.transform;root.position=new Vector3(x,y,z);
                float scale=R(.81f,1.26f);root.localScale=Vector3.one*scale;
                root.localRotation=Quaternion.Euler(0,k<5?R(-5,5):k>=19?R(-20,20):R(0,360),0);
                cam.transform.position=pose+new Vector3(R(-.18f,.18f),0,R(-.09f,.09f));cam.fieldOfView=R(34.5f,37.5f);
                if(k<5)Rail(k);else if(k<15)Surface(k);else if(k<19)Debris(k);else Pole(k);
                var targetRenderers=group.GetComponentsInChildren<Renderer>();
                if(k==24){
                    var curb=Part("Foreground concrete divider",PrimitiveType.Cube,new Vector3(-.23f,.15f,.025f),new Vector3(.24f,.30f,.50f),Mat(Grey(R(.42f,.57f))));
                    curb.transform.localRotation=Quaternion.Euler(0,R(-8,8),0);
                }
                void Read() {cam.Render();RenderTexture.active=rt;tex.ReadPixels(new Rect(0,0,W,H),0,0);tex.Apply(false);}
                Read();File.WriteAllBytes(Path.Combine(output,image),tex.EncodeToJPG(92));
                foreach(var renderer in targetRenderers)renderer.sharedMaterial=mask;
                Read();var px=tex.GetPixels32();int xmin=W,ymin=H,xmax=-1,ymax=-1,count=0;
                for(int i=0;i<px.Length;i++){
                    var p=px[i]; if(p.r<220 || p.b<220 || p.g>70)continue;
                    int xx=i%W, yy=H-1-i/W;count++;xmin=Math.Min(xmin,xx);xmax=Math.Max(xmax,xx);ymin=Math.Min(ymin,yy);ymax=Math.Max(ymax,yy);
                }
                if(count<12||xmin==0||ymin==0||xmax>=W-1||ymax>=H-1)throw new InvalidDataException($"Invalid mask {name}: {count} {xmin} {ymin} {xmax} {ymax}");
                int bw=xmax-xmin+1,bh=ymax-ymin+1,cls=Classes[k];
                File.WriteAllText(Path.Combine(output,label),cls<0?"":string.Format(Inv,"{0} {1:F8} {2:F8} {3:F8} {4:F8}\n",cls,(xmin+bw*.5f)/W,(ymin+bh*.5f)/H,bw/(float)W,bh/(float)H));
                ledger.WriteLine(JsonUtility.ToJson(new Sample{split=split,variant=Variants[k],image=image,label=label,seed=seed,class_id=cls,
                    pixel_box=new[]{xmin,ymin,xmax+1,ymax+1},visible_pixels=count,position=new[]{x,y,z}}));ledger.Flush();
                Object.DestroyImmediate(group); foreach(var item in Owned) Object.DestroyImmediate(item);Owned.Clear();
            }
        }
        RenderTexture.active=null;cam.targetTexture=null;Object.DestroyImmediate(tex);Object.DestroyImmediate(rt);Object.DestroyImmediate(mask);
        File.WriteAllText(Path.Combine(output,"complete.txt"),"OK");
    }
}
