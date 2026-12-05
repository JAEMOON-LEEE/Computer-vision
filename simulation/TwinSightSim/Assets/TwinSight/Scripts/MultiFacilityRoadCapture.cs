#if UNITY_EDITOR
using System;
using System.Collections;
using System.IO;
using System.Linq;
using UnityEngine;

namespace TwinSight.Simulation
{
    // Opt-in capture. No scene or existing generator is changed; each seed is one image.
    public sealed class MultiFacilityRoadCapture : MonoBehaviour
    {
        public string outputRoot = "TwinSightExport/multi-facility-road-20261202";
        public int trainRepetitions = 20, validationRepetitions = 6, testRepetitions = 6;
        public int seedBase = 531000000;
        public bool onlyDelineators;
        public bool Finished { get; private set; }
        public string Progress { get; private set; }

        [Serializable]
        sealed class PlanRow
        {
            public string split, kind, variant, session;
            public int seed, normal_companions;
            public float camera_fov;
            public float[] target_world;
            public float[] companion_x;
        }

        static readonly FacilityCase[] FacilityCases = {
            FacilityCase.DelineatorNormal, FacilityCase.DelineatorBroken, FacilityCase.DelineatorFallen,
            FacilityCase.GuardrailNormal, FacilityCase.GuardrailBent, FacilityCase.GuardrailBentOpposite,
            FacilityCase.GuardrailBroken, FacilityCase.GuardrailDisplaced,
            FacilityCase.ManholeNormal, FacilityCase.ManholeOpen, FacilityCase.ManholeDisplaced
        };

        IEnumerator Start()
        {
            string root=Path.GetFullPath(outputRoot);
            string workspace=Path.GetFullPath(@"D:\Capston disign").TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar;
            if (!root.StartsWith(workspace,StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException("Capture must remain in project workspace");
            if (Directory.Exists(root) && Directory.EnumerateFileSystemEntries(root).Any()) throw new InvalidOperationException("Capture output must be empty");
            if (new[]{trainRepetitions,validationRepetitions,testRepetitions}.Any(n => n<1 || n>100)) throw new InvalidOperationException("Invalid repetitions");
            Directory.CreateDirectory(root); Application.runInBackground=true;
            var director=FindFirstObjectByType<RoadScenarioDirector>();
            var light=FindFirstObjectByType<DayNightEnvironment>();
            var cameraObject=GameObject.Find("VirtualCCTV");
            if (director==null || light==null || cameraObject==null) throw new InvalidOperationException("Missing existing CityLab components");
            var camera=cameraObject.GetComponent<Camera>(); var original=cameraObject.GetComponent<GroundTruthExporter>();
            if (camera==null || original==null) throw new InvalidOperationException("Missing camera/exporter");
            float oldFov=camera.fieldOfView; Vector3 oldPosition=camera.transform.position;
            var oldRange=director.incidentXRange;
            bool oldMarkedDelineatorRegion=director.useMarkedDelineatorRegion;
            director.automaticEpisodes=false; director.cleanDatasetCapture=false;
            director.exportDelineatorBoxes=true; director.exportOtherFacilityBoxes=true;
            director.useCloserFacilityPositions=true; director.useCenterlineFacilities=true; director.useNearestFacilityPositions=true;
            director.useMarkedDelineatorRegion=true;
            original.enabled=false; light.showControls=false;
            foreach(var spawner in FindObjectsByType<TrafficSpawner>(FindObjectsSortMode.None)) spawner.enabled=false;
            foreach(var vehicle in TrafficVehicleAgent.All.ToArray()) if(vehicle!=null) Destroy(vehicle.gameObject);
            foreach(var obj in TrackedObject.All.ToArray()) if(obj!=null && obj.className=="person") obj.gameObject.SetActive(false);
            var city=GameObject.Find("SeoulCity");
            if(city!=null) foreach(var renderer in city.GetComponentsInChildren<Renderer>())
                if(renderer.name=="Plane.002_Chrome_0") renderer.enabled=false;
            yield return null;
            int[] repetitions={trainRepetitions,validationRepetitions,testRepetitions};
            string[] splits={"train","val","test"};
            int caseCount=onlyDelineators ? 3 : FacilityCases.Length+9;
            for(int split=0;split<3;split++) for(int repeat=0;repeat<repetitions[split];repeat++) for(int item=0;item<caseCount;item++)
            {
                int seed=checked(seedBase+split*1000000+repeat*100+item);
                var rand=new System.Random(seed); director.ResetSampling(seed); light.Apply(SimulationTimeOfDay.Day,seed);
                camera.fieldOfView=oldFov*(.90f+(float)rand.NextDouble()*.05f);
                camera.transform.position=oldPosition+new Vector3(((float)rand.NextDouble()-.5f)*.4f,0,((float)rand.NextDouble()-.5f)*.2f);
                if(light.sun!=null) light.sun.intensity=.9f+(float)rand.NextDouble()*.35f;
                string kind,variant; int companions=0; float[] positions=new float[0];
                GameObject companionRoot=null;
                if(item<FacilityCases.Length)
                {
                    var choice=FacilityCases[item]; director.BeginFacilityEpisode(choice);
                    kind=choice.ToString().StartsWith("Delineator",StringComparison.Ordinal)?"delineator":
                        choice.ToString().StartsWith("Manhole",StringComparison.Ordinal)?"manhole":"guardrail";
                    variant=choice.ToString(); var reference=director.Facility.reference_position_world;
                    float[] offsets=kind=="delineator"?new[]{-2f,-1f,1f,2f}:kind=="guardrail"?new[]{-2.8f,2.8f}:new float[0];
                    companionRoot=new GameObject("MultiFacilityCompanions");
                    positions=offsets.Select(offset=>reference[0]+offset).ToArray();
                    foreach(float x in positions)
                    {
                        var position=new Vector3(x,reference[1],-.41f);
                        if(kind=="delineator") AddNormalPost(companionRoot.transform,position,director.concreteMaterial);
                        else AddNormalGuardrail(companionRoot.transform,position,director.rimMaterial);
                    }
                    companions=positions.Length;
                }
                else
                {
                    director.incidentXRange=new Vector2(-8f,-5f);
                    int road=item-FacilityCases.Length;
                    if(road==0) { director.BeginEpisode(RoadScenario.Normal); kind="normal_road"; variant="Normal"; }
                    else if(road<=4) { var v=(PotholeVariant)(road-1); director.BeginPotholeEpisode(v); kind="pothole"; variant=v.ToString(); }
                    else { var v=(DebrisVariant)(road-5); director.BeginDebrisEpisode(v); kind="debris"; variant=v.ToString(); }
                }
                var exporter=cameraObject.AddComponent<GroundTruthExporter>();
                exporter.outputRoot=root; exporter.calibrationGrid=original.calibrationGrid; exporter.manualCapture=true;
                exporter.imageWidth=1440; exporter.imageHeight=960; exporter.captureFps=8; exporter.maxFrames=0;
                exporter.warmupSeconds=0; exporter.stopPlayModeWhenDone=false;
                exporter.cameraId=$"multi-{splits[split]}-{kind}-{variant}-s{seed}";
                if(kind=="debris") yield return new WaitForSeconds(1.3f); else yield return null;
                yield return null;
                if(TrackedObject.All.Any(o=>o!=null && (o.className=="car"||o.className=="truck"||o.className=="bus"||o.className=="motorcycle")))
                    throw new InvalidOperationException("Unexpected tracked vehicle");
                Progress=$"{splits[split]} {repeat+1}/{repetitions[split]} {variant}";
                exporter.CaptureOneForDataset();
                var plan=new PlanRow {split=splits[split],kind=kind,variant=variant,seed=seed,normal_companions=companions,
                    session=Path.GetFileName(exporter.RunDirectory),camera_fov=camera.fieldOfView,
                    target_world=director.Facility!=null?director.Facility.reference_position_world:new float[0],companion_x=positions};
                File.AppendAllText(Path.Combine(root,"capture-plan.jsonl"),JsonUtility.ToJson(plan)+"\n");
                exporter.CompleteManualDataset(); Destroy(exporter);
                if(companionRoot!=null) { companionRoot.SetActive(false); Destroy(companionRoot); }
                yield return null;
            }
            camera.fieldOfView=oldFov; camera.transform.position=oldPosition; director.incidentXRange=oldRange;
            director.useMarkedDelineatorRegion=oldMarkedDelineatorRegion;
            Time.captureDeltaTime=0; Finished=true; Progress="complete";
            File.WriteAllText(Path.Combine(root,"capture-complete.txt"),DateTime.Now.ToString("O"));
        }

        static GameObject Part(Transform parent,string name,Vector3 position,Vector3 scale,Material material)
        {
            var obj=GameObject.CreatePrimitive(PrimitiveType.Cube); obj.name=name; obj.transform.SetParent(parent,true);
            obj.transform.position=position; obj.transform.localScale=scale; obj.GetComponent<Renderer>().sharedMaterial=material;
            var collider=obj.GetComponent<Collider>(); if(collider!=null) Destroy(collider); return obj;
        }
        static void AddNormalPost(Transform parent,Vector3 position,Material material)
        {
            var pole=Part(parent,"Companion_Delineator_Normal",position+Vector3.up*.45f,new Vector3(.12f,.9f,.12f),material);
            var color=new MaterialPropertyBlock(); color.SetColor("_BaseColor",new Color(1f,.28f,.02f)); color.SetColor("_Color",new Color(1f,.28f,.02f));
            pole.GetComponent<Renderer>().SetPropertyBlock(color); pole.AddComponent<TrackedObject>().className="delineator_normal";
        }
        static void AddNormalGuardrail(Transform parent,Vector3 position,Material material)
        {
            var group=new GameObject("Companion_Guardrail_Normal"); group.transform.SetParent(parent,true);
            for(int i=-1;i<=1;i++) Part(group.transform,"Beam",position+new Vector3(i*.8f,.65f,0),new Vector3(.8f,.2f,.09f),material);
            foreach(int i in new[]{-1,1}) Part(group.transform,"Post",position+new Vector3(i*.96f,.32f,0),new Vector3(.1f,.64f,.1f),material);
            group.AddComponent<TrackedObject>().className="guardrail_normal";
        }
    }
}
#endif
